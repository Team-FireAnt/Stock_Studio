"""VM에 넣은 줄의 기록. 다시 켤 때 그대로 넣어 같은 상태를 만든다(Alchemy 명세 11.3)."""

from __future__ import annotations

import json
import zlib
from typing import Any

from app import db


class JournalBroken(Exception):
    """기록이 빠졌거나 읽을 수 없다. 짐작으로 이어 가지 않는다."""


class Journal:
    """줄을 모아 두었다가 `save()` 때 한 덩어리로 적는다. 바깥에 무엇을 알리기 전에는 반드시 먼저 적는다."""

    def __init__(self, database: db.Database, live_id: str, epoch: int) -> None:
        self._db = database
        self._live_id = live_id
        self._epoch = epoch
        self._next = 0
        self._lines: list[str | None] = []
        self._quiet: dict[str, int] = {}  # 종목 → 아무 일도 없었던 마지막 체결이 적힌 자리

    async def read(self) -> tuple[dict[str, Any], list[str]] | None:
        """시작할 때 정한 것과 넣은 줄. 적은 적이 없으면 None."""
        async with self._db.begin() as conn:
            rows = await db.many(
                conn, "SELECT seq, lines FROM live_inputs WHERE live_id = %s AND epoch = %s ORDER BY seq", (self._live_id, self._epoch)
            )
        if not rows:
            return None
        if [row["seq"] for row in rows] != list(range(len(rows))):
            raise JournalBroken("missing chunk")
        try:
            lines = [line for row in rows for line in zlib.decompress(row["lines"]).decode().split("\n")]
            start = json.loads(lines[0])
        except (zlib.error, ValueError) as error:
            raise JournalBroken("unreadable chunk") from error
        self._next = len(rows)
        return start, lines[1:]

    def start(self, **settings: Any) -> None:
        self._lines = [json.dumps(settings)]

    def add(self, line: str) -> None:
        self._lines.append(line)
        self._quiet.clear()

    def add_quiet_trade(self, code: str, line: str) -> None:
        """아무 일도 일으키지 않은 체결. VM에는 어디까지 봤는지만 남으므로 종목마다 마지막 것만 적는다."""
        if code in self._quiet:
            self._lines[self._quiet[code]] = None
        self._quiet[code] = len(self._lines)
        self._lines.append(line)

    async def save(self) -> None:
        lines = [line for line in self._lines if line is not None]
        if not lines:
            return
        async with self._db.begin() as conn:
            await conn.execute(
                "INSERT INTO live_inputs (live_id, epoch, seq, lines) VALUES (%s, %s, %s, %s)",
                (self._live_id, self._epoch, self._next, zlib.compress("\n".join(lines).encode())),
            )
        self._next += 1
        self._lines = []
        self._quiet.clear()
