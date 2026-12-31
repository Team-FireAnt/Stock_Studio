"""관계 API(interfaces 6장)에 묻는다."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from app.errors import Refused

log = logging.getLogger(__name__)

_RETRY_SECONDS = 1.0
_LONGEST_WAIT = 30.0


class GraphUnavailable(Refused):
    def __init__(self) -> None:
        super().__init__(503, "no_graph", "지금 회사 관계를 받지 못하고 있으니 잠시 뒤에 다시 해 주세요.")


class GraphClient:
    def __init__(self, base_url: str, *, live_url: str = "", transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, timeout=httpx.Timeout(10.0, connect=1.0), transport=transport)
        self._live_url = live_url

    async def close(self) -> None:
        await self._http.aclose()

    async def raw(self, path: str, params: dict[str, Any]) -> httpx.Response:
        """답을 손대지 않고 전한다. 화면이 받는 모양은 KG가 정한다."""
        try:
            return await self._http.get(path, params={key: value for key, value in params.items() if value is not None})
        except httpx.HTTPError as error:
            raise GraphUnavailable() from error

    async def relations(self, code: str, t: int | None = None) -> dict[str, Any]:
        return self._read(await self.raw("/relations", {"code": code, "t": t}))

    async def history(self, code: str, first_t: int, last_t: int) -> list[dict[str, Any]]:
        """기간 동안의 관계. first_t 때의 모습이 첫 줄이다."""
        answer = self._read(await self.raw("/relations/history", {"code": code, "from": first_t, "to": last_t}))
        return answer["relations"]

    async def changes(self) -> AsyncIterator[set[str] | None]:
        """그래프가 바뀔 때마다 바뀐 것의 id. None이면 무엇이든 바뀌었을 수 있다. 끊긴 사이의 것은 놓쳤으니 다시 이으면 None을 준다."""
        wait, was_lost = _RETRY_SECONDS, False
        while self._live_url:
            try:
                # 관계 API는 같은 서버나 사설망에 있다. 압축하거나 프록시를 거칠 까닭이 없다
                async with connect(self._live_url, max_size=None, compression=None, proxy=None) as socket:
                    wait = _RETRY_SECONDS
                    if was_lost:
                        yield None
                    async for text in socket:
                        changed = json.loads(text)["changed"]
                        yield None if changed is None else set(changed)
            except (OSError, WebSocketException) as error:
                log.warning("graph connection lost: %s", type(error).__name__)
            was_lost = True
            await asyncio.sleep(wait)
            wait = min(wait * 2, _LONGEST_WAIT)

    @staticmethod
    def _read(response: httpx.Response) -> dict[str, Any]:
        try:
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise GraphUnavailable() from error
