"""새 값을 고르고 똑같은 값과 겨루기(명세 7.7, 8.1, 8.3, 13.1).

얼마나 함께 움직이는지 미리 정해 두고 만든 자료라서 답을 안다 (검증 1, 17).
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pytest
from made_graph import MadeLine, create_graph
from made_study import MadeEvent, create_materials

from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import (
    CO_MENTION,
    CO_MOVEMENT,
    KIND_CHECKING,
    KIND_FAILED,
    KIND_PASSED,
    OWNERSHIP,
    SAME_CUSTOMER,
    SUPPLY,
    THEME,
)
from knowledge_graph.measuring.hop_groups import ONE_HOP, TWO_HOPS, HopFinder
from knowledge_graph.measuring.kind_result import KindResult, PeriodResult
from knowledge_graph.measuring.learned_values import (
    find_hop_decay,
    find_kind_values,
)
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import (
    MOCK_EXAM,
    MOCK_PERIOD,
    PRACTICE,
    PRACTICE_PERIOD,
    Period,
    split_period,
)
from knowledge_graph.measuring.relation_gap import GapSummary
from knowledge_graph.measuring.study import run_study
from knowledge_graph.measuring.study_plan import (
    NO_DATA,
    NO_SPLIT,
    Split,
    StudyPlan,
    plan_made_up_study,
    plan_study,
)
from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 회사 셋이 한 조다. 첫째가 움직이면 공급 상대인 둘째는 열에 여섯 번, 같이
# 움직임으로 이어진 셋째는 열에 세 번 함께 움직인다.
GROUP_COUNT = 40
DAYS = tuple(date(2026, 1, 1) + timedelta(days=i) for i in range(300))
HALVES = split_period(DAYS[0], DAYS[150], DAYS[-1])
SMALL = {
    "relation_pass_count": 100,
    "benchmark_event_count": 100,
    "benchmark_pick_count": 1,
}


def test_study_finds_the_planted_relations() -> None:
    """지분으로 이어진 회사는 아무 사이도 아니게 만들었다."""
    study = run_study(_create_planted(), _PLAN)
    gaps = {item.kind: item.practice.same_day.gap for item in study.results}
    statuses = {item.kind: item.status for item in study.results}
    assert statuses == {
        SUPPLY: KIND_PASSED,
        CO_MOVEMENT: KIND_PASSED,
        OWNERSHIP: KIND_FAILED,
    }
    assert 50 < gaps[SUPPLY] < 60
    assert 20 < gaps[CO_MOVEMENT] < 35
    assert abs(gaps[OWNERSHIP]) < 5


def test_study_proposes_values_that_beat_equal_values() -> None:
    """굵기는 같이 움직임이 더 굵다. 똑같은 값이면 그쪽을 먼저 고른다."""
    study = run_study(_create_planted(), _PLAN)
    gaps = {item.kind: item.practice.same_day.gap for item in study.results}
    assert study.contest.event_count == SMALL["benchmark_event_count"]
    assert study.contest.is_ours_ahead()
    values = study.proposal.values["relation_kind_value"]
    assert values[SUPPLY] == 1
    assert values[CO_MOVEMENT] == pytest.approx(
        gaps[CO_MOVEMENT] / gaps[SUPPLY], abs=1e-4
    )
    assert values[THEME] == pytest.approx(3 / gaps[SUPPLY], abs=1e-4)
    changed = {item.name: item for item in study.proposal.statuses}
    assert set(changed) == {SUPPLY, CO_MOVEMENT, OWNERSHIP}
    assert changed[SUPPLY].gap == gaps[SUPPLY]
    assert not set(study.proposal.values) & {
        "co_movement_min",
        "co_movement_min_unlinked",
        "co_movement_days",
    }


def test_values_that_do_not_beat_equal_values_are_thrown_away() -> None:
    """고를 것이 하나뿐이라 어떤 값으로도 이기지 못한다.

    그러면 앞서 승인해 쓰던 값도 똑같은 값으로 되돌리자고 한다.
    """
    used = {**Parameters().relation_kind_value, SUPPLY: 0.4}
    materials = _create_planted(
        kinds=(SUPPLY,), relation_kind_value=used, hop_decay=0.7
    )
    study = run_study(materials, replace(_PLAN, kinds={SUPPLY: HALVES}))
    assert not study.contest.is_ours_ahead()
    assert study.proposal.values == {
        "relation_kind_value": Parameters().relation_kind_value,
        "hop_decay": 0.5,
    }


def test_too_few_events_propose_no_values() -> None:
    """이겼는지 졌는지 모른다. 지금 쓰는 값을 그대로 둔다."""
    materials = _create_planted(benchmark_event_count=1_000_000)
    study = run_study(materials, _PLAN)
    assert [trial.chosen for trial in study.trials] == [None] * 3
    assert study.proposal.values == {}
    assert study.proposal.statuses


@pytest.mark.parametrize(
    ("gaps", "expected"),
    [
        (
            {SUPPLY: (18, KIND_PASSED), OWNERSHIP: (9, KIND_PASSED)},
            {SUPPLY: 1, OWNERSHIP: 0.5, THEME: 0.1667},
        ),
        (
            {SUPPLY: (18, KIND_CHECKING), OWNERSHIP: (9, KIND_PASSED)},
            {SUPPLY: 0.3333, OWNERSHIP: 1, THEME: 0.3333},
        ),
        (
            {SUPPLY: (18, KIND_CHECKING), OWNERSHIP: (1, KIND_FAILED)},
            {SUPPLY: 1, OWNERSHIP: 1, THEME: 1},
        ),
        (
            {SAME_CUSTOMER: (30, KIND_PASSED), SUPPLY: (6, KIND_PASSED)},
            {SUPPLY: 1, OWNERSHIP: 0.5, THEME: 0.5},
        ),
    ],
)
def test_kind_values_follow_the_gaps(
    gaps: Mapping[str, tuple[float, str]], expected: Mapping[str, float]
) -> None:
    """명세 8.1의 보기. 공급 18점, 지분 9점, 확인 중은 3 ÷ 18이다."""
    results = [
        _create_result(kind, gap, status)
        for kind, (gap, status) in gaps.items()
    ]
    values = find_kind_values(results, Parameters())
    assert {kind: values[kind] for kind in expected} == expected
    assert SAME_CUSTOMER not in values


@pytest.mark.parametrize(
    ("one_hop", "two_hops", "expected"),
    [
        ((300, 12.0, 8.0), (300, 6.0, 2.0), 0.5),
        ((300, 12.0, 8.0), (299, 6.0, 2.0), None),
        ((300, 12.0, 8.0), (300, -1.0, -5.0), 0.0),
        ((300, 4.0, 1.0), (300, 6.0, 2.0), 1.0),
        ((300, 4.0, 0.0), (300, 2.0, 1.0), None),
        ((0, None, None), (0, None, None), None),
    ],
)
def test_hop_decay_is_two_hops_over_one_hop(
    one_hop: tuple, two_hops: tuple, expected: float | None
) -> None:
    summaries = [
        GapSummary(count, gap=gap, low=low)
        for count, gap, low in (one_hop, two_hops)
    ]
    assert find_hop_decay(*summaries, Parameters()) == expected


def test_company_near_in_two_ways_is_one_hop() -> None:
    lines = (
        MadeLine(SUPPLY, 0, 1, 0.9),
        MadeLine(SUPPLY, 1, 2, 0.9),
        MadeLine(OWNERSHIP, 0, 3, 0.9),
        MadeLine(OWNERSHIP, 3, 1, 0.9),
    )
    found = HopFinder(create_graph(lines)).find_groups(0, 10)
    assert {name: sorted(found[name].tolist()) for name in found} == {
        ONE_HOP: [1, 3],
        TWO_HOPS: [2],
    }


def test_plan_waits_for_the_split_day() -> None:
    """과거 자료가 없는 종류는 나누는 날을 적기 전에는 재지 않는다."""
    lines = (MadeLine(SUPPLY, 0, 1, 0.5), MadeLine(THEME, 0, 0, 1.0))
    records = _create_small(lines).records
    plan = plan_study(records, {}, DAYS[-1])
    main = (PRACTICE_PERIOD, MOCK_PERIOD)
    assert plan.kinds == {SUPPLY: main, SAME_CUSTOMER: main}
    assert plan.skipped == {
        THEME: NO_SPLIT,
        OWNERSHIP: NO_DATA,
        CO_MOVEMENT: NO_DATA,
        CO_MENTION: NO_DATA,
    }
    splits = {THEME: Split(THEME, DAYS[0], DAYS[150])}
    assert plan_study(records, splits, DAYS[-1]).kinds[THEME] == HALVES
    early = plan_study(records, splits, DAYS[149])
    assert early.skipped[THEME] == NO_SPLIT


def test_made_up_data_is_split_in_the_middle() -> None:
    known_at = find_day_start(date(2026, 3, 1))
    line = MadeLine(SUPPLY, 0, 1, 0.5, known_at=known_at)
    plan = plan_made_up_study(_create_small([line]).records, date(2026, 3, 10))
    assert plan.practice == Period(
        PRACTICE, date(2026, 3, 1), date(2026, 3, 5)
    )
    assert plan.mock == Period(
        MOCK_EXAM, date(2026, 3, 6), date(2026, 3, 10)
    )
    assert set(plan.kinds) == {SUPPLY, SAME_CUSTOMER}
    with pytest.raises(GraphError, match="expected relations"):
        plan_made_up_study(_create_small(()).records, date(2026, 3, 10))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_PLANTED_KINDS = (SUPPLY, CO_MOVEMENT, OWNERSHIP)
_PLAN = StudyPlan(
    practice=HALVES[0],
    mock=HALVES[1],
    kinds=dict.fromkeys(_PLANTED_KINDS, HALVES),
    skipped={},
)


def _create_planted(
    kinds: Sequence[str] = _PLANTED_KINDS, **values: object
) -> Materials:
    big_moves, has_disclosed = _create_moves()
    lines = [line for line in _create_planted_lines() if line.kind in kinds]
    triggers = np.argwhere(has_disclosed & (big_moves == 1)).tolist()
    events = [
        MadeEvent(find_day_start(DAYS[day]) + 8 * HOUR, subjects=(company,))
        for day, company in triggers
        if day
    ]
    return create_materials(
        DAYS,
        big_moves,
        lines,
        events,
        has_disclosed=has_disclosed,
        parameters=Parameters(**{**SMALL, **values}),
    )


def _create_planted_lines() -> list[MadeLine]:
    """지분은 다른 조의 첫째끼리 잇는다. 여럿이라 우연이 서로 지워진다."""
    firsts = [3 * group for group in range(GROUP_COUNT)]
    return [
        *(MadeLine(SUPPLY, first, first + 1, 0.5) for first in firsts),
        *(MadeLine(CO_MOVEMENT, first, first + 2, 0.9) for first in firsts),
        *(
            MadeLine(OWNERSHIP, first, firsts[i - away], 0.4)
            for i, first in enumerate(firsts)
            for away in (1, 2, 3)
        ),
    ]


@lru_cache
def _create_moves() -> tuple[np.ndarray, np.ndarray]:
    """저마다 열에 한 번 움직인다. 공시는 첫째만 이틀에 한 번쯤 낸다."""
    random = np.random.default_rng(3)
    shape = (len(DAYS), GROUP_COUNT)
    first, second, third = (random.random((3, *shape)) < 0.1).astype(float)
    second = np.where(random.random(shape) < 0.6, first, second)
    third = np.where(random.random(shape) < 0.3, first, third)
    big_moves = np.stack([first, second, third], axis=2).reshape(
        len(DAYS), 3 * GROUP_COUNT
    )
    has_disclosed = np.zeros(big_moves.shape, bool)
    has_disclosed[:, ::3] = random.random(shape) < 0.5
    big_moves[0] = np.nan
    return big_moves, has_disclosed


def _create_small(lines: Sequence[MadeLine]) -> Materials:
    """첫날 회사 0이 공시를 냈다."""
    shape = (len(DAYS), 8)
    has_disclosed = np.zeros(shape, bool)
    has_disclosed[0, 0] = True
    return create_materials(
        DAYS, np.zeros(shape), lines, has_disclosed=has_disclosed
    )


def _create_result(kind: str, gap: float, status: str) -> KindResult:
    """연습의 점수로 값을 정한다. 모의고사의 점수는 쓰지 않는다."""
    nothing = GapSummary(0)
    practice, mock = (
        PeriodResult(period, summary, nothing, nothing, nothing)
        for period, summary in (
            (PRACTICE_PERIOD, GapSummary(300, gap=gap)),
            (MOCK_PERIOD, GapSummary(300, gap=99.0)),
        )
    )
    return KindResult(kind, practice, mock, status)
