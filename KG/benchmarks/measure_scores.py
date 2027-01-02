"""뉴스 하나의 연관 점수를 셈하는 시간 (검증 14, 20).

미리 찾아 둔 방식은 관계가 바뀔 때 가까운 종목 표를 고쳐 두고 뉴스가 오면
꺼내 쓴다. 뉴스마다 찾는 방식은 선만 고쳐 두고 뉴스가 오면 길을 찾는다. 같은
자료로 둘을 견주고, 답이 같은지도 본다.
"""

from dataclasses import dataclass

import numpy as np
from measure_answers import find_busiest_company
from timing import METHOD, SCORE, Pace, Timing, time_call

from knowledge_graph.graph.follower import LoadedGraph
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.scores.relatedness import (
    EventStart,
    RelatedCompany,
    calculate_related,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MethodComparison:
    """`different_count`는 두 방식의 답이 다른 회사 수다."""

    timings: tuple[Timing, ...]
    company_count: int
    different_count: int


def measure_scores(
    loaded: LoadedGraph, random: np.random.Generator, pace: Pace
) -> list[Timing]:
    """짓는 프로그램의 방식. 테마에서 출발하는 것은 표가 없어 그때 찾는다."""
    graph = loaded.graph
    view = create_prepared_view(graph, loaded.view.at)
    companies = random.integers(0, len(graph.companies), _COUNT).tolist()
    busiest = find_busiest_company(graph, view.at)
    themes = range(len(graph.themes))
    choices = {
        "아무 회사의 뉴스": [EventStart((place,)) for place in companies],
        "선이 가장 많은 회사의 뉴스": [EventStart((busiest,))] * _COUNT,
        "주인공이 테마인 뉴스": [EventStart((), (), (i,)) for i in themes],
    }
    values = _create_traded_values(graph, random)

    def calculate(start: EventStart) -> list[RelatedCompany]:
        return calculate_related(graph, view, start, values)

    return [
        Timing(SCORE, name, pace.time_each(calculate, starts))
        for name, starts in choices.items()
    ]


def compare_scores(
    loaded: LoadedGraph, random: np.random.Generator
) -> MethodComparison:
    """모든 회사를 한 번씩 주인공으로 놓고 두 방식으로 셈한다."""
    graph, count = loaded.graph, len(loaded.graph.companies)
    ready = create_prepared_view(graph, loaded.view.at)
    searching = create_searching_view(graph, loaded.view.at)
    values = _create_traded_values(graph, random)
    prepared, searched, different_count = [], [], 0
    for company in random.permutation(count).tolist():
        start = EventStart((company,), ((company + 1) % count,))
        answers: list[list[RelatedCompany]] = []
        for view, times in ((ready, prepared), (searching, searched)):
            elapsed, answer = time_call(
                calculate_related, graph, view, start, values
            )
            times.append(elapsed)
            answers.append(answer)
        different_count += answers[0] != answers[1]
    timings = (
        Timing(METHOD, "뉴스 하나의 점수 계산, 미리 찾아 둠", prepared),
        Timing(METHOD, "뉴스 하나의 점수 계산, 뉴스마다 찾음", searched),
    )
    return MethodComparison(timings, count, different_count)


def create_prepared_view(graph: Graph, at: int) -> LiveView:
    """모든 회사의 가까운 종목 표까지 만들어 둔 것."""
    view = LiveView(graph, at)
    view.prepare_all()
    return view


def create_searching_view(graph: Graph, at: int) -> LiveView:
    """선만 만들어 두고 가까운 종목 표는 비워 둔 것."""
    view = LiveView(graph, at)
    view.lines.prepare(np.arange(len(graph.companies)))
    return view


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_COUNT = 2_000


def _create_traded_values(
    graph: Graph, random: np.random.Generator
) -> dict[int, float]:
    """점수가 같을 때 순위를 가르는 전날 거래대금."""
    return dict(enumerate(random.lognormal(20, 2, len(graph.companies))))
