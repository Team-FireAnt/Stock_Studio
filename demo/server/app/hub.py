"""WebSocket 구독 관리.

- 연결마다 구독한 채널 이름만 갖고, 서버는 `publish(채널, 값)`만 부른다. 누가 보고 있는지는 여기서만 안다.
- 느린 연결이 다른 연결을 늦추지 않게, 보낼 것을 연결마다 따로 모은다. 시세처럼 최신 값만 뜻이 있는 채널은 덮어쓰고
  (화면이 0.5초 멈춰도 밀린 값을 다 받지 않는다), 체결 목록과 알림처럼 빠지면 안 되는 채널은 줄을 세운다.
- 줄이 2,000개를 넘으면 연결을 끊는다. 화면은 다시 연결하면서 REST 로 처음부터 읽는다.
"""
from __future__ import annotations

import asyncio
import json
from collections import defaultdict, deque
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

# 순서와 개수가 중요한 채널. 나머지는 마지막 값만 보낸다.
EVENT_CHANNELS = ("trades:", "alerts", "run:")
MAX_QUEUE = 2_000


class Client:
    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.channels: set[str] = set()
        self.latest: dict[str, str] = {}
        self.queue: deque[str] = deque()
        self.wake = asyncio.Event()
        self.too_slow = False

    def put(self, channel: str, text: str) -> None:
        if channel.startswith(EVENT_CHANNELS):
            self.queue.append(text)
            self.too_slow = len(self.queue) > MAX_QUEUE
        else:
            self.latest[channel] = text
        self.wake.set()


class Hub:
    def __init__(self) -> None:
        self._clients: set[Client] = set()
        self._count: dict[str, int] = defaultdict(int)  # 채널 → 보고 있는 연결 수
        self._last: dict[str, str] = {}  # 보고 있는 채널에 마지막으로 보낸 값
        self._loop: asyncio.AbstractEventLoop | None = None

    def attach(self) -> None:
        """서버가 켜질 때 이벤트 루프를 기억한다."""
        self._loop = asyncio.get_running_loop()

    @property
    def clients(self) -> int:
        return len(self._clients)

    def wanted(self, prefix: str) -> set[str]:
        """prefix 로 시작하는 채널 가운데 지금 누가 보고 있는 것의 나머지 이름. wanted("book:") → {"000660"}"""
        return {c[len(prefix):] for c, n in list(self._count.items()) if n > 0 and c.startswith(prefix)}

    def publish(self, channel: str, data: Any) -> None:
        """채널을 보는 연결에 보낸다. 다른 스레드에서 불러도 된다."""
        if not self._count.get(channel):
            return
        text = json.dumps({"ch": channel, "d": data}, ensure_ascii=False, separators=(",", ":"))
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if here is self._loop:
            self._fan_out(channel, text)
        elif self._loop:
            self._loop.call_soon_threadsafe(self._fan_out, channel, text)

    def _fan_out(self, channel: str, text: str) -> None:
        if channel in self._count and not channel.startswith(EVENT_CHANNELS):
            self._last[channel] = text
        for client in self._clients:
            if channel in client.channels:
                client.put(channel, text)

    async def serve(self, ws: WebSocket) -> None:
        """연결 하나를 끝날 때까지 맡는다."""
        await ws.accept()
        client = Client(ws)
        self._clients.add(client)
        sender = asyncio.create_task(self._send(client))
        try:
            while True:
                match json.loads(await ws.receive_text()):
                    case {"op": "sub", "ch": [*names]}:
                        self._change(client, _names(names) - client.channels, +1)
                    case {"op": "unsub", "ch": [*names]}:
                        self._change(client, _names(names) & client.channels, -1)
        except (WebSocketDisconnect, RuntimeError, ValueError, KeyError):  # 떠났거나, 글(JSON)이 아닌 것을 보냈다
            pass
        finally:
            self._clients.discard(client)
            self._change(client, set(client.channels), -1)
            sender.cancel()

    def _change(self, client: Client, names: set[str], by: int) -> None:
        for name in names:
            self._count[name] += by
            if self._count[name] <= 0:
                del self._count[name]
                self._last.pop(name, None)
            elif by > 0 and name in self._last:  # 다음에 값이 바뀔 때까지 기다리지 않게 지금 값을 준다
                client.put(name, self._last[name])
        if by > 0:
            client.channels |= names
        else:
            client.channels -= names

    async def _send(self, client: Client) -> None:
        try:
            while True:
                await client.wake.wait()
                client.wake.clear()
                if client.too_slow:
                    await client.ws.close(code=1013, reason="too slow")
                    return
                batch = [*client.queue, *client.latest.values()]
                client.queue.clear()
                client.latest.clear()
                if batch:
                    await client.ws.send_text("[" + ",".join(batch) + "]")
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass


def _names(channels: list[Any]) -> set[str]:
    """화면이 보낸 채널 이름. 이상한 값이 와도 서버가 많은 것을 기억하지 않게 길이와 개수를 자른다."""
    return {str(c)[:64] for c in channels[:300]}
