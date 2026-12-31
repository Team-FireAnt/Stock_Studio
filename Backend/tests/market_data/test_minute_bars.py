"""1분봉의 규칙(지금-규칙 3번). 저장할 때 쓰는 make_bars와 장중에 쓰는 LiveBars가 늘 같은 답을 내야 한다."""

from __future__ import annotations

import random

import numpy as np
import pytest

from market_data.minute_bars import LiveBars, live_from_ticks, make_bars
from market_data.sample_market import SampleMarket
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import same

Row = tuple[int, int, int, int]  # ts, price, volume, cum_volume


def at(hour: int, minute: int, second: int = 0) -> int:
    return clock.at(DAY, hour, minute, second)


def batch(rows: list[Row], prev_close: int | None = 1_000) -> np.ndarray:
    columns = np.array(rows, dtype=np.int64).reshape(-1, 4).T
    return make_bars(*columns, prev_close)


def one_by_one(rows: list[Row], prev_close: int | None = 1_000) -> np.ndarray:
    live = LiveBars(prev_close)
    for ts, price, volume, cum_volume in rows:
        live.add(ts, price, volume, cum_volume)
    return live.to_array()


def bars_of(rows: list[Row], prev_close: int | None = 1_000) -> np.ndarray:
    """세 가지 길로 만들어 같은지 보고 하나를 준다."""
    made = batch(rows, prev_close)
    assert same(one_by_one(rows, prev_close), made)
    assert same(live_from_ticks(*np.array(rows, dtype=np.int64).reshape(-1, 4).T, prev_close).to_array(), made)
    return made


def test_trade_on_the_minute_starts_a_new_bar() -> None:
    bars = bars_of([(at(9, 30, 59), 100, 5, 5), (at(9, 31, 0), 110, 7, 12)])
    assert bars["time"].tolist() == [at(9, 30), at(9, 31)]
    assert bars["bar_close_time"].tolist() == [at(9, 31), at(9, 32)]
    assert bars["close"].tolist() == [100, 110]
    assert bars["volume"].tolist() == [5, 7]


def test_minute_without_trades_has_no_bar() -> None:
    bars = bars_of([(at(9, 30), 100, 5, 5), (at(9, 33), 120, 1, 6)])
    assert bars["time"].tolist() == [at(9, 30), at(9, 33)]


def test_missing_trades_are_counted_in_volume_and_value() -> None:
    """9:31에 30주가 빠졌다. 거래량은 누적의 차이로 세고, 거래대금은 받은 것의 평균 가격으로 늘린다."""
    bars = bars_of([(at(9, 30), 100, 10, 10), (at(9, 31, 1), 101, 3, 43), (at(9, 31, 2), 104, 4, 47)])
    assert bars["volume"].tolist() == [10, 37]
    assert bars["traded_value"].tolist() == [1_000, (101 * 3 + 104 * 4) * 37 // 7]


def test_first_bar_counts_from_zero() -> None:
    bars = bars_of([(at(9, 0), 100, 10, 500)])
    assert bars["volume"].tolist() == [500]
    assert bars["traded_value"].tolist() == [50_000]


def test_a_trade_without_a_quantity_does_not_break_the_bar() -> None:
    """LS가 수량 0인 체결을 주는지는 확인 필요. 예전에 그런 줄이 저장됐어도 나누기 0으로 멈추지 않고, 거래량 합은 그대로 맞아야 한다."""
    bars = bars_of([(at(9, 30), 100, 5, 5), (at(9, 32), 120, 0, 9), (at(9, 33), 130, 1, 10)])
    assert bars["volume"].tolist() == [5, 4, 1]
    assert bars["traded_value"].tolist() == [500, 480, 130]


def test_order_inside_a_second_is_by_cumulative_volume() -> None:
    rows = [(at(10, 0, 5), 103, 1, 13), (at(10, 0, 5), 101, 1, 11), (at(10, 0, 5), 109, 1, 12)]
    bars = bars_of(rows)
    assert (bars["open"][0], bars["high"][0], bars["low"][0], bars["close"][0]) == (101, 109, 101, 103)


@pytest.mark.parametrize(("hour", "minute", "session"), [(8, 0, 0), (8, 59, 0), (9, 0, 1), (15, 30, 1), (15, 39, 1), (15, 40, 2), (19, 59, 2)])
def test_session_is_decided_by_the_start_of_the_bar(hour: int, minute: int, session: int) -> None:
    assert bars_of([(at(hour, minute, 59), 100, 1, 1)])["session"].tolist() == [session]


def test_trades_without_cumulative_volume_are_left_out() -> None:
    assert batch([(at(9, 0), 100, 5, 0), (at(9, 0, 1), 101, 5, 5)])["open"].tolist() == [101]
    assert len(batch([(at(9, 0), 100, 5, 0)])) == 0
    assert len(batch([])) == 0


def test_the_same_trade_twice_counts_once() -> None:
    rows = [(at(9, 0), 100, 5, 5), (at(9, 0), 100, 5, 5), (at(9, 0, 1), 101, 5, 10)]
    bars = batch(rows)
    assert (bars["volume"][0], bars["traded_value"][0]) == (10, 1_005)


def test_unknown_previous_close_is_marked() -> None:
    assert bars_of([(at(9, 0), 100, 1, 1)], None)["prev_close"].tolist() == [-1]


def test_time_that_goes_back_does_not_make_negative_volume() -> None:
    """누적은 큰데 시각은 앞 분인 체결. 앞 봉까지의 가장 큰 누적을 쓰므로 뒤의 봉이 음수가 되지 않는다."""
    rows = [(at(9, 0, 10), 100, 10, 10), (at(9, 1, 0), 101, 5, 15), (at(9, 0, 59), 102, 5, 20)]
    bars = bars_of(rows)
    assert bars["volume"].tolist() == [20, 0]
    assert bars["traded_value"].tolist() == [(100 * 10 + 102 * 5) * 20 // 15, 0]


def test_live_bars_accept_trades_in_any_order(market: SampleMarket) -> None:
    """늦게 채운 체결이 섞여 와도, 다 온 뒤의 봉은 한꺼번에 만든 것과 같다. 봉의 거래량을 더하면 마지막 누적 거래량이다."""
    shuffler = random.Random(7)
    for code in ("990030", "990400"):
        ticks = market.ticks(code, DAY)
        rows = list(zip(ticks.ts.tolist(), ticks.price.tolist(), ticks.volume.tolist(), ticks.cum_volume.tolist(), strict=True))
        whole = batch(rows, ticks.prev_close)
        assert int(whole["volume"].sum()) == int(ticks.cum_volume[-1])
        late = set(shuffler.sample(range(len(rows)), len(rows) // 5))
        mixed = [row for i, row in enumerate(rows) if i not in late] + shuffler.sample([rows[i] for i in late], len(late))
        assert same(one_by_one(mixed, ticks.prev_close), whole)


def test_volumes_add_up_even_when_trades_are_missing(market: SampleMarket) -> None:
    ticks = market.ticks("990030", DAY)
    keep = np.random.default_rng(3).random(len(ticks)) > 0.1
    keep[-1] = True
    bars = make_bars(ticks.ts[keep], ticks.price[keep], ticks.volume[keep], ticks.cum_volume[keep], ticks.prev_close)
    assert int(bars["volume"].sum()) == int(ticks.cum_volume[-1])
    assert (bars["volume"] >= 0).all()


def test_changed_bars_are_reported() -> None:
    """늦은 체결은 자기 봉과, 거래량을 나눠 갖는 다음 봉을 바꾼다. 화면에 고쳐진 봉을 다시 보낼 때 쓴다."""
    live = LiveBars(1_000)
    live.add(at(9, 0), 100, 10, 10)
    live.add(at(9, 1), 101, 10, 40)
    live.add(at(9, 2), 102, 10, 50)
    assert live.bar(at(9, 1)).volume == 30
    assert set(live.add(at(9, 0, 30), 99, 20, 30)) == {at(9, 0), at(9, 1)}
    assert [live.bar(start).volume for start in live.starts] == [30, 10, 10]
