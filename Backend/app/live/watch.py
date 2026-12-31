"""정해진 간격으로 모든 계좌를 살피는 일: 하루 손실 한도와 손익 곡선"""

from __future__ import annotations

from collections import defaultdict

from app import accounts, alerts, constitution, db
from app.clients.market import MarketClient
from app.korean import won
from app.live import report, runs
from app.money import Lot
from shared import clock, market_calendar

PROFIT_SECONDS = 300  # 손익 곡선의 간격


async def stop_after_loss(database: db.Database, market: MarketClient) -> None:
    """오늘 손실이 한도에 닿은 사람에게 하루에 한 번 알리고, 켜 둔 매매 전략을 끈다(FE-MY-03)."""
    if market_calendar.session_at(clock.now()) == "closed":
        return
    for user_id, loss, limit in await _find_over_limit(database, market):
        async with database.begin() as conn:
            run = await db.one(conn, "SELECT * FROM live_runs WHERE user_id = %s AND state = 'on'", (user_id,))
            is_first = await constitution.note_loss_alert(conn, user_id)
            if is_first:
                too = f" 켜 둔 {run['name']} 전략도 껐어요.{await runs.tell_left_shares(conn, run)}" if run else ""
                await alerts.add(
                    conn, user_id, "blocked", "오늘 손실이 한도에 닿았어요",
                    f"오늘 손실 {won(loss)}이 하루 손실 한도 {won(limit)}에 닿아서, 오늘은 새로 살 수 없고 파는 주문만 낼 수 있어요.{too}",
                    link="/my/constitution",
                )
        if run is not None:
            why = f"오늘 손실이 하루 손실 한도 {won(limit)}에 닿아서 껐으니, 다음 거래일부터 다시 켤 수 있어요."
            await runs.finish(database, run["id"], "error", why, tell=not is_first)


async def _find_over_limit(database: db.Database, market: MarketClient) -> list[tuple[int, int, int]]:
    """(사람, 오늘 손실, 한도). 사람이 많아도 몇 번만 묻게 모든 계좌를 한꺼번에 읽는다."""
    since = clock.day_start(market_calendar.latest_trading_day(clock.now()))
    async with database.begin() as conn:
        held = await db.many(conn, "SELECT a.user_id, h.* FROM holdings h JOIN accounts a ON a.id = h.account_id WHERE a.active")
        traded = await db.many(
            conn,
            "SELECT a.user_id, f.code, f.side, f.price, f.shares, f.fee, f.tax FROM order_fills f JOIN accounts a ON a.id = f.account_id"
            " WHERE a.active AND f.t >= GREATEST(%s, a.reset_at)",
            (since,),
        )
        holdings: dict[int, dict[str, Lot]] = defaultdict(dict)
        fills: dict[int, list[db.Row]] = defaultdict(list)
        for row in held:
            holdings[row["user_id"]][row["code"]] = accounts.lot_of(row)
        for row in traded:
            fills[row["user_id"]].append(row)
        users = sorted(set(holdings) | set(fills))
        limits = await constitution.loss_limits(conn, users)
    quotes = await market.quotes({row["code"] for row in (*held, *traded)})
    losses = {user: accounts.loss_of(accounts.profits_today(holdings[user], fills[user], quotes)) for user in users}
    return [(user, losses[user], limit) for user in users if (limit := limits[user]) is not None and losses[user] >= limit]


async def save_profits(database: db.Database, market: MarketClient) -> None:
    """매매 전략이 낸 손익을 5분마다 한 점씩 남긴다(FE-MY-06)."""
    now = clock.now()
    if market_calendar.session_at(now) == "closed":
        return
    t = int(now // PROFIT_SECONDS) * PROFIT_SECONDS
    async with database.begin() as conn:
        rows = await db.many(
            conn,
            "SELECT * FROM accounts a WHERE active AND NOT EXISTS (SELECT 1 FROM live_profits WHERE account_id = a.id AND t = %s)"
            " AND (EXISTS (SELECT 1 FROM strategy_holdings WHERE account_id = a.id)"
            " OR EXISTS (SELECT 1 FROM live_runs WHERE account_id = a.id AND state = 'on'))",
            (t,),
        )
        codes = {code for row in rows for code in await report.strategy_lots(conn, row["id"])}
    quotes = await market.quotes(codes)
    for row in rows:
        async with database.begin() as conn:
            value = await report.profit(conn, row, quotes)
            if value is not None:
                await conn.execute(  # 그사이 지워진 계좌는 건너뛴다. 하나 때문에 나머지가 멈추지 않는다
                    "INSERT INTO live_profits (account_id, t, value) SELECT id, %s, %s FROM accounts WHERE id = %s FOR KEY SHARE"
                    " ON CONFLICT DO NOTHING",
                    (t, value, row["id"]),
                )
