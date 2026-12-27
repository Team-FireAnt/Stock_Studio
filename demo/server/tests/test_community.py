"""커뮤니티: 글, 댓글, 좋아요. 시세 DB 없이 돈다. 서버의 나머지는 만들지 않으므로, 시세를 읽으려 하면 바로 드러난다."""
import asyncio
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.community import Community
from app.hub import Hub
from app.main import READS, SETTINGS, app
from app.market import rules
from app.market.universe import load_bundled
from app.saved import Saved
from app.services import Services

HYNIX, HANMI, OTHER = "000660", "042700", "000270"
COOKIE = "stock-studio-visitor"
NOON = rules.at(rules.day_of(1_798_000_000), rules.REGULAR_OPEN) + 3 * 3600


class Clock:
    def __init__(self):
        self.t = NOON

    def __call__(self) -> float:
        return self.t


class Ears(Hub):
    """누가 보고 있지 않아도 보낸 것을 모두 적어 둔다."""

    def __init__(self):
        super().__init__()
        self.heard: list[tuple[str, int]] = []

    def publish(self, channel, data):
        self.heard.append((channel, data["rev"]))


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(rules, "now", clock)
    return clock


@pytest.fixture
def saved(tmp_path):
    saved = Saved(tmp_path / "studio.db")
    yield saved
    saved.close()


@pytest.fixture
def svc(saved, clock):
    hub = Ears()
    app.state.svc = SimpleNamespace(universe=load_bundled(), hub=hub, community=Community(saved, hub))
    return app.state.svc


class Browser:
    """쿠키를 저마다 갖는 브라우저."""

    def __init__(self):
        self.client = TestClient(app, base_url=f"http://localhost:{SETTINGS.port}", raise_server_exceptions=False)

    def ask(self, method, path, body=None, status=200, **more):
        reply = self.client.request(method, f"/api/community{path}", json=body, **more)
        assert reply.status_code == status, reply.text
        if status >= 400:
            assert re.search("[가-힣]", reply.json()["detail"])
            return reply.json()["detail"]
        return reply.json() if reply.content else None

    def write(self, text="안녕하세요", symbol=HYNIX, name="개미482", status=200):
        return self.ask("POST", f"/{symbol}", {"name": name, "text": text}, status)

    def answer(self, post, text="반가워요", name="개미482", status=200):
        return self.ask("POST", f"/posts/{post['id']}/comments", {"name": name, "text": text}, status)

    def like(self, post, on=True, status=200):
        return self.ask("PUT", f"/posts/{post['id']}/like", {"on": on}, status)

    def list(self, symbol=HYNIX, query=""):
        return self.ask("GET", f"/{symbol}{query}")

    def comments(self, post, status=200):
        return self.ask("GET", f"/posts/{post['id']}/comments", status=status)

    @property
    def id(self):
        return self.client.cookies.get(COOKIE)


@pytest.fixture
def me(svc):
    return Browser()


@pytest.fixture
def you(svc):
    return Browser()


def put(saved, text: str) -> int:
    """1분에 쓸 수 있는 수에 걸리지 않게, 글 하나를 표에 바로 넣는다."""
    return saved.run("INSERT INTO community_posts (symbol, visitor, name, text, t) VALUES (?, 'x', '이름', ?, ?)",
                     (HYNIX, text, NOON))


# ---- 쓰고 읽기 ----


def test_a_post_has_the_shape_of_the_contract(me, you):
    post = me.write("첫 글\n둘째 줄")
    assert post == {"id": post["id"], "symbol": HYNIX, "name": "개미482", "text": "첫 글\n둘째 줄", "t": NOON, "likes": 0,
                    "comments": 0, "liked": False, "mine": True}
    assert me.list() == {"posts": [post], "total": 1}
    assert you.list() == {"posts": [post | {"mine": False}], "total": 1}
    assert you.list(HANMI) == {"posts": [], "total": 0}


def test_a_comment_has_the_shape_of_the_contract(me, you, clock):
    post = me.write()
    clock.t += 60
    comment = you.answer(post, "댓글이에요")
    assert comment == {"id": comment["id"], "post_id": post["id"], "name": "개미482", "text": "댓글이에요", "t": NOON + 60,
                       "mine": True}
    later = me.answer(post, "고마워요")
    assert me.comments(post) == [comment | {"mine": False}, later]  # 오래된 것부터
    assert me.list()["posts"][0]["comments"] == 2


def test_newest_first_or_most_liked_first(me, clock):
    posts = []
    for n in range(4):
        posts.append(me.write(f"글 {n}"))
        clock.t += 1
    for post, likes in zip(posts, (1, 2, 1, 0), strict=True):
        for _ in range(likes):
            Browser().like(post)

    def order(query):
        return [p["text"][-1] for p in me.list(query=query)["posts"]]

    assert order("") == order("?sort=new") == ["3", "2", "1", "0"]
    assert order("?sort=likes") == ["1", "2", "0", "3"]  # 좋아요가 같으면 최신부터
    assert order("?sort=likes&limit=2") == ["1", "2"]


def test_limit_and_total(me, saved):
    for n in range(230):
        put(saved, str(n))
    for query, size in (("", 20), ("?limit=40", 40), ("?limit=200", 200), ("?limit=9999", 200), ("?limit=0", 1),
                        ("?limit=-5", 1)):
        assert len(me.list(query=query)["posts"]) == size, query
    assert me.list()["total"] == 230


def test_two_thousand_posts_take_two_queries(me, saved):
    """글마다 좋아요와 댓글을 따로 읽지 않는다."""
    with saved.together():
        for n in range(2_000):
            post_id = put(saved, str(n))
            for who in range(n % 4):
                saved.run("INSERT INTO community_likes VALUES (?, ?)", (post_id, str(who)))
    asked = []
    saved._db.set_trace_callback(asked.append)
    found = me.list(query="?sort=likes&limit=200")
    assert len(asked) == 2
    assert found["total"] == 2_000 and [p["text"] for p in found["posts"][:2]] == ["1999", "1995"]
    assert {p["likes"] for p in found["posts"]} == {3}


# ---- 받을 수 있는 글 ----


@pytest.mark.parametrize("sent, kept", [
    ("  앞뒤 빈칸 \n", "앞뒤 빈칸"), ("줄\r\n바꿈\r또", "줄\n바꿈\n또"), ("가\n\n나", "가\n\n나"), ("가\n\n\n\n나", "가\n\n나"),
    ("가\n \n\u3000\n\t\n나", "가\n\n나"), ("표에서\t베낌", "표에서 베낌"), ("가\u2028나", "가\n나"),
    ("👨‍👩‍👧 좋아요", "👨‍👩‍👧 좋아요"), ("ㅋ", "ㅋ"),
    # 보이지 않는 글자만 있는 줄도 빈 줄이고, 맨 앞의 보이지 않는 글자는 뗀다. 글자 사이의 것은 둔다
    ("\u200b" + "\n\u200b" * 400 + "끝", "끝"), ("가" + "\n\u3164\u200d" * 9 + "\n나", "가\n\n나"),
    ("\ufeff\u2060가", "가"), ("e\u0301\n👍\ufe0f", "e\u0301\n👍\ufe0f"), ("가\u200c나", "가\u200c나"),
    ("?", "?"), ("가" * 1_000, "가" * 1_000), ("  " + "가" * 1_000 + "\n\n", "가" * 1_000),
    ("<script>alert(1)</script> & <b>", "<script>alert(1)</script> & <b>"),
    ("'); DROP TABLE community_posts; --", "'); DROP TABLE community_posts; --"),
    ("%s ? :visitor {0}", "%s ? :visitor {0}")])
def test_text_is_kept_as_it_was_written(me, sent, kept):
    assert me.write(sent)["text"] == kept
    assert me.list()["posts"][0]["text"] == kept


@pytest.mark.parametrize("text, why", [
    ("", "글은 비워 둘 수 없어요"), (" \n\t\u3000", "글은 비워 둘 수 없어요"), ("\u200b\u200d\ufeff", "글은 비워 둘 수 없어요"),
    ("\u3164\u115f\u2800", "글은 비워 둘 수 없어요"), ("가\0나", "특수한 문자"), ("가\x1b[31m", "특수한 문자"), ("\x7f가", "특수한 문자"),
    ("가\u0085나", "특수한 문자"), ("가\u202e나", "특수한 문자"), ("가" * 1_001, "글은 1,000자까지 쓸 수 있어요. 지금은 1,001자예요"),
    ("가" * 100_001, "올바르지 않아요"), ("\ud800", "올바르지 않아요")])
def test_text_that_cannot_be_kept_is_explained(me, text, why):
    if text == "\ud800":  # 반쪽짜리 글자는 httpx 가 보내 주지 않아서 적힌 그대로의 JSON 으로 보낸다
        reply = me.client.post(f"/api/community/{HYNIX}", content=b'{"name": "a", "text": "\\ud800"}',
                               headers={"content-type": "application/json"})
        assert reply.status_code == 422 and why in reply.json()["detail"]
    else:
        assert why in me.write(text, status=422)
    assert me.id is None
    assert me.list()["total"] == 0


@pytest.mark.parametrize("name, kept", [("  개미  ", "개미"), ("가나다라마바사아자차카타", "가나다라마바사아자차카타"), ("두\n줄", "두 줄"),
                                        ("\u200b개미", "개미"), ("\u3164개미", "개미")])
def test_names(me, name, kept):
    assert me.write(name=name)["name"] == kept


@pytest.mark.parametrize("name, why", [("", "이름은 비워 둘 수 없어요"), ("   ", "이름은 비워"), ("가" * 13, "이름은 12자까지"),
                                       ("가\u202e", "특수한 문자"), ("\0", "특수한 문자")])
def test_wrong_names_are_explained(me, name, why):
    assert why in me.write(name=name, status=422)
    assert why in me.answer({"id": 1}, name=name, status=422)


def test_comments_are_shorter(me):
    post = me.write()
    assert me.answer(post, "가" * 300)["text"] == "가" * 300
    assert "댓글은 300자까지" in me.answer(post, "가" * 301, status=422)
    assert "댓글은 비워" in me.answer(post, " \n ", status=422)


@pytest.mark.parametrize("method, path, body, status", [
    ("GET", "/999999", None, 404), ("POST", "/999999", {"name": "a", "text": "b"}, 404),
    ("GET", "/%27%20OR%201=1", None, 404),
    ("GET", f"/{HYNIX}?sort=old", None, 422), ("GET", f"/{HYNIX}?limit=abc", None, 422),
    ("POST", f"/{HYNIX}", None, 422), ("POST", f"/{HYNIX}", {}, 422), ("POST", f"/{HYNIX}", {"text": "b"}, 422),
    ("POST", f"/{HYNIX}", {"name": "a"}, 422), ("POST", f"/{HYNIX}", {"name": 1, "text": ["b"]}, 422),
    ("POST", f"/{HYNIX}", {"name": None, "text": None}, 422),
    ("GET", "/posts/7/comments", None, 404), ("POST", "/posts/7/comments", {"name": "a", "text": "b"}, 404),
    ("PUT", "/posts/7/like", {"on": True}, 404), ("PUT", "/posts/7/like", {}, 422),
    ("PUT", "/posts/7/like", {"on": "아마"}, 422),
    ("DELETE", "/posts/7", None, 404), ("DELETE", "/comments/7", None, 404), ("DELETE", "/posts/abc", None, 422),
    ("DELETE", "/posts/-1", None, 422), ("DELETE", f"/posts/{2**63}", None, 422), ("PATCH", f"/{HYNIX}", None, 405)])
def test_wrong_requests_are_answered_in_korean(me, method, path, body, status):
    me.ask(method, path, body, status)
    assert me.id is None  # 하지 못한 일로 번호를 만들지 않는다


# ---- 누구의 것인지 ----


@pytest.mark.parametrize("method, body", [("GET", None), ("POST", {"name": "a", "text": "b"})])
def test_a_browser_keeps_the_number_it_gets_first(me, method, body):
    reply = me.client.request(method, f"/api/community/{HYNIX}", json=body)
    cookie = SimpleCookie(reply.headers["set-cookie"])[COOKIE]
    assert len(cookie.value) == 43  # 256비트를 base64 로 적은 길이
    assert (cookie["httponly"], cookie["samesite"], cookie["path"], cookie["max-age"]) == (
        True, "strict", "/api", str(365 * 24 * 3600))
    me.list()
    me.write("또")
    assert me.id == cookie.value  # 한 브라우저는 언제나 같은 번호다


def test_two_first_likes_at_once_are_from_one_browser(me, you):
    """화면은 목록을 읽은 뒤에야 좋아요를 누를 수 있다. 첫 좋아요 둘을 한꺼번에 보내도 번호는 읽을 때 받은 것 하나다."""
    posts = [you.write("하나"), you.write("둘")]
    me.list()
    with ThreadPoolExecutor() as pool:
        list(pool.map(me.like, posts))
    assert [(p["likes"], p["liked"]) for p in me.list()["posts"]] == [(1, True), (1, True)]
    me.like(posts[0], on=False)
    assert me.list()["posts"][1]["likes"] == 0


def test_the_number_is_never_told(me, you, caplog, svc, monkeypatch):
    caplog.set_level("DEBUG")
    post = me.write()
    me.like(post)
    comment = me.answer(post)
    you.ask("DELETE", f"/posts/{post['id']}", status=403)
    monkeypatch.setattr(svc.community, "posts", lambda *_: 1 / 0)
    broken = you.client.get(f"/api/community/{HYNIX}")
    monkeypatch.undo()
    told = [str(x) for x in (post, comment, you.list(), you.comments(post), broken.text, caplog.text)]
    assert broken.status_code == 500 and me.id and not [text for text in told if me.id in text]


def test_only_my_own_can_be_deleted(me, you):
    post = me.write()
    comment = you.answer(post)
    stranger = Browser()
    for who in (you, stranger):
        assert who.ask("DELETE", f"/posts/{post['id']}", status=403) == "이 브라우저에서 쓴 글만 지울 수 있어요."
    for who in (me, stranger):  # 내 글에 달린 댓글도 쓴 사람만 지운다
        assert "댓글만" in who.ask("DELETE", f"/comments/{comment['id']}", status=403)
    you.ask("DELETE", f"/comments/{comment['id']}", status=204)
    me.ask("DELETE", f"/posts/{post['id']}", status=204)
    assert "이미 지웠을" in me.ask("DELETE", f"/posts/{post['id']}", status=404)
    assert "없는 댓글" in you.ask("DELETE", f"/comments/{comment['id']}", status=404)


@pytest.mark.parametrize("made_up", ["", "x", "a" * 5_000, "../../etc", "' OR '1'='1", "None"])
def test_a_number_we_did_not_make_is_nobody(svc, made_up):
    """아주 길거나, 다른 뜻으로 읽히거나, SQL 이 섞인 번호를 보내도 처음 온 브라우저와 같다."""
    Browser().write("남의 글")
    thief = Browser()
    cookie = {"cookie": f"{COOKIE}={made_up}"}
    [post, *_] = thief.ask("GET", f"/{HYNIX}", headers=cookie)["posts"]
    assert not post["mine"] and not post["liked"]
    thief.ask("DELETE", f"/posts/{post['id']}", status=403, headers=cookie)
    liked = thief.ask("PUT", f"/posts/{post['id']}/like", {"on": True}, headers=cookie)
    assert liked["likes"] == post["likes"] + 1 and len(thief.id) == 43


def test_deleting_a_post_takes_its_comments_and_likes_along(me, you, saved):
    post, other = me.write("지울 글"), me.write("남길 글")
    for p in (post, other):
        comment = you.answer(p)
        you.like(p)
    me.ask("DELETE", f"/posts/{post['id']}", status=204)
    you.comments(post, status=404)
    you.like(post, status=404)
    you.answer(post, "늦은 댓글", status=404)
    assert me.list() == {"posts": [other | {"likes": 1, "comments": 1}], "total": 1}
    assert saved.rows("SELECT id, post_id FROM community_comments") == [{"id": comment["id"], "post_id": other["id"]}]
    assert [r["post_id"] for r in saved.rows("SELECT * FROM community_likes")] == [other["id"]]


def test_the_number_of_a_deleted_post_is_never_used_again(me):
    post = me.write("지울 글")
    comment = me.answer(post)
    me.ask("DELETE", f"/posts/{post['id']}", status=204)
    again = me.write("새 글")
    assert again["id"] > post["id"] and me.answer(again)["id"] > comment["id"]


@pytest.mark.parametrize("headers", [{"origin": "https://evil.example"}, {"origin": "http://localhost:3000"},
                                     {"host": "evil.example"}, {"sec-fetch-site": "cross-site"}])
def test_other_websites_cannot_write(me, headers):
    post = me.write()
    for method, path, body in (("POST", f"/{HYNIX}", {"name": "a", "text": "b"}),
                               ("DELETE", f"/posts/{post['id']}", None),
                               ("PUT", f"/posts/{post['id']}/like", {"on": True}), ("GET", f"/{HYNIX}", None)):
        me.ask(method, path, body, status=403, headers=headers)
    assert me.list() == {"posts": [post], "total": 1}


# ---- 좋아요 ----


def test_a_like_counts_once_for_each_browser(me, you):
    post = me.write()
    assert [me.like(post)["likes"], me.like(post)["likes"]] == [1, 1]
    both = you.like(post)
    assert (both["likes"], both["liked"], both["mine"]) == (2, True, False)
    assert [me.like(post, False)["likes"], me.like(post, False)["likes"]] == [1, 1]
    assert (me.list()["posts"][0]["liked"], you.list()["posts"][0]["liked"]) == (False, True)
    assert you.like(post, False) == post | {"mine": False}


# ---- 두 번 누르기와 너무 많은 글 ----


def test_a_double_click_makes_one_post(me, you, clock, svc):
    post = me.write("같은 글")
    svc.hub.heard.clear()
    clock.t += 9
    assert me.write("  같은 글\n") == post
    assert me.answer(post, "같은 댓글") == me.answer(post, "같은 댓글")
    assert len(svc.hub.heard) == 1  # 바뀐 것은 댓글 하나뿐이다
    assert you.write("같은 글")["id"] != post["id"]
    assert me.write("같은 글", HANMI)["id"] != post["id"]
    assert me.write("다른 글")["id"] != post["id"]
    clock.t += 2
    assert me.write("같은 글")["id"] != post["id"]  # 11초 뒤면 일부러 다시 쓴 것이다
    assert me.list()["total"] == 4


def test_writing_again_after_deleting_is_not_a_double_click(me):
    post = me.write()
    me.ask("DELETE", f"/posts/{post['id']}", status=204)
    assert me.write()["id"] > post["id"]


def test_one_browser_writes_ten_a_minute(me, you, clock, svc):
    first = me.write("글 0")
    for n in range(1, 6):
        me.write(f"글 {n}")
    for n in range(4):
        me.answer(first, f"댓글 {n}")
    svc.hub.heard.clear()
    assert me.write("열한 번째", status=429) == "글과 댓글은 합해서 1분에 10개까지 쓸 수 있어요. 잠시 쉬었다가 다시 올려 주세요."
    me.answer(first, "열한 번째", status=429)
    assert me.write("글 5")["text"] == "글 5"  # 두 번 누른 것은 막지 않는다
    assert svc.hub.heard == []
    me.like(first)
    you.write("다른 사람의 글")
    clock.t += 61
    me.write("열한 번째")


def test_a_clock_set_back_while_running_does_not_block(me, clock):
    for n in range(10):
        me.write(f"글 {n}")
    clock.t -= 3_600
    assert me.write("시계를 맞춘 뒤")["t"] == NOON - 3_600
    assert me.list()["posts"][0]["text"] == "시계를 맞춘 뒤"


def test_turning_the_clock_back_leaves_nothing_from_the_future(me, svc, clock):
    old = me.write("오래된 글")
    clock.t += 86_400
    for n in range(9):
        me.write(f"글 {n}")
    comment = me.answer(old)
    clock.t = NOON + 600
    svc.community.not_after(clock.t)
    posts = me.list()["posts"]
    assert [p["text"] for p in posts] == [f"글 {n}" for n in reversed(range(9))] + ["오래된 글"]
    assert max(p["t"] for p in posts) == NOON + 540 and posts[-1]["t"] == NOON
    assert me.comments(old) == [comment | {"t": NOON + 540}]
    me.write("되돌린 뒤의 글")  # 지난번에 쓴 열 개가 방금 쓴 것으로 세어지지 않는다


# ---- 한꺼번에, 그리고 실패할 때 ----


def test_twenty_browsers_at_once(me, svc):
    post = me.write("모두 여기로")
    browsers = [Browser() for _ in range(20)]
    for browser in browsers:
        browser.like(post, False)  # 번호를 받아 둔다

    def busy(n):
        for i in range(4):
            browsers[n].write(f"{n}의 글 {i}")
            browsers[n].answer(post, f"{n}의 댓글 {i}")
            browsers[n].like(post)
            browsers[n].like(post, on=n % 2 == 0)
        return browsers[n].id

    svc.hub.heard.clear()
    with ThreadPoolExecutor(20) as pool:
        ids = list(pool.map(busy, range(20)))
    assert len(set(ids)) == 20
    found = me.list(query="?limit=200")
    assert found["total"] == len(found["posts"]) == 81
    last = found["posts"][-1]
    assert (last["id"], last["likes"], last["comments"]) == (post["id"], 10, 80)
    revs = [rev for _, rev in svc.hub.heard]
    # 글 80, 댓글 80, 짝수는 처음 한 번 켜고, 홀수는 네 번 켜고 끈다
    assert len(revs) == 80 + 80 + 10 + 10 * 8 and revs == sorted(set(revs))


def test_ten_clicks_at_once_make_one_post(me):
    me.write("번호 받기")
    with ThreadPoolExecutor(10) as pool:
        posts = list(pool.map(lambda _: me.write("한꺼번에 누름"), range(10)))
    assert len({p["id"] for p in posts}) == 1 and me.list()["total"] == 2


@pytest.mark.parametrize("fails", ["INSERT", "DELETE", "COMMIT"])
def test_what_could_not_be_saved_is_told_and_nothing_is_half_done(me, you, svc, saved, fails):
    post = me.write()
    comment = me.answer(post)
    you.like(post)
    before = me.list(), me.comments(post), saved.rows("SELECT * FROM community_likes")
    svc.hub.heard.clear()

    class Full:
        """어떤 문장에서 디스크가 가득 차는 연결."""

        def __init__(self, db):
            self._db = db

        def execute(self, sql, *params):
            if sql.lstrip().startswith(fails):
                raise sqlite3.OperationalError("database or disk is full")
            return self._db.execute(sql, *params)

        def __getattr__(self, name):
            return getattr(self._db, name)

    real, saved._db = saved._db, Full(saved._db)
    asked = {"INSERT": [("POST", f"/{HYNIX}", {"name": "a", "text": "b"}),
                        ("POST", f"/posts/{post['id']}/comments", {"name": "a", "text": "b"}),
                        ("PUT", f"/posts/{post['id']}/like", {"on": True})],
             "DELETE": [("DELETE", f"/posts/{post['id']}", None), ("DELETE", f"/comments/{comment['id']}", None)]}
    asked["COMMIT"] = asked["INSERT"] + asked["DELETE"]
    for method, path, body in asked[fails]:
        assert "저장 파일을 읽거나 쓰지 못했어요" in me.ask(method, path, body, status=503)
    saved._db = real
    assert (me.list(), me.comments(post), saved.rows("SELECT * FROM community_likes")) == before
    assert svc.hub.heard == []
    me.write("다시 되는 글")


# ---- 실시간 ----


def test_every_change_is_told(me, you, svc):
    post = me.write()
    comment = you.answer(post)
    you.like(post)
    you.like(post, False)
    you.ask("DELETE", f"/comments/{comment['id']}", status=204)
    me.ask("DELETE", f"/posts/{post['id']}", status=204)
    me.write(symbol=HANMI)
    assert [channel for channel, _ in svc.hub.heard] == [f"posts:{HYNIX}"] * 6 + [f"posts:{HANMI}"]
    revs = [rev for _, rev in svc.hub.heard]
    assert revs == sorted(set(revs)) and max(revs) < 2**53  # 자바스크립트의 수로도 정확하다
    svc.hub.heard.clear()
    me.like(me.list(HANMI)["posts"][0], False)  # 바뀐 것이 없다
    assert svc.hub.heard == []


def test_rev_keeps_growing_after_a_restart(me, svc, saved):
    me.write()
    svc.community = Community(saved, svc.hub)
    me.write("다시 켠 뒤")
    [(_, before), (_, after)] = svc.hub.heard
    assert after > before


# ---- 서버와 이어진 곳 ----


def test_it_does_not_wait_with_the_market_database():
    """시세 DB 가 멈춰 있어도 쓸 수 있게, 시세를 읽는 요청의 줄(main.SEATS)에 서지 않는다."""
    paths = [path for path in app.openapi()["paths"] if path.startswith("/api/community")]
    assert len(paths) == 5 and not [path for path in paths if READS.match(path)]


@pytest.mark.parametrize("shift, latest", [(0, NOON + 86_400), (-3_600, NOON - 60)])
def test_the_server_corrects_the_times_when_its_clock_was_turned_back(tmp_path, monkeypatch, clock, shift, latest):
    saved = Saved(tmp_path / "studio.db")
    board = Community(saved, Ears())
    clock.t = NOON + 86_400
    board.write(HYNIX, "v", "이름", "내일 쓴 글")
    clock.t = NOON
    monkeypatch.setattr(rules, "CLOCK_SHIFT_S", shift)

    async def nothing():
        pass

    class Small(Services):
        """시세 DB 를 읽는 것은 만들지 않은 서버."""

        def __init__(self, settings, stocks):
            self.community, self.hub = board, Hub()
            self.market = self.trading = SimpleNamespace(start=nothing)

    asyncio.run(Small.open(SimpleNamespace(is_sample=True)))
    assert board.posts(HYNIX, "v", "new", 1)["posts"][0]["t"] == latest
    saved.close()


def test_a_wrong_stock_says_the_same_as_the_other_stock_pages(me):
    assert me.list(HYNIX)["total"] == 0
    assert me.write(symbol="999999", status=404) == "없는 종목이에요. 종목코드를 확인해 주세요."
