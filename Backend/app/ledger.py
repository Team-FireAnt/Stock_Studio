"""체결 하나를 주문, 계좌, 전략의 몫에 함께 적는다.

모든 함수는 계좌의 줄을 잠근 트랜잭션 안에서 부른다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app import accounts, db, events
from app.accounts import Snapshot
from app.money import add_buy, cost_of, drop_shares, take_sell
from shared import clock


async def fill(
    conn: db.Connection, snapshot: Snapshot, order: db.Row, price: int, shares: int, t: float, cum_volume: int | None
) -> db.Row:
    """`cum_volume`은 이 체결을 만든 시장 체결의 순서다. 호가로 바로 체결했으면 None이다.

    수수료와 세금은 주문 전체의 금액으로 셈한다. 그래야 나눠 체결돼도 합이 한 번에 체결된 것과 같다.
    """
    amount = price * shares
    filled_amount = order["filled_amount"] + amount
    is_buy = order["side"] == "buy"
    fee = cost_of(filled_amount, order["fee_pct"]) - order["fee"]
    tax = 0 if is_buy else cost_of(filled_amount, order["tax_pct"]) - order["tax"]
    code, account_id = order["code"], snapshot.account["id"]
    held = snapshot.holdings.get(code)
    if is_buy:
        lot, profit = add_buy(held, shares, amount, fee, t), None
        cash = -(amount + fee)
    else:
        assert held is not None
        sale = take_sell(held, shares, amount, fee, tax)
        lot, profit = sale.left, sale.profit
        cash = amount - fee - tax
    account = await db.one(
        conn,
        "UPDATE accounts SET cash = cash + %s, realized = realized + %s WHERE id = %s RETURNING *",
        (cash, profit or 0, account_id),
    )
    assert account is not None
    await accounts.save_lot(conn, account_id, code, lot)
    snapshot.account = account
    snapshot.holdings.pop(code, None)
    if lot is not None:
        snapshot.holdings[code] = lot
    sold = await _share_with_strategies(conn, order, lot.shares if lot else 0, shares, amount, fee, tax, t)
    await conn.execute(
        "INSERT INTO order_fills (order_id, account_id, code, side, t, bar_t, price, shares, fee, tax, profit, cum_volume,"
        " lot_cost, lot_buy_fee, lot_first_t) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (order["id"], account_id, code, order["side"], t, bar_end(t), price, shares, fee, tax, profit, cum_volume, *sold),
    )
    saved = await db.one(
        conn,
        "UPDATE orders SET filled_shares = filled_shares + %s, filled_amount = %s, fee = fee + %s, tax = tax + %s,"
        " filled_t = %s, updated_t = %s, seen_volume = GREATEST(seen_volume, %s) WHERE id = %s RETURNING *",
        (shares, filled_amount, fee, tax, t, clock.now(), cum_volume or 0, order["id"]),
    )
    assert saved is not None
    return saved


async def set_status(
    conn: db.Connection, order: Mapping[str, Any], status: str, unfilled: str | None = None, reason: str | None = None
) -> db.Row:
    row = await db.one(
        conn,
        "UPDATE orders SET status = %s, unfilled = %s, reason = %s, updated_t = %s WHERE id = %s RETURNING *",
        (status, unfilled, reason, clock.now(), order["id"]),
    )
    assert row is not None
    return row


async def announce(conn: db.Connection, order: db.Row) -> db.Row:
    """화면과 전략 실행에 주문이 바뀌었다고 알린다."""
    await events.publish(conn, "order", user=order["user_id"], id=order["id"], code=order["code"], live=order["live_id"])
    return order


def bar_end(t: float) -> int:
    """이 체결이 든 1분봉이 끝나는 때. 10:03:00부터 10:03:59까지가 10:04에 끝나는 봉이다."""
    return int(t // 60) * 60 + 60


async def _share_with_strategies(
    conn: db.Connection, order: db.Row, account_shares: int, shares: int, amount: int, fee: int, tax: int, t: float
) -> tuple[int | None, int | None, float | None]:
    """전략이 산 몫을 따로 센다. 전략의 매도면 판 몫의 산 값, 매수 수수료, 처음 산 때를 돌려준다.

    사용자가 전략이 산 주식까지 팔았으면 전략의 몫을 줄이고 전략 실행에 알린다.
    """
    account_id, code = order["account_id"], order["code"]
    rows = await db.many(
        conn, "SELECT * FROM strategy_holdings WHERE account_id = %s AND code = %s ORDER BY strategy_id", (account_id, code)
    )
    if order["source"] == "strategy":
        mine = next((accounts.lot_of(row) for row in rows if row["strategy_id"] == order["strategy_id"]), None)
        if order["side"] == "buy":
            await accounts.save_strategy_lot(conn, account_id, order["strategy_id"], code, add_buy(mine, shares, amount, fee, t))
            return None, None, None
        assert mine is not None
        sale = take_sell(mine, shares, amount, fee, tax)
        await accounts.save_strategy_lot(conn, account_id, order["strategy_id"], code, sale.left)
        return sale.cost, sale.buy_fee, mine.first_t
    excess = sum(row["shares"] for row in rows) - account_shares
    for row in rows:
        if excess <= 0:
            break
        dropped = min(excess, row["shares"])
        excess -= dropped
        await accounts.save_strategy_lot(conn, account_id, row["strategy_id"], code, drop_shares(accounts.lot_of(row), dropped))
        await events.publish(conn, "strategy_position", user=order["user_id"], strategy=row["strategy_id"], code=code)
    return None, None, None
