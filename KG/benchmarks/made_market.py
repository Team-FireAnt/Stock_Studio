"""지금의 100배로 지어낸 자료. DB에서 읽은 것과 모양이 같다 (검증 20).

회사, 계약, 뉴스는 모두 지어낸 것이다. 씨앗이 같으면 늘 같은 자료가 나온다.
크기와 비율을 이렇게 정한 까닭은 README.md에 있다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import date

import numpy as np
from made_companies import (
    FIRST_COMPANY,
    FIRST_THEME,
    CompanyPool,
    create_company_rows,
    create_theme_rows,
)
from made_events import EventMaker, EventSize, MadeEvents, create_scores
from made_relations import (
    Columns,
    RelationMaker,
    RelationSize,
    merge_kinds,
)

from knowledge_graph.graph.coverage import (
    DISCLOSURE,
    NEWS,
    OWNERSHIP_DATA,
    PRICE,
    THEME_DATA,
)
from knowledge_graph.kinds import EVENT_KINDS, KIND_CHECKING, RELATION_KINDS
from knowledge_graph.moments import (
    DAY,
    FOREVER,
    HOUR,
    find_day_start,
    parse_moment,
)
from knowledge_graph.parameters import START_VALUES_BEGIN, Parameters
from knowledge_graph.storage.graph_rows import GraphRows, TableRows
from knowledge_graph.storage.kind_rows import KIND_CONFIRMED

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 재는 시각. 진짜 시계를 보지 않아야 늘 같은 자료가 나온다.
MARKET_NOW = parse_moment("2026-12-29T18:00:00+09:00")
FIRST_RELATION_KIND = 101
FIRST_EVENT_KIND = 201

# DB에서 읽을 때와 같은 칸, 같은 순서
TABLE_COLUMNS = {
    "relations": (
        "seq",
        "relation",
        "known_at",
        "kind",
        "from_company",
        "to_company",
        "to_theme",
        "starts_at",
        "ends_at",
        "is_active",
        "strength",
        "strength_back",
    ),
    "events": (
        "seq",
        "event",
        "known_at",
        "kind",
        "stage",
        "is_checked",
        "checked_by",
        "is_active",
        "merged_into",
        "is_live",
        "is_unsure",
    ),
    "event_sources": (
        "seq",
        "event",
        "known_at",
        "source",
        "origin",
        "is_article",
        "published_at",
        "site",
        "is_active",
    ),
    "event_links": (
        "seq",
        "event",
        "known_at",
        "company",
        "theme",
        "role",
        "source",
        "is_article",
        "published_at",
        "site",
        "is_active",
    ),
    "issues": ("seq", "issue", "known_at", "event", "order", "is_active"),
    "event_scores": (
        "seq",
        "event",
        "known_at",
        "company",
        "score",
        "rank",
        "rank_without_subject",
        "hops",
    ),
}


@dataclass(frozen=True)
class MarketSize:
    companies: int = 2_700
    stopped_companies: int = 119
    relations: RelationSize = field(default_factory=RelationSize)
    events: EventSize = field(default_factory=EventSize)


@dataclass(frozen=True)
class Market:
    rows: GraphRows
    pool: CompanyPool
    now: int


def create_market(
    seed: int = 20261229, size: MarketSize | None = None
) -> Market:
    size = size or MarketSize()
    random = np.random.default_rng(seed)
    pool = CompanyPool(random, size.companies)
    maker = RelationMaker(random, pool, size.relations, MARKET_NOW)
    made = maker.create()
    events = EventMaker(random, pool, MARKET_NOW).create(
        made[RELATION_KINDS[0].name],
        size.events.news,
        size.relations.themes,
    )
    scores = create_scores(random, events.score_batches, size.companies)
    relations = merge_kinds(made, [kind.name for kind in RELATION_KINDS])
    tables = {
        **_create_small_tables(random, size),
        **_create_big_tables(relations, events, scores),
    }
    last_change = max(
        int(table.rows[-1][table.names.index("seq")])
        for table in tables.values()
        if "seq" in table.names
    )
    return Market(GraphRows(last_change, tables), pool, MARKET_NOW)


def create_table(columns: Columns, names: Sequence[str]) -> TableRows:
    """배열을 DB에서 받은 것처럼 줄마다 파이썬 값의 묶음으로 바꾼다."""
    values = (columns[name].tolist() for name in names)
    return TableRows(tuple(names), list(zip(*values, strict=True)))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 줄이 적은 표가 쓰는 번호보다 뒤
_FIRST_SEQ = 20_001
_FIRST_COVERAGE = 5_001
_FIRST_GAP = 10_001
_START = START_VALUES_BEGIN


def _create_small_tables(
    random: np.random.Generator, size: MarketSize
) -> dict[str, TableRows]:
    parameters = asdict(Parameters())
    return {
        "companies": create_company_rows(size.companies),
        "themes": create_theme_rows(size.relations.themes),
        "methods": TableRows(("method_no", "starts_at"), [(1, _START)]),
        "parameters": TableRows(
            ("seq", "name", "value", "starts_at"),
            [
                (i, item.name, parameters[item.name], _START)
                for i, item in enumerate(fields(Parameters), 1)
            ],
        ),
        "relation_kinds": TableRows(
            ("number", "seq", "name", "status", "gap", "starts_at"),
            [
                (number, number, kind.name, KIND_CHECKING, None, _START)
                for number, kind in enumerate(
                    RELATION_KINDS, FIRST_RELATION_KIND
                )
            ],
        ),
        "event_kinds": TableRows(
            ("number", "seq", "name", "status", "merged_into", "starts_at"),
            [
                (number, number, kind.name, KIND_CONFIRMED, -1, _START)
                for number, kind in enumerate(EVENT_KINDS, FIRST_EVENT_KIND)
            ],
        ),
        "coverage": _create_coverage(random, size.companies),
        "trading_gaps": _create_gaps(random, size),
    }


def _create_coverage(
    random: np.random.Generator, company_count: int
) -> TableRows:
    """자료마다 하나와, 회사마다 네이버 과거 기사를 받은 기간 하나."""
    news_day = date(2026, 1, 1)
    starts = [
        (DISCLOSURE, "dart", date(2015, 1, 1)),
        (OWNERSHIP_DATA, "dart", date(2015, 1, 1)),
        (PRICE, "ls", date(2015, 1, 1)),
        (THEME_DATA, "ls", date(2015, 1, 1)),
        (NEWS, "ls", news_day),
    ]
    general = [
        (None, data, source, find_day_start(day), True)
        for data, source, day in starts
    ]
    days = random.integers(30, 2_000, company_count).tolist()
    own = [
        (FIRST_COMPANY + i, NEWS, "naver", first, False)
        for i, first in enumerate(
            find_day_start(news_day) - day * DAY for day in days
        )
    ]
    names = (
        "number",
        "seq",
        "known_at",
        "company",
        "theme",
        "data",
        "source",
        "starts_at",
        "ends_at",
        "is_complete",
    )
    rows = [
        (seq, seq, start, company, None, data, source, start, FOREVER, full)
        for seq, (company, data, source, start, full) in enumerate(
            (*general, *own), _FIRST_COVERAGE
        )
    ]
    return TableRows(names, rows)


def _create_gaps(random: np.random.Generator, size: MarketSize) -> TableRows:
    """지금 멈춰 있는 회사들. 멈춘 날은 지난 두 해 가운데 하루다."""
    companies = np.sort(
        random.choice(size.companies, size.stopped_companies, replace=False)
    )
    days = np.sort(random.integers(1, 700, len(companies)))[::-1]
    names = (
        "number",
        "seq",
        "known_at",
        "company",
        "stopped_at",
        "resumed_at",
    )
    rows = [
        (seq, seq, moment, FIRST_COMPANY + company, moment, FOREVER)
        for seq, (company, moment) in enumerate(
            zip(
                companies.tolist(),
                (MARKET_NOW - days * DAY - 9 * HOUR).tolist(),
                strict=True,
            ),
            _FIRST_GAP,
        )
    ]
    return TableRows(names, rows)


def _create_big_tables(
    relations: Columns, events: MadeEvents, scores: Columns
) -> dict[str, TableRows]:
    """번호(seq)를 붙이고, 자리를 DB의 번호로 바꾼다."""
    columns = {
        "events": _fill_event_rows(events.events),
        "event_sources": dict(events.event_sources),
        "event_links": dict(events.event_links),
        "relations": dict(relations),
        "issues": dict(events.issues),
        "event_scores": dict(events.score_batches),
    }
    _number_rows(columns)
    numbers = _find_first_numbers(columns["events"], "event")
    for name in ("event_sources", "event_links", "issues", "event_scores"):
        columns[name]["event"] = numbers[columns[name]["event"]]
    columns["events"]["event"] = numbers[columns["events"]["event"]]
    for name, key in (("relations", "relation"), ("issues", "issue")):
        table = columns[name]
        table[key] = _find_first_numbers(table, key)[table[key]]
    columns["event_scores"] = _spread_batches(columns["event_scores"], scores)
    return {
        name: create_table(_format_columns(table), TABLE_COLUMNS[name])
        for name, table in columns.items()
    }


def _fill_event_rows(events: Columns) -> dict[str, np.ndarray]:
    count = len(events["event"])
    return {
        **events,
        "kind": events["kind"] + FIRST_EVENT_KIND - FIRST_RELATION_KIND,
        "merged_into": np.full(count, -1),
        "is_unsure": np.zeros(count, bool),
    }


def _number_rows(tables: Mapping[str, dict[str, np.ndarray]]) -> None:
    """안 순서대로 번호를 붙이고 그 순서로 늘어놓는다.

    번호는 표가 달라도 겹치지 않는다. 같은 때면 사건의 줄이 먼저다.
    """
    known_at = np.concatenate([table["known_at"] for table in tables.values()])
    order = np.argsort(known_at, kind="stable")
    seq = np.empty(len(order), np.int64)
    seq[order] = np.arange(len(order)) + _FIRST_SEQ
    first = 0
    for table in tables.values():
        count = len(table["known_at"])
        table["seq"] = seq[first : first + count]
        own_order = np.argsort(table["seq"])
        for name in table:
            table[name] = table[name][own_order]
        first += count


def _find_first_numbers(table: Columns, key: str) -> np.ndarray:
    """같은 것의 첫 줄의 번호가 그것의 번호다."""
    keys, first = np.unique(table[key], return_index=True)
    numbers = np.full(int(keys.max()) + 1, -1, np.int64)
    numbers[keys] = table["seq"][first]
    return numbers


def _spread_batches(batches: Columns, scores: Columns) -> Columns:
    """묶음의 번호를 회사마다의 줄에 적는다. 순위 순서를 지킨다."""
    places = np.repeat(
        np.arange(len(batches["seq"])), np.bincount(scores["batch"])
    )
    shared = {
        name: batches[name][places] for name in ("seq", "event", "known_at")
    }
    return {**scores, **shared}


def _format_columns(columns: Columns) -> Columns:
    """회사, 테마, 종류의 자리를 DB의 번호로 바꾸고 빈칸을 채운다."""
    formatted = {
        "is_active": np.ones(len(columns["seq"]), bool),
        **columns,
    }
    first_numbers = {
        "company": FIRST_COMPANY,
        "from_company": FIRST_COMPANY,
        "to_company": FIRST_COMPANY,
        "theme": FIRST_THEME,
        "to_theme": FIRST_THEME,
    }
    for name, first in first_numbers.items():
        if name in formatted:
            places = formatted[name]
            formatted[name] = np.where(places < 0, -1, places + first)
    if "kind" in formatted:
        formatted["kind"] = formatted["kind"] + FIRST_RELATION_KIND
    return formatted
