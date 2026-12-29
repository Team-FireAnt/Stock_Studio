import pytest

from knowledge_graph.co_movement.link_check import (
    HitCount,
    LinkResult,
    check_links,
)
from knowledge_graph.co_movement.link_score import Link
from knowledge_graph.co_movement.stock_moves import StockMoves

# 고객사는 1, 2, 4번째 날에 3% 이상 올랐다.
BUYER = StockMoves([0.05, 0.03, 0.04, 0.029, 0.10], [0.0] * 5)
SELLER = StockMoves([0.0] * 5, [0.01, 0.01, -0.01, 0.01, 0.0])
MOVES = {"S": SELLER, "B": BUYER}


def check(score, days=range(1, 5), moves=MOVES):
    return check_links([Link("S", "B", score)], moves, days, 0.3)


def test_v56_counts_only_days_buyer_rose_in_given_days():
    # 시장 평균과 똑같이 움직인 날은 더 오른 것이 아니다.
    assert check(0.5).linked == HitCount(1, 3)


@pytest.mark.parametrize("score, is_linked", [
    (0.3, True), (0.2999, False), (-0.5, False),
])
def test_v56_score_at_threshold_is_linked(score, is_linked):
    result = check(score)
    assert result.linked_pairs == is_linked
    assert result.unlinked_pairs == (not is_linked)
    assert result.unlinked.total == (0 if is_linked else 3)


def test_v56_unknown_score_is_not_counted_as_unlinked():
    assert check(None) == LinkResult(unknown_pairs=1)


def test_v56_day_without_seller_price_is_not_counted():
    seller = StockMoves([None] * 5, [0.01, 0.01, None, 0.01, 0.01])
    assert check(0.5, moves={"S": seller, "B": BUYER}).linked == (
        HitCount(2, 2)
    )


def test_v56_no_counted_day_has_no_rate():
    assert HitCount().rate is None
    assert (HitCount(1, 2) + HitCount(2, 2)).rate == 0.75
