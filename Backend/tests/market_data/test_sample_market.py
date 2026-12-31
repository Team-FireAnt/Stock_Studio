"""지어낸 시세. 언제 만들어도 같아야 가짜 LS가 건너뛰거나 빠뜨린 체결을 그대로 다시 줄 수 있다."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from market_data import sample_market
from market_data.minute_bars import make_bars
from market_data.sample_market import SampleMarket
from shared import clock, market_calendar, tick_size
from tests.market_data.conftest import DAY

CODES = ("990010", "990030", "990400")


def test_the_same_day_is_always_the_same(market: SampleMarket) -> None:
    other = SampleMarket()
    for code in reversed(CODES):  # 만드는 순서가 달라도 같다
        first, second = market.ticks(code, DAY), other.ticks(code, DAY)
        for name in ("time", "price", "volume", "side", "nxt", "cum_volume", "sell_n", "buy_vol"):
            assert np.array_equal(getattr(first, name), getattr(second, name)), name
    assert not np.array_equal(SampleMarket(seed=1).ticks("990010", DAY).price[:100], market.ticks("990010", DAY).price[:100])


def test_tick_sizes_match_the_shared_rule() -> None:
    prices = np.array([1, 999, 1_999, 2_000, 4_995, 5_000, 19_990, 20_000, 49_950, 50_000, 199_900, 200_000, 499_500, 500_000, 1_000_000])
    assert sample_market.tick_sizes(prices).tolist() == [tick_size.tick_size(int(price)) for price in prices]


def test_prices_are_valid_and_within_limits(market: SampleMarket) -> None:
    for code in market.codes:
        ticks = market.ticks(code, DAY)
        lower, upper = (int(value) for value in sorted(sample_market.price_limits(ticks.prev_close)))
        prices = np.unique(ticks.price)
        assert all(tick_size.is_valid_price(int(price)) for price in prices), code
        assert lower <= prices[0] and prices[-1] <= upper, code


def test_trades_look_like_a_day(market: SampleMarket) -> None:
    """누적은 늘기만 하고, 거래는 정규장에 몰리고, 여는 때와 닫는 때가 바쁘다."""
    for code in CODES:
        ticks = market.ticks(code, DAY)
        assert (np.diff(ticks.time) >= 0).all()
        assert np.array_equal(np.cumsum(ticks.volume), ticks.cum_volume)
        assert (ticks.volume > 0).all()
        assert ticks.time[0] >= clock.at(DAY, 8) and ticks.time[-1] < clock.at(DAY, 20)
    ticks = market.ticks("990010", DAY)
    minutes = np.bincount((ticks.ts - clock.at(DAY, 8)) // 60, minlength=720)
    opening, noon, closing = minutes[60:75].mean(), minutes[240:300].mean(), minutes[425:440].mean()
    assert opening > 2 * noon and closing > 1.2 * noon
    regular = (ticks.time >= clock.at(DAY, 9)) & (ticks.time < clock.at(DAY, 15, 30))
    assert regular.mean() > 0.85
    assert set(np.unique(ticks.nxt[~regular & (ticks.time < clock.at(DAY, 9))])) == {True}  # 장 전에는 NXT만 열린다


def test_days_join_up(market: SampleMarket) -> None:
    before = market_calendar.previous_trading_day(DAY)
    for code in CODES:
        ticks = market.ticks(code, before)
        regular = (ticks.time < clock.at(before, 15, 40)) & ~ticks.nxt
        assert ticks.price[regular][-1] == market.close(code, before) == market.prev_close(code, DAY)


def test_orderbooks_are_ordered(market: SampleMarket) -> None:
    ticks = market.ticks("990010", DAY)
    times = clock.at(DAY, 9) + np.arange(0, 22_000, 97.0)
    books = market.books(ticks, times)
    asks, bids = books["ask_prices"].astype(int), books["bid_prices"].astype(int)
    assert asks.shape == bids.shape == (len(times), 10)
    assert (asks[:, 0] > bids[:, 0]).all()
    assert (np.diff(asks, axis=1) > 0).all() and (np.diff(bids, axis=1) < 0).all()
    assert all(tick_size.is_valid_price(price) for price in np.unique(np.concatenate([asks, bids])).tolist())
    assert (books["ask_volumes"] > 0).all()


def test_suppliers_follow_their_customer_but_not_always(market: SampleMarket) -> None:
    """고객사가 3% 넘게 움직인 날 공급사가 같은 쪽으로 움직인 일이 절반보다 잦되, 늘 그렇지는 않다."""
    returns = np.diff(np.log(market.closes[-250:].astype(float)), axis=0)
    returns -= np.median(returns, axis=1, keepdims=True)
    pairs = {(row["seller"], row["buyer"]) for row in market.data["contracts"] if row["buyer"]}
    hits, count = 0, 0
    for seller, buyer in pairs:
        big = np.abs(returns[:, market.position[buyer]]) > 0.03
        together = np.sign(returns[big, market.position[seller]]) == np.sign(returns[big, market.position[buyer]])
        hits, count = hits + int(together.sum()), count + int(big.sum())
    assert count > 100
    assert 0.55 < hits / count < 0.9


@pytest.mark.parametrize("day", [date(2026, 1, 2), date(2026, 12, 29)])
def test_minute_bars_of_old_days(market: SampleMarket, day: date) -> None:
    ticks = market.ticks("990020", day)
    bars = make_bars(ticks.ts, ticks.price, ticks.volume, ticks.cum_volume, ticks.prev_close)
    assert len(bars) > 300
    assert bars["volume"].sum() == ticks.cum_volume[-1]


def test_a_burst_only_adds_trades(market: SampleMarket) -> None:
    second = 10 * 3600
    burst = SampleMarket(bursts={("990030", DAY): [(second, 14_000)]}).ticks("990030", DAY)
    plain = market.ticks("990030", DAY)
    before = plain.time < clock.at(DAY, 10)
    assert len(burst) == len(plain) + 14_000
    assert np.array_equal(burst.cum_volume[: before.sum()], plain.cum_volume[before])
    assert (burst.ts == clock.at(DAY, 10)).sum() >= 14_000
