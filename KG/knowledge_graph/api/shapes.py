"""바깥에 주는 모양은 모두 여기에서 만든다 (검증 4).

모름은 `null`, 찾아봤는데 없음은 `[]`다. `/graph`로 시작하는 주소의 칸은
관계 명세 10절의 JSON과 똑같아야 하고(`tests/test_spec_shapes.py`),
`/relations`는 화면 명세 8.2의 모양이다. 바꾸려면 화면 팀과 먼저 정한다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from knowledge_graph.api.graph_reader import (
    GraphAnswer,
    GraphTexts,
    ThemeMoves,
    find_told_event,
)
from knowledge_graph.api.impact_reader import ImpactAnswer
from knowledge_graph.api.movements import CoMovement
from knowledge_graph.api.node_ids import format_node_id
from knowledge_graph.api.signals import Signal
from knowledge_graph.api.texts import LinkText, RelationText
from knowledge_graph.graph.edges import (
    COMPANY,
    ISSUE_EDGE,
    MENTIONED_EDGE,
    NEXT_EDGE,
    PART_OF_EDGE,
    RELATED_EDGE,
    SUBJECT_EDGE,
    THEME_NODE,
    Edge,
    Node,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.node_details import (
    CompanyDetail,
    EventDetail,
    IssueDetail,
    ThemeDetail,
)
from knowledge_graph.graph.relation_lookup import SupplyRow, SupplySnapshot
from knowledge_graph.graph.surrounding_changes import (
    Change,
    ChangeLog,
    NodeVersion,
)
from knowledge_graph.graph.surroundings import find_nodes
from knowledge_graph.kinds import (
    RELATION_KINDS,
    SUPPLY,
    THEME_SOURCE_LABELS,
)
from knowledge_graph.moments import (
    convert_moment,
    count_seconds,
    find_day,
    format_moment,
)
from knowledge_graph.scores.impact import Impact
from knowledge_graph.strategies.backtest import Backtest, UnknownPeriod

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

Shape = dict[str, Any]


def create_error(code: str, message: str) -> Shape:
    """`message`는 화면이 그대로 보여 줄 문장이다."""
    return {"error": {"code": code, "message": message}}


def create_health(is_connected: bool, last_change: int) -> Shape:
    return {"ok": is_connected, "last_change": last_change}


def create_codes(
    graph: Graph, places: Iterable[int] | None
) -> list[str] | None:
    """종목코드 순서. 코드가 없는 해외 회사는 뺀다."""
    if places is None:
        return None
    codes = [graph.companies[place].code for place in places]
    return sorted(code for code in codes if code is not None)


def create_relation_history(
    graph: Graph, code: str, history: Sequence[SupplySnapshot]
) -> Shape:
    """같은 초에 두 번 바뀌었으면 마지막 모습만 준다."""
    rows = {
        count_seconds(snapshot.known_at): {
            "known_at": count_seconds(snapshot.known_at),
            "suppliers": create_codes(graph, snapshot.suppliers),
            "customers": create_codes(graph, snapshot.customers),
        }
        for snapshot in history
    }
    return {"code": code, "relations": list(rows.values())}


def create_theme_members(
    graph: Graph, members: Mapping[int, Sequence[int]] | None
) -> Shape:
    if members is None:
        return {"themes": None}
    themes = [
        {**_create_theme(graph, theme), "codes": create_codes(graph, places)}
        for theme, places in members.items()
    ]
    return {"themes": themes}


def create_company_themes(
    graph: Graph, themes: Sequence[int] | None
) -> Shape:
    if themes is None:
        return {"themes": None}
    return {"themes": [_create_theme(graph, theme) for theme in themes]}


def create_relations(
    graph: Graph,
    code: str,
    rows: Sequence[SupplyRow] | None,
    texts: Mapping[int, RelationText],
    movement: CoMovement | None,
) -> Shape:
    """가운데 회사와 납품으로 이어진 회사. 가운데 회사가 맨 앞이다."""
    center = graph.companies.find_by_code(code)
    if rows is None or center is None:
        return {
            "center": code,
            "nodes": [] if center is None else [_create_node(graph, center)],
            "edges": None,
            "contracts": None,
            "keywords": None,
            "co_movement": None,
        }
    ordered = sorted(rows, key=lambda row: _find_contract_order(row, texts))
    contracts = {
        row.seq: _create_contract(graph, row, texts) for row in ordered
    }
    neighbors = _find_neighbors(center, ordered)
    return {
        "center": code,
        "nodes": [_create_node(graph, place) for place in neighbors],
        "edges": _create_edges(graph, ordered, texts),
        "contracts": list(contracts.values()),
        "keywords": _create_keywords(ordered, contracts, texts),
        "co_movement": _create_co_movement(graph, movement),
    }


def create_graph(graph: Graph, answer: GraphAnswer) -> Shape:
    """그 시각에 없던 것이면 선과 개수가 모두 `null`이다."""
    center = {
        **_create_graph_node(graph, answer.center, answer),
        "detail": _create_detail(graph, answer),
    }
    surroundings = answer.surroundings
    if surroundings is None:
        return _create_unknown(answer.at, center)
    nodes = find_nodes(answer.center, answer.edges)
    return {
        "at": format_moment(answer.at),
        "center": center,
        "nodes": [_create_graph_node(graph, node, answer) for node in nodes],
        "edges": [
            _create_graph_edge(graph, edge, answer) for edge in answer.edges
        ],
        "counts": {
            kind: surroundings.count(kind) for kind in surroundings.edges
        },
    }


def create_unknown_graph(text: str, at: int) -> Shape:
    """우리 목록에 없는 회사나 테마."""
    kind = text.partition(":")[0]
    return _create_unknown(
        at, {"id": text, "type": kind, "name": None, "detail": None}
    )


def create_graph_changes(
    graph: Graph, log: ChangeLog, names: Mapping[int, str]
) -> Shape:
    """가운데 것은 `/graph`처럼 처음 모습의 `nodes`에 넣지 않는다."""
    nodes = [
        _create_node_version(graph, version, names)
        for node, version in log.start.nodes.items()
        if node != log.start.center
    ]
    edges = [
        _create_short_edge(graph, edge) for edge in log.start.edges.values()
    ]
    changes = [_create_change(graph, change, names) for change in log.changes]
    return {"start": {"nodes": nodes, "edges": edges}, "changes": changes}


def create_unknown_changes() -> Shape:
    return {"start": {"nodes": None, "edges": None}, "changes": None}


def create_signal(graph: Graph, signal: Signal) -> Shape:
    """`changed`가 `null`이면 모두 다시 묻는다.

    통째로 다시 지었거나, 자료를 받는 기간이나 규칙이 바뀐 때다.
    """
    if signal.nodes is None:
        return {"changed": None, "no": signal.no}
    changed = sorted(format_node_id(graph, node) for node in signal.nodes)
    return {"changed": changed, "no": signal.no}


def create_impacts(graph: Graph, answer: ImpactAnswer) -> Shape:
    """있었던 일만 적는다. `companies`가 `null`이면 아직 모른다."""
    period = answer.period
    return {
        "id": format_node_id(graph, answer.event),
        "at": format_moment(answer.at),
        "first_day": None if period is None else period.first_day,
        "last_day": None if period is None else period.last_day,
        "companies": (
            None
            if period is None
            else [
                _create_impact(graph, company, impact)
                for company, impact in answer.impacts.items()
            ]
        ),
    }


def create_backtest_notes(backtest: Backtest) -> list[str]:
    """백테스트 결과에 꼭 함께 보여 줄 문장. 알릴 것이 없으면 비어 있다."""
    notes = [
        _format_unknown_period(period) for period in backtest.unknown_periods
    ]
    if backtest.has_summary_only:
        notes.append("본문이 아니라 요약으로 확인한 뉴스가 들어 있습니다.")
    return notes


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 화면에 적는 숫자의 자릿수. 점수를 셈할 때는 자르지 않는다.
_DIGITS = 4
_NEWS, _DISCLOSURE, _CALCULATION = "뉴스", "공시", "계산"
_RELATION_SOURCES = {kind.name: kind.source for kind in RELATION_KINDS}
_DIRECTED_KINDS = {
    NEXT_EDGE,
    *(kind.name for kind in RELATION_KINDS if kind.is_directed),
}
_EVENT_EDGE_LABELS = {
    SUBJECT_EDGE: "주인공",
    MENTIONED_EDGE: "함께 나온 회사",
    NEXT_EDGE: "다음 사건",
    RELATED_EDGE: "연관 종목",
    PART_OF_EDGE: "속한 이슈",
    ISSUE_EDGE: "주인공인 이슈",
}


@dataclass(frozen=True)
class _Evidence:
    """선 하나를 왜 이었는지. 못 읽은 글자는 None이다."""

    label: str | None
    source: str | None
    link: str | None
    since: date | None


def _create_theme(graph: Graph, place: int) -> Shape:
    theme = graph.themes[place]
    return {"id": theme.code, "name": theme.name}


def _create_node(graph: Graph, place: int) -> Shape:
    company = graph.companies[place]
    return {"code": company.code, "name": company.name}


def _find_contract_order(
    row: SupplyRow, texts: Mapping[int, RelationText]
) -> tuple[int, int]:
    """나중에 알려진 계약이 앞이다."""
    text = texts.get(row.seq)
    since = 0 if text is None else text.since.toordinal()
    return -since, -row.relation


def _find_neighbors(center: int, rows: Sequence[SupplyRow]) -> list[int]:
    """가운데 회사 다음에, 가장 최근 계약이 있는 회사부터."""
    others = [
        row.buyer if row.seller == center else row.seller for row in rows
    ]
    return list(dict.fromkeys([center, *others]))


def _create_contract(
    graph: Graph, row: SupplyRow, texts: Mapping[int, RelationText]
) -> Shape:
    text = texts.get(row.seq)
    return {
        "from": graph.companies[row.seller].code,
        "to": graph.companies[row.buyer].code,
        "content": None if text is None else text.label,
        "link": None if text is None else text.link,
        "since": None if text is None else text.since,
    }


def _create_edges(
    graph: Graph, rows: Sequence[SupplyRow], texts: Mapping[int, RelationText]
) -> list[Shape]:
    """파는 회사에서 사는 회사로 가는 선. 한 쌍의 한 방향에 하나다."""
    pairs: dict[tuple[int, int], list[SupplyRow]] = {}
    for row in rows:
        pairs.setdefault((row.seller, row.buyer), []).append(row)
    return [
        _create_edge(graph, contracts, texts) for contracts in pairs.values()
    ]


def _create_edge(
    graph: Graph, rows: Sequence[SupplyRow], texts: Mapping[int, RelationText]
) -> Shape:
    found = [texts[row.seq] for row in rows if row.seq in texts]
    latest = found[0] if found else None
    return {
        "from": graph.companies[rows[0].seller].code,
        "to": graph.companies[rows[0].buyer].code,
        "kind": "supplies",
        "label": _format_edge_label(found),
        "source": None if latest is None else _RELATION_SOURCES[SUPPLY],
        "link": None if latest is None else latest.link,
        "since": min((text.since for text in found), default=None),
    }


def _format_edge_label(texts: Sequence[RelationText]) -> str | None:
    """가장 최근 계약의 내용. 더 있으면 몇 건 더 있는지 적는다."""
    if not texts:
        return None
    label = texts[0].label or "내용이 적혀 있지 않은 계약"
    others = len(texts) - 1
    return f"{label} 외 {others}건" if others else label


def _create_keywords(
    rows: Sequence[SupplyRow],
    contracts: Mapping[int, Shape],
    texts: Mapping[int, RelationText],
) -> list[Shape] | None:
    """공시의 말마다 그 말이 적힌 계약. 글자를 못 읽었으면 모름이다."""
    if rows and not texts:
        return None
    groups: dict[str, list[Shape]] = {}
    for row in rows:
        for word in texts[row.seq].words if row.seq in texts else ():
            groups.setdefault(word, []).append(contracts[row.seq])
    ordered = sorted(groups.items(), key=lambda item: -len(item[1]))
    return [{"name": name, "contracts": items} for name, items in ordered]


def _create_co_movement(
    graph: Graph, movement: CoMovement | None
) -> Shape | None:
    if movement is None:
        return None
    pairs = [
        {
            "from": graph.companies[seller].code,
            "to": graph.companies[buyer].code,
            "score": record.score,
            "hit_days": record.hit_days,
            "miss_days": record.miss_days,
        }
        for (seller, buyer), record in movement.records.items()
    ]
    return {
        "started_on": movement.started_on,
        "window_days": movement.window_days,
        "threshold": movement.threshold,
        "pairs": pairs,
    }


def _create_graph_node(
    graph: Graph, node: Node, answer: GraphAnswer
) -> Shape:
    row = answer.versions.get(node)
    return _create_named_node(graph, node, row, answer.texts.names)


def _create_named_node(
    graph: Graph, node: Node, row: int | None, names: Mapping[int, str]
) -> Shape:
    """회사와 테마의 이름은 메모리에, 사건과 이슈의 이름은 DB에 있다."""
    if node.type == COMPANY:
        name = graph.companies[node.number].name
    elif node.type == THEME_NODE:
        name = graph.themes[node.number].name
    else:
        name = None if row is None else names.get(row)
    return {
        "id": format_node_id(graph, node),
        "type": node.type,
        "name": name,
    }


def _create_detail(graph: Graph, answer: GraphAnswer) -> Shape | None:
    detail = answer.detail
    if isinstance(detail, CompanyDetail):
        return {
            "code": graph.companies[answer.center.number].code,
            "recent_event_count": detail.recent_event_count,
        }
    if isinstance(detail, IssueDetail):
        return {
            "started_on": find_day(detail.started_at),
            "last_news_at": format_moment(detail.last_news_at),
            "articles_by_day": [
                {"day": day, "count": count}
                for day, count in detail.articles_by_day.items()
            ],
        }
    if isinstance(detail, EventDetail):
        return _create_event_detail(detail, answer.texts)
    if isinstance(detail, ThemeDetail):
        return _create_theme_detail(detail, answer.theme_moves)
    return None


def _create_event_detail(detail: EventDetail, texts: GraphTexts) -> Shape:
    state = detail.state
    ratio = detail.usual_ratio
    sources = [
        _create_source(texts.sources[row])
        for row in detail.source_rows
        if row in texts.sources
    ]
    is_unread = bool(detail.source_rows) and not texts.sources
    return {
        "kind": detail.kind,
        "stage": state.stage,
        "checked": state.is_checked,
        "checked_by": state.checked_by,
        "known_at": format_moment(detail.known_at),
        "article_count": detail.article_count,
        "usual_ratio": None if ratio is None else round(ratio, _DIGITS),
        "sources": None if is_unread else sources,
    }


def _create_source(text: LinkText) -> Shape:
    return {
        "type": "기사" if text.is_article else "공시",
        "title": text.title,
        "press": text.press,
        "link": text.link,
        "time": format_moment(text.published_at),
    }


def _create_theme_detail(
    detail: ThemeDetail, moves: ThemeMoves | None
) -> Shape:
    """등락률은 그 시각에 이미 끝난 마지막 거래일의 것이다."""
    return {
        "average_change": (
            None if moves is None else round(moves.average_change, _DIGITS)
        ),
        "risen_percent": (
            None if moves is None else round(moves.risen_percent, _DIGITS)
        ),
        "source": THEME_SOURCE_LABELS.get(detail.source, detail.source),
    }


def _create_unknown(at: int, center: Shape) -> Shape:
    return {
        "at": format_moment(at),
        "center": center,
        "nodes": None,
        "edges": None,
        "counts": None,
    }


def _create_graph_edge(
    graph: Graph, edge: Edge, answer: GraphAnswer
) -> Shape:
    evidence = (
        _find_relation_evidence(graph, edge, answer.texts)
        if edge.relation_rows
        else _find_event_evidence(edge, answer)
    )
    return {
        "from": format_node_id(graph, edge.start),
        "to": format_node_id(graph, edge.end),
        "kind": edge.kind,
        "directed": edge.kind in _DIRECTED_KINDS,
        "label": evidence.label,
        "strength": _round_strength(edge.strength),
        "source": evidence.source,
        "link": evidence.link,
        "since": evidence.since,
    }


def _find_relation_evidence(
    graph: Graph, edge: Edge, texts: GraphTexts
) -> "_Evidence":
    """관계의 줄에서. 계약이 여럿이면 가장 최근 것을 적는다."""
    rows = [row for row in edge.relation_rows if row in texts.relations]
    found = sorted(
        (texts.relations[row] for row in rows),
        key=lambda text: text.since,
        reverse=True,
    )
    source = _RELATION_SOURCES.get(edge.kind)
    if edge.end.type == THEME_NODE:
        site = graph.themes[edge.end.number].source
        source = THEME_SOURCE_LABELS.get(site, site)
    return _Evidence(
        label=(
            _format_customers(graph, edge.shared)
            if edge.shared
            else _format_edge_label(found)
        ),
        source=source,
        link=found[0].link if found else None,
        since=min((text.since for text in found), default=None),
    )


def _format_customers(graph: Graph, customers: Sequence[Node]) -> str:
    name = graph.companies[customers[0].number].name
    others = len(customers) - 1
    return f"같은 고객사 {name}" + (f" 외 {others}곳" if others else "")


def _find_event_evidence(edge: Edge, answer: GraphAnswer) -> "_Evidence":
    """사건에 붙은 글에서. 가장 먼저 나온 글을 적는다."""
    links = answer.texts.links
    found = [links[row] for row in edge.link_rows if row in links]
    first = min(found, key=lambda text: text.published_at, default=None)
    return _Evidence(
        label=_EVENT_EDGE_LABELS[edge.kind],
        source=_find_event_source(edge, first, answer),
        link=None if first is None else first.link,
        since=None if edge.known_at is None else find_day(edge.known_at),
    )


def _find_event_source(
    edge: Edge, first: LinkText | None, answer: GraphAnswer
) -> str | None:
    """점수는 계산한 것이고, 나머지는 처음 나온 글이 기사인지 공시인지다."""
    if edge.kind == RELATED_EDGE:
        return _CALCULATION
    if edge.kind in (NEXT_EDGE, PART_OF_EDGE):
        is_article = answer.news_first.get(find_told_event(edge))
    else:
        is_article = None if first is None else first.is_article
    if is_article is None:
        return None
    return _NEWS if is_article else _DISCLOSURE


def _round_strength(strength: float | None) -> float | None:
    return None if strength is None else round(strength, _DIGITS)


def _create_node_version(
    graph: Graph, version: NodeVersion, names: Mapping[int, str]
) -> Shape:
    """사건이면 단계도 적는다."""
    node = _create_named_node(graph, version.node, version.row, names)
    if version.stage is None:
        return node
    return {**node, "stage": version.stage}


def _create_short_edge(graph: Graph, edge: Edge) -> Shape:
    return {
        "from": format_node_id(graph, edge.start),
        "to": format_node_id(graph, edge.end),
        "kind": edge.kind,
        "strength": _round_strength(edge.strength),
    }


def _create_change(
    graph: Graph, change: Change, names: Mapping[int, str]
) -> Shape:
    shape: Shape = {
        "no": change.no,
        "at": format_moment(change.at),
        "do": change.action,
    }
    if change.node is not None:
        shape["node"] = _create_node_version(graph, change.node, names)
    if change.edge is not None:
        shape["edge"] = _create_short_edge(graph, change.edge)
    return shape


def _create_impact(
    graph: Graph, company: int, impact: Impact | None
) -> Shape:
    node = Node(COMPANY, company)
    return {
        "id": format_node_id(graph, node),
        "name": graph.companies[company].name,
        "change": None if impact is None else round(impact.change, 2),
        "market_change": (
            None if impact is None else round(impact.market_change, 2)
        ),
        "excess": None if impact is None else round(impact.excess, 2),
    }


def _format_unknown_period(period: UnknownPeriod) -> str:
    first, last = (
        format(convert_moment(moment), "%Y-%m-%d %H:%M")
        for moment in (period.starts_at, period.ends_at)
    )
    return (
        f"{first}부터 {last}까지는 {period.data} 자료가 없어 "
        "그 조건을 '모름'으로 두었습니다."
    )
