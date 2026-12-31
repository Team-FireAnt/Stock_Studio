"""관심 종목. 놓인 순서대로 둔다."""

from __future__ import annotations

from app import config, db
from app.codes import check_codes


async def get(conn: db.Connection, user_id: int) -> list[str]:
    return await db.value(conn, "SELECT codes FROM watchlists WHERE user_id = %s", (user_id,)) or []


async def put(conn: db.Connection, user_id: int, codes: list[str]) -> list[str]:
    checked = check_codes(codes, most=config.WATCHLIST_LIMIT, what="관심 종목", allow_empty=True)
    await conn.execute(
        "INSERT INTO watchlists (user_id, codes) VALUES (%s, %s) ON CONFLICT (user_id) DO UPDATE SET codes = EXCLUDED.codes",
        (user_id, checked),
    )
    return checked
