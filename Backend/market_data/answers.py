"""같은 물음에는 만들어 둔 답을 함께 쓴다(명세 9번). 동시에 물으면 하나만 만들고 나머지는 기다린다."""

from __future__ import annotations

import asyncio
import gzip
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from market_data.shapes import dump

GZIP_FROM = 1_000  # 이보다 작으면 압축해도 줄지 않는다
IN_THREAD_FROM = 100_000  # 이보다 크면 만드는 동안 다른 화면이 기다리지 않게 스레드에서 압축한다


class Answer:
    """JSON 글과 그것을 압축한 것."""

    __slots__ = ("body", "_packed")

    def __init__(self, value: Any) -> None:
        self.body = dump(value).encode()
        self._packed: bytes | None = None

    async def respond(self, request: Request) -> Response:
        headers = {"Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
        if len(self.body) < GZIP_FROM or "gzip" not in request.headers.get("accept-encoding", ""):
            return Response(self.body, media_type="application/json", headers=headers)
        if self._packed is None:
            self._packed = await asyncio.to_thread(_pack, self.body) if len(self.body) > IN_THREAD_FROM else _pack(self.body)
        return Response(self._packed, media_type="application/json", headers={**headers, "Content-Encoding": "gzip"})


def _pack(body: bytes) -> bytes:
    return gzip.compress(body, compresslevel=1, mtime=0)


class Answers:
    def __init__(self, max_bytes: int = 64_000_000) -> None:
        self.max_bytes = max_bytes
        self.used = 0
        self._made: OrderedDict[tuple[Any, ...], tuple[Answer, float]] = OrderedDict()
        self._making: dict[tuple[Any, ...], asyncio.Task[Answer]] = {}

    async def get(self, key: tuple[Any, ...], seconds: float, make: Callable[[], Awaitable[Any]]) -> Answer:
        """seconds 동안 같은 답을 준다."""
        found = self._made.get(key)
        if found and time.monotonic() < found[1]:
            self._made.move_to_end(key)
            return found[0]
        task = self._making.get(key)
        if task is None:
            task = self._making[key] = asyncio.create_task(self._make(key, seconds, make))
        return await asyncio.shield(task)  # 한 사람이 기다리다 떠나도 나머지는 받는다

    async def _make(self, key: tuple[Any, ...], seconds: float, make: Callable[[], Awaitable[Any]]) -> Answer:
        try:
            answer = Answer(await make())
        finally:
            self._making.pop(key, None)
        if key in self._made:
            self.used -= len(self._made.pop(key)[0].body)
        self._made[key] = (answer, time.monotonic() + seconds)
        self.used += len(answer.body)
        while self.used > self.max_bytes and len(self._made) > 1:
            _, (dropped, _) = self._made.popitem(last=False)
            self.used -= len(dropped.body)
        return answer

    def clear(self) -> None:
        self._made.clear()
        self.used = 0
