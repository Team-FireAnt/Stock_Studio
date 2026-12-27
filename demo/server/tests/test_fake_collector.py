"""테스트에 쓰는 지어낸 체결이 시장의 규칙을 지키고 수집기가 저장한 것과 같은 성질을 갖는지."""
from datetime import date

import numpy as np
import pytest
from fake_collector.generate import Generator

from app.market import rules, universe

LAST = date(2026, 12, 24)
STOCKS = [universe.load_bundled().get(s) for s in ("000660", "042700", "036930")]


@pytest.fixture(scope="module")
def gen():
    return Generator(universe.load_bundled(), LAST, STOCKS)


@pytest.fixture(scope="module", params=[-3, -1])
def ticks(request, gen):
    """(종목, 날, 체결을 거래소 순서대로 늘어놓은 것)"""
    day = gen.days[request.param]
    out = []
    for stock in STOCKS:
        rows = gen.day_ticks(stock, day)
        out.append((stock, day, rows[np.lexsort((rows["recv"], rows["cum"], rows["ts"]))]))
    return out


def test_closing_price_is_the_next_base_price(gen):
    for stock in STOCKS:
        for day, following in zip(gen.days, gen.days[1:]):
            assert gen.close_price(stock.symbol, day) == gen.base_price(stock.symbol, following)


def test_last_regular_trade_is_the_closing_price(gen, ticks):
    for stock, day, rows in ticks:
        regular = rows[(rows["venue"] == 0) & (rows["ts"] < rules.at(day, rules.REGULAR_DATA_END))]
        assert int(regular["price"][-1]) == gen.close_price(stock.symbol, day)


def test_prices_follow_market_rules(gen, ticks):
    for stock, day, rows in ticks:
        low, high = rules.price_limits(gen.base_price(stock.symbol, day))
        prices = np.unique(rows["price"])
        assert low <= prices.min() and prices.max() <= high
        assert all(rules.is_valid_price(int(p)) for p in prices)


def test_ticks_arrive_after_they_happen_and_cumulative_volume_adds_up(ticks):
    twice = 0
    for _, _, rows in ticks:
        delay = rows["recv"] / 1e6 - rows["ts"]
        assert delay.min() >= 0 and np.median(delay) < 2
        # 수집기가 받는 누적 거래량은 KRX 와 NXT 를 합친 값이다
        unique = np.sort(np.unique(rows[["ts", "venue", "price", "volume", "side", "cum"]]), order="cum")
        assert np.array_equal(np.cumsum(unique["volume"].astype("i8")), unique["cum"].astype("i8"))
        twice += len(rows) - len(unique)
    assert twice > 0  # 같은 체결이 두 번 들어오는 경우를 일부러 섞는다
