"""`/graph`에 답할 것을 모은다(명세 10.2) (검증 1, 2, 4, 10, 25).

메모리에서 찾는 것을 먼저 다 끝내고 나서 글자와 주가를 읽는다. 읽는 동안
그래프가 바뀌어도 반쯤 바뀐 모습이 나가지 않는다. DB나 ClickHouse가 답하지
않으면 그 칸만 "모름"이 된다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

import numpy as np

from knowledge_graph.api.price_book import PriceBook
from knowledge_graph.api.texts import LinkText, RelationText, TextReader
from knowledge_graph.graph.edges import (
    EVENT,
    ISSUE,
    NEXT_EDGE,
    PART_OF_EDGE,
    Edge,
    Node,
    Surroundings,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.node_details import (
    Detail,
    EventDetail,
    ThemeDetail,
    find_detail,
)
from knowledge_graph.graph.surroundings import (
    choose_edges,
    find_current_node,
    find_nodes,
    find_surroundings,
    find_versions,
    is_node_known,
)
from knowledge_graph.moments import DAY, find_day
from knowledge_graph.parameters import Parameters
from knowledge_graph.scores.impact import is_day_usable

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GraphQuestion:
    """`kind`나 `limit`이 있으면 "더 보기"다. 옛 사건까지 준다."""

    center: Node
    at: int
    kind: str | None = None
    limit: int | None = None


@dataclass(frozen=True)
class ThemeMoves:
    """`day`는 등락률을 셈한 거래일이다. 둘 다 %다."""

    day: date
    average_change: float
    risen_percent: float


@dataclass(frozen=True)
class GraphTexts:
    """DB에서 줄의 번호(seq)로 읽은 글자. 못 읽었으면 비어 있다."""

    names: Mapping[int, str] = field(default_factory=dict)
    relations: Mapping[int, RelationText] = field(default_factory=dict)
    links: Mapping[int, LinkText] = field(default_factory=dict)
    sources: Mapping[int, LinkText] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphAnswer:
    """`surroundings`가 None이면 그 시각에는 없던 것이다.

    `versions`는 사건과 이슈마다 그때의 이름이 적힌 줄의 번호(seq)다.
    `news_first`는 사건마다 처음 나온 글이 기사였는지다. 공시면 거짓이다.
    """

    center: Node
    at: int
    surroundings: Surroundings | None = None
    edges: Sequence[Edge] = ()
    versions: Mapping[Node, int] = field(default_factory=dict)
    news_first: Mapping[int, bool] = field(default_factory=dict)
    detail: Detail | None = None
    theme_moves: ThemeMoves | None = None
    texts: GraphTexts = field(default_factory=GraphTexts)


async def read_graph_answer(
    graph: Graph, texts: TextReader, prices: PriceBook, question: GraphQuestion
) -> GraphAnswer:
    answer = _find_answer(graph, question)
    if answer.surroundings is None:
        return answer
    return replace(
        answer,
        theme_moves=await _read_theme_moves(graph, prices, answer),
        texts=GraphTexts(
            names=await texts.read_names(list(answer.versions.values())),
            relations=await texts.read_relations(
                _gather(edge.relation_rows for edge in answer.edges)
            ),
            links=await texts.read_links(
                _gather(edge.link_rows for edge in answer.edges)
            ),
            sources=await texts.read_sources(_find_source_rows(answer)),
        ),
    )


def find_told_event(edge: Edge) -> int:
    """그 선을 알려 준 사건. 차례를 이은 선이면 뒤의 사건이다."""
    return edge.end.number if edge.kind == NEXT_EDGE else edge.start.number


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 쉬는 날이 이어져도 마지막 거래일이 들어올 만큼
_THEME_PRICE_DAYS = 14


def _find_answer(graph: Graph, question: GraphQuestion) -> GraphAnswer:
    """메모리에서만 찾는다. 합친 사건이면 남은 사건으로 답한다."""
    at = question.at
    center = find_current_node(graph, question.center, at)
    if not is_node_known(graph, center, at):
        return GraphAnswer(center, at)
    surroundings = find_surroundings(graph, center, at)
    edges = _choose_edges(graph, surroundings, question)
    return GraphAnswer(
        center=center,
        at=at,
        surroundings=surroundings,
        edges=edges,
        versions=find_versions(graph, [center, *find_nodes(center, edges)], at),
        news_first=_find_news_first(graph, edges, at),
        detail=find_detail(graph, center, at),
    )


def _choose_edges(
    graph: Graph, surroundings: Surroundings, question: GraphQuestion
) -> list[Edge]:
    """처음에는 최근의 큰 소식만, "더 보기"면 옛것과 작은 것까지 준다."""
    parameters = graph.parameters.find(question.at)
    edges = surroundings.edges
    if question.kind is not None:
        edges = {question.kind: edges.get(question.kind, ())}
    elif question.limit is None:
        return _choose_first_edges(surroundings, parameters, question.at)
    limit = question.limit or parameters.screen_per_kind
    return choose_edges(replace(surroundings, edges=edges), limit)


def _choose_first_edges(
    surroundings: Surroundings, parameters: Parameters, at: int
) -> list[Edge]:
    """회사와 테마의 소식은 개수가 아니라 점수로 자른다. 나머지는 개수다."""
    oldest = at - parameters.recent_event_days * DAY
    recent = {
        kind: tuple(
            edge
            for edge in items
            if not _is_old_story(edge, surroundings.center, oldest)
        )
        for kind, items in surroundings.edges.items()
    }
    others = {
        kind: tuple(edge for edge in items if edge.news_score is None)
        for kind, items in recent.items()
    }
    big_news = [
        edge
        for items in recent.values()
        for edge in items
        if edge.news_score is not None
        and edge.news_score >= parameters.news_min_score
    ]
    limit = parameters.screen_per_kind
    return [
        *choose_edges(replace(surroundings, edges=others), limit),
        *big_news,
    ]


def _is_old_story(edge: Edge, center: Node, oldest: int) -> bool:
    """둘레에 있는 옛 사건인지. 회사와 테마에서는 이슈도 사건처럼 본다.

    가운데가 옛 사건이어도 그 주인공과 속한 이슈는 남겨야 그림이 비지 않는다.
    """
    is_story = center.type in (EVENT, ISSUE)
    hidden = (EVENT,) if is_story else (EVENT, ISSUE)
    return (
        edge.latest_at is not None
        and edge.latest_at < oldest
        and any(
            node.type in hidden
            for node in (edge.start, edge.end)
            if node != center
        )
    )


def _find_news_first(
    graph: Graph, edges: Iterable[Edge], at: int
) -> dict[int, bool]:
    """사건끼리, 사건과 이슈를 이은 선에는 글이 따로 적혀 있지 않다."""
    sources = graph.event_sources
    found = {}
    for edge in edges:
        if edge.kind not in (NEXT_EDGE, PART_OF_EDGE):
            continue
        event = find_told_event(edge)
        rows = sources.find_rows("event", event, at)
        if len(rows):
            first = rows[np.argmin(sources["published_at"][rows])]
            found[event] = bool(sources["is_article"][first])
    return found


async def _read_theme_moves(
    graph: Graph, prices: PriceBook, answer: GraphAnswer
) -> ThemeMoves | None:
    """그 시각에 이미 끝난 마지막 거래일의 단순 평균(명세 7.4)."""
    detail, at = answer.detail, answer.at
    if not isinstance(detail, ThemeDetail) or not detail.members:
        return None
    parameters = graph.parameters.find(at)
    today = find_day(at)
    first = today - timedelta(days=_THEME_PRICE_DAYS)
    moves = await prices.read_moves(
        graph, first, today, parameters.price_refresh_seconds
    )
    usable = [
        i
        for i, day in enumerate(() if moves is None else moves.days)
        if is_day_usable(day, at, parameters.daily_work_hour)
    ]
    if moves is None or not usable:
        return None
    changes = moves.changes[usable[-1], list(detail.members)]
    return _average_changes(moves.days[usable[-1]], changes)


def _average_changes(day: date, changes: np.ndarray) -> ThemeMoves | None:
    """거래되지 않은 회사는 빼고 셈한다. 모두 모르면 None."""
    known = changes[~np.isnan(changes)]
    if not len(known):
        return None
    risen_percent = float((known > 0).mean() * 100)
    return ThemeMoves(day, float(known.mean()), risen_percent)


def _gather(groups: Iterable[Sequence[int]]) -> list[int]:
    return sorted({row for rows in groups for row in rows})


def _find_source_rows(answer: GraphAnswer) -> Sequence[int]:
    detail = answer.detail
    return detail.source_rows if isinstance(detail, EventDetail) else ()
