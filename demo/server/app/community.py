"""종목마다 의견을 남기는 커뮤니티. 글, 댓글, 좋아요.

로그인이 없어서 브라우저마다 만든 무작위 번호(visitor)로 누가 썼는지 가린다. 번호를 아는 사람은 그 글을 지울 수 있으므로, 번호는
답에도 로그에도 적지 않는다. 시세 DB 는 읽지 않는다. 그래서 시세 DB 가 꺼져 있어도 쓸 수 있다.
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from itertools import count
from typing import Any, Literal

from fastapi import HTTPException

from .hub import Hub
from .market import rules
from .saved import Saved

# 지운 글의 번호를 다시 쓰면 열려 있던 화면의 댓글과 좋아요가 새 글에 붙으므로 AUTOINCREMENT 로 막는다. 글을 지우면 댓글과 좋아요는 SQLite 가 함께 지운다(ON DELETE CASCADE)
SCHEMA = """
CREATE TABLE IF NOT EXISTS community_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, visitor TEXT NOT NULL, name TEXT NOT NULL,
    text TEXT NOT NULL, t INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS community_posts_of_symbol ON community_posts (symbol);
CREATE INDEX IF NOT EXISTS community_posts_of_visitor ON community_posts (visitor, t);
CREATE TABLE IF NOT EXISTS community_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER NOT NULL REFERENCES community_posts ON DELETE CASCADE,
    visitor TEXT NOT NULL, name TEXT NOT NULL, text TEXT NOT NULL, t INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS community_comments_of_post ON community_comments (post_id);
CREATE INDEX IF NOT EXISTS community_comments_of_visitor ON community_comments (visitor, t);
CREATE TABLE IF NOT EXISTS community_likes (
    post_id INTEGER NOT NULL REFERENCES community_posts ON DELETE CASCADE, visitor TEXT NOT NULL,
    PRIMARY KEY (post_id, visitor)) WITHOUT ROWID;
"""
POSTS = """
SELECT id, symbol, name, text, t,
    (SELECT count(*) FROM community_likes WHERE post_id = p.id) AS likes,
    (SELECT count(*) FROM community_comments WHERE post_id = p.id) AS comments,
    EXISTS (SELECT 1 FROM community_likes WHERE post_id = p.id AND visitor = :visitor) AS liked,
    visitor IS :visitor AS mine
FROM community_posts p
"""
COMMENTS = """
SELECT id, post_id, name, text, t, visitor IS :visitor AS mine FROM community_comments
"""
# 시계를 되돌리면 나중에 쓴 글의 시각이 앞설 수 있어서, 쓴 차례는 번호로 본다
ORDERS = {"new": "id DESC", "likes": "likes DESC, id DESC"}
Sort = Literal["new", "likes"]

NAME_MAX, POST_MAX, COMMENT_MAX = 12, 1_000, 300
DOUBLE_CLICK_S = 10
LIMIT, LIMIT_S = 10, 60  # 한 브라우저가 1분에 쓸 수 있는 글과 댓글

GONE = "없는 글이에요. 이미 지웠을 수 있어요."
# 글자의 방향을 바꾸는 문자. 이름 뒤에 놓인 시각과 단추까지 거꾸로 보이게 할 수 있다
TURNING = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
# 유니코드는 글자로 치지만 화면에는 아무것도 보이지 않는다: 한글 채움 문자와 빈 점자
UNSEEN = frozenset("\u115f\u1160\u3164\uffa0\u2800")


def _seen(c: str) -> bool:
    """혼자서도 화면에 보이는 글자인지."""
    return unicodedata.category(c)[0] in "LNPS" and c not in UNSEEN


def cleaned(text: str, what: str, longest: int) -> str:
    """앞뒤 빈칸을 떼고, 줄바꿈은 두 번까지만 남긴다. 받을 수 없는 글이면 까닭을 적어 422 를 낸다. what 은 "글은"처럼 쓴다."""
    text = re.sub(r"\r\n?|[\u2028\u2029]", "\n", text).replace("\t", " ")  # 표에서 베껴 온 글에는 탭이 들어 있다
    if any(c in TURNING or (c != "\n" and unicodedata.category(c) == "Cc") for c in text):
        raise HTTPException(422, f"{what} 화면에 보이지 않는 특수한 문자를 담을 수 없어요. 지우고 다시 해 주세요.")
    # 보이지 않는 글자만 있는 줄도 빈 줄이다. 그러지 않으면 그런 줄로 빈칸을 끝없이 늘릴 수 있다
    lines = [line if any(map(_seen, line)) else "" for line in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).rstrip()
    text = text[next((i for i, c in enumerate(text) if _seen(c)), len(text)):]
    if not text:
        raise HTTPException(422, f"{what} 비워 둘 수 없어요. 한 글자 이상 적어 주세요.")
    if len(text) > longest:
        raise HTTPException(422, f"{what} {longest:,}자까지 쓸 수 있어요. 지금은 {len(text):,}자예요.")
    return text


def cleaned_name(name: str) -> str:
    return cleaned(re.sub(r"[\r\n\u2028\u2029]+", " ", name), "이름은", NAME_MAX)


def _out(row: dict[str, Any]) -> dict[str, Any]:
    """SQLite 가 0 과 1 로 준 것을 참과 거짓으로 바꾼다."""
    return row | {key: bool(row[key]) for key in ("liked", "mine") if key in row}


class Community:
    """visitor 는 이 요청을 보낸 브라우저의 번호다. 번호를 받은 적이 없는 브라우저는 빈 글자이고, 읽기만 할 수 있다."""

    def __init__(self, saved: Saved, hub: Hub):
        self._saved = saved
        self._hub = hub
        # 화면은 rev 가 커진 것을 보고 다시 읽는다. 서버를 다시 켜도 앞의 번호보다 크도록 지금 시각에서 센다
        self._revs = count(int(time.time() * 1000))
        self._telling = threading.Lock()
        saved.init(SCHEMA)

    # ---- 글 ----

    def posts(self, symbol: str, visitor: str, sort: Sort, limit: int) -> dict[str, Any]:
        """types.ts 의 Posts."""
        rows = self._saved.rows(f"{POSTS} WHERE symbol = :symbol ORDER BY {ORDERS[sort]} LIMIT :limit",
                                {"visitor": visitor, "symbol": symbol, "limit": limit})
        total = self._saved.one("SELECT count(*) AS n FROM community_posts WHERE symbol = ?", (symbol,))
        return {"posts": [_out(row) for row in rows], "total": total["n"]}

    def write(self, symbol: str, visitor: str, name: str, text: str) -> dict[str, Any]:
        name, text = cleaned_name(name), cleaned(text, "글은", POST_MAX)
        with self._saved.together():
            post_id, is_new = self._keep("community_posts", "symbol", symbol, visitor, name, text)
            post = self._post(post_id, visitor)
        if is_new:
            self._tell(symbol)
        return post

    def delete(self, post_id: int, visitor: str) -> None:
        with self._saved.together():
            row = self._saved.one("SELECT symbol, visitor FROM community_posts WHERE id = ?", (post_id,))
            self._must_be_mine(row, visitor, "글")
            self._saved.run("DELETE FROM community_posts WHERE id = ?", (post_id,))
        self._tell(row["symbol"])

    def like(self, post_id: int, visitor: str, on: bool) -> dict[str, Any]:
        with self._saved.together():
            before = self._post(post_id, visitor)
            if on:
                self._saved.run("INSERT INTO community_likes VALUES (?, ?) ON CONFLICT DO NOTHING", (post_id, visitor))
            else:
                self._saved.run("DELETE FROM community_likes WHERE post_id = ? AND visitor = ?", (post_id, visitor))
            post = self._post(post_id, visitor)
        if post["liked"] != before["liked"]:
            self._tell(post["symbol"])
        return post

    # ---- 댓글 ----

    def comments(self, post_id: int, visitor: str) -> list[dict[str, Any]]:
        self._post(post_id, visitor)
        rows = self._saved.rows(f"{COMMENTS} WHERE post_id = :post ORDER BY id", {"visitor": visitor, "post": post_id})
        return [_out(row) for row in rows]

    def answer(self, post_id: int, visitor: str, name: str, text: str) -> dict[str, Any]:
        name, text = cleaned_name(name), cleaned(text, "댓글은", COMMENT_MAX)
        with self._saved.together():
            post = self._post(post_id, visitor)
            comment_id, is_new = self._keep("community_comments", "post_id", post_id, visitor, name, text)
            comment = self._saved.one(f"{COMMENTS} WHERE id = :id", {"visitor": visitor, "id": comment_id})
        if is_new:
            self._tell(post["symbol"])
        return _out(comment)

    def delete_comment(self, comment_id: int, visitor: str) -> None:
        with self._saved.together():
            row = self._saved.one("SELECT c.visitor, p.symbol FROM community_comments c"
                                  " JOIN community_posts p ON p.id = c.post_id WHERE c.id = ?", (comment_id,))
            self._must_be_mine(row, visitor, "댓글")
            self._saved.run("DELETE FROM community_comments WHERE id = ?", (comment_id,))
        self._tell(row["symbol"])

    # ---- 함께 쓰는 것 ----

    def not_after(self, t: int) -> None:
        """시계를 t(초)로 되돌려 켰을 때 부른다. 그 뒤에 쓴 글의 시각을 t 의 1분 앞으로 고친다.

        t 로 고치면 지난번에 쓴 글이 모두 방금 쓴 글이 되어, 새 글이 1분에 쓸 수 있는 수에 걸린다.
        """
        with self._saved.together():
            for table in ("community_posts", "community_comments"):
                self._saved.run(f"UPDATE {table} SET t = min(t, ?)", (t - LIMIT_S,))

    def _post(self, post_id: int, visitor: str) -> dict[str, Any]:
        if row := self._saved.one(f"{POSTS} WHERE id = :id", {"visitor": visitor, "id": post_id}):
            return _out(row)
        raise HTTPException(404, GONE)

    def _must_be_mine(self, row: dict[str, Any] | None, visitor: str, what: str) -> None:
        if row is None:
            raise HTTPException(404, f"없는 {what}이에요. 이미 지웠을 수 있어요.")
        if row["visitor"] != visitor:
            raise HTTPException(403, f"이 브라우저에서 쓴 {what}만 지울 수 있어요.")

    def _keep(self, table: str, place: str, where: str | int, visitor: str, name: str, text: str) -> tuple[int, bool]:
        """글이나 댓글 하나를 넣고 (번호, 새로 넣었는지)를 준다. 조금 전에 같은 곳에 쓴 같은 글이면 두 번 누른 것으로 보고 그 번호를 준다."""
        now = int(rules.now())
        twice = self._saved.one(f"SELECT id FROM {table} WHERE visitor = ? AND {place} = ? AND text = ?"
                                " AND t BETWEEN ? AND ?", (visitor, where, text, now - DOUBLE_CLICK_S, now))
        if twice:
            return twice["id"], False
        # 컴퓨터의 시계가 뒤로 맞춰져도 막히지 않게, 지금보다 뒤로 적힌 글은 세지 않는다
        recent = self._saved.one("SELECT count(*) AS n FROM (SELECT visitor, t FROM community_posts"
                                 " UNION ALL SELECT visitor, t FROM community_comments)"
                                 " WHERE visitor = ? AND t > ? AND t <= ?", (visitor, now - LIMIT_S, now))
        if recent["n"] >= LIMIT:
            raise HTTPException(429, f"글과 댓글은 합해서 1분에 {LIMIT}개까지 쓸 수 있어요. 잠시 쉬었다가 다시 올려 주세요.")
        return self._saved.run(f"INSERT INTO {table} ({place}, visitor, name, text, t) VALUES (?, ?, ?, ?, ?)",
                               (where, visitor, name, text, now)), True

    def _tell(self, symbol: str) -> None:
        """이 종목의 글이 바뀌었다고 보고 있는 화면에 알린다."""
        with self._telling:  # 여러 스레드가 함께 써도 나중에 보낸 rev 가 더 크게 한다
            self._hub.publish(f"posts:{symbol}", {"rev": next(self._revs)})
