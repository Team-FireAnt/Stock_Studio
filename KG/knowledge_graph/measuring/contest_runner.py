"""우리 점수와 다른 상대를 같은 사건으로 겨루게 한다(명세 8.3) (검증 1)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.measuring.contest import (
    EQUAL,
    OURS,
    OUTSIDE,
    RANDOM,
    ContestEvent,
    ContestResult,
    Picks,
    count_hits,
    list_contest_events,
    pick_by_score,
)
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.partners import Groups
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.relation_gap import (
    GapSummary,
    GroupFinder,
    collect_event_gaps,
    summarize_gaps,
)
from knowledge_graph.measuring.supply_scale import create_scale_graph
from knowledge_graph.measuring.trial_graph import create_trial_graph
from knowledge_graph.moments import find_day
from knowledge_graph.parameters import Parameters
from knowledge_graph.trading_calendar import find_regular_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 명세 13.1의 "먼저 학습". 나머지는 자료가 쌓이면 하나씩 한다.
KIND_VALUE = "relation_kind_value"
HOP_DECAY = "hop_decay"
SUPPLY_SCALE = "supply_strength_scale"
MAX_HOPS = "max_hops"
SUPPLY_UNKNOWN = "supply_unknown_strength"
LEARNED_NAMES = (
    KIND_VALUE,
    HOP_DECAY,
    SUPPLY_SCALE,
    MAX_HOPS,
    SUPPLY_UNKNOWN,
)


@dataclass(frozen=True)
class OutsideContest:
    """`gap`은 바깥 AI가 고른 회사를 관계처럼 잰 것이다(명세 8.3).

    우리가 지지 않았으면 잴 까닭이 없어 None이다.
    """

    model: str
    trained_until: date
    result: ContestResult
    gap: GapSummary | None


def compete(
    materials: Materials,
    period: Period,
    learned: Mapping[str, Any],
    statuses: Mapping[str, str],
) -> ContestResult:
    """그 구간의 가장 최근 사건들로 아무거나, 똑같은 값, 우리 점수를 겨룬다."""
    rivals = _create_rivals(materials, learned, statuses)
    events = choose_events(
        materials, rivals[EQUAL], list_events(materials, period)
    )
    return count_contest(
        materials, events, _pick_all_rivals(materials, rivals, events)
    )


def compete_outside(
    materials: Materials,
    period: Period,
    learned: Mapping[str, Any],
    statuses: Mapping[str, str],
) -> OutsideContest | None:
    """바깥 AI가 답한 사건만으로 넷이 겨룬다. 셀 답이 없으면 None이다."""
    outside = materials.outside
    if outside is None:
        return None
    events = [
        event
        for event in list_events(materials, period)
        if event.number in outside.picks
        and find_day(event.known_at) > outside.trained_until
    ]
    if not events:
        return None
    rivals = _create_rivals(materials, learned, statuses)
    picks = {
        **_pick_all_rivals(materials, rivals, events),
        OUTSIDE: [outside.picks[event.number] for event in events],
    }
    result = count_contest(materials, events, picks)
    is_behind = result.hits[OUTSIDE] > result.hits[OURS]
    return OutsideContest(
        model=outside.model,
        trained_until=outside.trained_until,
        result=result,
        gap=(
            _measure_picks(materials, period, events, picks[OUTSIDE])
            if is_behind
            else None
        ),
    )


def list_events(materials: Materials, period: Period) -> list[ContestEvent]:
    return list_contest_events(
        materials.graph,
        materials.records.stock_days,
        materials.moves,
        period,
        materials.at,
    )


def choose_events(
    materials: Materials, equal: Graph, events: Sequence[ContestEvent]
) -> list[ContestEvent]:
    """이어진 상장사가 있는 사건 가운데 가장 최근 것들."""
    linked = find_linked_events(materials, equal, events)
    return linked[-materials.parameters.benchmark_event_count :]


def find_linked_events(
    materials: Materials, graph: Graph, events: Sequence[ContestEvent]
) -> list[ContestEvent]:
    """이어진 상장사가 하나라도 있는 사건.

    아무도 이어지지 않은 사건은 모두가 아무거나 고르게 되어 가릴 것이 없다.
    """
    picks = pick_all(materials, graph, events)
    pairs = zip(events, picks, strict=True)
    return [event for event, picked in pairs if picked]


def pick_all(
    materials: Materials, graph: Graph, events: Sequence[ContestEvent]
) -> list[Picks]:
    pick_count = materials.parameters.benchmark_pick_count
    return list(pick_by_score(graph, materials.moves, events, pick_count))


def count_contest(
    materials: Materials,
    events: Sequence[ContestEvent],
    picks: Mapping[str, Sequence[Picks]],
) -> ContestResult:
    pick_count = materials.parameters.benchmark_pick_count
    return ContestResult(
        event_count=len(events),
        pick_count=pick_count,
        hits={
            name: count_hits(
                materials.records.stock_days, events, chosen, pick_count
            )
            for name, chosen in picks.items()
        },
    )


def set_equal_values(parameters: Parameters) -> Parameters:
    """학습하지 않은 값. 모든 관계가 1이고 나머지 넷은 시작값이다."""
    start = Parameters()
    return replace(
        parameters, **{name: getattr(start, name) for name in LEARNED_NAMES}
    )


def create_equal_graph(
    materials: Materials, statuses: Mapping[str, str]
) -> Graph:
    """이겨야 할 상대. 탈락한 종류는 우리 점수와 똑같이 뺀다."""
    equal = set_equal_values(materials.parameters)
    return create_value_graph(materials, equal, statuses)


def create_value_graph(
    materials: Materials, parameters: Parameters, statuses: Mapping[str, str]
) -> Graph:
    """처음부터 이 값을 썼으면 되었을 그래프."""
    graph = create_scale_graph(
        materials.rows,
        materials.supply_lines,
        parameters.supply_strength_scale,
    )
    return create_trial_graph(graph, parameters, statuses, materials.at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_rivals(
    materials: Materials,
    learned: Mapping[str, Any],
    statuses: Mapping[str, str],
) -> dict[str, Graph]:
    parameters = replace(materials.parameters, **learned)
    return {
        EQUAL: create_equal_graph(materials, statuses),
        OURS: create_value_graph(materials, parameters, statuses),
    }


def _pick_all_rivals(
    materials: Materials,
    rivals: Mapping[str, Graph],
    events: Sequence[ContestEvent],
) -> dict[str, Sequence[Picks]]:
    """아무거나 고르는 쪽은 자리를 모두 비워 두고 나중에 몫으로 센다."""
    nothing: list[Picks] = [()] * len(events)
    chosen = {
        name: pick_all(materials, graph, events)
        for name, graph in rivals.items()
    }
    return {RANDOM: nothing, **chosen}


def _measure_picks(
    materials: Materials,
    period: Period,
    events: Sequence[ContestEvent],
    picks: Sequence[Picks],
) -> GapSummary:
    """고른 회사를 관계의 한 종류처럼 7.7로 잰다."""
    finder = _create_pick_finder(materials, events, picks)
    gaps = collect_event_gaps(materials.records, period, finder)
    width = materials.parameters.confidence_width
    return summarize_gaps(gaps.get(OUTSIDE, ()), width)


def _create_pick_finder(
    materials: Materials,
    events: Sequence[ContestEvent],
    picks: Sequence[Picks],
) -> GroupFinder:
    """관계를 묻는 시각은 사건이 있던 날의 앞 장이 끝나기 바로 전이다."""
    days = materials.records.stock_days.days
    chosen: dict[tuple[int, int], set[int]] = {}
    for event, companies in zip(events, picks, strict=True):
        before = find_regular_close(days[event.day - 1]) - 1
        known = {company for company in companies if company >= 0}
        for subject in event.start.subjects:
            chosen.setdefault((subject, before), set()).update(known)

    def find_groups(company: int, at: int) -> Groups:
        found = chosen.get((company, at), set()) - {company}
        return {OUTSIDE: np.array(sorted(found), np.int64)}

    return find_groups
