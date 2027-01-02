"""DB 없이, 재는 데 쓰는 것을 통째로 만든다. 모두 지어낸 것이다."""

from collections.abc import Mapping, Sequence
from dataclasses import astuple, dataclass, fields, replace
from datetime import date
from types import MappingProxyType
from typing import Any

import numpy as np
from made_graph import MadeLine, create_graph, create_rows

from knowledge_graph.graph.graph import MENTIONED, NOTHING, SUBJECT, Graph
from knowledge_graph.graph.kind_history import KindRow
from knowledge_graph.measuring.day_closes import DayCloses
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.news_days import NewsDays
from knowledge_graph.measuring.outside_answers import OutsidePicks
from knowledge_graph.measuring.relation_gap import Records
from knowledge_graph.measuring.stock_days import StockDays
from knowledge_graph.measuring.supply_scale import SupplyLine
from knowledge_graph.moments import HOUR
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.market_moves import MarketMoves
from knowledge_graph.storage.graph_rows import GraphRows, TableRows
from knowledge_graph.trading_calendar import find_day_close, find_regular_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

FIRST_LINE = 10_001


@dataclass(frozen=True)
class MadeEvent:
    """`known_at`에 처음 안 사건. 회사와 테마는 자리로 적는다."""

    known_at: int
    subjects: tuple[int, ...] = ()
    mentioned: tuple[int, ...] = ()
    themes: tuple[int, ...] = ()


def parse_moves(rows: Sequence[str]) -> np.ndarray:
    """날마다 한 줄. 1이면 크게 움직인 것, ?면 모름이다."""
    values = {"0": 0.0, "1": 1.0, "?": np.nan}
    return np.array([[values[letter] for letter in row] for row in rows])


def create_made_news(
    days: Sequence[date],
    has_disclosed: np.ndarray,
    has_news: np.ndarray | None = None,
) -> NewsDays:
    """`has_news`를 빼면 공시를 낸 날에만 소식이 있던 것이다.

    모두 저녁에도 거래할 수 있고, 공시는 정규장이 끝나기 1시간 전에 냈다.
    """
    closes = create_made_closes(days, np.ones(has_disclosed.shape, bool))
    return NewsDays(
        closes,
        has_disclosed,
        has_disclosed if has_news is None else has_news,
        {
            (day, company): int(closes.regular[day]) - HOUR
            for day, company in np.argwhere(has_disclosed).tolist()
        },
    )


def create_made_closes(
    days: Sequence[date], has_evening: np.ndarray
) -> DayCloses:
    return DayCloses(
        regular=np.array([find_regular_close(day) for day in days]),
        latest=np.array([find_day_close(day) for day in days]),
        has_evening=has_evening,
        is_unclear=np.zeros(len(days), bool),
    )


def create_materials(
    days: Sequence[date],
    big_moves: np.ndarray,
    lines: Sequence[MadeLine],
    events: Sequence[MadeEvent] = (),
    *,
    has_disclosed: np.ndarray | None = None,
    traded_values: np.ndarray | None = None,
    supply_lines: Mapping[int, SupplyLine] = MappingProxyType({}),
    parameters: Parameters = Parameters(),
    outside: OutsidePicks | None = None,
) -> Materials:
    """모든 회사가 한 묶음이다. 공시를 주지 않으면 아무도 내지 않은 것이다."""
    shape = big_moves.shape
    if has_disclosed is None:
        has_disclosed = np.zeros(shape, bool)
    if traded_values is None:
        traded_values = np.ones(shape)
    rows = create_study_rows(lines, events, company_count=shape[1])
    graph = Graph()
    graph.load(rows)
    records = Records(
        graph=graph,
        stock_days=StockDays(
            tuple(days), big_moves, np.zeros(shape, np.int32)
        ),
        news_days=create_made_news(days, has_disclosed),
    )
    return Materials(
        records=records,
        old_records=replace(records, is_old_rule=True),
        moves=MarketMoves(tuple(days), big_moves, big_moves, traded_values),
        rows=rows,
        supply_lines=supply_lines,
        parameters=parameters,
        at=find_day_close(days[-1]),
        is_made_up=True,
        outside=outside,
    )


def create_study_rows(
    lines: Sequence[MadeLine], events: Sequence[MadeEvent], company_count: int
) -> GraphRows:
    """관계의 seq는 `FIRST_LINE`부터, 사건의 번호는 1부터다."""
    made = create_graph((), company_count)
    kinds = [
        made.relation_kinds.find_row(place, 0)
        for place in range(len(made.relation_kinds))
    ]
    relations = create_rows(lines, FIRST_LINE)
    first = relations.last_change
    tables = {
        **relations.tables,
        "companies": _list_fields(made.companies.nodes),
        "themes": _list_fields(made.themes.nodes),
        "relation_kinds": _list_fields(kinds),
        "event_kinds": _list_fields([KindRow(1, 1, "시험", "확정", 0)]),
        **_create_event_tables(events, first),
    }
    return GraphRows(first + 2 * len(events), tables)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _list_fields(items: Sequence[Any]) -> TableRows:
    names = tuple(item.name for item in fields(items[0]))
    return TableRows(names, [astuple(item) for item in items])


def _create_event_tables(
    events: Sequence[MadeEvent], first_seq: int
) -> dict[str, TableRows]:
    if not events:
        return {}
    states = [
        _create_state(i + 1, first_seq + 2 * i, event.known_at)
        for i, event in enumerate(events)
    ]
    links = [
        _create_link(i + 1, first_seq + 2 * i + 1, event.known_at, *link)
        for i, event in enumerate(events)
        for link in _list_links(event)
    ]
    return {
        "events": _list_records(states),
        "event_links": _list_records(links),
    }


def _list_records(records: Sequence[Mapping[str, Any]]) -> TableRows:
    names = tuple(records[0])
    return TableRows(names, [tuple(record.values()) for record in records])


def _create_state(event: int, seq: int, known_at: int) -> dict[str, Any]:
    return {
        "seq": seq,
        "event": event,
        "known_at": known_at,
        "kind": 1,
        "stage": 0,
        "is_checked": True,
        "checked_by": 0,
        "is_active": True,
        "merged_into": NOTHING,
        "is_live": True,
        "is_unsure": False,
    }


def _list_links(event: MadeEvent) -> list[tuple[int, int, int]]:
    """(회사, 테마, 역할). 표에는 번호로 적혀 있어 자리에 맞춰 바꾼다."""
    return [
        *((company + 1, NOTHING, SUBJECT) for company in event.subjects),
        *((company + 1, NOTHING, MENTIONED) for company in event.mentioned),
        *((NOTHING, theme + 1_001, SUBJECT) for theme in event.themes),
    ]


def _create_link(
    event: int, seq: int, known_at: int, company: int, theme: int, role: int
) -> dict[str, Any]:
    return {
        "seq": seq,
        "event": event,
        "known_at": known_at,
        "company": company,
        "theme": theme,
        "role": role,
        "source": event,
        "is_article": True,
        "published_at": known_at,
        "site": 2,
        "is_active": True,
    }
