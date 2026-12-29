from datetime import date

import pytest

from knowledge_graph.price_reaction.price_files import (
    DailyBar,
    MinuteClose,
    RawPrices,
)
from knowledge_graph.price_reaction.regular_close import (
    create_regular_closes,
)


def _create(day, bar, krx=None, minute=None):
    return create_regular_closes(RawPrices(
        "000660", {day: bar},
        {} if krx is None else {day: krx},
        {} if minute is None else {day: minute},
    ))


def test_v43_old_day_uses_daily_close():
    day = date(2025, 1, 31)
    assert _create(day, DailyBar(100, 1, 1), krx=90) == {day: 100}


@pytest.mark.parametrize("day", [date(2025, 2, 1), date(2026, 9, 13)])
def test_v43_uses_krx_close_while_only_nxt_trades_at_night(day):
    closes = _create(
        day, DailyBar(100, 1, 1), krx=98, minute=MinuteClose(97, 100)
    )
    assert closes == {day: 98}


def test_v43_uses_minute_close_after_krx_trades_at_night():
    day = date(2026, 9, 14)
    closes = _create(
        day, DailyBar(1003, 1, 1), krx=1002, minute=MinuteClose(980, 1002)
    )
    # 일봉과 1분봉의 저녁 가격이 0.1% 달라도 3시 30분 가격은 그대로 쓴다.
    assert closes == {day: 980}


@pytest.mark.parametrize("day", [date(2025, 5, 2), date(2026, 10, 1)])
def test_v48_unknown_regular_close_is_left_out(day):
    assert _create(day, DailyBar(100, 1, 1)) == {}


def test_v42_day_without_trades_is_left_out():
    assert _create(date(2020, 1, 2), DailyBar(100, 0, 0)) == {}


def test_v44_minute_close_before_split_is_adjusted_like_daily():
    # 5대 1로 나눈 뒤라 일봉은 5분의 1로 고쳐져 있다.
    day = date(2026, 10, 1)
    closes = _create(
        day, DailyBar(20_000, 1, 1), minute=MinuteClose(98_000, 100_000)
    )
    assert closes[day] == pytest.approx(19_600)
