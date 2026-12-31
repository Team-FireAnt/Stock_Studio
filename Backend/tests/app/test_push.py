"""`/ws/user`. 진짜 서버를 빈 포트에 켜고 붙어 본다."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
import uvicorn
import websockets

from app import alerts, config
from app.clients import graph
from tests.app.conftest import Person, Site
from tests.app.standins import CHIP, SHIP, GraphNews, GraphServer
from tests.app.test_orders import order


@pytest.fixture
async def address(site: Site) -> AsyncIterator[str]:
    server = uvicorn.Server(uvicorn.Config(site.app, host="127.0.0.1", port=0, log_level="warning", lifespan="off"))
    running = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    yield f"ws://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/ws/user"
    server.should_exit = True
    await running


@pytest.fixture
async def graph_news(graph_server: GraphServer) -> AsyncIterator[GraphNews]:
    """`address`보다 먼저 적어야 서버가 켜질 때 이 주소를 안다."""
    async with GraphNews() as news:
        graph_server.live_url = news.url
        yield news


class Screen:
    """붙어 있는 화면. 원하는 종류의 소식이 올 때까지 읽는다."""

    def __init__(self, socket: Any) -> None:
        self.socket = socket

    async def next(self, kind: str) -> dict[str, Any]:
        async with asyncio.timeout(3):
            while True:
                message = json.loads(await self.socket.recv())
                if message["type"] == kind:
                    return message

    async def is_closed(self) -> bool:
        try:
            async with asyncio.timeout(3):
                while True:
                    await self.socket.recv()
        except websockets.ConnectionClosed:
            return True


async def open_screen(address: str, person: Person | None = None, **options: Any) -> Screen:
    headers = {"Cookie": f"ss_session={person.http.cookies['ss_session']}"} if person else {}
    return Screen(await websockets.connect(address, additional_headers=headers, **options))


async def test_order_and_account_are_pushed_only_to_their_owner(address: str, me: Person, other: Person) -> None:
    mine, theirs = await open_screen(address, me), await open_screen(address, other)
    assert (await mine.next("hello"))["user"]["id"] == me.id
    await theirs.next("hello")
    placed = await me.post("/api/orders", order(shares=2))
    assert (await mine.next("order"))["order"] == placed
    assert (await mine.next("account"))["account"] == await me.get("/api/account")
    await other.post("/api/orders", order(shares=1))
    assert (await theirs.next("order"))["order"]["shares"] == 1
    await mine.socket.close()
    await theirs.socket.close()


async def test_limits_changed_in_another_window_are_told(address: str, me: Person) -> None:
    screen = await open_screen(address, me)
    await screen.next("hello")
    await me.put("/api/constitution", {"limits": {"order_amount": 100_000}})
    assert await screen.next("constitution") == {"type": "constitution"}
    await me.post("/api/orders", order(shares=10), 409)  # 70만 원이라 막힌다
    assert await screen.next("constitution") == {"type": "constitution"}
    assert len((await me.get("/api/constitution"))["blocked"]) == 1
    await screen.socket.close()


async def test_alert_comes_with_the_unread_count(address: str, me: Person, site: Site) -> None:
    screen = await open_screen(address, me)
    await screen.next("hello")
    async with site.services.db.begin() as conn:
        await alerts.add(conn, me.id, "order", "제목", "본문")
    pushed = await screen.next("alert")
    assert pushed["unread"] == 1 and pushed["alert"]["title"] == "제목"
    await screen.socket.close()


async def test_visitor_gets_only_the_community_it_watches(address: str, me: Person) -> None:
    screen = await open_screen(address)
    assert (await screen.next("hello"))["user"] is None
    await screen.socket.send(json.dumps({"type": "watch", "community": [CHIP]}))
    await asyncio.sleep(0.1)
    await me.post("/api/community/990020/posts", {"text": "다른 종목"})
    post = await me.post(f"/api/community/{CHIP}/posts", {"text": "글"})
    assert await screen.next("community") == {"type": "community", "code": CHIP, "post_id": post["id"], "what": "post"}
    await screen.socket.close()


async def test_only_the_graph_on_screen_is_told(graph_news: GraphNews, address: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph, "_RETRY_SECONDS", 0.01)
    chip, ship = f"company:{CHIP}", f"company:{SHIP}"
    screen, beside = await open_screen(address), await open_screen(address)
    await screen.socket.send(json.dumps({"type": "watch", "community": [], "graph": [chip, "event:7"]}))
    await beside.socket.send(json.dumps({"type": "watch", "community": [], "graph": [ship]}))
    await graph_news.is_heard()
    await asyncio.sleep(0.1)
    await graph_news.tell([chip, "theme:T1"])
    assert await screen.next("graph") == {"type": "graph", "changed": [chip]}
    await graph_news.tell(None)  # 무엇이든 바뀌었을 수 있으면 보고 있는 것을 모두 다시 묻게 한다
    assert await screen.next("graph") == {"type": "graph", "changed": [chip, "event:7"]}
    assert await beside.next("graph") == {"type": "graph", "changed": [ship]}
    await graph_news.drop()  # 끊긴 사이에 바뀐 것은 듣지 못했다
    assert (await screen.next("graph"))["changed"] == [chip, "event:7"]
    await screen.socket.close()
    await beside.socket.close()


async def test_logout_closes_open_screens(address: str, me: Person) -> None:
    screen = await open_screen(address, me)
    await screen.next("hello")
    await me.post("/api/auth/logout", expect=204)
    assert await screen.is_closed()


async def test_other_sites_cannot_attach(address: str, me: Person) -> None:
    with pytest.raises(websockets.InvalidStatus):
        await open_screen(address, me, origin="http://evil.example")
    screen = await open_screen(address, me, origin="http://testserver")
    await screen.next("hello")
    await screen.socket.close()


async def test_nonsense_only_closes_that_screen(address: str, me: Person) -> None:
    bad, good = await open_screen(address, me), await open_screen(address, me)
    await bad.socket.send("not json")
    assert await bad.is_closed()
    await good.next("hello")
    await me.post("/api/orders", order(shares=1))
    await good.next("order")
    await good.socket.close()


async def test_too_many_screens(address: str, me: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "SOCKETS_PER_USER", 2)
    screens = [await open_screen(address, me) for _ in range(3)]
    assert await screens[2].is_closed()
    await screens[0].next("hello")
    for screen in screens[:2]:
        await screen.socket.close()
