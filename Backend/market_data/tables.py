"""큐를 거치지 않는 것(호가, VI, 장 상태, 지수, 뉴스 제목)을 모아 ClickHouse에 넣는다(지금-규칙 2번).

표마다 따로 돈다. 하나가 막혀도 나머지와 체결은 기다리지 않는다.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import deque
from collections.abc import Sequence
from typing import Any

from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data import db
from market_data.config import Config

log = logging.getLogger(__name__)

_WHO = (("source", "LowCardinality(String)"), ("key_id", "LowCardinality(String)"))
_WHEN = (("ts", "DateTime64(3, 'Asia/Seoul')"), ("recv_ts", "DateTime64(6, 'Asia/Seoul')"))
_STEPS = tuple((name, "Array(UInt32)") for name in ("ask_prices", "ask_volumes", "bid_prices", "bid_volumes"))
TABLES: dict[str, tuple[tuple[str, str], ...]] = {
    "ticks_orderbook": (("symbol", "LowCardinality(String)"), *_WHEN, *_WHO, ("venue", "LowCardinality(String)"), *_STEPS, ("total_ask_volume", "UInt64"), ("total_bid_volume", "UInt64"), ("raw", "String")),
    "market_events": (("symbol", "LowCardinality(String)"), *_WHEN, *_WHO, ("venue", "LowCardinality(String)"), ("kind", "LowCardinality(String)"), ("state", "LowCardinality(String)"), ("price", "UInt32"), ("raw", "String")),
    "market_index": (("code", "LowCardinality(String)"), *_WHEN, *_WHO, *((name, "LowCardinality(String)") for name in ("kind", "name", "tr")),
                     *((name, "Float64") for name in ("price", "change", "change_rate", "open", "high", "low")), ("volume", "UInt64"), ("value", "UInt64"), ("raw", "String")),
    "ls_news": (("realkey", "String"), *_WHEN, *_WHO, ("kind", "LowCardinality(String)"), *((name, "String") for name in ("title", "codes", "category_id", "code_accu", "raw"))),
}  # fmt: skip

BATCH = 50_000
FILE_AFTER_FAILURES = 5
MAX_WAIT_SECONDS = 30.0


class TableWriter:
    """표 하나에 1초마다 모아 넣는다. DB가 받지 못하면 간격을 늘리며 다시 넣고, 오래가면 파일에 적었다가 나중에 넣는다."""

    def __init__(self, config: Config, table: str) -> None:
        self.config = config
        self.table = table
        self.names = [name for name, _ in TABLES[table]]
        self.types = [kind for _, kind in TABLES[table]]
        self.waiting: deque[tuple[Any, ...]] = deque()
        self.file = config.spool / f"{table}.jsonl"
        self.stored = 0
        self._client: Client | None = None
        self._unsure: list[tuple[Any, ...]] = []  # 넣다가 실패한 묶음. 들어갔는지 몰라서 똑같은 묶음으로 다시 넣는다

    def put(self, row: tuple[Any, ...]) -> None:
        self.waiting.append(row)

    async def run(self) -> None:
        failures = 0
        while True:
            await asyncio.sleep(self.config.table_seconds if not failures else min(2.0**failures, MAX_WAIT_SECONDS))
            try:
                await asyncio.to_thread(self.flush)
                failures = 0
            except (ClickHouseError, OSError) as error:
                failures += 1
                log.warning("cannot store %s (%d waiting): %s", self.table, len(self.waiting), type(error).__name__)
                if failures >= FILE_AFTER_FAILURES or len(self.waiting) > self.config.table_memory:
                    await asyncio.to_thread(self.write_file)

    async def close(self) -> None:
        """끌 때 남은 것을 넣는다. 못 넣으면 파일에 남긴다."""
        try:
            await asyncio.to_thread(self.flush)
        except (ClickHouseError, OSError):
            await asyncio.to_thread(self.write_file)

    def flush(self) -> None:
        """파일에 적어 둔 것이 있으면 그것부터 넣는다."""
        if self.file.exists():
            self._store_file()
        if self._unsure:
            self._insert(self._unsure, check=True)
            self._unsure = []
        while self.waiting:
            rows = [self.waiting.popleft() for _ in range(min(len(self.waiting), BATCH))]
            self._unsure = rows
            self._insert(rows)
            self._unsure = []

    def _insert(self, rows: Sequence[Sequence[Any]], check: bool = False) -> None:
        """한 번에 넣은 것은 모두 들어가거나 모두 안 들어간다. 그래서 다시 넣을 때는 마지막 줄이 있는지만 본다."""
        if self._client is None:
            self._client = db.connect(self.config)
        if check and self._is_stored(rows[-1]):
            return
        self._client.insert(self.table, rows, column_names=self.names, column_type_names=self.types)
        self.stored += len(rows)

    def _is_stored(self, row: Sequence[Any]) -> bool:
        assert self._client is not None
        found = self._client.query(
            f"""SELECT count() FROM {self.table} WHERE {self.names[0]} = {{name:String}} AND toUnixTimestamp64Milli(ts) = {{ts:Int64}}
                AND toUnixTimestamp64Micro(recv_ts) = {{recv:Int64}} AND toYYYYMM(ts) = toYYYYMM(fromUnixTimestamp64Milli({{ts:Int64}}, 'Asia/Seoul'))""",
            parameters={"name": row[0], "ts": row[1], "recv": row[2]},
        )
        return bool(found.result_rows[0][0])

    # --- 파일: 한 줄이 한 행이고, 빈 줄이 묶음의 끝이다 ---

    def write_file(self) -> None:
        batches = [self._unsure] if self._unsure else []
        self._unsure = []
        while self.waiting:
            batches.append([self.waiting.popleft() for _ in range(min(len(self.waiting), BATCH))])
        if not batches:
            return
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("a", encoding="utf-8") as file:
            for batch in batches:
                file.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in batch)
                file.write("\n")
        log.warning("wrote %d rows of %s to %s", sum(map(len, batches)), self.table, self.file.name)

    def _store_file(self) -> None:
        """넣는 가운데 꺼져도 두 번 넣지 않게, 묶음마다 이미 들어갔는지 먼저 본다."""
        count = 0
        with self.file.open(encoding="utf-8") as file:
            batch: list[list[Any]] = []
            for line in file:
                if line != "\n":
                    batch.append(json.loads(line))
                    continue
                self._insert(batch, check=True)
                count += len(batch)
                batch = []
        self.file.unlink()
        log.info("stored %d rows of %s from the file", count, self.table)
