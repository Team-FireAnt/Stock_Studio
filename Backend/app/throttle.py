"""한 사람이 짧은 시간에 너무 많이 쓰지 못하게 한다. 프로그램의 메모리에서만 세므로 다시 켜면 처음부터다."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from app.errors import Refused


class Throttle:
    def __init__(self, limit: int, seconds: float, message: str) -> None:
        self._limit = limit
        self._seconds = seconds
        self._message = message
        self._times: defaultdict[int, deque[float]] = defaultdict(deque)

    def check(self, user_id: int) -> None:
        now = time.monotonic()
        times = self._times[user_id]
        while times and times[0] <= now - self._seconds:
            times.popleft()
        if len(times) >= self._limit:
            raise Refused(429, "too_many", self._message)
        times.append(now)
