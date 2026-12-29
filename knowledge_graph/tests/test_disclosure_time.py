from datetime import date, time

import pytest

from knowledge_graph.price_reaction.disclosure_time import (
    find_closing_time,
    find_move_position,
    read_disclosure_times,
)
from knowledge_graph.price_reaction.errors import PriceError

# 2025년 7월 16일(수), 17일(목), 18일(금), 21일(월)
DAYS = tuple(date(2025, 7, day) for day in (16, 17, 18, 21))


@pytest.mark.parametrize("day, clock, expected", [
    (17, time(8, 0), 0),
    # 로지시스 공시 20250717900243이다. 16일 종가에서 17일 종가까지다.
    (17, time(14, 33), 0),
    (17, time(15, 29), 0),
    (17, time(15, 30), 1),
    (17, time(18, 0), 1),
    (18, time(18, 0), 2),
    (19, time(10, 0), 2),
    (20, time(23, 59), 2),
    (21, time(9, 0), 2),
    (16, time(9, 0), None),
    (15, time(18, 0), None),
])
def test_v14_time_chooses_the_day(day, clock, expected):
    assert find_move_position(DAYS, date(2025, 7, day), clock) == expected


@pytest.mark.parametrize("day, expected", [
    (date(2016, 7, 29), time(15, 0)), (date(2016, 8, 1), time(15, 30)),
    (date(2015, 11, 12), time(16, 0)), (date(2026, 11, 19), time(16, 30)),
    (date(2026, 11, 18), time(15, 30)),
])
def test_v14_closing_time_changed_over_the_years(day, expected):
    assert find_closing_time(day) == expected


def test_v14_exam_day_afternoon_is_still_open():
    days = (date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20))
    assert find_move_position(days, days[1], time(16, 0)) == 0
    assert find_move_position(days, days[1], time(16, 30)) == 1


def test_v20_time_file_problems_are_errors(tmp_path):
    path = tmp_path / "disclosure_times.tsv"
    with pytest.raises(PriceError, match="not found"):
        read_disclosure_times(path)
    path.write_text("1\t14:33\n2\t\n", encoding="utf-8")
    with pytest.raises(PriceError, match="disclosure_times.tsv:2"):
        read_disclosure_times(path)
