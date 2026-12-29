from datetime import date, datetime

import pytest

from knowledge_graph.co_movement.link_check import HitCount
from knowledge_graph.co_movement.link_score import Link
from knowledge_graph.co_movement.saved_month import (
    SavedLink,
    SavedMonth,
    check_months,
    create_saved_months,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.tests.test_co_movement_main import (
    DAYS,
    JANUARY,
    RELATIONS,
    create_closes,
    create_moves,
)
from knowledge_graph.tests.test_parameter_history import create_record

NOW = datetime(2025, 1, 2, 16, 30, tzinfo=KOREA_TIME)
START = DAYS[JANUARY]


def find_month(*effective_days, decided_on=None, now=NOW):
    history = [
        create_record(i, day, window=20 - i, decided_on=decided_on)
        for i, day in enumerate(effective_days, start=1)
    ]
    (month,) = create_saved_months(
        RELATIONS, create_moves(create_closes()), DAYS, START, history, now
    )
    return month


def test_v60_month_drawn_in_time_is_known_when_saved():
    month = find_month(START)
    assert not month.is_backfilled
    assert month.known_at == NOW


def test_v60_old_month_is_marked_and_known_from_its_first_day():
    # 값은 그해 1월부터 쓴 것으로 적혀 있어도, 적은 날은 나중이다.
    month = find_month(date(2025, 1, 1), decided_on=date(2025, 6, 1))
    assert month.is_backfilled
    assert month.known_at == datetime(
        START.year, START.month, START.day, tzinfo=KOREA_TIME
    )


def test_v59_month_uses_value_of_its_first_day():
    assert find_month(date(2024, 11, 1), START).parameter_no == 2
    assert find_month(date(2024, 11, 1), DAYS[-1]).parameter_no == 1


def test_v59_month_before_first_value_is_an_error():
    with pytest.raises(PriceError, match="expected a parameter"):
        find_month(DAYS[-1])


def test_v60_counts_days_of_same_window_for_both_sides():
    # 창은 1월 첫 거래일 바로 앞 20일이고, 그날부터의 가격은 쓰지 않는다.
    same, opposite = (
        {item.link.seller: item for item in find_month(START).links}[seller]
        for seller in ("042700", "005960")
    )
    risen = sum(i % 2 for i in range(JANUARY - 19, JANUARY))
    assert same.seller_hits == HitCount(risen, risen)
    assert same.buyer_hits == HitCount(risen, risen)
    assert opposite.seller_hits == HitCount(0, risen)


def create_month(unknown, total=10):
    links = [
        SavedLink(
            Link(f"S{i}", "B", None if i < unknown else 0.5),
            HitCount(), HitCount(),
        )
        for i in range(total)
    ]
    return SavedMonth(START, links, NOW, False, 1)


@pytest.mark.parametrize("unknown, old_shares", [
    (2, []), (2, [0.01] * 6), (6, [0.9, *[0.3] * 6]),
])
def test_v61_usual_number_of_unknown_links_is_saved(unknown, old_shares):
    check_months([create_month(unknown)], old_shares)


@pytest.mark.parametrize("unknown, old_shares", [
    (3, []), (3, [0.01] * 6), (7, [0.9, *[0.3] * 6]), (10, []),
])
def test_v61_too_many_unknown_links_is_an_error(unknown, old_shares):
    with pytest.raises(PriceError, match="without a score"):
        check_months([create_month(unknown)], old_shares)


def test_v61_month_without_links_is_an_error():
    with pytest.raises(PriceError, match="100.0%"):
        check_months([create_month(0, total=0)], [])
