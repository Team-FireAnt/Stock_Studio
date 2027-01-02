"""값 하나만 바꿔 가며 겨뤄서 고른다(명세 13.1) (검증 1, 17).

주가에서 바로 나오지 않는 값을 모두 같은 방법으로 고른다. 어느 후보든 같은
사건으로 겨룬다.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from knowledge_graph.graph.graph import Graph
from knowledge_graph.measuring.contest_runner import (
    LEARNED_NAMES,
    MAX_HOPS,
    SUPPLY_SCALE,
    SUPPLY_UNKNOWN,
    count_contest,
    create_value_graph,
    find_linked_events,
    list_events,
    pick_all,
)
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.study_plan import StudyPlan
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PeriodTrial:
    """한 구간에서, 해 본 값마다 맞힌 수."""

    period: Period
    event_count: int
    hits: Mapping[float, float]


@dataclass(frozen=True)
class ValueTrial:
    """`now`는 지금 쓰는 값, `others`는 그때 함께 쓴 나머지 학습하는 값이다.

    `chosen`이 None이면 사건이 모자라 고르지 못한 것이다.
    """

    name: str
    now: float
    others: Mapping[str, Any]
    practice: PeriodTrial
    mock: PeriodTrial
    chosen: float | None

    @property
    def settled(self) -> float:
        """앞으로 쓸 값. 고르지 못했으면 지금 값을 그대로 쓴다."""
        return self.now if self.chosen is None else self.chosen


def try_value(
    materials: Materials,
    plan: StudyPlan,
    statuses: Mapping[str, str],
    base: Parameters,
    name: str,
) -> ValueTrial:
    """`base`에서 이 값만 바꿔 가며 겨룬다. 지금 쓰는 값도 늘 함께 해 본다."""
    rule = _RULES[name]
    now = getattr(materials.parameters, name)
    choices = getattr(materials.parameters, rule.choices_name)
    graphs = {
        value: create_value_graph(
            materials, replace(base, **{name: value}), statuses
        )
        for value in sorted({*choices, now})
    }
    widest = graphs[rule.find_widest(graphs)]
    practice, mock = (
        _try_period(materials, period, graphs, widest)
        for period in (plan.practice, plan.mock)
    )
    count = min(practice.event_count, mock.event_count)
    is_enough = count >= materials.parameters.benchmark_event_count
    return ValueTrial(
        name=name,
        now=now,
        others={
            other: getattr(base, other)
            for other in LEARNED_NAMES
            if other != name
        },
        practice=practice,
        mock=mock,
        chosen=(
            choose_value(practice.hits, mock.hits, now) if is_enough else None
        ),
    )


def choose_value(
    practice: Mapping[float, float], mock: Mapping[float, float], now: float
) -> float:
    """연습에서 가장 많이 맞힌 값. 지금 것보다 나을 때만 바꾼다.

    연습에서는 더 많이 맞히고 모의고사에서도 덜 맞히지 않아야 한다. 비기면
    지금 것에 가까운 쪽이다.
    """
    best = max(practice, key=lambda value: (practice[value], -abs(value - now)))
    is_better = practice[best] > practice[now] and mock[best] >= mock[now]
    return best if is_better else now


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Rule:
    """`find_widest`는 가장 멀리까지 이어지는 후보를 고른다."""

    choices_name: str
    find_widest: Callable[[Iterable[float]], float]


_RULES = {
    # 기준이 가장 작을 때 선이 가장 굵어서 가장 멀리까지 이어진다
    SUPPLY_SCALE: _Rule("supply_scale_choices", min),
    MAX_HOPS: _Rule("max_hops_choices", max),
    SUPPLY_UNKNOWN: _Rule("supply_unknown_choices", max),
}


def _try_period(
    materials: Materials,
    period: Period,
    graphs: Mapping[float, Graph],
    widest: Graph,
) -> PeriodTrial:
    """가장 멀리 이어지는 그래프에서 이어진 사건을 모든 후보가 함께 쓴다."""
    events = find_linked_events(
        materials, widest, list_events(materials, period)
    )
    picks = {
        str(value): pick_all(materials, graph, events)
        for value, graph in graphs.items()
    }
    counted = count_contest(materials, events, picks)
    hits = {value: counted.hits[str(value)] for value in graphs}
    return PeriodTrial(period, len(events), hits)
