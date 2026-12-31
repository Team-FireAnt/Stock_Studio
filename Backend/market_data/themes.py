"""테마에 든 종목을 관계 API에서 받아 온다. 이 서버는 평균만 낸다.

뒤에서 따로 받아 두므로 관계 API가 느리거나 꺼져도 시세는 기다리지 않는다. 오래 못 받으면 모르는 것(None)으로 돌린다.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import httpx

from market_data.config import Config
from shared import clock

log = logging.getLogger(__name__)

KEEP_SECONDS = 600  # 마지막으로 받은 답을 이만큼까지 쓴다. 관계는 하루에 몇 번 바뀐다
RETRY_SECONDS = 3


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    codes: tuple[str, ...]


class Themes:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._found: list[Theme] | None = None
        self._received = 0.0

    @property
    def all(self) -> list[Theme] | None:
        """모르면 None."""
        return self._found if clock.now() - self._received < KEEP_SECONDS else None

    def of(self, code: str) -> list[Theme] | None:
        found = self.all
        return None if found is None else [theme for theme in found if code in theme.codes]

    async def run(self) -> None:
        if not self.config.graph_server_url:
            return
        failed = False
        async with httpx.AsyncClient(base_url=self.config.graph_server_url, timeout=self.config.graph_timeout_seconds) as client:
            while True:
                try:
                    self._found = await self._read(client)
                    self._received = clock.now()
                    failed = False
                except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as error:
                    if not failed:
                        log.warning("cannot read themes: %s", type(error).__name__)
                    failed = True
                await asyncio.sleep(RETRY_SECONDS if failed else self.config.themes_seconds)

    async def _read(self, client: httpx.AsyncClient) -> list[Theme]:
        async with asyncio.timeout(self.config.graph_timeout_seconds):
            answer = await client.get("/themes/members", params={"t": int(clock.now())})
        answer.raise_for_status()
        return [Theme(str(row["id"]), str(row["name"]), tuple(row["codes"])) for row in answer.json()["themes"]]
