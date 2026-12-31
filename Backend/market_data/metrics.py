"""프로그램이 얼마나 바쁜지 1분마다 로그에 남긴다(명세 9번). 시세 서버를 하나 더 켤 때를 이 숫자로 정한다."""

from __future__ import annotations

import asyncio
import logging
import math
import resource
import sys
import time
from collections import deque
from collections.abc import Callable

log = logging.getLogger(__name__)

REPORT_SECONDS = 60.0
BUSY_CPU, LATE_SECONDS = 70, 0.5  # 이보다 바쁘거나 늦으면 서버를 늘릴 때다


class Usage:
    """앞에서 물은 뒤로 쓴 CPU(1개를 다 쓰면 100%)와, 켠 뒤로 가장 많이 쓴 메모리(MB)."""

    def __init__(self) -> None:
        self._before = time.monotonic(), time.process_time()

    def read(self) -> tuple[float, float]:
        now = time.monotonic(), time.process_time()
        wall, cpu = now[0] - self._before[0], now[1] - self._before[1]
        self._before = now
        unit = 1 if sys.platform == "darwin" else 1024  # macOS는 바이트, 리눅스는 KB로 준다
        return 100 * cpu / max(wall, 1e-9), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit / 1_000_000


class Meter:
    """화면까지 늦어진 시간. 수집기가 받은 때부터 이 서버가 화면에 보낸 때까지다."""

    def __init__(self) -> None:
        self.delays: deque[float] = deque(maxlen=50_000)
        self.usage = Usage()

    def report(self, connections: int) -> str:
        delays = sorted(self.delays)
        self.delays.clear()
        half, most = (delays[math.ceil(len(delays) * share) - 1] if delays else 0.0 for share in (0.5, 0.95))
        cpu, memory = self.usage.read()
        text = f"last minute: {connections} connections, {len(delays)} sends, {half:.2f}s delay (95%: {most:.2f}s), cpu {cpu:.0f}%, memory {memory:.0f}MB"
        log.log(logging.WARNING if cpu > BUSY_CPU or most > LATE_SECONDS else logging.INFO, "%s", text)
        return text

    async def run(self, connections: Callable[[], int]) -> None:
        while True:
            await asyncio.sleep(REPORT_SECONDS)
            self.report(connections())
