"""계좌의 돈, 보유, 손익.

돈이나 주식을 바꾸기 전에는 반드시 `lock()`으로 그 계좌의 줄을 잠근다. 서비스 서버와 전략 실행이 함께 바꾼다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from app import config, db
from app.clients.market import Quote
from app.errors import Refused, not_found
from app.money import Lot, cost_of
from shared import clock, market_calendar

OPEN_STATUSES = ("armed", "waiting", "partial")
_WAITING = ("waiting", "partial")


@dataclass
class Snapshot:
    """한 순간의 계좌. 시세를 모르는 종목이 있으면 그것에 기대는 값은 None이다."""

    account: db.Row
    holdings: dict[str, Lot]
    open_orders: list[db.Row]
    fills_today: list[db.Row]
    quotes: Mapping[str, Quote] = field(default_factory=dict)

    @property
    def codes(self) -> set[str]:
        """손익을 셈하는 데 시세가 필요한 종목. 오늘 다 판 종목도 전일 종가가 필요하다."""
        return set(self.holdings) | {fill["code"] for fill in self.fills_today}

    # --- 주문할 수 있는 돈과 주식 ---

    @property
    def orderable_cash(self) -> int:
        return self.account["cash"] - sum(reserved_cash(order) for order in self.open_orders)

    def orderable_shares(self, code: str) -> int:
        held = self.holdings[code].shares if code in self.holdings else 0
        return held - sum(
            order["shares"] - order["filled_shares"]
            for order in self.open_orders
            if order["code"] == code and order["side"] == "sell" and order["status"] in _WAITING
        )

    # --- 평가와 손익 ---

    def value_of(self, code: str) -> int | None:
        quote = self.quotes.get(code)
        return None if quote is None or quote.price is None else quote.price * self.holdings[code].shares

    @property
    def stock_value(self) -> int | None:
        return _sum_known(self.value_of(code) for code in self.holdings)

    @property
    def total(self) -> int | None:
        stocks = self.stock_value
        return None if stocks is None else self.account["cash"] + stocks

    @property
    def unrealized(self) -> int | None:
        """평가 손익. 살 때 낸 수수료를 뺀다. 그래야 시작 금액 + 확정 + 평가 = 총 평가가 된다."""
        stocks = self.stock_value
        return None if stocks is None else stocks - sum(lot.cost + lot.buy_fee for lot in self.holdings.values())

    @property
    def today(self) -> int | None:
        """오늘 손익. 지난 거래일의 종가로 셈한 계좌와 지금 계좌의 차이다."""
        return _sum_known(profits_today(self.holdings, self.fills_today, self.quotes).values())

    # --- 거래 헌법이 보는 값 ---

    @property
    def bought_today(self) -> int:
        """오늘 산 금액과, 기다리는 매수 주문이 다 체결되면 쓸 금액."""
        filled = sum(fill["price"] * fill["shares"] for fill in self.fills_today if fill["side"] == "buy")
        return filled + sum(_waiting_amount(order) for order in self.open_orders)

    @property
    def loss_today(self) -> int:
        return loss_of(profits_today(self.holdings, self.fills_today, self.quotes))

    @property
    def safe_total(self) -> int:
        """비중을 셈할 총액. 현재가를 모르는 종목은 산 값으로 센다. 모른다고 한도를 풀지 않는다."""
        return self.account["cash"] + sum(self.safe_value(code) for code in self.holdings)

    def safe_value(self, code: str) -> int:
        if code not in self.holdings:
            return 0
        value = self.value_of(code)
        return self.holdings[code].cost if value is None else value

    def committed_to(self, code: str) -> int:
        """이 종목에 들어 있는 돈. 기다리는 매수 주문까지 센다."""
        return self.safe_value(code) + sum(_waiting_amount(order) for order in self.open_orders if order["code"] == code)


def profits_today(
    holdings: Mapping[str, Lot], fills_today: Iterable[Mapping[str, Any]], quotes: Mapping[str, Quote]
) -> dict[str, int | None]:
    """종목마다의 오늘 손익. 시세를 모르면 None이다.

    오늘의 체결만 있으면 어제의 보유를 되짚을 수 있어서, 날마다 잔고를 따로 적어 두지 않는다.
    """
    flow: Counter[str] = Counter({code: 0 for code in holdings})
    net: Counter[str] = Counter()
    for fill in fills_today:
        code, amount = fill["code"], fill["price"] * fill["shares"]
        if fill["side"] == "buy":
            flow[code] -= amount + fill["fee"]
            net[code] += fill["shares"]
        else:
            flow[code] += amount - fill["fee"] - fill["tax"]
            net[code] -= fill["shares"]
    profits: dict[str, int | None] = {}
    for code, cash in flow.items():
        quote = quotes.get(code)
        price, prev_close = (quote.price, quote.prev_close) if quote else (None, None)
        now = holdings[code].shares if code in holdings else 0
        before = now - net[code]
        if (now and price is None) or (before and prev_close is None):
            profits[code] = None
        else:
            profits[code] = cash + now * (price or 0) - before * (prev_close or 0)
    return profits


def loss_of(profits: Mapping[str, int | None]) -> int:
    """오늘 손실의 크기. 이익이면 0이다. 시세를 모르는 종목이 있어도 아는 종목의 손실은 센다."""
    return max(0, -sum(profit for profit in profits.values() if profit is not None))


def reserved_cash(order: Mapping[str, Any]) -> int:
    """기다리는 매수 주문이 다 체결되면 나갈 돈(수수료까지)."""
    if order["side"] != "buy" or order["status"] not in _WAITING:
        return 0
    rest = (order["shares"] - order["filled_shares"]) * order["limit_price"]
    return rest + cost_of(order["filled_amount"] + rest, order["fee_pct"]) - order["fee"]


def _waiting_amount(order: Mapping[str, Any]) -> int:
    if order["side"] != "buy" or order["status"] not in _WAITING:
        return 0
    return (order["shares"] - order["filled_shares"]) * order["limit_price"]


def _sum_known(values: Iterable[int | None]) -> int | None:
    total = 0
    for value in values:
        if value is None:
            return None
        total += value
    return total


# --- 읽기와 잠그기 ---


async def open_mock(conn: db.Connection, user_id: int) -> None:
    now = clock.now()
    await conn.execute(
        "INSERT INTO accounts (user_id, kind, broker, active, start_cash, cash, created, reset_at)"
        " VALUES (%s, 'mock', NULL, true, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (user_id, config.START_CASH, config.START_CASH, now, now),
    )


async def start_over(conn: db.Connection, account_id: int) -> None:
    """모의 계좌를 시작 금액만 있는 처음으로 돌린다. 이보다 앞의 체결은 손익 셈에 넣지 않는다."""
    await conn.execute("DELETE FROM holdings WHERE account_id = %s", (account_id,))
    await conn.execute("DELETE FROM strategy_holdings WHERE account_id = %s", (account_id,))
    await conn.execute("UPDATE accounts SET cash = start_cash, realized = 0, reset_at = %s WHERE id = %s", (clock.now(), account_id))


async def active(conn: db.Connection, user_id: int) -> db.Row:
    row = await db.one(conn, "SELECT * FROM accounts WHERE user_id = %s AND active", (user_id,))
    if row is None:
        raise not_found("계좌를 찾지 못했어요.")
    return row


async def lock(conn: db.Connection, account_id: int) -> db.Row:
    row = await db.one(conn, "SELECT * FROM accounts WHERE id = %s FOR UPDATE", (account_id,))
    if row is None:
        raise not_found("계좌를 찾지 못했어요.")
    return row


async def lock_active(conn: db.Connection, user_id: int) -> db.Row:
    """지금 연결된 계좌를 잠근다. 잠그는 사이에 다른 계좌로 바뀌었으면 바뀐 것을 잠근다."""
    for _ in range(3):
        row = await lock(conn, (await active(conn, user_id))["id"])
        if row["active"]:
            return row
    raise Refused(409, "busy", "계좌를 바꾸는 중이니 잠시 뒤에 다시 해 주세요.")


async def load(conn: db.Connection, account: db.Row) -> Snapshot:
    """시세를 뺀 계좌의 모습. 시세는 부르는 쪽이 `quotes`에 채운다."""
    held = await db.many(conn, "SELECT * FROM holdings WHERE account_id = %s ORDER BY first_t, code", (account["id"],))
    open_orders = await db.many(
        conn,
        "SELECT * FROM orders WHERE account_id = %s AND status IN ('armed', 'waiting', 'partial') ORDER BY id",
        (account["id"],),
    )
    since = max(clock.day_start(market_calendar.latest_trading_day(clock.now())), account["reset_at"])
    fills = await db.many(
        conn,
        "SELECT code, side, price, shares, fee, tax, t FROM order_fills WHERE account_id = %s AND t >= %s ORDER BY id",
        (account["id"], since),
    )
    return Snapshot(account, {row["code"]: lot_of(row) for row in held}, open_orders, fills)


def lot_of(row: Mapping[str, Any]) -> Lot:
    return Lot(row["shares"], row["cost"], row["buy_fee"], row["first_t"])


async def save_lot(conn: db.Connection, account_id: int, code: str, lot: Lot | None) -> None:
    if lot is None:
        await conn.execute("DELETE FROM holdings WHERE account_id = %s AND code = %s", (account_id, code))
        return
    await conn.execute(
        "INSERT INTO holdings (account_id, code, shares, cost, buy_fee, first_t) VALUES (%s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (account_id, code) DO UPDATE SET shares = EXCLUDED.shares, cost = EXCLUDED.cost, buy_fee = EXCLUDED.buy_fee",
        (account_id, code, lot.shares, lot.cost, lot.buy_fee, lot.first_t),
    )


async def save_strategy_lot(conn: db.Connection, account_id: int, strategy_id: int, code: str, lot: Lot | None) -> None:
    if lot is None:
        await conn.execute(
            "DELETE FROM strategy_holdings WHERE account_id = %s AND strategy_id = %s AND code = %s", (account_id, strategy_id, code)
        )
        return
    await conn.execute(
        "INSERT INTO strategy_holdings (account_id, strategy_id, code, shares, cost, buy_fee, first_t)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (account_id, strategy_id, code)"
        " DO UPDATE SET shares = EXCLUDED.shares, cost = EXCLUDED.cost, buy_fee = EXCLUDED.buy_fee",
        (account_id, strategy_id, code, lot.shares, lot.cost, lot.buy_fee, lot.first_t),
    )
