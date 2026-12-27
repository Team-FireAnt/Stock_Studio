"""전략 코드가 차트에 그린 것을 모은다. 시각은 봉이 시작한 시각이라 차트의 봉과 바로 맞는다."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from ..contracts import Drawing, PlotSpec

Key = tuple[str, str]  # (PlotSpec.id, 종목)
MARKS = ("mark", "signal", "alert")  # 한 봉에 찍는 점으로 그린다


class DrawingBook:
    def __init__(self, plots: Sequence[PlotSpec], interval: int):
        self._specs = {p.id: p for p in plots}
        self._interval = interval  # 전략이 보는 봉의 분
        self._all = _Lists()
        self._new = _Lists()  # 마지막으로 보낸 뒤에 생긴 것
        self._before: set[Key] = set()  # 바로 앞 봉에서 켜져 있던 것

    def add(self, bar_t: int, drawings: Iterable[Drawing]) -> list[tuple[PlotSpec, str]]:
        """이번 봉의 그림을 더한다. 바로 앞 봉에는 없다가 이번에 켜진 (그림, 종목)을 돌려준다."""
        on: set[Key] = set()
        for d in drawings:
            key, kind = (d.id, d.symbol), self._specs[d.id].kind
            if kind == "plot":
                for lists in (self._all, self._new):
                    lists.points.setdefault(key, []).append((bar_t, d.value))
                continue
            on.add(key)
            if kind in MARKS:
                for lists in (self._all, self._new):
                    lists.times.setdefault(key, []).append(bar_t)
            elif kind == "highlight":
                ranges = self._all.ranges.setdefault(key, {})
                start = next(reversed(ranges)) if key in self._before else bar_t
                ranges[start] = bar_t
                self._new.ranges.setdefault(key, {})[start] = bar_t
        started = [(self._specs[key[0]], key[1]) for key in sorted(on - self._before)]
        self._before = on
        return started

    def out(self) -> dict[str, Any]:
        """types.ts 의 Drawings."""
        return self._json(self._all)

    def news(self) -> dict[str, Any] | None:
        """지난번에 부른 뒤 새로 생긴 것만. 이어지는 배경은 같은 시작 봉으로 다시 나온다. 없으면 None."""
        new, self._new = self._new, _Lists()
        return self._json(new) if new.points or new.times or new.ranges else None

    def _json(self, lists: _Lists) -> dict[str, Any]:
        def head(key: Key) -> dict[str, Any]:
            spec = self._specs[key[0]]
            return {"id": spec.id, "name": spec.name, "color": spec.color, "symbol": key[1], "line": spec.line}

        def hline(p: PlotSpec) -> dict[str, Any]:
            return {"id": p.id, "name": p.name, "color": p.color, "pane": p.pane, "unit": p.unit, "line": p.line,
                    "symbols": list(p.symbols), "value": p.value}

        return {
            "interval": self._interval,
            "plots": [head(k) | {"pane": self._specs[k[0]].pane, "unit": self._specs[k[0]].unit, "points": points}
                      for k, points in lists.points.items()],
            "hlines": [hline(p) for p in self._specs.values() if p.kind == "hline"],
            "highlights": [head(k) | {"ranges": [list(r) for r in found.items()]} for k, found in lists.ranges.items()],
            "marks": [head(k) | {"times": times} for k, times in lists.times.items()],
        }


class _Lists:
    def __init__(self) -> None:
        self.points: dict[Key, list[tuple[int, float | bool | None]]] = {}
        self.ranges: dict[Key, dict[int, int]] = {}  # 시작 봉 → 끝 봉
        self.times: dict[Key, list[int]] = {}
