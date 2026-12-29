from dataclasses import replace

import pytest

from knowledge_graph.price_reaction.condition_groups import (
    Condition,
    split_events,
)
from knowledge_graph.price_reaction.condition_text import (
    create_condition_report,
)
from knowledge_graph.price_reaction.contract_facts import ContractFacts
from knowledge_graph.price_reaction.disclosure_days import Role
from knowledge_graph.price_reaction.event_builder import create_stock_result
from knowledge_graph.price_reaction.reaction_count import count_reactions
from knowledge_graph.tests.price_helpers import (
    create_days,
    create_prices,
    create_stock_disclosures,
)

DAYS = create_days(300)


def _create_result(ratios):
    """짝수 자리의 공시는 시장보다 1% 더 오르고 홀수 자리는 내린다."""
    closes = {day: 1000 + 10 * (i % 2) for i, day in enumerate(DAYS)}
    return create_stock_result(
        create_prices(closes, "A"), "KOSPI", {day: 100.0 for day in DAYS},
        create_stock_disclosures(supplier=ratios),
        {str(i): ContractFacts(ratio) for i, ratio in ratios.items()},
    )


def _get_starts(group):
    return [DAYS.index(event.start_day) for event in group.events]


def test_v24_size_borders_belong_to_the_bigger_group():
    result = _create_result({
        10: 4.99, 20: 5.0, 30: 9.99, 40: 10.0, 50: 30.0, 60: 900.0, 70: None,
    })
    groups = split_events(result.events, Condition.CONTRACT_SIZE)
    assert [_get_starts(group) for group in groups] == [
        [10], [20, 30], [40], [50, 60], [70]
    ]
    assert [group.is_unknown for group in groups] == [False] * 4 + [True]


def test_v24_thirds_have_the_same_number_of_events():
    (first, *_) = _create_result({200: 1.0}).events
    events = [
        replace(first, features=replace(first.features, usual_value=value))
        for value in (300, 100, 200, 600, 500, 400, None)
    ]
    groups = split_events(events, Condition.USUAL_VALUE)
    assert [len(group.events) for group in groups] == [2, 2, 2, 1]
    # 백만 원 단위를 억 원으로 바꾼다.
    assert [group.low for group in groups[:3]] == [None, 3.0, 5.0]


def test_v24_groups_add_up_to_the_whole():
    result = _create_result({i: i / 5 for i in range(130, 290, 7)})
    whole = count_reactions([result], Role.SUPPLIER)
    for condition in Condition:
        parts = [
            count_reactions([result], Role.SUPPLIER, group.events)
            for group in split_events(result.events, condition)
        ]
        for name in ("ups", "big_ups", "big_downs"):
            total = getattr(whole, name)
            tallies = [getattr(part, name) for part in parts]
            assert sum(item.hits for item in tallies) == total.hits
            assert sum(item.total for item in tallies) == total.total
            assert sum(item.expected for item in tallies) == (
                pytest.approx(total.expected)
            )


def test_v21_table_has_counts_and_quiet_share():
    result = _create_result({200: 4.0, 210: 4.0, 221: 4.0})
    text = "\n".join(create_condition_report([result]))
    assert "5.0 미만 | 3번 (적음) | 2/3 66.7% (50.0%)" in text
    assert "+1.00%" in text
