"""여러 표와 시세를 함께 읽어 화면에 줄 것을 만든다. 모양은 shapes.py가 정한다."""

from __future__ import annotations

from datetime import date
from typing import Any

from app import accounts, config, constitution, db, shapes
from app.accounts import Snapshot
from app.backtest import queue
from app.clients.market import MarketUnavailable
from app.errors import not_found
from app.live import runs
from app.live.report import fills_of
from app.services import Services
from shared import clock, market_calendar

_ORDERS = "SELECT orders.*, accounts.kind AS account_kind FROM orders JOIN accounts ON accounts.id = orders.account_id"


async def snapshot(services: Services, user_id: int) -> Snapshot:
    """지금의 계좌. 시세를 받지 못했으면 시세에 기대는 값만 비운다. 현금과 보유 수량은 보여 준다."""
    async with services.db.begin() as conn:
        found = await accounts.load(conn, await accounts.active(conn, user_id))
    try:
        found.quotes = await services.market.quotes(found.codes)
    except MarketUnavailable:
        pass
    return found


async def order(conn: db.Connection, user_id: int, order_id: int) -> dict[str, Any]:
    row = await db.one(conn, f"{_ORDERS} WHERE orders.id = %s AND orders.user_id = %s", (order_id, user_id))
    if row is None:
        raise not_found("주문을 찾지 못했어요.")
    return shapes.order(row, (await fills_of(conn, [order_id]))[order_id])


async def order_page(
    conn: db.Connection, user_id: int, *, day: date | None, statuses: list[str] | None, code: str | None, before: int | None, limit: int
) -> dict[str, Any]:
    rows = await db.many(
        conn,
        f"{_ORDERS} WHERE orders.user_id = %(user)s AND (%(day)s::date IS NULL OR orders.day = %(day)s)"
        " AND (%(statuses)s::text[] IS NULL OR orders.status = ANY(%(statuses)s)) AND (%(code)s::text IS NULL OR orders.code = %(code)s)"
        " AND (%(before)s::bigint IS NULL OR orders.id < %(before)s) ORDER BY orders.id DESC LIMIT %(limit)s",
        {"user": user_id, "day": day, "statuses": statuses, "code": code, "before": before, "limit": limit + 1},
    )
    page = rows[:limit]
    fills = await fills_of(conn, [row["id"] for row in page])
    return {"orders": [shapes.order(row, fills[row["id"]]) for row in page], "more": len(rows) > limit}


async def limits(services: Services, user_id: int) -> dict[str, Any]:
    """거래 헌법과 오늘 쓴 양, 오늘 막힌 주문"""
    now = await snapshot(services, user_id)
    async with services.db.begin() as conn:
        row = await constitution.read(conn, user_id)
        blocked = await constitution.blocked_on(conn, user_id, market_calendar.latest_trading_day(clock.now()))
    return shapes.limits(row, now, blocked)


async def live(conn: db.Connection, user_id: int, live_id: str) -> dict[str, Any]:
    row = await db.one(conn, "SELECT * FROM live_runs WHERE id = %s AND user_id = %s", (live_id, user_id))
    if row is None:
        raise not_found("켜 둔 전략을 찾지 못했어요.")
    return (await lives(conn, [row]))[0]


async def lives(conn: db.Connection, rows: list[db.Row]) -> list[dict[str, Any]]:
    waiting = await runs.waiting_orders(conn, [row["id"] for row in rows])
    heard = await db.value(conn, "SELECT max(t) FROM trader_state")
    return [shapes.live(row, waiting[row["id"]], _stopped_since(row, heard)) for row in rows]


def _stopped_since(row: db.Row, heard: float | None) -> float | None:
    """전략 실행 프로그램이 답하지 않기 시작한 때. 멈춘 전략이 도는 것처럼 보이지 않게 한다."""
    since = max(row["started_t"], heard or 0)
    return since if row["state"] == "on" and clock.now() - since > config.TRADER_SILENT_SECONDS else None


async def health(conn: db.Connection) -> dict[str, bool]:
    """주소가 없는 프로그램이 살아 있는지. 감시 프로그램(market_data.watcher)이 묻는다."""
    trader = await db.value(conn, "SELECT max(t) FROM trader_state")
    worker = await db.value(conn, "SELECT max(seen) FROM backtest_workers")
    now = clock.now()
    return {"trader": now - (trader or 0) <= config.TRADER_SILENT_SECONDS, "backtest_worker": now - (worker or 0) <= config.BACKTEST_SILENT_SECONDS}


async def backtest_progress(conn: db.Connection, user_id: int, backtest_id: int) -> dict[str, Any] | None:
    """지운 것이면 None."""
    row = await db.one(conn, "SELECT * FROM backtests WHERE id = %s AND user_id = %s", (backtest_id, user_id))
    return None if row is None else shapes.backtest_progress(row, queue_ahead=await queue.count_ahead(conn, row))
