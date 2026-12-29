from datetime import date, datetime

import pytest

from knowledge_graph.co_movement.link_score import Link
from knowledge_graph.co_movement.saved_month import (
    RiseDays,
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


def test_v60_keeps_hit_and_miss_days_of_same_window():
    # 창은 1월 첫 거래일 바로 앞 19일이고, 그날부터의 가격은 쓰지 않는다.
    links = {item.link.seller: item for item in find_month(START).links}
    risen = [DAYS[i] for i in range(JANUARY - 19, JANUARY) if i % 2]
    fallen = [DAYS[i] for i in range(JANUARY - 19, JANUARY) if not i % 2]
    same, opposite = links["042700"], links["005960"]
    assert same.seller_days == same.buyer_days == RiseDays(risen, [])
    assert opposite.seller_days == RiseDays([], risen)
    # 000660은 005960이 오른 날마다 내렸다.
    assert opposite.buyer_days == RiseDays([], fallen)


def test_v60_unknown_score_has_no_days():
    closes = create_closes()
    closes["042700"][JANUARY - 5] = 0.001
    moves = create_moves(closes)
    (month,) = create_saved_months(
        RELATIONS, moves, DAYS, START,
        [create_record(1, START, window=19)], NOW,
    )
    unknown = next(i for i in month.links if i.link.seller == "042700")
    assert unknown.link.score is None
    assert unknown.seller_days == unknown.buyer_days == RiseDays()


def create_month(unknown, total=10):
    links = [
        SavedLink(
            Link(f"S{i}", "B", None if i < unknown else 0.5),
            RiseDays(), RiseDays(),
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
