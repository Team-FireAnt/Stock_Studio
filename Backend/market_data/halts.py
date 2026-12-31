"""거래 정지: LS의 매매정지 목록을 5분마다 받아, 지난번과 달라진 종목만 market_events에 halt로 넣는다.

실시간으로 알려 주지 않아서 목록을 비교한다. 그래서 적힌 시각은 실제 정지나 해제보다 5분까지 늦다.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

import httpx
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data import db, ls
from market_data.config import Config
from shared import clock, market_calendar

log = logging.getLogger(__name__)

POLL_SECONDS = 300.0
OPEN, CLOSE = (7, 50), (20, 10)


class HaltWatcher:
    def __init__(self, config: Config, api: ls.Api, take: Callable[[ls.Row], None]) -> None:
        self.config = config
        self.api = api
        self.take = take
        self._halted: set[str] | None = None  # 정지로 저장한 종목. None이면 아직 DB에서 읽지 않았다

    async def run(self) -> None:
        """켤 때 한 번, 그 뒤로는 장이 열리는 날의 장중에만 묻는다. 실패하면 다음 차례에 다시 묻는다."""
        asked = False
        while True:
            if not asked or _is_open():
                try:
                    await self.check()
                    asked = True
                except (httpx.HTTPError, ls.LsError, ClickHouseError, OSError, ValueError, LookupError, TypeError, AttributeError) as error:
                    log.warning("cannot check trading halts: %s: %s", type(error).__name__, error)
            await asyncio.sleep(POLL_SECONDS)

    async def check(self) -> None:
        if self._halted is None:
            self._halted = await asyncio.to_thread(self._read_stored)
        rows = await self.api.halted()
        if not rows and self._halted:
            raise ls.LsError("the list of halted stocks is empty")  # 모두 한꺼번에 풀리는 일은 없다
        started, ended = sorted(rows.keys() - self._halted), sorted(self._halted - rows.keys())
        now = clock.now()
        for state, codes in (("on", started), ("off", ended)):
            for code in codes:
                raw = json.dumps(rows[code], ensure_ascii=False) if code in rows else ""
                self.take(ls.Row("market_events", (code, int(now * 1_000), int(now * 1_000_000), ls.SOURCE, self.api.key.name, "", "halt", state, 0, raw)))
        self._halted = set(rows)
        if started or ended:
            log.info("%d stocks are halted (%d new, %d released)", len(rows), len(started), len(ended))

    def _read_stored(self) -> set[str]:
        """다시 켜도 이어서 비교하도록 마지막으로 저장한 상태를 읽는다."""
        client = db.connect(self.config)
        try:
            sql = "SELECT toString(symbol) FROM market_events WHERE kind = 'halt' GROUP BY symbol HAVING argMax(state, recv_ts) = 'on'"
            return {row[0] for row in client.query(sql).result_rows}
        finally:
            client.close()


def _is_open() -> bool:
    now = clock.to_kst(clock.now())
    return market_calendar.is_trading_day(now.date()) and OPEN <= (now.hour, now.minute) < CLOSE
