"""전략 공유의 글(FE-STRAT-13~19). 올릴 때의 코드와 성과 숫자를 복사해 둔다."""

from __future__ import annotations

from app import config, db, strategies
from app.clients.alchemy import AlchemyClient
from app.errors import Refused, bad_input, not_found
from shared import clock

_SELECT = "SELECT shared_strategies.*, users.nickname AS author FROM shared_strategies JOIN users ON users.id = user_id"


async def list_page(
    conn: db.Connection, *, kind: str | None, text: str | None, before: int | None, limit: int
) -> tuple[list[db.Row], bool]:
    """최신 글부터. `text`는 제목, 설명, 올린 사람에서 찾는다."""
    like = None if not text else "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = await db.many(
        conn,
        f"{_SELECT} WHERE (%(kind)s::text IS NULL OR kind = %(kind)s) AND (%(before)s::bigint IS NULL OR shared_strategies.id < %(before)s)"
        " AND (%(like)s::text IS NULL OR title ILIKE %(like)s OR description ILIKE %(like)s OR users.nickname ILIKE %(like)s)"
        " ORDER BY shared_strategies.id DESC LIMIT %(limit)s",
        {"kind": kind, "before": before, "like": like, "limit": limit + 1},
    )
    return rows[:limit], len(rows) > limit


async def get(conn: db.Connection, post_id: int) -> db.Row:
    row = await db.one(conn, f"{_SELECT} WHERE shared_strategies.id = %s", (post_id,))
    if row is None:
        raise not_found("글을 찾지 못했어요. 올린 사람이 내렸을 수 있어요.")
    return row


async def create(
    database: db.Database, alchemy: AlchemyClient, user_id: int, title: str, description: str, strategy_id: int, backtest_id: int | None
) -> db.Row:
    title, description = " ".join(title.split()), description.strip()
    if not 1 <= len(title) <= config.SHARE_TITLE_MAX:
        raise bad_input(f"제목은 1자부터 {config.SHARE_TITLE_MAX}자까지 적어 주세요.")
    if len(description) > config.SHARE_DESCRIPTION_MAX:
        raise bad_input(f"설명은 {config.SHARE_DESCRIPTION_MAX}자까지 적어 주세요.")
    async with database.begin() as conn:
        source = (await strategies.get(conn, user_id, strategy_id))["source"]
    checked = await alchemy.check(source)
    if not checked["ok"]:
        raise Refused(422, "bad_source", "코드에 틀린 곳이 있어서 공유할 수 없으니 먼저 고쳐 주세요.", check=checked)
    async with database.begin() as conn:
        performance = None
        if checked["kind"] == "trade":
            performance = await _performance(conn, user_id, source, backtest_id)
        post_id = await db.value(
            conn,
            "INSERT INTO shared_strategies (user_id, title, description, kind, source, performance, created)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (user_id, title, description, checked["kind"], source, db.json_value(performance) if performance else None, clock.now()),
        )
        return await get(conn, post_id)


async def _performance(conn: db.Connection, user_id: int, source: str, backtest_id: int | None) -> dict:
    """백테스트한 성과 숫자(FE-STRAT-16). 공유하는 것과 같은 코드로 돌린 것만 쓴다."""
    row = await db.one(
        conn,
        "SELECT request, summary FROM backtests WHERE user_id = %s AND status = 'done' AND request ->> 'source' = %s"
        " AND (%s::bigint IS NULL OR id = %s) ORDER BY id DESC LIMIT 1",
        (user_id, source, backtest_id, backtest_id),
    )
    if row is None:
        raise Refused(409, "needs_backtest", "매매 전략을 공유하려면 지금 코드로 돌린 백테스트가 있어야 하니 먼저 백테스트를 돌려 주세요.")
    request, summary = row["request"], row["summary"]
    return {
        "from": request["from"],
        "to": request["to"],
        "codes": request["codes"],
        **{name: summary[name] for name in ("return_pct", "win_rate_pct", "mdd_pct", "trade_count")},
    }


async def import_to(conn: db.Connection, user_id: int, post_id: int) -> db.Row:
    post = await get(conn, post_id)
    return await strategies.create(conn, user_id, post["title"], post["source"])


async def delete(conn: db.Connection, user_id: int, post_id: int) -> None:
    row = await db.one(conn, "DELETE FROM shared_strategies WHERE id = %s AND user_id = %s RETURNING id", (post_id, user_id))
    if row is None:
        raise not_found("내가 올린 글 가운데 그 글을 찾지 못했어요.")
