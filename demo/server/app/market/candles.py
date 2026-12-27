"""체결과 1분봉을 차트의 봉으로 묶고, 차트가 달라는 만큼 옛날 쪽으로 이어 준다."""
from __future__ import annotations

import math
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from datetime import date, time, timedelta
from itertools import batched

import numpy as np

from . import rules
from .store import MIN_BAR, Store

MINUTES_OF = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "60m": 60, "120m": 120, "240m": 240}
PERIODS = ("1d", "1w", "1mo", "1y")
TICK = "tick"
TIMEFRAMES = (*MINUTES_OF, *PERIODS, TICK)  # types.ts 의 Timeframe
# 장 시작 전, 정규장, 장 마감 뒤가 시작하는 때. 봉은 이 시각을 넘어 이어지지 않는다. 그래서 정규장의 봉은 하루 전체를 보는
# 차트와 정규장만 보는 차트에서 똑같다
_PARTS = (rules.NXT_OPEN, rules.REGULAR_OPEN, rules.NXT_REOPEN)
# 정규장 앞뒤의 봉을 언제부터 보여 주고, 어디서부터 어디까지 읽는지. 15:20 뒤에 찍힌 NXT 체결은 15:40 봉에 들어가므로 거기서부터 읽는다
OFF_HOURS = ((rules.NXT_OPEN, rules.NXT_OPEN, rules.REGULAR_OPEN), (rules.NXT_REOPEN, rules.CLOSING_AUCTION, rules.ALL_DATA_END))
_FIELDS = ["t", "open", "high", "low", "close", "volume", "value"]

BarTuple = tuple[float, int, int, int, int, int, int]  # types.ts 의 BarTuple


# ---- 묶기 ---------------------------------------------------------------------


def join(bars: np.ndarray, starts: np.ndarray) -> np.ndarray:
    """시간 순서인 봉들을 큰 봉으로 묶는다. starts 는 봉마다 그것이 들어갈 큰 봉의 시작이고, 같은 것끼리 이어져 있다."""
    if not len(bars):
        return bars
    first = np.flatnonzero(np.diff(starts, prepend=-1))
    out = bars[first].copy()  # 시가는 첫 봉의 것
    out["t"] = starts[first]
    out["high"] = np.maximum.reduceat(bars["high"], first)
    out["low"] = np.minimum.reduceat(bars["low"], first)
    out["close"] = bars["close"][np.append(first[1:], len(bars)) - 1]
    for name in ("volume", "value", "buy", "sell"):
        out[name] = np.add.reduceat(bars[name], first)
    return out


def resample(bars: np.ndarray, day: date, minutes: int) -> np.ndarray:
    """하루치 1분봉을 09:00 부터 minutes 분씩 묶는다. 체결이 없던 구간은 봉을 만들지 않는다."""
    parts = np.array([rules.at(day, t) for t in _PARTS])
    t, opened, width = bars["t"].astype("i8"), rules.at(day, rules.REGULAR_OPEN), minutes * 60
    part = parts[np.maximum(np.searchsorted(parts, t, side="right") - 1, 0)]
    return join(bars, np.maximum(opened + (t - opened) // width * width, part))


def day_bar(bars: np.ndarray, day: date) -> np.ndarray:
    """하루치 1분봉에서 정규장만 묶은 일봉. 체결이 없었으면 비어 있다."""
    mine = regular(bars, day)
    return join(mine, np.full(len(mine), rules.at(day, rules.REGULAR_OPEN)))


def period_start(day: date, tf: str) -> date:
    """그날이 든 주·월·년 봉이 시작하는 날. 휴일이어도 월요일과 1일로 적어, 봉의 시각이 나중에 바뀌지 않게 한다."""
    if tf == "1w":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if tf == "1mo" else day.replace(month=1, day=1) if tf == "1y" else day


def periods(days: np.ndarray, tf: str) -> np.ndarray:
    """일봉들을 주·월·년 봉으로 묶는다."""
    starts = [rules.at(period_start(rules.day_of(t), tf), rules.REGULAR_OPEN) for t in days["t"].tolist()]
    return join(days, np.array(starts, "i8"))


def regular(bars: np.ndarray, day: date) -> np.ndarray:
    """하루치 1분봉에서 정규장의 것만."""
    a, b = np.searchsorted(bars["t"], [rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_DATA_END)])
    return bars[a:b]


def tuples(bars: np.ndarray) -> list[BarTuple]:
    return bars[_FIELDS].tolist()


# ---- 잘라 주기 -----------------------------------------------------------------


def last(bars: list[BarTuple], count: int, before: float | None) -> tuple[list[BarTuple], bool]:
    """before 보다 먼저 시작한 봉 가운데 가장 최근 count 개와, 그보다 오래된 봉이 더 있는지."""
    found = bars if before is None else [b for b in bars if b[0] < before]
    return found[-count:], len(found) > count


def page(days: Sequence[date], read: Callable[[Sequence[date]], Iterable[np.ndarray]], opens: time, per_day: int, count: int,
         before: float | None) -> tuple[list[BarTuple], bool]:
    """last 와 같은 것을, 필요한 만큼만 하루씩 거슬러 올라가며 읽어서 준다.

    days 는 오래된 날부터, read 는 그 날들의 봉을 준다. per_day 는 하루에 봉이 몇 개쯤인지다.
    """
    left = [d for d in days if before is None or rules.at(d, opens) < before]
    out: list[BarTuple] = []
    take = math.ceil((count + 1) / max(per_day, 1))
    while left and len(out) <= count:  # 하나 더 모아 보면 더 오래된 봉이 있는지 알 수 있다
        left, now = left[:-take], left[-take:]
        out = [bar for bars in read(now) for bar in tuples(bars) if before is None or bar[0] < before] + out
        take *= 2  # 거래가 뜸한 종목은 하루에 봉이 몇 개 없다. 조회 횟수가 늘지 않게 읽는 날을 두 배씩 늘린다
    return out[-count:], len(out) > count


def tick_page(days: Sequence[date], read: Callable[[int, int], np.ndarray], until: int, count: int,
              before: float | None) -> tuple[list[BarTuple], bool]:
    """틱 차트의 봉. 체결 하나가 봉 하나다. read(start, end) 는 그 사이의 체결을 체결된 순서로 준다."""
    out: list[BarTuple] = []
    seconds = 60
    for day in reversed(days):
        opened, end = rules.at(day, rules.NXT_OPEN), min(until, rules.at(day, rules.ALL_DATA_END))
        if before is not None:
            end = min(end, math.floor(before) + 1)
        while end > opened and len(out) <= count:
            start = max(opened, end - seconds)
            out = [b for b in _one_each(read(start, end)) if before is None or b[0] < before] + out
            end, seconds = start, seconds * 4
        if len(out) > count:
            break
    return out[-count:], len(out) > count


def _one_each(trades: np.ndarray) -> list[BarTuple]:
    """체결마다 봉 하나. 거래소 시각이 초 단위라서, 같은 초의 체결은 온 순서대로 만분의 1초씩 뒤로 적어 시각이 겹치지 않게 한다."""
    ts, price, volume = (trades[name].astype("i8") for name in ("ts", "price", "volume"))
    nth = np.arange(len(ts)) - np.searchsorted(ts, ts)
    t = np.round(ts + nth / 10_000, 4)
    return list(zip(*(column.tolist() for column in (t, price, price, price, price, volume, price * volume))))


# ---- 지난 날 -------------------------------------------------------------------


def off_hours(store: Store, symbol: str, day: date, until: int) -> list[np.ndarray]:
    """그날 until 까지의, 정규장 앞의 1분봉과 뒤의 1분봉."""
    found = []
    for shown, opens, ends in OFF_HOURS:
        rows = np.zeros(0, MIN_BAR)
        if until > rules.at(day, shown):
            rows = store.minute_bars([symbol], rules.at(day, opens), min(rules.at(day, ends), until), all_hours=True)
        found.append(rows[~in_regular(rows, day)])
    return found


def in_regular(bars: np.ndarray, day: date) -> np.ndarray:
    """봉마다 정규장의 것인지."""
    return (bars["t"] >= rules.at(day, rules.REGULAR_OPEN)) & (bars["t"] < rules.at(day, rules.REGULAR_DATA_END))


class PastBars:
    """종목 하나의 지난 날 1분봉. 끝난 날의 것은 기억해 두고, 그날의 체결이 나중에 바뀌었을 때만 다시 읽는다."""

    KEEP = 4_000  # (종목, 날)의 수. 하나가 20KB 쯤이다
    DAYS_AT_ONCE = 20  # 거래가 가장 많은 종목은 20일 치에 3초쯤 걸린다. 몇 달을 한 번에 물으면 DB 가 시간 안에 답하지 못한다

    def __init__(self, store: Store):
        self._store = store
        self._kept: OrderedDict[tuple[str, date, int], np.ndarray] = OrderedDict()
        self._lock = threading.Lock()

    def read(self, symbol: str, days: Sequence[date], live_from: date) -> list[np.ndarray]:
        """days(오래된 날부터) 하루마다의 1분봉. 정규장 밖의 것도 들어 있다. live_from 부터는 아직 바뀔 수 있어 기억하지 않는다."""
        keys = {d: (symbol, d, self._store.changes(d)) for d in days}
        with self._lock:
            found = {d: self._kept.get(keys[d]) for d in days}
        for part in batched([d for d in days if found[d] is None], self.DAYS_AT_ONCE):
            start, end = rules.at(part[0], rules.NXT_OPEN), rules.at(part[-1], rules.ALL_DATA_END)
            rows = self._store.minute_bars([symbol], start, end, all_hours=True)
            for d in part:
                a, b = np.searchsorted(rows["t"], [rules.at(d, rules.NXT_OPEN), rules.at(d, rules.ALL_DATA_END)])
                found[d] = rows[a:b].copy()
            with self._lock:
                self._kept |= {keys[d]: found[d] for d in part if d < live_from}
                while len(self._kept) > self.KEEP:
                    self._kept.popitem(last=False)
        return [found[d] for d in days]
