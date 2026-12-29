from collections import Counter
from math import comb

import pytest

from knowledge_graph.price_reaction.disclosure_days import Role
from knowledge_graph.price_reaction.event_builder import (
    MIXED_DAY,
    StockResult,
    create_stock_result,
)
from knowledge_graph.price_reaction.reaction_count import (
    Tally,
    count_reactions,
)
from knowledge_graph.price_reaction.reaction_text import (
    LIMITS,
    create_report,
)
from knowledge_graph.price_reaction.usual_range import MoveSize
from knowledge_graph.tests.price_helpers import (
    create_days,
    create_prices,
    create_stock_disclosures,
)

DAYS = create_days(300)
FORBIDDEN = ("때문", "덕분", "오를", "내릴", "추천", "예상", "전망")


def _create_result(positions, stock_code="A", market="KOSPI"):
    """하루는 1% 오르고 하루는 내린다. 짝수 자리의 공시는 모두 오른다."""
    closes = {day: 1000 + 10 * (i % 2) for i, day in enumerate(DAYS)}
    return create_stock_result(
        create_prices(closes, stock_code), market,
        {day: 100.0 for day in DAYS},
        create_stock_disclosures(supplier=positions), {},
    )


def test_v45_counts_ups_and_expected_by_quiet_days():
    result = _create_result([10, 20, 31])
    count = count_reactions([result], Role.SUPPLIER)
    assert (count.ups.hits, count.ups.total) == (2, 3)
    assert count.ups.expected == pytest.approx(
        3 * result.quiet_ups / result.quiet_days
    )
    assert count_reactions([result], Role.CUSTOMER).ups.total == 0


def test_v45_stock_with_more_events_weighs_more():
    results = [
        StockResult("A", "KOSPI", _create_result([10, 20, 30]).events,
                    Counter(), 100, 60, Counter()),
        StockResult("B", "KOSPI", _create_result([10]).events,
                    Counter(), 100, 20, Counter()),
    ]
    count = count_reactions(results, Role.SUPPLIER)
    assert count.ups.expected == pytest.approx(3 * 0.6 + 0.2)
    assert count.stock_count == 2


def test_v47_big_moves_are_compared_with_counted_quiet_days():
    events = _create_result([250, 260]).events
    sizes = Counter({
        MoveSize.BIG_UP: 10, MoveSize.BIG_DOWN: 30, MoveSize.USUAL: 60,
        MoveSize.UNKNOWN: 900,
    })
    result = StockResult("A", "KOSPI", events, Counter(), 1000, 500, sizes)
    count = count_reactions([result], Role.SUPPLIER)
    assert count.big_ups.expected == pytest.approx(2 * 0.1)
    assert count.big_downs.expected == pytest.approx(2 * 0.3)


@pytest.mark.parametrize("hits, is_common", [
    (10, True), (12, True), (14, True), (15, False), (5, False),
])
def test_v47_chance_is_like_tossing_a_coin(hits, is_common):
    # 동전 20번에서 양쪽으로 이만큼 벗어날 확률이 5%보다 큰지.
    many = sum(comb(20, i) for i in range(max(hits, 20 - hits), 21))
    assert (2 * many / 2**20 > 0.05) is is_common
    assert Tally(hits, 20, 10.0).is_common_by_chance is is_common


def test_v47_chance_works_for_many_events():
    assert Tally(9_050, 18_000, 9_000.0).is_common_by_chance
    assert not Tally(9_300, 18_000, 9_000.0).is_common_by_chance


def test_v49_report_has_counts_quiet_days_and_limits():
    text = "\n".join(create_report([_create_result([250])], "A"))
    assert "공급계약 공시 1번 중 1번(100.0%, 횟수가 적어요)" in text
    assert "코스피보다 더 올랐어요" in text
    assert "공시가 없던 날 298번 중 149번(50.0%)" in text
    assert "셀 수 있는 공급계약 공시가 없어요" in text
    assert all(limit in text for limit in LIMITS)
    assert not any(word in text for word in FORBIDDEN)


def test_v49_enough_events_are_not_called_few():
    result = _create_result(range(10, 90, 4))
    text = "\n".join(create_report([result], "A"))
    assert "20번 중 20번(100.0%), 그 하루" in text


def test_v42_report_tells_why_events_are_left_out():
    result = StockResult(
        "A", "KOSDAQ", (), Counter({(Role.SUPPLIER, MIXED_DAY): 2}), 9, 4,
        Counter(),
    )
    text = "\n".join(create_report([result], "A"))
    assert f"세지 않은 것: {MIXED_DAY} 2번" in text
    assert "코스닥보다" in text


def test_v49_two_markets_are_not_called_kospi():
    results = [
        _create_result([10]), _create_result([10], "B", "KOSDAQ"),
    ]
    text = "\n".join(create_report(results, "전체"))
    assert "속한 시장의 지수보다" in text
