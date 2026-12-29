from datetime import date
from statistics import correlation

import pytest

from knowledge_graph.co_movement.link_score import (
    Link,
    create_links,
    find_month_starts,
)
from knowledge_graph.co_movement.stock_moves import StockMoves

BUYER = [0.03, -0.02, 0.01, -0.01, 0.02]
SELLER = [0.02, -0.01, 0.02, -0.02, 0.00]


def create_moves(**excesses):
    return {
        code: StockMoves(list(row), list(row))
        for code, row in excesses.items()
    }


def find_score(start=5, window=5, **excesses):
    moves = create_moves(**excesses)
    (link,) = create_links([("S", "B")], moves, start, window)
    return link.score


def test_v26_score_equals_correlation():
    expected = correlation(SELLER, BUYER)
    assert find_score(S=SELLER, B=BUYER) == pytest.approx(expected)


def test_v26_same_shape_is_one_and_opposite_is_minus_one():
    # 움직이는 폭이 달라도 모양이 같으면 1이다.
    double = [value * 2 + 0.01 for value in BUYER]
    opposite = [-value for value in BUYER]
    assert find_score(S=double, B=BUYER) == pytest.approx(1)
    assert find_score(S=opposite, B=BUYER) == pytest.approx(-1)


def test_v27_ignores_start_day_and_later():
    before = find_score(start=4, window=4, S=SELLER, B=BUYER)
    changed = [*SELLER[:4], 0.29]
    assert find_score(start=4, window=4, S=changed, B=BUYER) == before


def test_v27_uses_only_window_days():
    old = [0.29, *SELLER[1:]]
    assert find_score(window=4, S=old, B=BUYER) == pytest.approx(
        find_score(window=4, S=SELLER, B=BUYER)
    )


@pytest.mark.parametrize("seller", [
    [None, *SELLER[1:]],
    [0.0] * 5,
])
def test_v26_missing_day_or_still_price_is_unknown(seller):
    assert find_score(S=seller, B=BUYER) is None


def test_v26_too_few_days_or_no_price_is_unknown():
    assert find_score(start=3, window=4, S=SELLER, B=BUYER) is None
    assert find_score(B=BUYER) is None


def test_v26_same_pair_is_one_link():
    moves = create_moves(S=SELLER, B=BUYER)
    links = create_links([("S", "B"), ("S", "B")], moves, 5, 5)
    assert links == [Link("S", "B", links[0].score)]


def test_v27_month_start_is_first_trading_day():
    days = [
        date(2026, 1, 29), date(2026, 1, 30), date(2026, 2, 2),
        date(2026, 2, 3), date(2026, 3, 3),
    ]
    assert find_month_starts(days) == [2, 4]
