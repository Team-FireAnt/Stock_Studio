from datetime import date

import pytest

from knowledge_graph.price_reaction.excess_return import (
    MissingReason,
    create_day_moves,
)

THURSDAY, FRIDAY, MONDAY = (
    date(2026, 1, 8), date(2026, 1, 9), date(2026, 1, 12)
)
DAYS = (THURSDAY, FRIDAY, MONDAY)
INDEX = {THURSDAY: 100.0, FRIDAY: 101.0, MONDAY: 98.98}


def test_v41_subtracts_index_return_from_stock_return():
    closes = {THURSDAY: 1000, FRIDAY: 1030, MONDAY: 1030}
    first, second, _ = create_day_moves(closes, INDEX, DAYS)
    assert first.stock_return == pytest.approx(0.03)
    assert first.index_return == pytest.approx(0.01)
    assert first.excess == pytest.approx(0.02)
    # 종목이 그대로여도 시장이 2% 내렸으면 시장보다 2% 더 오른 것이다.
    assert second.excess == pytest.approx(0.02)


def test_v44_days_before_wider_limit_are_left_out():
    # 2015년 6월 15일부터 하루에 30%까지 움직일 수 있다.
    days = (date(2015, 6, 11), date(2015, 6, 12), date(2015, 6, 15))
    values = dict.fromkeys(days, 100.0)
    before, first, _ = create_day_moves(values, values, days)
    assert before is MissingReason.BEFORE_START
    assert first.excess == 0


def test_v42_day_without_price_is_not_replaced_by_another_day():
    moves = create_day_moves({THURSDAY: 1000, MONDAY: 1100}, INDEX, DAYS)
    assert moves[:2] == [MissingReason.NO_PRICE] * 2


def test_v42_last_day_has_no_next_day():
    moves = create_day_moves({THURSDAY: 1000, FRIDAY: 1000}, INDEX, DAYS)
    assert moves[1:] == [MissingReason.NO_NEXT_DAY] * 2


@pytest.mark.parametrize("close", [500, 1400])
def test_v44_move_over_daily_limit_is_not_counted(close):
    closes = {THURSDAY: 1000, FRIDAY: close, MONDAY: close}
    moves = create_day_moves(closes, INDEX, DAYS)
    assert moves[0] is MissingReason.OVER_LIMIT


def test_v44_move_at_daily_limit_is_counted():
    closes = {THURSDAY: 1000, FRIDAY: 1300, MONDAY: 1300}
    moves = create_day_moves(closes, INDEX, DAYS)
    assert moves[0].stock_return == pytest.approx(0.3)
