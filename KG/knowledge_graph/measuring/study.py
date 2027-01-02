"""관계의 쓸모를 재고, 새 값을 고르고, 똑같은 값과 겨룬다.

명세 7.7, 8.1, 8.3, 13.1이다 (검증 1, 17). 아무것도 바꾸지 않는다. 고른 값은
제안이고 사람이 승인해야 쓴다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from knowledge_graph.building.people_choices import RelationStatus
from knowledge_graph.graph.graph import Graph
from knowledge_graph.measuring.contest import ContestResult
from knowledge_graph.measuring.contest_runner import (
    HOP_DECAY,
    KIND_VALUE,
    LEARNED_NAMES,
    SUPPLY_SCALE,
    OutsideContest,
    compete,
    compete_outside,
    count_contest,
    create_equal_graph,
    create_value_graph,
    find_linked_events,
    list_events,
    pick_all,
    set_equal_values,
)
from knowledge_graph.measuring.hop_groups import ONE_HOP, TWO_HOPS, HopFinder
from knowledge_graph.measuring.kind_result import (
    KindResult,
    judge_relation,
    measure_kinds,
)
from knowledge_graph.measuring.learned_values import (
    find_hop_decay,
    find_kind_values,
)
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.relation_gap import (
    GapSummary,
    collect_event_gaps,
    summarize_gaps,
)
from knowledge_graph.measuring.study_plan import StudyPlan
from knowledge_graph.measuring.supply_scale import choose_scale

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HopResult:
    """`decay`가 None이면 자료가 모자라거나 우연일 수 있어 정하지 못했다."""

    one_hop: GapSummary
    two_hops: GapSummary
    decay: float | None


@dataclass(frozen=True)
class ScaleTrial:
    """한 구간에서, 굵기 기준마다 맞힌 수."""

    period: Period
    event_count: int
    hits: Mapping[float, float]


@dataclass(frozen=True)
class ScaleResult:
    """`chosen`이 None이면 사건이 모자라 고르지 못한 것이다."""

    practice: ScaleTrial
    mock: ScaleTrial
    chosen: float | None


@dataclass(frozen=True)
class Proposal:
    """승인을 기다리는 것. 지금 쓰는 것과 달라지는 것만 들어 있다."""

    statuses: tuple[RelationStatus, ...]
    values: Mapping[str, Any]


@dataclass(frozen=True)
class Study:
    """`learned`는 고른 세 값이다. 똑같은 값을 이기지 못했으면 버린다.

    `outside`가 None이면 바깥 AI와는 겨루지 않은 것이다.
    """

    plan: StudyPlan
    results: tuple[KindResult, ...]
    hops: HopResult
    scales: ScaleResult
    learned: Mapping[str, Any]
    contest: ContestResult
    outside: OutsideContest | None
    proposal: Proposal


def run_study(materials: Materials, plan: StudyPlan) -> Study:
    parameters = materials.parameters
    results = _measure_all_kinds(materials, plan)
    statuses = {result.kind: result.status for result in results}
    hops = _measure_hops(materials, plan.practice, statuses)
    scales = _try_scales(materials, plan, statuses)
    found = {
        KIND_VALUE: find_kind_values(results, parameters),
        HOP_DECAY: hops.decay,
        SUPPLY_SCALE: scales.chosen,
    }
    # 자료가 모자라 못 정한 것은 지금 값을 그대로 쓴다
    learned = {
        name: getattr(parameters, name) if value is None else value
        for name, value in found.items()
    }
    contest = compete(materials, plan.mock, learned, statuses)
    return Study(
        plan=plan,
        results=results,
        hops=hops,
        scales=scales,
        learned=learned,
        contest=contest,
        outside=compete_outside(materials, plan.mock, learned, statuses),
        proposal=Proposal(
            statuses=_find_new_statuses(materials, results),
            values=_find_new_values(materials, learned, contest),
        ),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _measure_all_kinds(
    materials: Materials, plan: StudyPlan
) -> tuple[KindResult, ...]:
    """구간이 같은 종류는 한 번에 센다."""
    groups: dict[tuple[Period, Period], list[str]] = {}
    for kind, periods in plan.kinds.items():
        groups.setdefault(periods, []).append(kind)
    results = {
        result.kind: result
        for periods, kinds in groups.items()
        for result in _measure_group(materials, periods, kinds)
    }
    return tuple(results[kind] for kind in plan.kinds)


def _measure_group(
    materials: Materials,
    periods: tuple[Period, Period],
    kinds: Sequence[str],
) -> list[KindResult]:
    parameters = materials.parameters
    practice, mock = (
        measure_kinds(
            materials.records,
            materials.old_records,
            period,
            kinds,
            parameters.confidence_width,
        )
        for period in periods
    )
    return [
        KindResult(
            kind=kind,
            practice=practice[kind],
            mock=mock[kind],
            status=judge_relation(
                (practice[kind].same_day, mock[kind].same_day), parameters
            ),
        )
        for kind in kinds
    ]


def _measure_hops(
    materials: Materials, period: Period, statuses: Mapping[str, str]
) -> HopResult:
    """한 칸과 두 칸을 같은 회사들(두 칸 안에 없는 회사)과 견준다."""
    finder = HopFinder(create_equal_graph(materials, statuses))
    gaps = collect_event_gaps(materials.records, period, finder.find_groups)
    width = materials.parameters.confidence_width
    one_hop = summarize_gaps(gaps.get(ONE_HOP, ()), width)
    two_hops = summarize_gaps(gaps.get(TWO_HOPS, ()), width)
    decay = find_hop_decay(one_hop, two_hops, materials.parameters)
    return HopResult(one_hop, two_hops, decay)


def _try_scales(
    materials: Materials, plan: StudyPlan, statuses: Mapping[str, str]
) -> ScaleResult:
    """굵기 기준만 바꿔 가며 겨룬다. 나머지는 똑같은 값이다."""
    equal = set_equal_values(materials.parameters)
    now = materials.parameters.supply_strength_scale
    graphs = {
        scale: create_value_graph(
            materials, replace(equal, supply_strength_scale=scale), statuses
        )
        for scale in sorted({*equal.supply_scale_choices, now})
    }
    practice = _try_period(materials, plan.practice, graphs)
    mock = _try_period(materials, plan.mock, graphs)
    count = min(practice.event_count, mock.event_count)
    if count < equal.benchmark_event_count:
        return ScaleResult(practice, mock, chosen=None)
    chosen = choose_scale(practice.hits, mock.hits, now)
    return ScaleResult(practice, mock, chosen)


def _try_period(
    materials: Materials, period: Period, graphs: Mapping[float, Graph]
) -> ScaleTrial:
    # 기준이 가장 작을 때 선이 가장 굵어서 가장 멀리까지 이어진다
    widest = graphs[min(graphs)]
    events = find_linked_events(
        materials, widest, list_events(materials, period)
    )
    picks = {
        str(scale): pick_all(materials, graph, events)
        for scale, graph in graphs.items()
    }
    counted = count_contest(materials, events, picks)
    hits = {scale: counted.hits[str(scale)] for scale in graphs}
    return ScaleTrial(period, len(events), hits)


def _find_new_statuses(
    materials: Materials, results: Sequence[KindResult]
) -> tuple[RelationStatus, ...]:
    """관계 점수와 사건 수는 값을 정할 때 쓴 연습 구간의 것이다."""
    kinds = materials.graph.relation_kinds
    now = {
        name: kinds.find_row(place, materials.at).status
        for place, name in enumerate(kinds.names)
    }
    return tuple(
        RelationStatus(
            name=result.kind,
            status=result.status,
            gap=result.practice.same_day.gap,
            count=result.practice.same_day.count,
        )
        for result in results
        if result.status != now[result.kind]
    )


def _find_new_values(
    materials: Materials, learned: Mapping[str, Any], contest: ContestResult
) -> Mapping[str, Any]:
    """똑같은 값을 이기지 못했으면 학습한 값 대신 똑같은 값을 낸다.

    정한 횟수만큼 겨루지 못했으면 이겼는지 졌는지 모르니 아무것도 내지 않는다.
    """
    if contest.event_count < materials.parameters.benchmark_event_count:
        return {}
    equal = set_equal_values(materials.parameters)
    values = (
        learned
        if contest.is_ours_ahead()
        else {name: getattr(equal, name) for name in LEARNED_NAMES}
    )
    return {
        name: value
        for name, value in values.items()
        if value != getattr(materials.parameters, name)
    }
