"""체결로 1분봉을 만드는 규칙(지금-규칙 3번). 시세 서버와 저장 프로그램이 같은 규칙을 쓰게 한곳에 둔다.

- 순서는 시각이 아니라 누적 거래량(cum_volume)이다. 시각은 초까지만 있어 같은 초의 앞뒤를 모른다.
- 봉은 체결 시각의 분으로 나눈다. 정각 체결은 새 봉에 들어간다.
- 거래량은 "이 봉까지의 가장 큰 누적"에서 "앞 봉까지의 가장 큰 누적"을 뺀 값이다. 빠진 체결까지 세기 위해서다.
- 거래대금은 가격 × 수량의 합이고, 받은 수량이 거래량과 다르면 그 비율로 고친 뒤 소수점을 버린다.

한꺼번에 만드는 `make_bars`와, 체결이 올 때마다 고치는 `LiveBars`가 있다. 시험이 둘의 답이 같은지 본다.
"""

from __future__ import annotations

from bisect import bisect_left, insort
from typing import NamedTuple

import numpy as np

from market_data.bar_files import MINUTE_BAR

DAY, HALF_DAY_SHIFT = 86_400, 9 * 3_600  # 한국 시각 0시는 Unix 시각으로 9시간 앞이다
_REGULAR_START, _REGULAR_END = 9 * 3_600, 15 * 3_600 + 40 * 60


class Bar(NamedTuple):
    time: int
    bar_close_time: int
    open: int
    high: int
    low: int
    close: int
    volume: int
    traded_value: int
    prev_close: int  # 모르면 -1
    session: int
    cum_volume: int  # 이 봉이 그날 누적 거래량 얼마까지 반영했는지


def session_of(start: int) -> int:
    """봉이 시작한 시각으로 정한다. 09:00 전은 pre, 15:40 전은 regular, 그 뒤는 after."""
    seconds = (start + HALF_DAY_SHIFT) % DAY
    if seconds < _REGULAR_START:
        return 0
    return 1 if seconds < _REGULAR_END else 2


def make_bars(ts: np.ndarray, price: np.ndarray, volume: np.ndarray, cum_volume: np.ndarray, prev_close: int | None) -> np.ndarray:
    """한 종목의 하루 체결로 봉을 만든다. 배열의 순서는 아무래도 된다. 같은 체결이 두 번 있으면 하나만 센다."""
    known = np.flatnonzero(cum_volume > 0)
    if not len(known):
        return np.zeros(0, MINUTE_BAR)
    _, unique = np.unique(cum_volume[known], return_index=True)
    known = known[unique]
    cum = cum_volume[known].astype(np.int64)
    price, volume = price[known].astype(np.int64), volume[known].astype(np.int64)
    minute = ts[known].astype(np.int64) // 60 * 60

    order = np.lexsort((cum, minute))
    minute, cum, price, volume = minute[order], cum[order], price[order], volume[order]
    first = np.flatnonzero(np.diff(minute, prepend=minute[0] - 60))
    last = np.append(first[1:], len(minute)) - 1
    top = np.maximum.accumulate(cum[last])
    counted = np.diff(top, prepend=0)
    received = np.add.reduceat(volume, first)
    amount = np.add.reduceat(price * volume, first)
    for i in np.flatnonzero(received != counted):
        amount[i] = _scaled(int(amount[i]), int(received[i]), int(counted[i]), int(price[last[i]]))  # 곱이 64비트를 넘을 수 있어 파이썬 정수로 센다

    bars = np.zeros(len(first), MINUTE_BAR)
    bars["time"] = minute[first]
    bars["bar_close_time"] = minute[first] + 60
    bars["open"], bars["close"] = price[first], price[last]
    bars["high"], bars["low"] = np.maximum.reduceat(price, first), np.minimum.reduceat(price, first)
    bars["volume"], bars["traded_value"] = counted, amount
    bars["prev_close"] = -1 if prev_close is None else prev_close
    seconds = (minute[first] + HALF_DAY_SHIFT) % DAY
    bars["session"] = (seconds >= _REGULAR_START).astype(np.int8) + (seconds >= _REGULAR_END)
    return bars


def _scaled(amount: int, received: int, volume: int, close: int) -> int:
    """받은 수량만큼의 거래대금을 봉의 거래량에 맞춰 늘린다. 수량이 0인 체결만 왔으면 평균 가격을 몰라 종가로 셈한다."""
    return amount * volume // received if received else close * volume


class _Minute:
    __slots__ = ("first_cum", "open", "last_cum", "close", "high", "low", "amount", "received", "top")

    def __init__(self, price: int, cum: int) -> None:
        self.first_cum = self.last_cum = cum
        self.open = self.close = self.high = self.low = price
        self.amount = self.received = 0
        self.top = 0  # 이 분까지의 가장 큰 누적 거래량


class LiveBars:
    """체결이 올 때마다 고치는 오늘의 봉. 늦게 온 체결도 제자리에 넣는다. 같은 체결을 두 번 넣지 않는 것은 부르는 쪽의 몫이다."""

    __slots__ = ("prev_close", "starts", "_minutes")

    def __init__(self, prev_close: int | None = None) -> None:
        self.prev_close = prev_close
        self.starts: list[int] = []
        self._minutes: dict[int, _Minute] = {}

    def add(self, ts: int, price: int, volume: int, cum_volume: int) -> tuple[int, ...]:
        """값이 바뀐 봉들의 시작 시각을 돌려준다. 늦은 체결은 다음 봉의 거래량까지 바꿀 수 있다."""
        start = ts - ts % 60
        minute = self._minutes.get(start)
        if minute is None:
            minute = self._minutes[start] = _Minute(price, cum_volume)
            if not self.starts or start > self.starts[-1]:
                self.starts.append(start)
            else:
                insort(self.starts, start)
        if cum_volume < minute.first_cum:
            minute.first_cum, minute.open = cum_volume, price
        if cum_volume >= minute.last_cum:
            minute.last_cum, minute.close = cum_volume, price
        if price > minute.high:
            minute.high = price
        if price < minute.low:
            minute.low = price
        minute.amount += price * volume
        minute.received += volume
        if start == self.starts[-1]:
            before = self._minutes[self.starts[-2]].top if len(self.starts) > 1 else 0
            minute.top = max(before, minute.last_cum)
            return (start,)
        return self._settle(start)

    def _settle(self, start: int) -> tuple[int, ...]:
        """늦은 체결로 앞쪽 봉이 바뀌었을 때, 그 뒤의 누적을 더 바뀌지 않을 때까지 고친다."""
        at = bisect_left(self.starts, start)
        top = self._minutes[self.starts[at - 1]].top if at else 0
        changed = []
        for i in range(at, len(self.starts)):
            minute = self._minutes[self.starts[i]]
            changed.append(self.starts[i])
            top = max(top, minute.last_cum)
            if i > at and minute.top == top:
                break
            minute.top = top
        return tuple(changed)

    def bar(self, start: int) -> Bar:
        minute = self._minutes[start]
        at = len(self.starts) - 1 if start == self.starts[-1] else bisect_left(self.starts, start)
        volume = minute.top - (self._minutes[self.starts[at - 1]].top if at else 0)
        amount = minute.amount if minute.received == volume else _scaled(minute.amount, minute.received, volume, minute.close)
        prev_close = -1 if self.prev_close is None else self.prev_close
        return Bar(start, start + 60, minute.open, minute.high, minute.low, minute.close, volume, amount, prev_close, session_of(start), minute.top)

    def before(self, start: int) -> int | None:
        """바로 앞 봉의 시작 시각."""
        at = bisect_left(self.starts, start)
        return self.starts[at - 1] if at else None

    def __contains__(self, start: int) -> bool:
        return start in self._minutes

    def __len__(self) -> int:
        return len(self.starts)

    @property
    def volume(self) -> int:
        """봉의 거래량을 모두 더한 값. 가장 큰 누적 거래량과 같다."""
        return self._minutes[self.starts[-1]].top if self.starts else 0

    def to_array(self) -> np.ndarray:
        rows = np.zeros(len(self.starts), MINUTE_BAR)
        for i, start in enumerate(self.starts):
            rows[i] = self.bar(start)[:10]
        return rows


def live_from_ticks(ts: np.ndarray, price: np.ndarray, volume: np.ndarray, cum_volume: np.ndarray, prev_close: int | None) -> LiveBars:
    """저장된 체결로 LiveBars를 한 번에 채운다. 시세 서버를 켤 때 하루치를 하나씩 넣으면 느리다."""
    live = LiveBars(prev_close)
    known = np.flatnonzero(cum_volume > 0)
    if not len(known):
        return live
    minute = ts[known].astype(np.int64) // 60 * 60
    cum, price, volume = cum_volume[known].astype(np.int64), price[known].astype(np.int64), volume[known].astype(np.int64)
    order = np.lexsort((cum, minute))
    minute, cum, price, volume = minute[order], cum[order], price[order], volume[order]
    first = np.flatnonzero(np.diff(minute, prepend=minute[0] - 60))
    last = np.append(first[1:], len(minute)) - 1
    columns = (minute[first], cum[first], price[first], cum[last], price[last], np.maximum.reduceat(price, first),
               np.minimum.reduceat(price, first), np.add.reduceat(price * volume, first), np.add.reduceat(volume, first))  # fmt: skip
    top = 0
    for start, first_cum, opened, last_cum, close, high, low, amount, received in zip(*(column.tolist() for column in columns), strict=True):
        row = live._minutes[start] = _Minute(opened, first_cum)
        row.last_cum, row.close, row.high, row.low, row.amount, row.received = last_cum, close, high, low, amount, received
        row.top = top = max(top, last_cum)
        live.starts.append(start)
    return live
