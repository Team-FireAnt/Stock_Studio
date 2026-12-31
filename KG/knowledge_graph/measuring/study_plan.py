"""무엇을 어느 구간으로 잴지. 재기 전에 정한다(명세 7.7, 8.2)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import RELATION_KINDS, SAME_CUSTOMER, SUPPLY
from knowledge_graph.measuring.periods import (
    LONG_KINDS,
    MOCK_PERIOD,
    PRACTICE_PERIOD,
    Period,
    split_period,
)
from knowledge_graph.measuring.relation_gap import Records
from knowledge_graph.moments import find_day

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

NO_DATA = "이어진 회사나 공시가 하나도 없음"
NO_SPLIT = "기간을 나누는 날을 정하지 않았거나 그날이 아직 오지 않음"


@dataclass(frozen=True)
class Split:
    """사람이 미리 나눠 적어 둔 종류. `split_day`부터가 뒤쪽이다.

    `is_late`면 이미 잰 뒤에 다시 나눈 것이다.
    """

    kind: str
    first_day: date
    split_day: date
    is_late: bool = False


@dataclass(frozen=True)
class StudyPlan:
    """앞쪽(연습)에서 고르고 뒤쪽(모의고사)에서 확인한다.

    `kinds`는 종류마다 잴 두 구간, `skipped`는 재지 않는 종류와 그 까닭이다.
    """

    practice: Period
    mock: Period
    kinds: Mapping[str, tuple[Period, Period]]
    skipped: Mapping[str, str]


def plan_study(
    records: Records, splits: Mapping[str, Split], today: date
) -> StudyPlan:
    """나눠 적어 둔 종류의 뒤쪽은 오늘까지 늘어난다."""
    main = PRACTICE_PERIOD, MOCK_PERIOD
    halves = {
        kind: split_period(split.first_day, split.split_day, today)
        for kind, split in splits.items()
        if split.split_day <= today
    }
    periods = {**dict.fromkeys(LONG_KINDS, main), **halves}
    return _create_plan(records, main, periods)


def plan_made_up_study(records: Records, today: date) -> StudyPlan:
    """지어낸 자료에는 옛날이 없다. 있는 기간을 한가운데서 나눈다."""
    days = [find_first_day(records, kind.name) for kind in RELATION_KINDS]
    known = [day for day in days if day is not None]
    if not known:
        raise GraphError(
            "measuring: expected relations and disclosures but found none"
        )
    first = min(known)
    halves = split_period(first, find_middle_day(first, today), today)
    periods = {kind.name: halves for kind in RELATION_KINDS}
    return _create_plan(records, halves, periods)


def find_first_day(records: Records, kind: str) -> date | None:
    """그 종류의 관계와 공시가 둘 다 있는 첫날. 없으면 None이다."""
    graph = records.graph
    # 같은 고객사는 따로 저장하지 않고 공급에서 찾는다
    stored = SUPPLY if kind == SAME_CUSTOMER else kind
    place = graph.relation_kinds.find_place(stored)
    rows = np.flatnonzero(graph.relations["kind"] == place)
    disclosed = np.flatnonzero(records.news_days.has_disclosed.any(axis=1))
    if not len(rows) or not len(disclosed):
        return None
    known_on = find_day(int(graph.relations["known_at"][rows].min()))
    return max(known_on, records.stock_days.days[disclosed[0]])


def find_middle_day(first: date, last: date) -> date:
    """뒤쪽이 시작되는 날."""
    return first + timedelta(days=((last - first).days + 1) // 2)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_plan(
    records: Records,
    main: tuple[Period, Period],
    periods: Mapping[str, tuple[Period, Period]],
) -> StudyPlan:
    kinds, skipped = {}, {}
    for kind in (kind.name for kind in RELATION_KINDS):
        if find_first_day(records, kind) is None:
            skipped[kind] = NO_DATA
        elif kind not in periods:
            skipped[kind] = NO_SPLIT
        else:
            kinds[kind] = periods[kind]
    return StudyPlan(*main, kinds=kinds, skipped=skipped)
