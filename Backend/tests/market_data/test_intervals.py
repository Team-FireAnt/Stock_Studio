"""1분봉과 일봉을 긴 봉으로 묶기. 봉은 끝난 시각으로 가리킨다."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from market_data import intervals
from market_data.intervals import STOCK_BAR, UNKNOWN
from market_data.minute_bars import make_bars
from market_data.sample_market import SampleMarket
from shared import clock
from tests.market_data.conftest import DAY


@pytest.fixture(scope="module")
def minutes(market: SampleMarket) -> np.ndarray:
    ticks = market.ticks("990010", DAY)
    return intervals.from_minutes(make_bars(ticks.ts, ticks.price, ticks.volume, ticks.cum_volume, ticks.prev_close))


def slowly(bars: np.ndarray, minutes: int, extended: bool) -> list[tuple[int, ...]]:
    """같은 규칙을 느리지만 알아보기 쉽게 적은 것."""
    groups: dict[int, list[np.void]] = {}
    for bar in bars:
        if extended or bar["session"] == 1:
            start = int(bar["t"]) - 60
            midnight = clock.day_start(clock.to_kst(start).date())
            groups.setdefault(midnight + (start - midnight) // (minutes * 60) * minutes * 60 + minutes * 60, []).append(bar)
    return [
        (t, int(rows[0]["open"]), max(int(row["high"]) for row in rows), min(int(row["low"]) for row in rows), int(rows[-1]["close"]), sum(int(row["volume"]) for row in rows), sum(int(row["value"]) for row in rows), int(rows[-1]["cum_volume"]))
        for t, rows in groups.items()
    ]  # fmt: skip


@pytest.mark.parametrize("extended", [True, False])
@pytest.mark.parametrize("name", list(intervals.MINUTES))
def test_minutes_are_cut_from_midnight(minutes: np.ndarray, name: str, extended: bool) -> None:
    grouped = intervals.group_minutes(minutes, intervals.MINUTES[name], extended)
    names = ["t", "open", "high", "low", "close", "volume", "value", "cum_volume"]
    assert [tuple(int(row[name]) for name in names) for row in grouped] == slowly(minutes, intervals.MINUTES[name], extended)
    assert set(np.unique(grouped["session"])) <= ({0, 1, 2} if extended else {1})


def test_last_bar_knows_the_cumulative_volume(minutes: np.ndarray, market: SampleMarket) -> None:
    assert minutes["cum_volume"][-1] == market.ticks("990010", DAY).cum_volume[-1]
    assert minutes["volume"].sum() == minutes["cum_volume"][-1]


def test_session_of_a_long_bar_is_decided_by_its_start(minutes: np.ndarray) -> None:
    hours = intervals.group_minutes(minutes, 60)
    found = {clock.to_kst(int(row["t"])).hour: int(row["session"]) for row in hours}
    assert (found[9], found[10], found[16], found[17], found[20]) == (0, 1, 1, 2, 2)


def test_daily_bar_ends_at_eight_in_the_evening(minutes: np.ndarray) -> None:
    day = intervals.daily_bar(minutes, 55_000)[0]
    assert day["t"] == clock.at(DAY, 20)
    assert (day["open"], day["close"], day["high"], day["low"]) == (minutes["open"][0], minutes["close"][-1], minutes["high"].max(), minutes["low"].min())
    assert (day["volume"], day["value"], day["prev_close"]) == (minutes["volume"].sum(), minutes["value"].sum(), 55_000)


def days(*wanted: date) -> np.ndarray:
    bars = np.zeros(len(wanted), STOCK_BAR)
    for i, day in enumerate(wanted):
        price = 100 + i
        bars[i] = (clock.at(day, 20), price, price + 5, price - 5, price + 1, 10, 1_000, UNKNOWN, price - 1, 10)
    return bars


@pytest.mark.parametrize(
    ("period", "day", "last"),
    [
        ("1w", date(2026, 12, 28), date(2026, 12, 30)),  # 12월 31일은 쉬고 1월 1일은 휴일이다
        ("1w", date(2026, 12, 21), date(2026, 12, 24)),  # 25일은 성탄절
        ("1w", date(2026, 12, 7), date(2026, 12, 11)),
        ("1mo", date(2026, 12, 1), date(2026, 12, 30)),
        ("1mo", date(2026, 11, 2), date(2026, 11, 30)),
        ("1y", date(2026, 1, 2), date(2026, 12, 30)),
    ],
)
def test_long_bars_end_on_the_last_scheduled_trading_day(period: str, day: date, last: date) -> None:
    """만들어지는 봉도 예정된 마지막 거래일을 쓴다. 그래서 지금보다 뒤일 수 있다."""
    assert intervals.group_days(days(day), period)["t"].tolist() == [clock.at(last, 20)]


def test_weeks_and_months_join_days() -> None:
    daily = days(date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 7))
    weeks = intervals.group_days(daily, "1w")
    assert [clock.to_kst(int(t)).date() for t in weeks["t"]] == [date(2026, 11, 27), date(2026, 12, 4), date(2026, 12, 11)]
    assert weeks["open"].tolist() == [100, 101, 103]
    assert weeks["close"].tolist() == [101, 103, 104]
    assert weeks["high"].tolist() == [105, 107, 108]
    assert weeks["volume"].tolist() == [10, 20, 10]
    assert weeks["prev_close"].tolist() == [99, 101, 103]  # 앞 주의 종가
    assert intervals.group_days(daily, "1mo")["volume"].tolist() == [20, 20]
    assert len(intervals.group_days(daily, "1y")) == 1
    assert intervals.group_days(daily, "1d") is daily


def test_index_bars_follow_the_last_value() -> None:
    """지수는 10초에 한 번쯤 오므로, 봉의 시가는 앞 봉의 종가를 이어받는다. 거래량은 단위를 몰라 비운다."""
    start = clock.at(DAY, 9)
    bars = intervals.index_bars(np.array([start, start + 30, start + 70]), np.array([100.0, 102.0, 101.0]), 99.5)
    assert bars["t"].tolist() == [start + 60, start + 120]
    assert bars["open"].tolist() == [100.0, 102.0]
    assert (bars["high"][1], bars["low"][1], bars["close"][1]) == (102.0, 101.0, 101.0)
    assert bars["volume"].tolist() == [UNKNOWN, UNKNOWN]
