"""`/ws/user`. 바뀐 것을 화면에 바로 보낸다.

PostgreSQL이 보낸 소식에는 번호만 있다. 여기서 다시 읽어 보내므로, 화면이 받는 것은 늘 저장된 값이다.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from app import alerts, config, db, events, shapes, views
from app.errors import Refused
from app.services import Services
from shared import clock

log = logging.getLogger(__name__)

_WAITING_MESSAGES = 500  # 이만큼 밀린 화면은 끊는다. 다시 이으면서 새로 읽는다
_ALIVE_SECONDS = 5
_ACCOUNT_GATHER_SECONDS = 0.1  # 나눠 체결된 주문이 계좌를 여러 번 보내지 않게 잠깐 모은다
_WATCHED_AT_ONCE = 50


class Socket:
    """화면 하나. 보내는 일은 줄에 넣고, 실제로 보내는 것은 붙은 쪽이 한다."""

    def __init__(self, user_id: int | None) -> None:
        self.user_id = user_id
        self.community: set[str] = set()
        self.graph: set[str] = set()
        self.queue: asyncio.Queue[str | None] = asyncio.Queue(_WAITING_MESSAGES)

    def send(self, message: dict[str, Any]) -> None:
        try:
            self.queue.put_nowait(json.dumps(message, ensure_ascii=False, separators=(",", ":")))
        except asyncio.QueueFull:
            self.close()

    def close(self) -> None:
        """밀린 것을 버리고 끊으라고 알린다."""
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(None)


class Hub:
    def __init__(self, services: Services) -> None:
        self._services = services
        self._sockets: set[Socket] = set()
        self._by_user: defaultdict[int, set[Socket]] = defaultdict(set)
        self._accounts_due: set[int] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._handlers: dict[str, Callable[[dict[str, Any]], Awaitable[None]]] = {
            "order": self._on_order,
            "account": self._on_account,
            "constitution": self._on_constitution,
            "live": self._on_live,
            "backtest": self._on_backtest,
            "alert": self._on_alert,
            "community": self._on_community,
        }

    # --- 붙고 떨어지기 ---

    def join(self, user: db.Row | None) -> Socket:
        socket = Socket(user["id"] if user else None)
        mine = self._by_user[user["id"]] if user else set()
        if len(mine) >= config.SOCKETS_PER_USER:
            raise Refused(429, "too_many", "한 번에 열 수 있는 화면의 수를 넘었으니 쓰지 않는 탭을 닫아 주세요.")
        self._sockets.add(socket)
        mine.add(socket)
        socket.send({"type": "hello", "user": shapes.user(user)})
        return socket

    def leave(self, socket: Socket) -> None:
        self._sockets.discard(socket)
        if socket.user_id is not None:
            mine = self._by_user[socket.user_id]
            mine.discard(socket)
            if not mine:
                del self._by_user[socket.user_id]

    def receive(self, socket: Socket, message: Any) -> None:
        """볼 커뮤니티와 그래프를 바꾼다. 보낼 때마다 앞의 것을 갈아 끼운다."""
        if isinstance(message, dict) and message.get("type") == "watch":
            socket.community = _watched(message.get("community"))
            socket.graph = _watched(message.get("graph"))

    def drop_user(self, user_id: int) -> None:
        """로그아웃하거나 비밀번호를 바꿨다. 이미 붙어 있는 화면도 끊는다."""
        for socket in list(self._by_user.get(user_id, ())):
            socket.close()

    # --- 소식 ---

    async def run(self) -> None:
        beside = [asyncio.create_task(self._keep_alive()), asyncio.create_task(self._follow_graph())]
        try:
            async for event in events.listen(self._services.db):
                if event is events.RESYNC:
                    # 그사이의 소식을 잃었다. 화면이 다시 이으면서 모두 새로 읽게 한다.
                    for socket in list(self._sockets):
                        socket.close()
                    continue
                handler = self._handlers.get(event["type"])
                if handler is None:
                    continue
                try:
                    await handler(event)
                except Exception:  # 소식 하나가 잘못돼도 다른 사람의 소식은 계속 보낸다
                    log.exception("could not push a %s event", event["type"])
        finally:
            for task in beside:
                task.cancel()

    async def _keep_alive(self) -> None:
        while True:
            await asyncio.sleep(_ALIVE_SECONDS)
            message = {"type": "alive", "t": int(clock.now())}
            for socket in list(self._sockets):
                socket.send(message)

    async def _follow_graph(self) -> None:
        """보고 있는 그래프가 바뀌었으면 다시 물으라고 알린다(관계 명세 10.4)."""
        async for changed in self._services.graph.changes():
            for socket in list(self._sockets):
                seen = socket.graph if changed is None else socket.graph & changed
                if seen:
                    socket.send({"type": "graph", "changed": sorted(seen)})

    def _send_to(self, user_id: int, message: dict[str, Any]) -> None:
        for socket in list(self._by_user.get(user_id, ())):
            socket.send(message)

    def _is_here(self, user_id: int) -> bool:
        return user_id in self._by_user

    async def _on_order(self, event: dict[str, Any]) -> None:
        user_id = event["user"]
        if not self._is_here(user_id):
            return
        async with self._services.db.begin() as conn:
            order = await views.order(conn, user_id, event["id"])
        self._send_to(user_id, {"type": "order", "order": order})
        self._send_account_soon(user_id)
        if event.get("live"):
            await self._on_live({"user": user_id, "id": event["live"]})

    async def _on_account(self, event: dict[str, Any]) -> None:
        if self._is_here(event["user"]):
            self._send_account_soon(event["user"])

    async def _on_constitution(self, event: dict[str, Any]) -> None:
        """한도를 바꿨거나 주문이 막혔다. 오늘 쓴 양은 시세가 있어야 셈하므로, 보고 있는 화면만 다시 묻게 한다."""
        self._send_to(event["user"], {"type": "constitution"})

    async def _on_live(self, event: dict[str, Any]) -> None:
        if not self._is_here(event["user"]):
            return
        async with self._services.db.begin() as conn:
            strategy = await views.live(conn, event["user"], event["id"])
        self._send_to(event["user"], {"type": "live", "strategy": strategy})

    async def _on_backtest(self, event: dict[str, Any]) -> None:
        if not self._is_here(event["user"]):
            return
        async with self._services.db.begin() as conn:
            progress = await views.backtest_progress(conn, event["user"], event["id"])
        if progress is not None:
            self._send_to(event["user"], {"type": "backtest", "id": event["id"], **progress})

    async def _on_alert(self, event: dict[str, Any]) -> None:
        if not self._is_here(event["user"]):
            return
        async with self._services.db.begin() as conn:
            row = await db.one(conn, "SELECT * FROM alerts WHERE id = %s AND user_id = %s", (event["id"], event["user"]))
            unread = await alerts.unread_count(conn, event["user"])
        if row is not None:
            self._send_to(event["user"], {"type": "alert", "alert": shapes.alert(row), "unread": unread})

    async def _on_community(self, event: dict[str, Any]) -> None:
        message = {name: event[name] for name in ("type", "code", "post_id", "what")}
        for socket in list(self._sockets):
            if event["code"] in socket.community:
                socket.send(message)

    def _send_account_soon(self, user_id: int) -> None:
        if user_id in self._accounts_due:
            return
        self._accounts_due.add(user_id)
        task = asyncio.create_task(self._send_account(user_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _send_account(self, user_id: int) -> None:
        await asyncio.sleep(_ACCOUNT_GATHER_SECONDS)
        self._accounts_due.discard(user_id)
        try:
            self._send_to(user_id, {"type": "account", "account": shapes.account(await views.snapshot(self._services, user_id))})
        except Refused as refused:
            log.warning("could not push an account: %s", refused.code)
        except Exception:
            log.exception("could not push an account")


def _watched(names: Any) -> set[str]:
    return {name for name in names[:_WATCHED_AT_ONCE] if isinstance(name, str)} if isinstance(names, list) else set()
