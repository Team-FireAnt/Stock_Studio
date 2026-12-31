"""사건 하나와 종목들의 연관 점수(명세 8.1) (검증 11, 12, 13, 14, 24).

오를 가능성이 아니라 얼마나 가깝게 이어졌는지다. 길은 가까운 종목 표에서
꺼내고, 테마에서 출발할 때만 그때 찾는다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.graph.near_tables import (
    NearCompany,
    NearPath,
    PathStep,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EventStart:
    """사건이 이어진 회사와 테마의 자리."""

    subjects: tuple[int, ...]
    mentioned: tuple[int, ...] = ()
    themes: tuple[int, ...] = ()


@dataclass(frozen=True)
class RelatedCompany:
    """`reasons`는 길마다 하나다. 그대로 JSON으로 저장한다."""

    company: int
    score: float
    hops: int
    rank: int
    rank_without_subject: int | None
    reasons: tuple[Mapping[str, Any], ...]


def calculate_related(
    graph: Graph,
    view: LiveView,
    start: EventStart,
    traded_values: Mapping[int, float],
) -> list[RelatedCompany]:
    """순위 순서. 점수가 같으면 전날 거래대금이 큰 쪽, 그다음 코드 순서다."""
    parameters = graph.parameters.find(view.at)
    totals = _Totals(graph, view.at)
    for company in start.subjects:
        totals.add_near(company, view.near.find(company))
    # 주인공이 회사가 아닐 때만 테마에서 출발한다
    for theme in () if start.subjects else start.themes:
        totals.add_theme(theme, view.near.find_from_theme(theme))
    for company in start.mentioned:
        totals.add_mention(company, parameters.mentioned_score)
    found = totals.create_results(start.subjects)
    return _rank(graph, found, set(start.subjects), traded_values)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Found:
    company: int
    score: float
    hops: int
    reasons: tuple[Mapping[str, Any], ...]


@dataclass
class _Total:
    """회사 하나로 온 길을 겹치는 중인 값."""

    remain: float = 1.0
    hops: int = 0
    reasons: list[Mapping[str, Any]] = field(default_factory=list)

    def add(
        self, score: float, hops: int, reasons: Iterable[Mapping[str, Any]]
    ) -> None:
        self.remain *= 1.0 - score
        self.hops = min(self.hops or hops, hops)
        self.reasons.extend(reasons)


class _Totals:
    def __init__(self, graph: Graph, at: int) -> None:
        self._graph = graph
        self._at = at
        self._totals: dict[int, _Total] = {}

    def add_near(self, subject: int, found: Sequence[NearCompany]) -> None:
        origin = {"from": self._graph.companies[subject].number}
        for near in found:
            self._add_paths(near, origin)

    def add_theme(self, theme: int, found: Sequence[NearCompany]) -> None:
        origin = {"from_theme": self._graph.themes[theme].number}
        for near in found:
            self._add_paths(near, origin)

    def add_mention(self, company: int, score: float) -> None:
        """이름만 나온 것도 길 하나다. 거기서 다시 출발하지는 않는다."""
        reason = {"value": score, "hops": 1, "role": "mentioned"}
        self._find(company).add(score, 1, [reason])

    def create_results(self, subjects: Sequence[int]) -> list[_Found]:
        """주인공은 다른 길과 상관없이 1점이다."""
        own = [
            _Found(company, 1.0, 0, ({"value": 1.0, "role": "subject"},))
            for company in subjects
        ]
        others = [
            _Found(company, 1.0 - item.remain, item.hops, tuple(item.reasons))
            for company, item in self._totals.items()
            if company not in subjects
        ]
        return [*own, *others]

    def _add_paths(
        self, near: NearCompany, origin: Mapping[str, Any]
    ) -> None:
        reasons = [
            {**origin, **self._format_path(path)} for path in near.paths
        ]
        self._find(near.company).add(near.score, near.hops, reasons)

    def _find(self, company: int) -> _Total:
        return self._totals.setdefault(company, _Total())

    def _format_path(self, path: NearPath) -> dict[str, Any]:
        return {
            "value": round(path.value, _DIGITS),
            "hops": len(path.steps),
            "steps": [self._format_step(step) for step in path.steps],
        }

    def _format_step(self, step: PathStep) -> dict[str, Any]:
        """관계의 종류, 굵기, 그 종류가 합격인지 확인 중인지."""
        kind = self._graph.relation_kinds.find_row(step.kind, self._at)
        formatted = {
            "to": self._graph.companies[step.company].number,
            "kind": kind.name,
            "strength": round(step.strength, _DIGITS),
            "status": kind.status,
        }
        if step.theme == NOTHING:
            return formatted
        return {**formatted, "theme": self._graph.themes[step.theme].number}


_DIGITS = 6


def _rank(
    graph: Graph,
    found: Sequence[_Found],
    subjects: set[int],
    traded_values: Mapping[int, float],
) -> list[RelatedCompany]:
    def find_order(item: _Found) -> tuple[float, float, str]:
        traded_value = traded_values.get(item.company, 0.0)
        code = graph.companies[item.company].code or ""
        return -round(item.score, _DIGITS), -traded_value, code

    ordered = sorted(found, key=find_order)
    others = [item.company for item in ordered if item.company not in subjects]
    other_ranks = {company: rank for rank, company in enumerate(others, 1)}
    return [
        RelatedCompany(
            company=item.company,
            score=item.score,
            hops=item.hops,
            rank=rank,
            rank_without_subject=other_ranks.get(item.company),
            reasons=item.reasons,
        )
        for rank, item in enumerate(ordered, 1)
    ]
