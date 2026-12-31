"""1분봉과 일봉을 긴 봉으로 묶는다. 화면에 주는 봉은 모두 여기서 나온 배열이다.

봉은 끝난 시각 `t`로 가리킨다(화면 명세 FE-JSON-07). 분봉의 칸은 한국 시각 0시부터 나누고, 일봉부터는 그 기간의
마지막 거래일 20:00을 쓴다(docs/interfaces.md 3장).
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import numpy as np

from market_data.bar_files import MINUTE_BAR
from shared import clock, market_calendar

MINUTES = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "60m": 60, "120m": 120, "240m": 240}
PERIODS = ("1d", "1w", "1mo", "1y")
INTERVALS = (*MINUTES, *PERIODS)

UNKNOWN = -1  # prev_close와 session을 모를 때


def _bar(price: str) -> np.dtype:
    return np.dtype([("t", "i8"), ("open", price), ("high", price), ("low", price), ("close", price), ("volume", "i8"), ("value", "i8"), ("session", "i1"), ("prev_close", price), ("cum_volume", "i8")])


STOCK_BAR = _bar("i8")
INDEX_BAR = _bar("f8")
"""cum_volume은 그 봉이 그날 누적 거래량 얼마까지 반영했는지. 지수의 거래량, 거래대금은 단위를 몰라 -1로 둔다."""

DAY, KST = 86_400, 9 * 3_600
PRE_END, REGULAR_END = 9 * 3_600, 15 * 3_600 + 40 * 60
CLOSE = market_calendar.CLOSE_HOUR * 3_600


def day_start(seconds: np.ndarray) -> np.ndarray:
    """그 시각이 든 날의 한국 시각 0시."""
    return (seconds + KST) // DAY * DAY - KST


def from_minutes(minutes: np.ndarray) -> np.ndarray:
    """저장된 1분봉을 화면의 봉으로. 봉의 거래량이 누적의 차이라서 날마다 더하면 누적 거래량이 된다."""
    assert minutes.dtype == MINUTE_BAR
    bars = np.zeros(len(minutes), STOCK_BAR)
    if not len(minutes):
        return bars
    bars["t"], bars["value"] = minutes["bar_close_time"], minutes["traded_value"]
    for name in ("open", "high", "low", "close", "volume", "session", "prev_close"):
        bars[name] = minutes[name]
    total = np.cumsum(minutes["volume"])
    first = np.flatnonzero(np.diff(day_start(minutes["time"]), prepend=-1))
    before = np.append(0, total)[first]
    bars["cum_volume"] = total - np.repeat(before, np.diff(np.append(first, len(minutes))))
    return bars


def group_minutes(bars: np.ndarray, minutes: int, extended: bool = True) -> np.ndarray:
    """1분봉을 minutes분봉으로. extended가 거짓이면 정규장 봉만으로 만든다."""
    if not extended:
        bars = bars[bars["session"] == 1]
    if not len(bars) or (minutes == 1):
        return bars
    step = minutes * 60
    start = bars["t"] - 60
    midnight = day_start(start)
    bucket = midnight + (start - midnight) // step * step
    first = np.flatnonzero(np.diff(bucket, prepend=-1))
    grouped = _reduce(bars, first)
    grouped["t"] = bucket[first] + step
    # 봉이 시작한 시각으로 정한다. 정규장만 볼 때는 08:00에 시작하는 칸도 안에 든 것은 정규장뿐이다
    since = (bucket - midnight)[first]
    grouped["session"] = (since >= PRE_END).astype(np.int8) + (since >= REGULAR_END) if extended else 1
    return grouped


def daily_bar(bars: np.ndarray, prev_close: float = UNKNOWN) -> np.ndarray:
    """하루의 1분봉을 일봉 하나로. prev_close는 바로 앞 일봉의 종가다."""
    if not len(bars):
        return bars
    day = _reduce(bars, np.array([0]))
    day["t"] = day_start(bars["t"][:1] - 60) + CLOSE
    day["session"], day["prev_close"] = UNKNOWN, prev_close
    return day


def group_days(bars: np.ndarray, period: str) -> np.ndarray:
    """일봉을 주봉, 월봉, 년봉으로. t는 달력으로 셈한 그 기간의 마지막 거래일이라, 만들어지는 봉은 지금보다 뒤다."""
    if not len(bars) or period == "1d":
        return bars
    days = ((bars["t"] + KST) // DAY).astype("datetime64[D]")
    if period == "1w":
        keys = (days.astype("i8") + 3) // 7  # 1970-01-01은 목요일이라 3을 더하면 월요일부터 센다
    elif period == "1mo":
        keys = days.astype("datetime64[M]").astype("i8")
    else:
        keys = days.astype("datetime64[Y]").astype("i8")
    first = np.flatnonzero(np.diff(keys, prepend=keys[0] - 1))
    grouped = _reduce(bars, first)
    grouped["t"] = [clock.at(_last_trading_day(day, period), market_calendar.CLOSE_HOUR) for day in days[first].tolist()]
    grouped["prev_close"][1:] = grouped["close"][:-1]
    grouped["prev_close"][0] = bars["prev_close"][0]
    grouped["session"] = UNKNOWN
    return grouped


@lru_cache(maxsize=4096)
def _last_trading_day(day: date, period: str) -> date:
    if period == "1w":
        end = day + timedelta(days=6 - day.weekday())
    elif period == "1mo":
        end = date(day.year + day.month // 12, day.month % 12 + 1, 1) - timedelta(days=1)
    else:
        end = date(day.year, 12, 31)
    return end if market_calendar.is_trading_day(end) else market_calendar.previous_trading_day(end)


def _reduce(bars: np.ndarray, first: np.ndarray) -> np.ndarray:
    last = np.append(first[1:], len(bars)) - 1
    grouped = np.zeros(len(first), bars.dtype)
    grouped["open"], grouped["close"] = bars["open"][first], bars["close"][last]
    grouped["high"], grouped["low"] = np.maximum.reduceat(bars["high"], first), np.minimum.reduceat(bars["low"], first)
    grouped["volume"], grouped["value"] = np.add.reduceat(bars["volume"], first), np.add.reduceat(bars["value"], first)
    grouped["prev_close"], grouped["cum_volume"] = bars["prev_close"][first], bars["cum_volume"][last]
    if (bars["volume"] < 0).any():  # 지수는 거래량을 모른다. 더하면 뜻 없는 숫자가 된다
        grouped["volume"] = grouped["value"] = UNKNOWN
    return grouped


def index_bars(ts: np.ndarray, value: np.ndarray, prev_close: float) -> np.ndarray:
    """하루의 지수 값으로 1분봉을 만든다. 값이 띄엄띄엄 오므로 시가는 앞 봉의 종가를 이어받는다."""
    if not len(ts):
        return np.zeros(0, INDEX_BAR)
    minute = ts // 60 * 60
    first = np.flatnonzero(np.diff(minute, prepend=-1))
    last = np.append(first[1:], len(ts)) - 1
    bars = np.zeros(len(first), INDEX_BAR)
    bars["t"], bars["close"] = minute[first] + 60, value[last]
    bars["open"] = np.append(value[0], value[last][:-1])
    bars["high"] = np.maximum(np.maximum.reduceat(value, first), bars["open"])
    bars["low"] = np.minimum(np.minimum.reduceat(value, first), bars["open"])
    bars["volume"] = bars["value"] = UNKNOWN
    bars["session"], bars["prev_close"] = 1, prev_close
    return bars


def index_days(ts: np.ndarray, opened: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray, prev_close: np.ndarray) -> np.ndarray:
    """날마다 마지막 줄에 적힌 하루 값으로 일봉을 만든다."""
    bars = np.zeros(len(ts), INDEX_BAR)
    bars["t"] = day_start(ts) + CLOSE
    bars["open"], bars["high"], bars["low"], bars["close"], bars["prev_close"] = opened, high, low, close, prev_close
    bars["volume"] = bars["value"] = bars["session"] = UNKNOWN
    return bars
