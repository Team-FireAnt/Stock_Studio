from dataclasses import replace
from datetime import date

import pytest

from knowledge_graph.co_movement.choose import main
from knowledge_graph.co_movement.link_check import HitCount
from knowledge_graph.co_movement.window_choice import (
    PairMonth,
    choose_window,
    create_pair_months,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.tests.test_co_movement_main import (  # noqa: F401
    DAYS,
    RELATIONS,
    create_closes,
    create_moves,
    directory,
)

WINDOWS = (60, 120)


def create_year(year, short_hits, long_hits):
    """앞 스무 짝은 60일, 뒤 스무 짝은 120일로 볼 때 점수가 높다."""
    return [
        *[PairMonth(year, (0.9, 0.1), HitCount(short_hits, 100))] * 20,
        *[PairMonth(year, (0.1, 0.9), HitCount(long_hits, 100))] * 20,
        *[PairMonth(year, (0.0, 0.0), HitCount(50, 100))] * 60,
    ]


def test_v63_chooses_window_with_larger_gap():
    months = create_year(2020, short_hits=60, long_hits=80)
    window, gaps = choose_window(months, 2021, WINDOWS)
    assert window == 120
    assert gaps[1] > gaps[0]


@pytest.mark.parametrize("long_hits, expected", [
    (80, 60), (81, 60), (82, 120),
])
def test_v63_similar_gap_keeps_shorter_window(long_hits, expected):
    # 81이면 조금 낫지만 차이가 1%p 안이고, 82면 넘는다.
    months = create_year(2020, short_hits=80, long_hits=long_hits)
    assert choose_window(months, 2021, WINDOWS)[0] == expected


def test_v63_same_year_and_later_do_not_change_choice():
    past = create_year(2020, short_hits=60, long_hits=80)
    before = choose_window(past, 2021, WINDOWS)
    for year in (2021, 2022):
        later = create_year(year, short_hits=100, long_hits=0)
        assert choose_window([*past, *later], 2021, WINDOWS) == before
    # 다음 해에는 그 자료를 본다.
    seen = [*past, *create_year(2021, short_hits=100, long_hits=0)]
    assert choose_window(seen, 2022, WINDOWS)[0] == 60


def test_v63_each_year_counts_the_same():
    small = create_year(2019, short_hits=90, long_hits=50)
    large = create_year(2020, short_hits=50, long_hits=80) * 5
    _, gaps = choose_window([*small, *large], 2021, WINDOWS)
    alone = [
        choose_window(months, 2021, WINDOWS)[1]
        for months in (small, large)
    ]
    assert gaps == pytest.approx([sum(pair) / 2 for pair in zip(*alone)])


def test_v63_no_earlier_year_is_an_error():
    months = create_year(2021, short_hits=60, long_hits=80)
    with pytest.raises(PriceError, match="before 2021"):
        choose_window(months, 2021, WINDOWS)


def test_v63_year_without_counted_day_is_an_error():
    months = [
        replace(item, count=HitCount()) for item in create_year(2020, 1, 1)
    ]
    with pytest.raises(PriceError, match="both sides"):
        choose_window(months, 2021, WINDOWS)


def test_v63_pair_is_used_only_when_every_window_is_known():
    moves = create_moves(create_closes())
    both = create_pair_months(RELATIONS, moves, DAYS, 2025, (10, 20))
    assert [item.year for item in both] == [2025, 2025]
    assert all(len(item.scores) == 2 for item in both)
    assert not create_pair_months(RELATIONS, moves, DAYS, 2025, (10, 59))
    assert not create_pair_months(RELATIONS, moves, DAYS, 2026, (10, 20))


def test_v63_program_does_not_read_the_year_it_chooses_for(
    directory, monkeypatch  # noqa: F811
):
    seen = []

    def read_days(prices, first_day, last_day, window):
        seen.append(last_day)
        raise PriceError("stop")

    monkeypatch.setattr(
        "knowledge_graph.co_movement.choose.read_trading_days", read_days
    )
    assert main([str(directory), "--last-year", "2025"]) == 1
    assert seen == [date(2024, 12, 31)]
