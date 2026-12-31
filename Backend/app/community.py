"""종목마다의 커뮤니티(FE-STOCK). 읽기는 누구나, 쓰기는 로그인한 사람만 한다."""

from __future__ import annotations

from app import config, db, events
from app.errors import bad_input, not_found
from shared import clock

# `me`가 NULL(로그인하지 않음)이면 liked와 mine이 거짓이다.
_SELECT = (
    "SELECT posts.*, users.nickname AS author, COALESCE(posts.user_id = %(me)s, false) AS mine,"
    " EXISTS (SELECT 1 FROM post_likes WHERE post_id = posts.id AND post_likes.user_id = %(me)s) AS liked"
    " FROM posts JOIN users ON users.id = posts.user_id"
)


async def list_posts(
    conn: db.Connection, me: int | None, code: str, *, sort: str, before: int | None, limit: int
) -> tuple[list[db.Row], bool]:
    """`before`는 앞에서 받은 마지막 글의 id다. 인기순이면 그 글의 좋아요 수와 id로 이어 붙인다."""
    params = {"me": me, "code": code, "before": before, "limit": limit + 1}
    if sort == "popular":
        rows = await db.many(
            conn,
            f"{_SELECT} WHERE posts.code = %(code)s AND (%(before)s::bigint IS NULL OR (posts.likes, posts.id) <"
            " (SELECT likes, id FROM posts WHERE id = %(before)s)) ORDER BY posts.likes DESC, posts.id DESC LIMIT %(limit)s",
            params,
        )
    else:
        rows = await db.many(
            conn,
            f"{_SELECT} WHERE posts.code = %(code)s AND (%(before)s::bigint IS NULL OR posts.id < %(before)s)"
            " ORDER BY posts.id DESC LIMIT %(limit)s",
            params,
        )
    return rows[:limit], len(rows) > limit


async def get_post(conn: db.Connection, me: int | None, post_id: int) -> db.Row:
    row = await db.one(conn, f"{_SELECT} WHERE posts.id = %(id)s", {"me": me, "id": post_id})
    if row is None:
        raise not_found("글을 찾지 못했어요. 쓴 사람이 지웠을 수 있어요.")
    return row


async def write_post(conn: db.Connection, me: int, code: str, text: str) -> db.Row:
    body = _clean(text, config.POST_MAX, "글")
    post_id = await db.value(
        conn, "INSERT INTO posts (user_id, code, body, t) VALUES (%s, %s, %s, %s) RETURNING id", (me, code, body, clock.now())
    )
    await _announce(conn, code, post_id, "post")
    return await get_post(conn, me, post_id)


async def delete_post(conn: db.Connection, me: int, post_id: int) -> None:
    row = await db.one(conn, "DELETE FROM posts WHERE id = %s AND user_id = %s RETURNING code", (post_id, me))
    if row is None:
        raise not_found("내가 쓴 글 가운데 그 글을 찾지 못했어요.")
    await _announce(conn, row["code"], post_id, "delete")


async def like(conn: db.Connection, me: int, post_id: int, liked: bool) -> db.Row:
    # 글의 줄을 먼저 잠가, 여럿이 함께 눌러도 수가 맞게 한다.
    code = await db.value(conn, "SELECT code FROM posts WHERE id = %s FOR UPDATE", (post_id,))
    if code is None:
        raise not_found("글을 찾지 못했어요. 쓴 사람이 지웠을 수 있어요.")
    if liked:
        await conn.execute("INSERT INTO post_likes (post_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (post_id, me))
    else:
        await conn.execute("DELETE FROM post_likes WHERE post_id = %s AND user_id = %s", (post_id, me))
    await conn.execute("UPDATE posts SET likes = (SELECT count(*) FROM post_likes WHERE post_id = %s) WHERE id = %s", (post_id, post_id))
    await _announce(conn, code, post_id, "like")
    return await get_post(conn, me, post_id)


async def list_comments(conn: db.Connection, me: int | None, post_id: int) -> list[db.Row]:
    await get_post(conn, me, post_id)
    return await db.many(
        conn,
        "SELECT comments.*, users.nickname AS author, COALESCE(user_id = %s, false) AS mine FROM comments"
        " JOIN users ON users.id = user_id WHERE post_id = %s ORDER BY comments.id LIMIT 500",
        (me, post_id),
    )


async def write_comment(conn: db.Connection, me: int, post_id: int, text: str) -> list[db.Row]:
    body = _clean(text, config.COMMENT_MAX, "댓글")
    code = await db.value(conn, "SELECT code FROM posts WHERE id = %s FOR UPDATE", (post_id,))
    if code is None:
        raise not_found("글을 찾지 못했어요. 쓴 사람이 지웠을 수 있어요.")
    await conn.execute("INSERT INTO comments (post_id, user_id, body, t) VALUES (%s, %s, %s, %s)", (post_id, me, body, clock.now()))
    await _count_comments(conn, code, post_id)
    return await list_comments(conn, me, post_id)


async def delete_comment(conn: db.Connection, me: int, comment_id: int) -> None:
    found = await db.one(
        conn,
        "SELECT posts.id, posts.code FROM comments JOIN posts ON posts.id = post_id WHERE comments.id = %s AND comments.user_id = %s"
        " FOR UPDATE OF posts",
        (comment_id, me),
    )
    if found is None:
        raise not_found("내가 쓴 댓글 가운데 그 댓글을 찾지 못했어요.")
    await conn.execute("DELETE FROM comments WHERE id = %s", (comment_id,))
    await _count_comments(conn, found["code"], found["id"])


async def _count_comments(conn: db.Connection, code: str, post_id: int) -> None:
    await conn.execute("UPDATE posts SET comments = (SELECT count(*) FROM comments WHERE post_id = %s) WHERE id = %s", (post_id, post_id))
    await _announce(conn, code, post_id, "comment")


async def _announce(conn: db.Connection, code: str, post_id: int, what: str) -> None:
    await events.publish(conn, "community", code=code, post_id=post_id, what=what)


def _clean(text: str, most: int, what: str) -> str:
    text = text.replace("\0", "").strip()
    if not 1 <= len(text) <= most:
        raise bad_input(f"{what}은 1자부터 {most:,}자까지 적어 주세요.")
    return text
