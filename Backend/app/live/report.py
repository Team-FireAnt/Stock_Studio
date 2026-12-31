"""매매 전략이 낸 손익(FE-MY-06). 지금 연결된 계좌의 것만, 계좌를 처음으로 돌린 뒤부터 센다."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app import accounts, db, shapes
from app.clients.market import Quote
from app.ledger import bar_end
from app.money import Lot
from app.trades import Trade, exit_kind, performance, slippage
from shared import clock, market_calendar

_SCOPE = "account_id = %(account)s AND source = 'strategy' AND ordered_t >= %(since)s"
# 손익을 셈하는 데 쓰는 칸만 읽는다. 오래 켜 둔 전략은 주문이 수만 건이다
_COUNTED = (
    "id, code, side, filled_shares, filled_amount, fee, tax, signal_price, order_reason, unfilled, ordered_t,"
    " CASE WHEN side = 'sell' THEN conditions END AS conditions"
)


async def list_orders(
    conn: db.Connection, user_id: int, *, code: str | None, first_t: int | None, last_t: int | None, before: int | None, limit: int
) -> tuple[list[dict[str, Any]], bool]:
    """전략이 낸 주문을 최신 것부터. `limit`은 주문의 수이고, 나눠 체결된 주문은 여러 줄이 된다."""
    account = await accounts.active(conn, user_id)
    params = {
        "user": user_id, "account": account["id"], "since": account["reset_at"], "code": code,
        "first": first_t, "last": last_t, "before": before, "limit": limit + 1,
    }
    rows = await db.many(
        conn,
        # 거래의 번호는 거래 목록(build)과 같은 순서로 센다.
        f"SELECT o.*, CASE WHEN side = 'sell' AND filled_shares > 0 AND {_SCOPE} THEN"
        f" (SELECT count(*) FROM orders WHERE {_SCOPE} AND side = 'sell' AND filled_shares > 0 AND id <= o.id) END AS trade_no"
        " FROM orders o WHERE user_id = %(user)s AND source = 'strategy' AND (%(code)s::text IS NULL OR code = %(code)s)"
        " AND (%(first)s::float8 IS NULL OR COALESCE(filled_t, updated_t) >= %(first)s)"
        " AND (%(last)s::float8 IS NULL OR ordered_t <= %(last)s) AND (%(before)s::bigint IS NULL OR id < %(before)s)"
        " ORDER BY id DESC LIMIT %(limit)s",
        params,
    )
    page = rows[:limit]
    fills = await fills_of(conn, [row["id"] for row in page])
    return [line for row in page for line in shapes.live_orders(row, fills[row["id"]], row["trade_no"])], len(rows) > limit


async def fills_of(conn: db.Connection, order_ids: Sequence[int]) -> dict[int, list[db.Row]]:
    found: dict[int, list[db.Row]] = {order_id: [] for order_id in order_ids}
    if order_ids:
        for row in await db.many(conn, "SELECT * FROM order_fills WHERE order_id = ANY(%s) ORDER BY id", (list(order_ids),)):
            found[row["order_id"]].append(row)
    return found


async def strategy_lots(conn: db.Connection, account_id: int) -> dict[str, list[Lot]]:
    """종목마다 전략들이 산 몫. 전략을 바꿔 켰으면 한 종목에 여럿일 수 있다."""
    rows = await db.many(conn, "SELECT * FROM strategy_holdings WHERE account_id = %s ORDER BY first_t", (account_id,))
    found: dict[str, list[Lot]] = {}
    for row in rows:
        found.setdefault(row["code"], []).append(accounts.lot_of(row))
    return found


async def profit(conn: db.Connection, account: db.Row, quotes: Mapping[str, Quote]) -> int | None:
    """전략이 낸 손익(원). 갖고 있는 것은 현재가로 셈하고, 현재가를 모르면 None이다."""
    realized = await db.value(
        conn,
        "SELECT COALESCE(sum(f.price * f.shares - f.fee - f.tax - f.lot_cost - f.lot_buy_fee), 0) FROM order_fills f"
        " JOIN orders o ON o.id = f.order_id WHERE o.account_id = %(account)s AND o.source = 'strategy' AND o.ordered_t >= %(since)s"
        " AND f.side = 'sell'",
        {"account": account["id"], "since": account["reset_at"]},
    )
    total = int(realized)
    for code, lots in (await strategy_lots(conn, account["id"])).items():
        price = quotes[code].price if code in quotes else None
        if price is None:
            return None
        total += sum(price * lot.shares - lot.cost - lot.buy_fee for lot in lots)
    return total


async def build(conn: db.Connection, user_id: int, quotes: Mapping[str, Quote]) -> dict[str, Any]:
    """`GET /api/live/report`에서 지난 실행을 뺀 것."""
    account = await accounts.active(conn, user_id)
    scope = {"account": account["id"], "since": account["reset_at"]}
    rows = await db.many(conn, f"SELECT {_COUNTED} FROM orders WHERE {_SCOPE} ORDER BY id", scope)
    fills = await fills_of(conn, [row["id"] for row in rows if row["side"] == "sell" and row["filled_shares"]])
    snapshot = await accounts.load(conn, account)
    snapshot.quotes = quotes
    lots = await strategy_lots(conn, account["id"])
    trades = [_closed(row, fills[row["id"]]) for row in rows if row["side"] == "sell" and row["filled_shares"]]
    trades += [_open(code, lot, quotes.get(code)) for code, items in lots.items() for lot in items]
    curve = await db.many(
        conn, "SELECT t, value FROM live_profits WHERE account_id = %(account)s AND t >= %(since)s ORDER BY t", scope
    )
    points = [[row["t"], row["value"]] for row in curve]
    now_profit = await profit(conn, account, quotes)
    if now_profit is not None and rows:
        points.append([int(clock.now()), now_profit])
    filled = [row for row in rows if row["filled_shares"]]
    summary = {
        "return_pct": None,  # 시작 금액이 없다(FE-RUN-14)
        "pnl": now_profit,
        "trade_count": len(filled),
        **performance(trades),
        "mdd_pct": None,
        "mdd_t": None,
        "fees": sum(row["fee"] for row in filled),
        "taxes": sum(row["tax"] for row in filled),
        "slippage_pct": slippage(
            (row["side"], row["signal_price"], row["filled_amount"] / row["filled_shares"], row["filled_shares"]) for row in filled
        ),
        "days": len(market_calendar.trading_days(clock.to_kst(rows[0]["ordered_t"]).date(), clock.today())) if rows else 0,
        "blocked": sum(row["unfilled"] == "no_cash" and row["side"] == "buy" for row in rows),
    }
    total = snapshot.total
    return {
        "holdings": [
            shapes.holding(code, _merged(items), quotes.get(code), min(snapshot.orderable_shares(code), sum(lot.shares for lot in items)), total)
            for code, items in lots.items()
        ],
        "trades": [shapes.trade(number, trade) for number, trade in enumerate(trades, 1)],
        "equity": {"columns": ["t", "value"], "rows": points},
        "summary": shapes.summary(summary),
    }


def _closed(row: db.Row, fills: list[db.Row]) -> Trade:
    """판 주문 하나가 거래 하나다. 여러 번에 나눠 체결됐으면 평균 가격과 마지막 체결의 때를 쓴다."""
    shares = row["filled_shares"]
    cost, buy_fee = sum(fill["lot_cost"] for fill in fills), sum(fill["lot_buy_fee"] for fill in fills)
    return Trade(
        code=row["code"],
        shares=shares,
        buy_t=bar_end(min(fill["lot_first_t"] for fill in fills)),
        buy_price=cost / shares,
        sell_t=fills[-1]["bar_t"],
        sell_price=row["filled_amount"] / shares,
        exit=exit_kind(row["order_reason"], row["conditions"] or []),
        pnl=row["filled_amount"] - row["fee"] - row["tax"] - cost - buy_fee,
        basis=cost + buy_fee,
        cost=row["fee"] + row["tax"] + buy_fee,
    )


def _open(code: str, lot: Lot, quote: Quote | None) -> Trade:
    price = quote.price if quote else None
    basis = lot.cost + lot.buy_fee
    return Trade(
        code=code,
        shares=lot.shares,
        buy_t=bar_end(lot.first_t),
        buy_price=lot.average,
        sell_t=None,
        sell_price=None,
        exit="open",
        pnl=None if price is None else price * lot.shares - basis,
        basis=basis,
        cost=lot.buy_fee,
    )


def _merged(lots: Sequence[Lot]) -> Lot:
    return Lot(sum(lot.shares for lot in lots), sum(lot.cost for lot in lots), sum(lot.buy_fee for lot in lots), min(lot.first_t for lot in lots))

