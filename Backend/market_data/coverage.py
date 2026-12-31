"""받은 체결이 그날 누적 거래량의 어디를 채웠는지 기억한다.

체결 하나는 (cum_volume - volume, cum_volume]을 채운다. 이것으로 같은 체결이 두 번 온 것을 가리고, 빠진 곳을 안다.
체결 번호를 모두 기억하지 않아도 되어, 하루 수십만 건이어도 구간 몇 개만 남는다.
"""

from __future__ import annotations

from bisect import bisect_left

import numpy as np


class Coverage:
    __slots__ = ("starts", "ends")

    def __init__(self) -> None:
        # 겹치지 않고 순서대로인 구간들. 이어진 것은 하나로 합쳐 둔다
        self.starts: list[int] = []
        self.ends: list[int] = []

    @classmethod
    def of(cls, cum_volume: np.ndarray, volume: np.ndarray) -> Coverage:
        """누적 거래량 순서로 놓인 하루치에서 한 번에 만든다."""
        found = cls()
        if len(cum_volume):
            ends = cum_volume.astype(np.int64)
            starts = np.maximum(ends - volume.astype(np.int64), np.append(0, ends[:-1]))
            broken = np.flatnonzero(starts[1:] > ends[:-1]) + 1
            found.starts = starts[np.append(0, broken)].tolist()
            found.ends = ends[np.append(broken - 1, len(ends) - 1)].tolist()
        return found

    @property
    def last(self) -> int:
        """지금까지 온 가장 큰 누적 거래량."""
        return self.ends[-1] if self.ends else 0

    @property
    def missing(self) -> int:
        """0부터 마지막까지 가운데 비어 있는 거래량."""
        return self.last - sum(end - start for start, end in zip(self.starts, self.ends, strict=True))

    def has(self, cum_volume: int) -> bool:
        at = bisect_left(self.ends, cum_volume)
        return at < len(self.ends) and self.starts[at] < cum_volume

    def add(self, cum_volume: int, volume: int) -> bool:
        """새 체결이면 채우고 참, 이미 온 체결이면 거짓."""
        start = cum_volume - volume
        if not self.ends or start >= self.ends[-1]:
            if self.ends and start == self.ends[-1]:
                self.ends[-1] = cum_volume
            else:
                self.starts.append(start)
                self.ends.append(cum_volume)
            return True
        at = bisect_left(self.ends, cum_volume)
        if at < len(self.ends) and self.starts[at] < cum_volume:
            return False
        self._insert(at, start, cum_volume)
        return True

    def _insert(self, at: int, start: int, end: int) -> None:
        if at and self.ends[at - 1] > start:  # 앞 구간과 겹치면 겹친 만큼만 뺀다
            start = self.ends[at - 1]
        self.starts.insert(at, start)
        self.ends.insert(at, end)
        if at + 1 < len(self.starts) and self.starts[at + 1] == end:
            self.ends[at] = self.ends.pop(at + 1)
            self.starts.pop(at + 1)
        if at and self.ends[at - 1] == start:
            self.starts.pop(at)
            self.ends[at - 1] = self.ends.pop(at)

    def is_broken(self, first: int, last: int) -> bool:
        """누적 거래량 first부터 last까지 빈 곳이 있는지. last 바로 뒤가 빈 것도 센다."""
        if first == 0 and self.starts and self.starts[0] > 0:
            return True
        at = bisect_left(self.ends, first)
        return at < len(self.ends) - 1 and self.ends[at] <= last

    def holes(self) -> list[tuple[int, int]]:
        """비어 있는 구간 (앞 누적, 뒤 구간이 시작하는 누적)."""
        edges = [0, *self.ends[:-1]] if self.ends else []
        return [(before, start) for before, start in zip(edges, self.starts, strict=True) if start > before]
