"""종목 하나의 봉 이력과, 봉에서 읽는 값(데모 문법 4절).

값은 모두 소수 6자리 고정소수점이고 시각만 epoch 초 그대로다. 코드가 읽는 값만 계산하고, 읽는 데까지만 기억한다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import NamedTuple

from ..contracts import MICRO, Bar
from .fixed import divided

LIMITS = frozenset({"upper_limit_price", "lower_limit_price"})
TODAY = frozenset({"day_open", "day_high", "day_low", "day_volume", "day_traded_value", "vwap"})  # 오늘 쌓은 값


class Basis(NamedTuple):
    """그날의 기준이 되는 가격. 모르면 None."""

    prev_close: int | None
    reference: int | None
    limits: tuple[int, int] | None  # (하한가, 상한가). 읽는 코드에만 준다


class Tape:
    """now 는 가장 최근 봉의 값, past 는 지난 봉들의 값이다(past 의 맨 뒤가 가장 최근 봉).

    오늘 누적한 값(day_…, vwap)은 실행 오류가 난 봉까지 센다. 그 봉의 계산을 버렸다고 오늘 체결된 거래량이 줄지는 않는다.
    """

    def __init__(self, fields: Mapping[str, int]):
        """fields 는 읽는 필드 → 몇 봉 전까지 읽는지."""
        self.reads_limits = not LIMITS.isdisjoint(fields)
        self._reads = [(name, _READ[name]) for name in fields]
        self._keeps = [(name, lag + 1) for name, lag in fields.items() if lag]
        self.now: dict[str, int | None] = dict.fromkeys(fields)
        self.past: dict[str, list[int | None]] = {name: [] for name, _ in self._keeps}
        self.count = 0  # 지금까지 받은 봉의 수
        self.bar: Bar | None = None
        self.close_t = 0
        self._clear_day()

    def _clear_day(self) -> None:
        self.today = 0  # 오늘 받은 봉의 수
        self.day_open: int | None = None
        self.day_high = self.day_low = self.day_volume = self.day_value = 0

    def new_day(self, basis: Basis) -> None:
        """날이 바뀌었다. 오늘 첫 봉이 오기 전에 다른 종목의 조건이 이 종목을 읽으면, 어제 등락률이 아니라 오늘 기준의 값을 준다."""
        self._clear_day()
        self._know(basis)
        if self.bar:
            self.now = {name: read(self) for name, read in self._reads}

    def _know(self, basis: Basis) -> None:
        self.prev_close, self.reference = _positive(basis.prev_close), _positive(basis.reference)
        self.lower, self.upper = basis.limits or (None, None)

    def push(self, bar: Bar, close_t: int, basis: Basis) -> None:
        if self.day_open is None:
            self.day_open, self.day_high, self.day_low = bar.open, bar.high, bar.low
        elif bar.high > self.day_high or bar.low < self.day_low:
            self.day_high, self.day_low = max(self.day_high, bar.high), min(self.day_low, bar.low)
        self.day_volume += bar.volume
        self.day_value += bar.value
        self._before = self.now, self.bar, self.close_t
        self.bar, self.close_t = bar, close_t
        self._know(basis)
        self.now = {name: read(self) for name, read in self._reads}
        for name, keep in self._keeps:
            values = self.past[name]
            values.append(self.now[name])
            if len(values) > 2 * keep + 256:  # 앞을 한 칸씩 지우면 느려서 모아서 지운다
                del values[: -keep - 1]
        self.count += 1
        self.today += 1

    def undo(self) -> None:
        """방금 넣은 봉을 뺀다."""
        self.now, self.bar, self.close_t = self._before
        for name, _ in self._keeps:
            self.past[name].pop()
        self.count -= 1
        self.today -= 1

    def read(self, name: str, lag: int) -> int | None:
        """lag 봉 전의 값. day_high[1] 이 어제의 봉이면 오늘 고가가 아니므로 값없음이다. close[1] 은 날짜를 넘어 이어진다."""
        if lag == 0:
            return self.now[name]
        if lag >= self.today and name in TODAY:
            return None
        values = self.past[name]
        return values[-1 - lag] if len(values) > lag else None


def _positive(price: int | None) -> int | None:
    return price if price and price > 0 else None


def _won(value: int | None) -> int | None:
    return None if value is None else value * MICRO


def _change(t: Tape) -> int | None:
    return divided((t.bar.close - t.prev_close) * MICRO, t.prev_close) if t.prev_close else None


def _today(name: str) -> Callable[[Tape], int | None]:
    """오늘 첫 봉이 오기 전에는 값없음."""
    return lambda t: None if t.day_open is None else getattr(t, name) * MICRO


_READ: dict[str, Callable[[Tape], int | None]] = {
    "open": lambda t: t.bar.open * MICRO,
    "high": lambda t: t.bar.high * MICRO,
    "low": lambda t: t.bar.low * MICRO,
    "close": lambda t: t.bar.close * MICRO,
    "volume": lambda t: t.bar.volume * MICRO,
    "traded_value": lambda t: t.bar.value * MICRO,
    "bar_open_time": lambda t: t.bar.t,
    "bar_close_time": lambda t: t.close_t,
    "prev_day_close": lambda t: _won(t.prev_close),
    "reference_price": lambda t: _won(t.reference),
    "change_from_prev_close_pct": _change,
    "day_open": _today("day_open"),
    "day_high": _today("day_high"),
    "day_low": _today("day_low"),
    "day_volume": _today("day_volume"),
    "day_traded_value": _today("day_value"),
    "vwap": lambda t: divided(t.day_value * MICRO, t.day_volume) if t.day_volume > 0 else None,
    "upper_limit_price": lambda t: _won(t.upper),
    "lower_limit_price": lambda t: _won(t.lower),
}
