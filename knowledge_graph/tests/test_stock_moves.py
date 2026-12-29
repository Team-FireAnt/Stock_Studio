import pytest

from knowledge_graph.co_movement.stock_moves import (
    create_returns,
    create_stock_moves,
)
from knowledge_graph.tests.price_helpers import create_days

DAYS = create_days(4)


def test_v26_return_starts_from_previous_trading_day():
    closes = dict(zip(DAYS, (100, 110, 99, 99)))
    returns = create_returns(closes, DAYS)
    assert returns[0] is None
    assert returns[1:] == pytest.approx([0.1, -0.1, 0.0])


def test_v26_day_without_price_hides_that_day_and_the_next():
    closes = {DAYS[0]: 100, DAYS[1]: 110, DAYS[3]: 120}
    assert create_returns(closes, DAYS)[2:] == [None, None]


def test_v26_move_over_daily_limit_is_unknown():
    closes = dict(zip(DAYS, (100, 200, 260, 260)))
    returns = create_returns(closes, DAYS)
    assert returns[1] is None
    assert returns[2] == pytest.approx(0.3)


def test_v26_subtracts_average_of_same_market_only():
    moves = create_stock_moves(
        {"A": [None, 0.04], "B": [None, 0.02], "C": [None, 0.10]},
        {"A": "KOSPI", "B": "KOSPI", "C": "KOSDAQ"},
    )
    assert moves["A"].excesses == [None, pytest.approx(0.01)]
    assert moves["B"].excesses == [None, pytest.approx(-0.01)]
    assert moves["C"].excesses == [None, pytest.approx(0.0)]
    assert moves["A"].returns == [None, 0.04]


def test_v26_stopped_stock_is_left_out_of_average():
    moves = create_stock_moves(
        {"A": [0.04], "B": [0.02], "C": [None]},
        dict.fromkeys("ABC", "KOSPI"),
    )
    assert moves["A"].excesses == pytest.approx([0.01])
    assert moves["C"].excesses == [None]


def test_v26_stock_without_market_is_left_out():
    moves = create_stock_moves(
        {"A": [0.04], "B": [0.02]}, {"A": "KOSPI"}
    )
    assert moves.keys() == {"A"}
    assert moves["A"].excesses == [0.0]
