"""모의 주문을 내고, 고치고, 취소하고, 체결한다(FE-ACCT-07~10).

직접 낸 주문과 매매 전략의 주문이 같은 길을 지난다. 순서는 늘 같다.
시세를 받아 둔다 → 계좌의 줄을 잠근다 → 거래 헌법과 돈을 살핀다 → 호가로 바로 체결한다 → 나머지는 기다리거나 취소한다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from app import accounts, alerts, config, constitution, db, events, ledger
from app.accounts import Snapshot
from app.clients.market import MarketClient, MarketUnavailable, Quote
from app.errors import Refused, bad_input, not_found
from app.korean import closed_reason, won
from app.matching import BOOK_LEVELS, MarketTrade, Orderbook, is_reached, match_trade, walk_book
from app.money import cost_of
from shared import clock, market_calendar, tick_size

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LiveTag:
    """매매 전략이 낸 주문에 붙는 것."""

    live_id: str
    epoch: int
    vm_order_id: str
    strategy_id: int
    strategy_name: str
    reason: str  # "strategy" | "stop_loss"
    judged_t: int
    signal_price: float | None
    conditions: list[dict[str, Any]]
    had_gap: bool = False  # 판단한 봉에 빠진 체결이 있었다
    expires_t: float | None = None


@dataclass(frozen=True)
class Draft:
    """내려는 주문."""

    code: str
    side: str
    order_type: str
    shares: int
    limit_price: int | None = None
    trigger_price: int | None = None
    fee_pct: Decimal = config.FEE_PCT
    tax_pct: Decimal = config.TAX_PCT
    live: LiveTag | None = None


class Blocked(Refused):
    """거래 헌법에 막혔다."""

    def __init__(self, block: constitution.Block, name: str, price: int | None) -> None:
        super().__init__(409, "blocked", block.message, rule=block.rule)
        self.block = block
        self.stock_name = name
        self.price = price


async def submit(database: db.Database, market: MarketClient, user_id: int, draft: Draft) -> db.Row:
    """직접 낸 주문. 막히거나 거절되면 까닭을 던지고 주문을 남기지 않는다. 거래 헌법에 막힌 것은 목록에 적는다."""
    _check_hours()
    view = await _look(database, market, user_id, draft.code)
    try:
        async with database.begin() as conn:
            account = await accounts.lock_active(conn, user_id)
            return await _place(conn, account, draft, view)
    except Blocked as blocked:
        await _note_block(database, user_id, draft, blocked)
        raise


async def submit_for_strategy(
    database: db.Database, market: MarketClient, user_id: int, account_id: int, draft: Draft
) -> db.Row | None:
    """매매 전략의 주문. 거절되어도 까닭과 함께 남긴다(FE-RUN-13, 14).

    같은 주문을 두 번 부르면 처음 것을 돌려준다. 그사이 전략이 꺼졌으면 내지 않고 None을 돌려준다.
    """
    live = draft.live
    assert live is not None
    try:
        _check_hours()
        view = await _look(database, market, user_id, draft.code)
        async with database.begin() as conn:
            account = await accounts.lock(conn, account_id)
            known = await _find_strategy_order(conn, live)
            if known is not None:
                return known
            if not await _is_on(conn, live, account_id):
                return None
            return await _place(conn, account, draft, view)
    except Refused as refused:
        return await reject_for_strategy(database, user_id, account_id, draft, refused)


async def reject_for_strategy(
    database: db.Database, user_id: int, account_id: int, draft: Draft, refused: Refused
) -> db.Row:
    """내지 못한 전략의 주문을 까닭과 함께 남긴다."""
    live = draft.live
    assert live is not None
    async with database.begin() as conn:
        await accounts.lock(conn, account_id)
        known = await _find_strategy_order(conn, live)
        if known is not None:
            return known
        name = refused.stock_name if isinstance(refused, Blocked) else await _known_name(conn, live, draft.code)
        order = await _insert(
            conn, {"id": account_id, "user_id": user_id}, draft, name,
            status="rejected", reason=refused.message, unfilled=_unfilled_name(refused, draft.side),
        )
        await _alert_rejected(conn, order, refused)
        await ledger.announce(conn, order)
    if isinstance(refused, Blocked):
        await _note_block(database, user_id, draft, refused)
    return order


async def amend(
    database: db.Database, market: MarketClient, user_id: int, order_id: int, limit_price: int | None, shares: int | None
) -> db.Row:
    """기다리는 주문의 가격과 수량을 고친다. `shares`는 이미 체결된 것까지 더한 전체 수량이다."""
    if limit_price is None and shares is None:
        raise bad_input("고칠 가격이나 수량을 적어 주세요.")
    _check_hours()
    async with database.begin() as conn:
        code = (await _own_order(conn, user_id, order_id))["code"]
    view = await _look(database, market, user_id, code)
    changed: db.Row = {}
    try:
        async with database.begin() as conn:
            account, order = await _lock_order(conn, order_id)
            _check_amendable(order, limit_price, shares)
            changed = order | {
                "limit_price": order["limit_price"] if limit_price is None else limit_price,
                "shares": order["shares"] if shares is None else shares,
            }
            _check_price_and_shares(_draft_of(changed), view)
            snapshot = await _load_without(conn, account, order_id, view)
            now = clock.now()
            saved = await _update(
                conn, order_id, limit_price=changed["limit_price"], shares=changed["shares"],
                waiting_since=now, updated_t=now, seen_volume=view.volume_today(code),
            )
            grew = _rest_amount(changed) > _rest_amount(order)
            if saved["status"] == "armed":
                await _check_armed(conn, snapshot, saved, check_limits=grew, repeat=False)
                return await ledger.announce(conn, saved)
            return await _execute(conn, snapshot, saved, view, check_limits=grew, repeat=False)
    except Blocked as blocked:
        await _note_block(database, user_id, _draft_of(changed), blocked)
        raise


async def cancel(database: db.Database, user_id: int, order_id: int) -> db.Row:
    async with database.begin() as conn:
        await _own_order(conn, user_id, order_id)
        _, order = await _lock_order(conn, order_id)
        if order["status"] not in accounts.OPEN_STATUSES:
            raise Refused(409, "not_open", "이미 끝난 주문이라 취소할 수 없으니 주문 목록에서 결과를 확인해 주세요.")
        return await close(conn, order, "cancelled", "직접 취소했어요.")


async def close(conn: db.Connection, order: db.Row, unfilled: str, reason: str) -> db.Row:
    """기다리던 주문을 끝낸다. 이미 체결된 것은 그대로 남는다. 계좌를 잠근 뒤에 부른다."""
    return await ledger.announce(conn, await ledger.set_status(conn, order, "cancelled", unfilled, reason))


async def close_live(conn: db.Connection, live_id: str, reason: str) -> None:
    """매매 전략의 기다리는 주문을 체결되지 않은 것으로 남긴다(FE-RUN-11). 계좌를 잠근 뒤에 부른다."""
    rows = await db.many(
        conn, "SELECT * FROM orders WHERE live_id = %s AND status IN ('armed', 'waiting', 'partial')", (live_id,)
    )
    for row in rows:
        await close(conn, row, "cancelled", reason)


async def cancel_for_stop_loss(database: db.Database, order_id: int) -> db.Row:
    """손절이 먼저라서 전략의 기다리던 주문을 거둔다(Alchemy 명세 12.3). 그사이 끝났으면 그대로 둔다."""
    async with database.begin() as conn:
        _, order = await _lock_order(conn, order_id)
        if order["status"] not in accounts.OPEN_STATUSES:
            return order
        return await close(conn, order, "cancelled", "손절해야 해서 기다리던 주문을 취소했어요.")


async def fill_from_trade(database: db.Database, order_id: int, trade: MarketTrade) -> int:
    """기다리던 지정가 주문을 시장 체결로 채우고 채운 수량을 돌려준다.

    같은 체결이 두 번 와도 한 번만 채우고, 한 사람의 주문들이 체결 하나의 수량을 나눠 쓴다.
    """
    async with database.begin() as conn:
        account, order = await _lock_order(conn, order_id)
        if not is_fillable(order, trade):
            return 0
        left = order["shares"] - order["filled_shares"]
        shares = match_trade(order["side"], order["limit_price"], left, trade.price, await _unused_volume(conn, order, trade))
        if shares == 0:
            return 0
        snapshot = await accounts.load(conn, account)
        order = await ledger.fill(conn, snapshot, order, order["limit_price"], shares, float(trade.t), trade.cum_volume)
        order = await ledger.set_status(conn, order, "filled" if shares == left else "partial")
        if order["status"] == "filled":
            await _alert_filled(conn, order)
        await ledger.announce(conn, order)
        return shares


async def fire_trigger(database: db.Database, market: MarketClient, order_id: int, trade: MarketTrade) -> bool:
    """조건 가격에 닿은 주문을 낸다. 그때 막히거나 돈이 모자라면 까닭과 함께 끝낸다.

    시세 서버가 답하지 않으면 그대로 두고 False를 돌려준다. 다음 체결 때 다시 본다.
    """
    async with database.begin() as conn:
        order = await db.one(conn, "SELECT * FROM orders WHERE id = %s", (order_id,))
    if order is None or not is_triggered(order, trade):
        return False
    try:
        view = await _look(database, market, order["user_id"], order["code"])
    except MarketUnavailable:
        return False
    try:
        async with database.begin() as conn:
            account, order = await _lock_order(conn, order_id)
            if not is_triggered(order, trade):
                return False
            snapshot = await _load_without(conn, account, order_id, view)
            now = clock.now()
            placed = await _update(conn, order_id, status="waiting", waiting_since=now, updated_t=now, seen_volume=trade.cum_volume)
            placed = await _execute(conn, snapshot, placed, view, check_limits=True, repeat=False)
            await _alert_triggered(conn, placed)
            return True
    except Refused as refused:
        async with database.begin() as conn:
            _, order = await _lock_order(conn, order_id)
            if order["status"] != "armed":
                return False
            order = await ledger.set_status(conn, order, "rejected", refused.code, refused.message)
            await _alert_rejected(conn, order, refused)
            await ledger.announce(conn, order)
        if isinstance(refused, Blocked):
            await _note_block(database, order["user_id"], _draft_of(order), refused)
        return True


async def expire(database: db.Database, order_id: int, *, day_over: bool) -> None:
    """기다릴 시간이 끝난 주문을 취소한다."""
    async with database.begin() as conn:
        _, order = await _lock_order(conn, order_id)
        if order["status"] not in accounts.OPEN_STATUSES:
            return
        until = "장이 끝날 때까지" if day_over else "정해 둔 시간 안에"
        what = "조건 가격에 닿지 않아서" if order["status"] == "armed" else "다 체결되지 않아서"
        order = await close(conn, order, "expired", f"{until} {what} 취소했어요.")
        filled = f" {order['shares']:,}주 가운데 {order['filled_shares']:,}주만 체결됐어요." if order["filled_shares"] else ""
        await alerts.add(
            conn, order["user_id"], "order", "기다리던 주문을 취소했어요", f"{_describe(order)} {order['reason']}{filled}", link="/my/orders"
        )


async def expire_old(database: db.Database, user_id: int | None = None) -> None:
    """장이 끝났는데 남아 있는 주문과 기다릴 시간이 지난 주문을 취소한다.

    전략 실행 프로그램이 꺼져 있었어도 어제의 주문이 돈을 잡고 있지 않게, 계좌를 읽을 때도 부른다.
    """
    now = clock.now()
    is_closed = market_calendar.session_at(now) == "closed"
    async with database.begin() as conn:
        rows = await db.many(
            conn,
            "SELECT id, expires_t FROM orders WHERE status IN ('armed', 'waiting', 'partial')"
            " AND (%(user)s::bigint IS NULL OR user_id = %(user)s)"
            " AND (day < %(today)s OR (day = %(today)s AND %(closed)s) OR expires_t <= %(now)s) ORDER BY id",
            {"user": user_id, "today": clock.today(), "closed": is_closed, "now": now},
        )
    for row in rows:
        await expire(database, row["id"], day_over=row["expires_t"] is None or row["expires_t"] > now)


def is_fresh(order: Mapping[str, Any], trade: MarketTrade) -> bool:
    """주문을 낸 뒤에 난 체결인지. 거래소 시각은 초까지만 있어 받은 시각도 함께 본다."""
    return (
        clock.to_kst(trade.t).date() == order["day"]
        and trade.t >= int(order["waiting_since"])
        and trade.received >= order["waiting_since"]
        and trade.cum_volume > order["seen_volume"]
    )


def is_fillable(order: Mapping[str, Any], trade: MarketTrade) -> bool:
    if order["status"] not in ("waiting", "partial") or not is_fresh(order, trade):
        return False
    return order["expires_t"] is None or trade.t < order["expires_t"]


def is_triggered(order: Mapping[str, Any], trade: MarketTrade) -> bool:
    return order["status"] == "armed" and is_fresh(order, trade) and is_reached(order["trigger_when"], order["trigger_price"], trade.price)


def is_moved_by(order: Mapping[str, Any], trade: MarketTrade) -> bool:
    """이 체결로 주문이 체결되거나 조건에 닿는지. 주문을 고칠 일이 있을 때만 DB에 묻기 위해 먼저 본다."""
    if order["status"] == "armed":
        return is_triggered(order, trade)
    left = order["shares"] - order["filled_shares"]
    return match_trade(order["side"], order["limit_price"], left, trade.price, trade.volume) > 0 and is_fillable(order, trade)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다.
# ---------------------------------------------------------------------------


def _unfilled_name(refused: Refused, side: str) -> str:
    """체결되지 않은 까닭의 이름. 화면 명세 8.2가 이미 정한 것이 있으면 그것을 쓰고, 나머지는 거절의 code를 그대로 쓴다."""
    if refused.code == "not_enough":
        return "no_cash" if side == "buy" else "no_shares"
    return "no_price" if refused.code == "no_orderbook" else refused.code


@dataclass(frozen=True)
class _View:
    """주문을 살피는 데 쓸 시세. 잠근 채로 다른 서버를 기다리지 않으려고 계좌를 잠그기 전에 받아 둔다."""

    stock: Quote
    quotes: Mapping[str, Quote] = field(default_factory=dict)
    book: Orderbook | None = None
    lowest: int | None = None  # 하한가
    highest: int | None = None  # 상한가

    def volume_today(self, code: str) -> int:
        """주문을 낼 때까지의 누적 거래량. 그 앞의 체결로는 채우지 않는다."""
        quote = self.quotes[code]
        is_today = quote.t is not None and clock.to_kst(quote.t).date() == clock.today()
        return (quote.volume or 0) if is_today else 0


async def _look(database: db.Database, market: MarketClient, user_id: int, code: str) -> _View:
    async with database.begin() as conn:
        snapshot = await accounts.load(conn, await accounts.active(conn, user_id))
    quotes, detail, book = await asyncio.gather(
        market.quotes(snapshot.codes | {code}), market.detail(code), market.orderbook(code)
    )
    if code not in quotes or detail is None:
        raise not_found("종목을 찾지 못했으니 종목을 다시 골라 주세요.")
    if book is not None and not await _is_current(market, book):
        book = None
    return _View(quotes[code], quotes, book, detail.get("lower_limit"), detail.get("upper_limit"))


async def _is_current(market: MarketClient, book: Orderbook) -> bool:
    """낡은 호가로 체결하면 지금은 없는 물량을 산 것이 된다(FE-ACCT-07).

    호가는 바뀔 때만 와서, 조용한 종목의 것은 오래됐어도 지금 호가다. 그래서 오래됐으면 시장 전체에 체결이 오고 있는지로 가린다.
    """
    if clock.to_kst(book.t).date() != clock.today():
        return False
    now = clock.now()
    if now - book.t <= config.FEED_SILENT_SECONDS:
        return True
    last = await market.last_trade_t()
    return last is not None and now - last <= config.FEED_SILENT_SECONDS


async def _place(conn: db.Connection, account: db.Row, draft: Draft, view: _View) -> db.Row:
    _check_price_and_shares(draft, view)
    snapshot = await accounts.load(conn, account)
    snapshot.quotes = view.quotes
    if draft.live is not None and draft.side == "sell":
        draft = await _fit_strategy_sell(conn, snapshot, draft)
    waits = draft.trigger_price is not None
    order = await _insert(
        conn, account, draft, view.stock.name,
        status="armed" if waits else "waiting", trigger_when=_trigger_when(draft, view), seen_volume=view.volume_today(draft.code),
    )
    if waits:
        await _check_armed(conn, snapshot, order, check_limits=True, repeat=True)
        return await ledger.announce(conn, order)
    return await _execute(conn, snapshot, order, view, check_limits=True, repeat=True)


async def _execute(
    conn: db.Connection, snapshot: Snapshot, order: db.Row, view: _View, *, check_limits: bool, repeat: bool
) -> db.Row:
    """돈과 한도를 살핀 뒤, 지금 호가에서 체결할 수 있는 만큼 체결한다."""
    rest = order["shares"] - order["filled_shares"]
    is_market = order["order_type"] == "market"
    if is_market and view.book is None:
        raise Refused(409, "no_orderbook", "지금 호가를 받지 못해서 시장가 주문을 낼 수 없으니 잠시 뒤에 다시 하거나 지정가로 주문해 주세요.")
    matches = walk_book(view.book, order["side"], rest, order["limit_price"]) if view.book else []
    left = rest - sum(match.shares for match in matches)
    if order["side"] == "buy":
        # 시장가로 쓸 돈은 실제로 체결될 만큼이다. 한도는 사람이 사려던 수량 모두로 본다.
        spent = sum(match.price * match.shares for match in matches) if is_market else rest * order["limit_price"]
        asked = spent + left * matches[-1].price if is_market and matches else spent
        if check_limits:
            await _check_constitution(conn, snapshot, order, asked, repeat=repeat)
        _check_cash(snapshot, order, spent)
    else:
        _check_shares(snapshot, order, rest)
    now = clock.now()
    for match in matches:
        order = await ledger.fill(conn, snapshot, order, match.price, match.shares, now, None)
    if left == 0:
        order = await ledger.set_status(conn, order, "filled")
    elif is_market:
        order = await ledger.set_status(conn, order, "cancelled", "no_price", _leftover_reason(order, left))
    elif matches:
        order = await ledger.set_status(conn, order, "partial")
    if order["source"] == "strategy" and order["filled_shares"] and order["status"] != "partial":
        await _alert_filled(conn, order)
    return await ledger.announce(conn, order)


async def _check_armed(conn: db.Connection, snapshot: Snapshot, order: db.Row, *, check_limits: bool, repeat: bool) -> None:
    """조건 주문을 걸 때 미리 살핀다. 돈과 주식을 잡아 두지는 않아서, 조건에 닿으면 다시 살핀다."""
    amount = _rest_amount(order)
    if order["side"] == "sell":
        _check_shares(snapshot, order, order["shares"])
        return
    if check_limits:
        await _check_constitution(conn, snapshot, order, amount, repeat=repeat)
    _check_cash(snapshot, order, amount)


# --- 살피기 ---


def _check_hours() -> None:
    now = clock.now()
    if market_calendar.session_at(now) == "closed":
        raise Refused(409, "closed", closed_reason(now))


def _check_price_and_shares(draft: Draft, view: _View) -> None:
    if not 1 <= draft.shares <= config.ORDER_SHARES_MAX:
        raise bad_input(f"수량은 1주부터 {config.ORDER_SHARES_MAX:,}주 사이로 적어 주세요.")
    if draft.order_type == "limit" and draft.limit_price is None:
        raise bad_input("지정가 주문에는 가격을 적어 주세요.")
    for price in (draft.limit_price, draft.trigger_price):
        if price is None:
            continue
        if price <= 0:
            raise bad_input("가격은 0원보다 크게 적어 주세요.")
        if not tick_size.is_valid_price(price):
            below, above = tick_size.near_prices(price)
            raise Refused(
                422, "invalid_price",
                f"{won(price)}은 호가 단위에 맞지 않으니 가까운 {won(below)}이나 {won(above)}으로 주문해 주세요.", near=[below, above],
            )
        if view.highest is not None and price > view.highest:
            raise Refused(422, "price_limit", f"오늘의 상한가가 {won(view.highest)}이니 그 이하의 가격으로 주문해 주세요.")
        if view.lowest is not None and price < view.lowest:
            raise Refused(422, "price_limit", f"오늘의 하한가가 {won(view.lowest)}이니 그 이상의 가격으로 주문해 주세요.")


async def _check_constitution(conn: db.Connection, snapshot: Snapshot, order: db.Row, amount: int, *, repeat: bool) -> None:
    limits = (await constitution.read(conn, order["user_id"]))["limits"]
    usage = constitution.Usage(
        daily_buy=snapshot.bought_today,
        daily_loss=snapshot.loss_today,
        total=snapshot.safe_total,
        stock_amount=snapshot.committed_to(order["code"]),
        repeated_seconds_ago=await _seconds_since_same(conn, order) if repeat else None,
    )
    block = constitution.find_block(limits, usage, amount, order["name"])
    if block is not None:
        price = order["limit_price"] or order["trigger_price"] or snapshot.quotes[order["code"]].price
        raise Blocked(block, order["name"], price)


async def _seconds_since_same(conn: db.Connection, order: db.Row) -> float | None:
    """똑같은 매수(종목, 종류, 수량, 가격)를 낸 뒤 지난 시간. 하나도 체결되지 않고 끝난 주문은 세지 않는다."""
    last = await db.value(
        conn,
        "SELECT max(ordered_t) FROM orders WHERE account_id = %(account_id)s AND id <> %(id)s AND side = 'buy' AND code = %(code)s"
        " AND order_type = %(order_type)s AND shares = %(shares)s AND limit_price IS NOT DISTINCT FROM %(limit_price)s"
        " AND trigger_price IS NOT DISTINCT FROM %(trigger_price)s"
        " AND (status IN ('armed', 'waiting', 'partial', 'filled') OR filled_shares > 0)",
        {name: order[name] for name in ("account_id", "id", "code", "order_type", "shares", "limit_price", "trigger_price")},
    )
    return None if last is None else order["ordered_t"] - last


def _check_cash(snapshot: Snapshot, order: db.Row, amount: int) -> None:
    fee = cost_of(order["filled_amount"] + amount, order["fee_pct"]) - order["fee"]
    if amount + fee > snapshot.orderable_cash:
        raise Refused(
            409, "not_enough",
            f"수수료까지 {won(amount + fee)}이 필요한데 주문할 수 있는 돈은 {won(max(0, snapshot.orderable_cash))}이니"
            " 수량을 줄여 주세요.",
        )


def _check_shares(snapshot: Snapshot, order: db.Row, shares: int) -> None:
    available = snapshot.orderable_shares(order["code"])
    if shares <= available:
        return
    if available > 0:
        raise Refused(409, "not_enough", f"지금 팔 수 있는 주식이 {available:,}주이니 수량을 줄여 주세요.")
    raise Refused(409, "not_enough", "지금 팔 수 있는 주식이 없으니 보유와 기다리는 매도 주문을 확인해 주세요.")


async def _fit_strategy_sell(conn: db.Connection, snapshot: Snapshot, draft: Draft) -> Draft:
    """전략은 자기가 산 주식만 판다. 사용자가 따로 팔아 모자라면 남은 만큼만 판다(Alchemy 명세 12.3)."""
    assert draft.live is not None
    owned = await db.value(
        conn,
        "SELECT shares FROM strategy_holdings WHERE account_id = %s AND strategy_id = %s AND code = %s",
        (snapshot.account["id"], draft.live.strategy_id, draft.code),
    )
    shares = min(draft.shares, owned or 0, snapshot.orderable_shares(draft.code))
    if shares <= 0:
        raise Refused(409, "not_enough", "이 전략이 산 주식 가운데 지금 팔 수 있는 것이 없어서 주문하지 않았어요.")
    return replace(draft, shares=shares)


def _check_amendable(order: db.Row, limit_price: int | None, shares: int | None) -> None:
    if order["status"] not in accounts.OPEN_STATUSES:
        raise Refused(409, "not_open", "이미 끝난 주문이라 고칠 수 없으니 새로 주문해 주세요.")
    if order["source"] == "strategy":
        raise Refused(409, "strategy_order", "매매 전략이 낸 주문은 고칠 수 없으니, 바꾸려면 취소하고 직접 주문해 주세요.")
    if limit_price is not None and order["order_type"] != "limit":
        raise bad_input("시장가 주문에는 가격이 없으니 수량만 고쳐 주세요.")
    if shares is not None and shares <= order["filled_shares"]:
        raise bad_input(f"이미 {order['filled_shares']:,}주가 체결됐으니 그보다 많은 수량으로 고쳐 주세요.")


def _trigger_when(draft: Draft, view: _View) -> str | None:
    """조건 가격이 지금보다 위면 올라서 닿을 때, 아래면 내려서 닿을 때 주문한다."""
    if draft.trigger_price is None:
        return None
    if view.stock.price is None:
        raise Refused(409, "no_price", "지금 가격을 몰라서 조건 주문을 걸 수 없으니 거래가 시작된 뒤에 다시 해 주세요.")
    return "above" if draft.trigger_price >= view.stock.price else "below"


def _leftover_reason(order: Mapping[str, Any], left: int) -> str:
    if order["filled_shares"] == 0:
        return f"{'팔려는' if order['side'] == 'buy' else '사려는'} 호가가 하나도 없어서 주문을 취소했어요."
    return f"호가 {BOOK_LEVELS}단을 다 채우고도 남은 {left:,}주는 취소했어요."


# --- 주문의 줄 ---


async def _insert(conn: db.Connection, account: Mapping[str, Any], draft: Draft, name: str, **more: Any) -> db.Row:
    now = clock.now()
    live = draft.live
    values: dict[str, Any] = {
        "user_id": account["user_id"],
        "account_id": account["id"],
        "day": clock.today(),
        "code": draft.code,
        "name": name,
        "side": draft.side,
        "order_type": draft.order_type,
        "limit_price": draft.limit_price if draft.order_type == "limit" else None,
        "trigger_price": draft.trigger_price,
        "shares": draft.shares,
        "fee_pct": draft.fee_pct,
        "tax_pct": draft.tax_pct,
        "ordered_t": now,
        "updated_t": now,
        "waiting_since": now,
        "source": "user" if live is None else "strategy",
    }
    if live is not None:
        values |= {
            "live_id": live.live_id,
            "live_epoch": live.epoch,
            "vm_order_id": live.vm_order_id,
            "strategy_id": live.strategy_id,
            "strategy_name": live.strategy_name,
            "order_reason": live.reason,
            "judged_t": live.judged_t,
            "signal_price": live.signal_price,
            "conditions": db.json_value(live.conditions),
            "had_gap": live.had_gap,
            "expires_t": live.expires_t,
        }
    values |= more
    marks = ", ".join(f"%({column})s" for column in values)
    row = await db.one(conn, f"INSERT INTO orders ({', '.join(values)}) VALUES ({marks}) RETURNING *", values)
    assert row is not None
    return row


async def _update(conn: db.Connection, order_id: int, **values: Any) -> db.Row:
    pairs = ", ".join(f"{column} = %({column})s" for column in values)
    row = await db.one(conn, f"UPDATE orders SET {pairs} WHERE id = %(order_id)s RETURNING *", values | {"order_id": order_id})
    assert row is not None
    return row


async def _own_order(conn: db.Connection, user_id: int, order_id: int) -> db.Row:
    row = await db.one(conn, "SELECT * FROM orders WHERE id = %s AND user_id = %s", (order_id, user_id))
    if row is None:
        raise not_found("주문을 찾지 못했어요.")
    return row


async def _lock_order(conn: db.Connection, order_id: int) -> tuple[db.Row, db.Row]:
    """주문이 든 계좌를 먼저 잠그고 주문을 다시 읽는다. 순서가 늘 같아야 서로 기다리며 멈추지 않는다."""
    account_id = await db.value(conn, "SELECT account_id FROM orders WHERE id = %s", (order_id,))
    account = await accounts.lock(conn, account_id)
    order = await db.one(conn, "SELECT * FROM orders WHERE id = %s", (order_id,))
    assert order is not None
    return account, order


async def _load_without(conn: db.Connection, account: db.Row, order_id: int, view: _View) -> Snapshot:
    """이 주문이 잡아 둔 돈과 주식을 뺀 계좌."""
    snapshot = await accounts.load(conn, account)
    snapshot.open_orders = [order for order in snapshot.open_orders if order["id"] != order_id]
    snapshot.quotes = view.quotes
    return snapshot


async def _unused_volume(conn: db.Connection, order: db.Row, trade: MarketTrade) -> int:
    """이 시장 체결에서 이 사람의 다른 주문이 아직 쓰지 않은 수량."""
    used = await db.value(
        conn,
        "SELECT COALESCE(sum(shares), 0) FROM order_fills WHERE account_id = %s AND t = %s AND code = %s AND cum_volume = %s",
        (order["account_id"], trade.t, trade.code, trade.cum_volume),
    )
    return max(0, trade.volume - int(used))


def _draft_of(order: Mapping[str, Any]) -> Draft:
    return Draft(
        code=order["code"],
        side=order["side"],
        order_type=order["order_type"],
        shares=order["shares"],
        limit_price=order["limit_price"],
        trigger_price=order["trigger_price"],
        fee_pct=order["fee_pct"],
        tax_pct=order["tax_pct"],
    )


def _rest_amount(order: Mapping[str, Any]) -> int:
    price = order["limit_price"] or order["trigger_price"] or 0
    return (order["shares"] - order["filled_shares"]) * price


# --- 매매 전략의 주문 ---


async def _find_strategy_order(conn: db.Connection, live: LiveTag) -> db.Row | None:
    return await db.one(
        conn,
        "SELECT * FROM orders WHERE live_id = %s AND live_epoch = %s AND vm_order_id = %s",
        (live.live_id, live.epoch, live.vm_order_id),
    )


async def _is_on(conn: db.Connection, live: LiveTag, account_id: int) -> bool:
    row = await db.one(conn, "SELECT state, epoch, account_id FROM live_runs WHERE id = %s", (live.live_id,))
    return row is not None and (row["state"], row["epoch"], row["account_id"]) == ("on", live.epoch, account_id)


async def _known_name(conn: db.Connection, live: LiveTag, code: str) -> str:
    """시세를 받지 못해 거절할 때 쓸 종목 이름. 켤 때 적어 둔 것이다."""
    names = await db.value(conn, "SELECT names FROM live_runs WHERE id = %s", (live.live_id,))
    return (names or {}).get(code, code)


async def _note_block(database: db.Database, user_id: int, draft: Draft, blocked: Blocked) -> None:
    """막힌 주문의 목록에 적는다. 주문을 되돌린 트랜잭션과 따로 적어야 남는다."""
    async with database.begin() as conn:
        await constitution.note_block(
            conn, user_id=user_id, code=draft.code, name=blocked.stock_name, shares=draft.shares, price=blocked.price,
            block=blocked.block, source="user" if draft.live is None else "strategy", live_id=draft.live.live_id if draft.live else None,
        )
        await events.publish(conn, "constitution", user=user_id)


# --- 알림의 문장 ---


async def _alert_filled(conn: db.Connection, order: db.Row) -> None:
    verb = "샀어요" if order["side"] == "buy" else "팔았어요"
    who = f"{order['strategy_name']} 전략의 주문이 " if order["strategy_name"] else ""
    price = won(order["filled_amount"] / order["filled_shares"])
    await alerts.add(
        conn, order["user_id"], "order", f"{order['name']} {order['filled_shares']:,}주를 {verb}",
        f"{who}평균 {price}에 체결됐어요.", link="/my/orders",
    )


async def _alert_triggered(conn: db.Connection, order: db.Row) -> None:
    if order["status"] == "filled":
        await _alert_filled(conn, order)
        return
    await alerts.add(
        conn, order["user_id"], "order", "조건 가격에 닿아서 주문했어요",
        f"{_describe(order)} {order['reason'] or '체결을 기다리고 있어요.'}", link="/my/orders",
    )


async def _alert_rejected(conn: db.Connection, order: db.Row, refused: Refused) -> None:
    """같은 까닭으로 봉마다 거절되어도 하루에 한 번만 알린다."""
    if refused.code == "first_bar":
        return  # 날마다 있는 일이다. 주문 목록에만 남긴다
    is_blocked = isinstance(refused, Blocked)
    why = refused.block.rule if is_blocked else refused.code
    who = f"{order['strategy_name']} 전략의 " if order["strategy_name"] else "조건에 닿은 "
    await alerts.add(
        conn, order["user_id"], "blocked" if is_blocked else "order",
        f"{who}주문이 거래 헌법에 막혔어요" if is_blocked else f"{who}주문을 내지 못했어요",
        f"{_describe(order)} {refused.message}", link="/my/constitution" if is_blocked else "/my/orders",
        once=f"reject:{order['live_id'] or order['id']}:{order['code']}:{order['side']}:{why}:{clock.today()}",
    )


def _describe(order: Mapping[str, Any]) -> str:
    price = f"{won(order['limit_price'])}에" if order["limit_price"] else "시장가로"
    return f"{order['name']} {order['shares']:,}주를 {price} {'사는' if order['side'] == 'buy' else '파는'} 주문이에요."
