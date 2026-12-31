"""알림. 바뀐 일과 같은 트랜잭션에 적어서, 일은 되었는데 알림이 없거나 그 반대인 경우를 만들지 않는다."""

from __future__ import annotations

from app import db, events
from shared import clock


async def add(
    conn: db.Connection, user_id: int, kind: str, title: str, body: str, *, link: str | None = None, once: str | None = None
) -> bool:
    """`once`가 같은 알림은 한 번만 남긴다. 봉마다 같은 까닭으로 막힐 때 알림이 쌓이지 않게 한다."""
    row = await db.one(
        conn,
        "INSERT INTO alerts (user_id, t, kind, title, body, link, once_key) VALUES (%s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (user_id, once_key) DO NOTHING RETURNING id",
        (user_id, clock.now(), kind, title, body, link, once),
    )
    if row is None:
        return False
    await events.publish(conn, "alert", user=user_id, id=row["id"])
    return True


async def unread_count(conn: db.Connection, user_id: int) -> int:
    return await db.value(conn, "SELECT count(*) FROM alerts WHERE user_id = %s AND NOT read", (user_id,))


async def list_page(conn: db.Connection, user_id: int, before: int | None, limit: int) -> tuple[list[db.Row], bool]:
    rows = await db.many(
        conn,
        "SELECT * FROM alerts WHERE user_id = %s AND (%s::bigint IS NULL OR id < %s) ORDER BY id DESC LIMIT %s",
        (user_id, before, before, limit + 1),
    )
    return rows[:limit], len(rows) > limit


async def mark_read(conn: db.Connection, user_id: int, ids: list[int] | None) -> int:
    """`ids`가 None이면 모두 읽은 것으로 바꾼다. 남은 읽지 않은 수를 돌려준다."""
    await conn.execute(
        "UPDATE alerts SET read = true WHERE user_id = %s AND NOT read AND (%s::bigint[] IS NULL OR id = ANY(%s))", (user_id, ids, ids)
    )
    return await unread_count(conn, user_id)
