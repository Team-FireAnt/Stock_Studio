"""VM에 넣는 줄(TSV)을 만든다(Alchemy 명세 10.3). 백테스트와 켜 둔 매매 전략이 같은 봉에서 같은 줄을 넣는다."""

from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import Any

import numpy as np

from app.clients.market import Bar
from market_data import intervals

_PRICES = ("open", "high", "low", "close")
_DAY_COLUMNS = ("day_open", "day_high", "day_low", "day_volume", "day_traded_value")
_LEADER_PRICES = {"leader.close": "close", "leader.prev_day_close": "prev_close"}
_RELATIONS = ("leader.suppliers", "leader.customers")
_OTHER_NAMES = {"prev_day_close": "prev_close", "traded_value": "value"}  # 줄의 이름 → 봉의 이름
_BASE = ("bar_close_time", *_PRICES, "stock.ticker")
_KNOWN = {*_BASE, "bar_open_time", "volume", *_OTHER_NAMES, *_DAY_COLUMNS, *_LEADER_PRICES, *_RELATIONS}

Bars = np.ndarray
NO_BARS: Bars = np.zeros(0, intervals.STOCK_BAR)


def columns_for(checked: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """코드 검사 결과로 정한 열과, 우리 시세에 없어 넣을 수 없는 열."""
    required = checked["required_fields"]
    return [*_BASE, *(name for name in required if name not in _BASE)], [name for name in required if name not in _KNOWN]


class RowMaker:
    """봉을 줄로 바꾼다. 기준 종목의 봉과 관계는 그 시각까지 알려진 마지막 것을 붙인다(Alchemy 명세 5.5)."""

    def __init__(self, codes: Sequence[str], minutes: int, columns: Sequence[str]) -> None:
        self.columns = list(columns)
        self.needs_leader_bars = any(name in self.columns for name in _LEADER_PRICES)
        self.needs_relations = any(name in self.columns for name in _RELATIONS)
        self._codes = list(codes)
        self._minutes = minutes
        self._needs_days = any(name in _DAY_COLUMNS for name in self.columns)
        self._leader = NO_BARS
        self._known_at: list[int] = []
        self._relations: dict[str, list[str]] = {name: [] for name in _RELATIONS}

    @property
    def header(self) -> str:
        return "\t".join(self.columns)

    def add_leader(self, bars: Bars) -> None:
        """종목의 봉이 시각 순서로 오므로 지난 봉은 마지막 하나만 남긴다."""
        last = self._leader["t"][-1] if len(self._leader) else 0
        self._leader = np.concatenate([self._leader[-1:], bars[bars["t"] > last]])

    def set_relations(self, rows: Iterable[Mapping[str, Any]]) -> None:
        """이제부터 붙일 관계. 모르는 것은 null이고 없는 것은 []이다."""
        rows = sorted(rows, key=lambda row: row["known_at"])
        self._known_at = [row["known_at"] for row in rows]
        for name in _RELATIONS:
            lists = [row[name.removeprefix("leader.")] for row in rows]
            self._relations[name] = ["null" if codes is None else json.dumps(codes, separators=(",", ":")) for codes in lists]

    def lines(self, bars: Mapping[str, Bars], after: Mapping[str, int] = MappingProxyType({})) -> list[str]:
        """마감 시각, 고른 종목의 순서로 늘어놓는다. 이 순서가 같은 시각에 돈을 먼저 쓰는 순서다.

        그날의 고가 같은 값을 셈하려면 그날의 첫 봉부터 있어야 한다. 줄은 종목마다 `after`보다 늦게 끝난 봉만 만든다.
        """
        found = [(self._codes.index(code), rows, rows["t"] > after.get(code, 0)) for code, rows in bars.items()]
        found = [item for item in found if item[2].any()]
        if not found:
            return []
        merged = np.concatenate([rows[is_new] for _, rows, is_new in found])
        order = np.repeat([order for order, _, _ in found], [np.count_nonzero(is_new) for _, _, is_new in found])
        daily = np.concatenate([_day_values(rows)[is_new] for _, rows, is_new in found]) if self._needs_days else None
        place = np.lexsort((order, merged["t"]))
        merged, order = merged[place], order[place]
        if daily is not None:
            daily = daily[place]
        columns = (self._column(name, merged, order, daily) for name in self.columns)
        return list(map("\t".join, zip(*columns, strict=True)))

    @staticmethod
    def read(line: str) -> tuple[int, str]:
        """줄 하나의 마감 시각과 종목."""
        cells = line.split("\t", len(_BASE))
        return int(cells[_BASE.index("bar_close_time")]), cells[_BASE.index("stock.ticker")]

    def _column(self, name: str, bars: Bars, order: np.ndarray, daily: np.ndarray | None) -> list[str]:
        if name == "stock.ticker":
            return [self._codes[i] for i in order.tolist()]
        if name == "bar_close_time":
            return _texts(bars["t"])
        if name == "bar_open_time":
            return _texts(bars["t"] - self._minutes * 60)
        if name in _LEADER_PRICES:
            index = np.searchsorted(self._leader["t"], bars["t"], side="right") - 1
            texts = [*_texts(self._leader[_LEADER_PRICES[name]]), ""]  # 앞선 봉이 없으면 -1이라 맨 뒤의 빈칸을 고른다
            return [texts[i] for i in index.tolist()]
        if name in _RELATIONS:
            texts = [*self._relations[name], ""]
            return [texts[bisect_right(self._known_at, t) - 1] for t in bars["t"].tolist()]
        if name in _DAY_COLUMNS:
            assert daily is not None
            return _texts(daily[name])
        return _texts(bars[_OTHER_NAMES.get(name, name)])


def first_of_days(bars: Bars) -> np.ndarray:
    """날마다의 첫 봉이 있는 자리."""
    return np.flatnonzero(np.diff(intervals.day_start(bars["t"] - 1), prepend=-1))


def from_market(bars: Sequence[Bar]) -> Bars:
    """시세 서버에서 받은 봉."""
    found = np.zeros(len(bars), intervals.STOCK_BAR)
    for name in ("t", *_PRICES, "volume", "value"):
        found[name] = [getattr(bar, name) for bar in bars]
    found["prev_close"] = [intervals.UNKNOWN if bar.prev_close is None else bar.prev_close for bar in bars]
    return found


def _texts(values: np.ndarray) -> list[str]:
    """모르는 값(-1)은 빈칸으로 적는다."""
    return ["" if value < 0 else str(value) for value in values.tolist()]


def _day_values(bars: Bars) -> np.ndarray:
    """그날의 시가, 고가, 저가, 거래량, 거래대금을 그 봉까지로 셈한다."""
    values = np.zeros(len(bars), [(name, "i8") for name in _DAY_COLUMNS])
    first = first_of_days(bars)
    for start, stop in zip(first, np.append(first[1:], len(bars)), strict=True):
        day = slice(start, stop)
        values["day_open"][day] = bars["open"][start]
        values["day_high"][day] = np.maximum.accumulate(bars["high"][day])
        values["day_low"][day] = np.minimum.accumulate(bars["low"][day])
        values["day_volume"][day] = np.cumsum(bars["volume"][day])
        values["day_traded_value"][day] = np.cumsum(bars["value"][day])
    return values
