"""전략, 관심 종목, 알림, 공유, 커뮤니티"""

from __future__ import annotations

from pathlib import Path

from app import alerts, db, strategies
from app.services import Services
from tests.app.conftest import FakeClock, Person, Site
from tests.app.standins import CHIP, SHIP, GraphServer

BUY = "on candle(1m) { if close > open { buy(1주) } }"
CHART = "on candle(1m) { draw(close) }"


async def test_new_strategies_come_first_and_can_be_moved(me: Person) -> None:
    ids = [(await me.post("/api/strategies", {"name": name, "source": BUY}))["id"] for name in "가나다"]
    listed = [row["id"] for row in (await me.get("/api/strategies"))["strategies"]]
    assert listed == ids[::-1]
    await me.put("/api/strategies/order", {"ids": [ids[1], ids[0], 999_999]}, 204)
    assert [row["id"] for row in (await me.get("/api/strategies"))["strategies"]] == [ids[1], ids[0], ids[2]]


async def test_saving_over_a_newer_version_is_a_conflict(me: Person) -> None:
    first = await me.post("/api/strategies", {"name": "가", "source": BUY})
    second = await me.put(f"/api/strategies/{first['id']}", {"source": CHART, "base_updated": first["updated"]})
    # 같은 1초 안에 저장해도 다른 것으로 가린다.
    assert second["updated"] > first["updated"]
    refused = await me.put(f"/api/strategies/{first['id']}", {"name": "나", "base_updated": first["updated"]}, 409)
    assert refused["error"]["code"] == "conflict" and refused["current"] == second
    renamed = await me.put(f"/api/strategies/{first['id']}", {"name": "나", "base_updated": second["updated"]})
    assert (renamed["name"], renamed["source"]) == ("나", CHART)


async def test_wrong_source_can_be_saved_while_writing(me: Person) -> None:
    saved = await me.post("/api/strategies", {"name": "가", "source": "on candle(1m) { 틀린"})
    assert (await me.get(f"/api/strategies/{saved['id']}"))["source"] == "on candle(1m) { 틀린"


async def test_copy_name_stays_within_the_limit(me: Person) -> None:
    long = await me.post("/api/strategies", {"name": "가" * 60, "source": BUY})
    copied = await me.post(f"/api/strategies/{long['id']}/copy")
    assert copied["name"].endswith(" 사본") and len(copied["name"]) == 60 and copied["source"] == BUY
    await me.post("/api/strategies", {"name": "가" * 61, "source": BUY}, 422)


async def test_other_people_cannot_touch_my_things(me: Person, other: Person) -> None:
    mine = await me.post("/api/strategies", {"name": "가", "source": BUY})
    path = f"/api/strategies/{mine['id']}"
    await other.get(path, 404)
    await other.put(path, {"name": "나", "base_updated": mine["updated"]}, 404)
    await other.delete(path, 404)
    await other.post(f"{path}/copy", expect=404)
    await other.put("/api/strategies/order", {"ids": [mine["id"]]}, 204)
    assert (await me.get("/api/strategies"))["strategies"] == [mine]
    await me.delete(path, 204)
    await me.get(path, 404)


async def test_watchlist_keeps_order(me: Person, other: Person) -> None:
    assert await me.get("/api/watchlist") == {"codes": []}
    assert await me.put("/api/watchlist", {"codes": [SHIP, CHIP, SHIP]}) == {"codes": [SHIP, CHIP]}
    assert await me.get("/api/watchlist") == {"codes": [SHIP, CHIP]}
    assert await other.get("/api/watchlist") == {"codes": []}
    await me.put("/api/watchlist", {"codes": ["bad code"]}, 422)


async def test_alerts_page_and_read(me: Person, other: Person, database: db.Database) -> None:
    async with database.begin() as conn:
        for number in range(5):
            await alerts.add(conn, me.id, "order", f"알림 {number}", "본문", link="/my/orders")
        assert await alerts.add(conn, me.id, "strategy", "한 번", "본문", once="같은 일")
        assert not await alerts.add(conn, me.id, "strategy", "한 번", "본문", once="같은 일")
    page = await me.get("/api/alerts", limit=4)
    assert [item["title"] for item in page["alerts"]] == ["한 번", "알림 4", "알림 3", "알림 2"]
    assert page["more"] and page["unread"] == 6
    rest = await me.get("/api/alerts", limit=4, before=page["alerts"][-1]["id"])
    assert [item["title"] for item in rest["alerts"]] == ["알림 1", "알림 0"] and not rest["more"]
    ids = [item["id"] for item in rest["alerts"]]
    assert await other.post("/api/alerts/read", {"ids": ids}) == {"unread": 0}
    assert await me.post("/api/alerts/read", {"ids": ids}) == {"unread": 4}
    assert await me.post("/api/alerts/read", {"all": True}) == {"unread": 0}


# --- 공유 ---


async def finished_backtest(database: db.Database, user_id: int, source: str) -> int:
    summary = {"return_pct": 3.2, "win_rate_pct": 50.0, "mdd_pct": -1.5, "trade_count": 12, "pnl": 320_000}
    request = {"strategy_id": None, "source": source, "codes": [CHIP], "from": "2026-12-01", "to": "2026-12-29"}
    async with database.begin() as conn:
        return await db.value(
            conn,
            "INSERT INTO backtests (user_id, name, request, checked, lane, status, created, summary) VALUES (%s, '가', %s, '{}', 'short', 'done', 0, %s)"
            " RETURNING id",
            (user_id, db.json_value(request), db.json_value(summary)),
        )


async def test_sharing_a_trade_strategy_needs_its_own_backtest(me: Person, other: Person, database: db.Database) -> None:
    mine = await me.post("/api/strategies", {"name": "가", "source": BUY})
    body = {"title": "첫 글", "description": "설명", "strategy_id": mine["id"], "backtest_id": None}
    assert (await me.post("/api/share", body, 409))["error"]["code"] == "needs_backtest"
    await finished_backtest(database, me.id, BUY + " // 다른 코드")
    await finished_backtest(database, other.id, BUY)
    await me.post("/api/share", body, 409)
    backtest_id = await finished_backtest(database, me.id, BUY)
    post = await me.post("/api/share", body | {"backtest_id": backtest_id})
    assert post["kind"] == "trade" and post["mine"] and post["author"] == "새벽"
    assert post["performance"] == {
        "from": "2026-12-01", "to": "2026-12-29", "codes": [CHIP], "return_pct": 3.2, "win_rate_pct": 50.0, "mdd_pct": -1.5, "trade_count": 12,
    }
    await other.post("/api/share", body, 404)


async def test_shared_posts_are_public_and_can_be_imported(site: Site, me: Person, other: Person) -> None:
    mine = await me.post("/api/strategies", {"name": "가", "source": CHART})
    post = await me.post("/api/share", {"title": "100% 선", "description": "", "strategy_id": mine["id"], "backtest_id": None})
    assert post["kind"] == "chart" and post["performance"] is None
    await me.delete(f"/api/strategies/{mine['id']}", 204)
    seen = (await site.visitor().get("/api/share", q="100%"))["posts"]
    assert [item["id"] for item in seen] == [post["id"]] and not seen[0]["mine"]
    assert (await site.visitor().get("/api/share", q="1000"))["posts"] == []
    assert (await site.visitor().get("/api/share", kind="trade"))["posts"] == []
    imported = await other.post(f"/api/share/{post['id']}/import")
    assert (imported["name"], imported["source"]) == ("100% 선", CHART)
    await other.delete(f"/api/share/{post['id']}", 404)
    await me.delete(f"/api/share/{post['id']}", 204)
    await site.visitor().get(f"/api/share/{post['id']}", 404)


async def test_wrong_source_is_not_shared(me: Person) -> None:
    mine = await me.post("/api/strategies", {"name": "가", "source": "틀린 코드"})
    refused = await me.post("/api/share", {"title": "글", "strategy_id": mine["id"]}, 422)
    assert refused["error"]["code"] == "bad_source" and refused["check"]["errors"]


# --- 커뮤니티 ---


async def test_posts_likes_and_comments(site: Site, me: Person, other: Person, now: FakeClock) -> None:
    path = f"/api/community/{CHIP}/posts"
    posts = [await me.post(path, {"text": f"글 {number}"}) for number in range(3)]
    liked = await other.put(f"/api/community/posts/{posts[0]['id']}/like", {"liked": True})
    assert (liked["likes"], liked["liked"], liked["mine"]) == (1, True, False)
    await other.put(f"/api/community/posts/{posts[0]['id']}/like", {"liked": True})
    popular = (await site.visitor().get(path, sort="popular", limit=2))["posts"]
    assert [item["text"] for item in popular] == ["글 0", "글 2"] and popular[0]["likes"] == 1 and not popular[0]["liked"]
    rest = await site.visitor().get(path, sort="popular", limit=2, before=popular[-1]["id"])
    assert [item["text"] for item in rest["posts"]] == ["글 1"] and not rest["more"]
    latest = await me.get(path, limit=2)
    assert [item["text"] for item in latest["posts"]] == ["글 2", "글 1"] and latest["more"] and latest["posts"][0]["mine"]

    comments = f"/api/community/posts/{posts[1]['id']}/comments"
    written = (await other.post(comments, {"text": "댓글"}))["comments"]
    assert written[0]["author"] == "노을" and written[0]["mine"]
    assert (await me.get(path))["posts"][1]["comments"] == 1
    await me.delete(f"/api/community/comments/{written[0]['id']}", 404)
    await other.delete(f"/api/community/comments/{written[0]['id']}", 204)
    assert (await site.visitor().get(comments)) == {"comments": []}

    await other.delete(f"/api/community/posts/{posts[1]['id']}", 404)
    await me.delete(f"/api/community/posts/{posts[1]['id']}", 204)
    await site.visitor().get(comments, 404)
    await site.visitor().post(path, {"text": "로그인 없이"}, 401)
    await me.post(path, {"text": "가" * 1001}, 422)


async def test_writing_too_fast_is_slowed_down(me: Person) -> None:
    for number in range(30):
        await me.post(f"/api/community/{CHIP}/posts", {"text": str(number)})
    assert (await me.post(f"/api/community/{CHIP}/posts", {"text": "하나 더"}, 429))["error"]["code"] == "too_many"


# --- 예제와 관계 ---


async def test_examples_that_do_not_pass_are_hidden(services: Services, tmp_path: Path) -> None:
    (tmp_path / "01-a.alc").write_text("// 이름\n// 설명 하나\n// 설명 둘\non candle(1m) { draw(close) }\n", encoding="utf-8")
    (tmp_path / "02-b.alc").write_text("// 틀린 것\n틀린\n", encoding="utf-8")
    found = await strategies.examples(services.alchemy, tmp_path)
    assert [(example.id, example.name, example.description, example.kind) for example in found] == [("01-a", "이름", "설명 하나 설명 둘", "chart")]


async def test_examples_need_no_login(site: Site) -> None:
    examples = (await site.visitor().get("/api/strategies/examples"))["examples"]
    assert all(set(example) == {"id", "name", "description", "kind", "source"} for example in examples)


async def test_graph_is_passed_on_untouched(site: Site, graph_server: GraphServer) -> None:
    """화면이 받는 JSON은 관계 명세 10절이다. 서비스 서버는 칸을 더하거나 바꾸지 않는다."""
    picture = {"at": "2026-12-30T10:00:00+09:00", "center": {"id": f"company:{CHIP}"}, "nodes": None, "edges": None, "counts": None}
    log = {"start": {"nodes": [], "edges": []}, "changes": []}
    graph_server.graphs = {"/graph": picture, "/graph/changes": log}
    visitor = site.visitor()
    assert await visitor.get("/api/graph", id=f"company:{CHIP}") == picture
    assert graph_server.asked[-1] == {"id": f"company:{CHIP}"}
    more = {"id": "theme:T1", "at": "2026-12-30T10:00:00+09:00", "kind": "supply", "limit": "30"}
    assert await visitor.get("/api/graph", **more) == picture
    assert graph_server.asked[-1] == more
    period = {"id": f"company:{CHIP}", "from": "2026-11-30T00:00:00+09:00", "to": "2026-12-30T10:00:00+09:00"}
    assert await visitor.get("/api/graph/changes", **period) == log
    assert graph_server.asked[-1] == period
    await visitor.get("/api/graph", 422)
    await visitor.get("/api/graph", 422, id="company:" + "9" * 40)
    graph_server.is_down = True
    assert (await visitor.get("/api/graph", 503, id=f"company:{CHIP}"))["error"]["code"] == "no_graph"


async def test_relations_are_passed_on_untouched(site: Site, graph_server: GraphServer) -> None:
    graph_server.now[CHIP] = {"nodes": [{"code": CHIP, "name": "미리내반도체"}], "new_field": 1}
    visitor = site.visitor()
    answer = await visitor.get("/api/relations", code=CHIP, t=1_798_592_400)
    assert answer["nodes"][0]["name"] == "미리내반도체"
    assert answer["new_field"] == 1  # KG가 칸을 더해도 그대로 전한다
    assert graph_server.asked[-1] == {"code": CHIP, "t": "1798592400"}
    await visitor.get("/api/relations", code=CHIP)
    assert graph_server.asked[-1] == {"code": CHIP}
    graph_server.relations[CHIP] = [{"t": 1, "suppliers": [], "customers": [SHIP]}]
    assert (await visitor.get("/api/relations/history", code=CHIP, **{"from": 1, "to": 2}))["relations"] == graph_server.relations[CHIP]
    await visitor.get("/api/relations", 422, code="../../secret")
    graph_server.is_down = True
    assert (await visitor.get("/api/relations", 503, code=CHIP))["error"]["code"] == "no_graph"
