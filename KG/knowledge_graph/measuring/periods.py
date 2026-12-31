"""과거 자료를 나눈 구간(명세 7.7, 8.2).

연습은 마음껏, 모의고사는 가끔, 진짜 시험은 한 번만 본다.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import (
    CO_MENTION,
    CO_MOVEMENT,
    OWNERSHIP,
    SAME_CUSTOMER,
    SUPPLY,
    THEME,
)

PRACTICE = "연습"
MOCK_EXAM = "모의고사"
REAL_EXAM = "진짜 시험"


@dataclass(frozen=True)
class Period:
    """양끝을 넣는다. `name`은 `지식.experiments`에 적는 이름이다."""

    name: str
    first_day: date
    last_day: date


PRACTICE_PERIOD = Period(PRACTICE, date(2015, 1, 1), date(2021, 12, 31))
MOCK_PERIOD = Period(MOCK_EXAM, date(2022, 1, 1), date(2024, 12, 31))
REAL_PERIOD = Period(REAL_EXAM, date(2025, 1, 1), date(2026, 12, 31))

# 위의 구간으로 나눠 재는 종류
LONG_KINDS = (SUPPLY, OWNERSHIP, CO_MOVEMENT, SAME_CUSTOMER)
# 과거 자료가 없어서, 모은 기간을 앞뒤로 나눠 재는 종류
SPLIT_KINDS = (THEME, CO_MENTION)
# 2025~2026년의 값을 아직 보지 않은 종류. 같이 움직임은 이미 봤다.
UNSEEN_KINDS = (SUPPLY, OWNERSHIP, SAME_CUSTOMER)


def split_period(
    first_day: date, split_day: date, last_day: date
) -> tuple[Period, Period]:
    """`split_day`부터가 뒤쪽이다. 앞을 연습, 뒤를 모의고사로 친다."""
    if not first_day < split_day <= last_day:
        raise GraphError(
            f"split day: expected a day after {first_day} and until "
            f"{last_day} but got {split_day}"
        )
    front = Period(PRACTICE, first_day, split_day - timedelta(days=1))
    return front, Period(MOCK_EXAM, split_day, last_day)
