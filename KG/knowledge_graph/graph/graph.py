"""메모리에 올린 그래프 (검증 1, 2, 10).

처음에는 통째로 올리고(load), 그 뒤로는 바뀐 줄만 더한다(apply). 두 길의
결과가 같아야 한다. 어느 시각으로 물어도 그때 알려진 것만 답한다.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from knowledge_graph.errors import GraphError
from knowledge_graph.graph.column_table import ColumnTable
from knowledge_graph.graph.coverage import CoverageRow, CoverageTable
from knowledge_graph.graph.kind_history import KindHistory, KindRow
from knowledge_graph.graph.nodes import Company, NodeList, Theme
from knowledge_graph.graph.trading_gaps import TradingGap, TradingGaps
from knowledge_graph.graph.versioned_table import VersionedTable
from knowledge_graph.moments import FOREVER
from knowledge_graph.parameters import ParameterHistory, ParameterValue
from knowledge_graph.storage.graph_rows import GraphRows, TableRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

NOTHING = -1
SUBJECT = 0
MENTIONED = 1


@dataclass(frozen=True)
class Method:
    """점수를 계산하는 방법. 바꾸면 번호를 올린다."""

    method_no: int
    starts_at: int


@dataclass(frozen=True)
class AddedRows:
    """방금 더한 줄의 번호. 표마다 따로 센다.

    `gap_companies`는 거래가 멈추거나 풀린 회사의 자리다.
    """

    rows: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    has_new_rules: bool = False
    has_new_coverage: bool = False
    gap_companies: frozenset[int] = frozenset()

    def find(self, table: str) -> tuple[int, ...]:
        return self.rows.get(table, ())


class Graph:
    table_type: type[VersionedTable] = VersionedTable

    def __init__(self) -> None:
        self.last_change = 0
        self.companies: NodeList[Company] = NodeList()
        self.themes: NodeList[Theme] = NodeList()
        self.parameters = ParameterHistory()
        self.event_kinds = KindHistory()
        self.relation_kinds = KindHistory()
        self.methods: tuple[Method, ...] = ()
        self.coverage = CoverageTable()
        self.trading_gaps = TradingGaps()
        self.scores = ColumnTable(_SCORE_COLUMNS)
        self.tables = {
            name: self.table_type(shape.columns, shape.key, shape.groups)
            for name, shape in _SHAPES.items()
        }

    @property
    def relations(self) -> VersionedTable:
        return self.tables["relations"]

    @property
    def events(self) -> VersionedTable:
        return self.tables["events"]

    @property
    def event_sources(self) -> VersionedTable:
        return self.tables["event_sources"]

    @property
    def event_links(self) -> VersionedTable:
        return self.tables["event_links"]

    @property
    def score_batches(self) -> VersionedTable:
        """사건 하나의 점수를 한 번 계산한 묶음. 점수는 scores에 있다."""
        return self.tables["event_scores"]

    @property
    def issues(self) -> VersionedTable:
        return self.tables["issues"]

    @property
    def byte_count(self) -> int:
        tables = sum(table.byte_count for table in self.tables.values())
        return tables + self.scores.byte_count

    def load(self, rows: GraphRows) -> None:
        """비어 있을 때 한 번만 부른다."""
        self._add_small_tables(rows.tables)
        for name, table in self.tables.items():
            columns = self._create_columns(name, rows.tables.get(name))
            table.load(columns)
        self.last_change = rows.last_change

    def apply(self, rows: GraphRows) -> AddedRows:
        """바뀐 줄만 더한다. 중간에 다른 일을 하지 않아 반쯤 바뀌지 않는다."""
        small = self._add_small_tables(rows.tables)
        added = {
            name: self._add_rows(name, rows.tables[name])
            for name in self.tables
            if name in rows.tables
        }
        self.last_change = rows.last_change
        return replace(small, rows=added)

    def _add_small_tables(self, tables: Mapping[str, TableRows]) -> AddedRows:
        """줄이 적은 표. 무엇이 바뀌었는지만 돌려준다."""
        self.companies.add(_create_items(Company, tables.get("companies")))
        self.themes.add(_create_items(Theme, tables.get("themes")))
        _check_places(len(self.companies), "companies")
        _check_places(len(self.themes), "themes")
        self.event_kinds.add(_create_items(KindRow, tables.get("event_kinds")))
        self.methods += tuple(_create_items(Method, tables.get("methods")))
        coverage = self._create_coverage(tables.get("coverage"))
        gaps = self._create_gaps(tables.get("trading_gaps"))
        kinds = _create_items(KindRow, tables.get("relation_kinds"))
        values = _create_items(ParameterValue, tables.get("parameters"))
        self.coverage.add(coverage)
        self.trading_gaps.add(gaps)
        self.relation_kinds.add(kinds)
        self.parameters = self.parameters.add(values)
        return AddedRows(
            has_new_rules=bool(kinds or values),
            has_new_coverage=bool(coverage),
            gap_companies=frozenset(gap.company for gap in gaps),
        )

    def _create_coverage(self, rows: TableRows | None) -> list[CoverageRow]:
        """회사와 테마의 번호를 자리로 바꾼다."""
        return [
            CoverageRow(
                **{
                    **row,
                    "company": self._find_company(row["company"]),
                    "theme": self._find_theme(row["theme"]),
                }
            )
            for row in _create_records(rows)
        ]

    def _create_gaps(self, rows: TableRows | None) -> list[TradingGap]:
        return [
            TradingGap(**{**row, "company": self._find_company(row["company"])})
            for row in _create_records(rows)
        ]

    def _find_company(self, number: int | None) -> int:
        if number is None:
            return NOTHING
        place = self.companies.find_by_number(number)
        return NOTHING if place is None else place

    def _find_theme(self, number: int | None) -> int:
        if number is None:
            return NOTHING
        place = self.themes.find_by_number(number)
        return NOTHING if place is None else place

    def _add_rows(self, name: str, rows: TableRows) -> tuple[int, ...]:
        columns = self._create_columns(name, rows)
        count = len(columns["seq"])
        table = self.tables[name]
        return tuple(
            table.add({column: columns[column][i] for column in columns})
            for i in range(count)
        )

    def _create_columns(
        self, name: str, rows: TableRows | None
    ) -> dict[str, np.ndarray]:
        """읽은 줄을 칸마다의 배열로 바꾼다. 번호는 자리로 바꾼다."""
        shape = _SHAPES[name]
        columns = _split_columns(rows, shape.read_types)
        for column in ("company", "from_company", "to_company"):
            if column in columns:
                columns[column] = self.companies.find_places(columns[column])
        for column in ("theme", "to_theme"):
            if column in columns:
                columns[column] = self.themes.find_places(columns[column])
        if name == "relations":
            columns["kind"] = self.relation_kinds.find_places(columns["kind"])
        if name == "events":
            columns["kind"] = self.event_kinds.find_places(columns["kind"])
        if name == "event_scores":
            columns = self._add_score_entries(columns)
        return _fill_missing_columns(columns)

    def _add_score_entries(
        self, columns: Mapping[str, np.ndarray]
    ) -> dict[str, np.ndarray]:
        """점수는 이어 붙이고, 한 번에 계산한 묶음마다 한 줄을 만든다."""
        offset = len(self.scores)
        self.scores.extend(columns)
        seq, first, count = np.unique(
            columns["seq"], return_index=True, return_counts=True
        )
        return {
            "seq": seq,
            "event": columns["event"][first],
            "known_at": columns["known_at"][first],
            "first": first + offset,
            "count": count,
        }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _TableShape:
    """`key`가 같으면 같은 것의 줄이다. `groups`로 줄을 찾는다."""

    columns: Mapping[str, str]
    key: tuple[str, ...]
    groups: Mapping[str, tuple[str, ...]]
    read_types: Mapping[str, str]


# 회사와 테마는 자리(0부터)로, 순위는 회사 수를 넘지 않게 적는다. 줄이 많아서
# 두 바이트로 줄이면 사건 3만 건과 관계 62만 줄에서 13MB가 준다.
_PLACE = "i2"
_MAX_PLACES = int(np.iinfo(_PLACE).max)
_VERSION_TYPES = {"seq": "i8", "known_at": "i8", "is_active": "?"}
_SCORE_COLUMNS = {
    "company": _PLACE,
    "score": "f8",
    "rank": _PLACE,
    "rank_without_subject": _PLACE,
    "hops": "i1",
}
_RELATION_COLUMNS = {
    "relation": "i4",
    "kind": "i1",
    "from_company": _PLACE,
    "to_company": _PLACE,
    "to_theme": _PLACE,
    "strength": "f8",
    "strength_back": "f8",
    "ends_at": "i8",
    "is_active": "?",
}
_EVENT_COLUMNS = {
    "event": "i4",
    "kind": "i1",
    "stage": "i1",
    "is_checked": "?",
    "checked_by": "i1",
    "merged_into": "i4",
    "is_live": "?",
    "is_unsure": "?",
}
_SOURCE_COLUMNS = {
    "event": "i4",
    "source": "i8",
    "origin": "i8",
    "is_article": "?",
    "published_at": "i8",
    "site": "i1",
}
_LINK_COLUMNS = {
    "event": "i4",
    "company": _PLACE,
    "theme": _PLACE,
    "role": "i1",
    "source": "i8",
    "is_article": "?",
    "published_at": "i8",
    "site": "i1",
}
_ISSUE_COLUMNS = {"issue": "i4", "event": "i4", "order": "i4"}
# 읽을 때는 DB의 번호라서 자리보다 크다. 읽은 뒤에 자리로 바꾼다.
_NUMBER_TYPES = {
    name: "i8"
    for name in (
        "kind",
        "company",
        "from_company",
        "to_company",
        "theme",
        "to_theme",
    )
}


def _create_read_types(
    columns: Mapping[str, str], others: Mapping[str, str] = _VERSION_TYPES
) -> dict[str, str]:
    types = {**others, **columns}
    return {name: _NUMBER_TYPES.get(name, types[name]) for name in types}


_SHAPES = {
    "relations": _TableShape(
        _RELATION_COLUMNS,
        key=("relation",),
        groups={
            "relation": ("relation",),
            "company": ("from_company", "to_company"),
            "theme": ("to_theme",),
        },
        read_types=_create_read_types(
            {**_RELATION_COLUMNS, "starts_at": "i8"}
        ),
    ),
    "events": _TableShape(
        _EVENT_COLUMNS,
        key=("event",),
        groups={"event": ("event",)},
        read_types=_create_read_types(_EVENT_COLUMNS),
    ),
    "event_sources": _TableShape(
        _SOURCE_COLUMNS,
        key=("event", "source"),
        groups={"event": ("event",), "source": ("source",)},
        read_types=_create_read_types(_SOURCE_COLUMNS),
    ),
    "event_links": _TableShape(
        _LINK_COLUMNS,
        key=("event", "company", "theme", "source"),
        groups={
            "event": ("event",),
            "company": ("company",),
            "theme": ("theme",),
        },
        read_types=_create_read_types(_LINK_COLUMNS),
    ),
    "event_scores": _TableShape(
        {"event": "i4", "first": "i4", "count": "i4"},
        key=("event",),
        groups={"event": ("event",)},
        read_types=_create_read_types(
            _SCORE_COLUMNS, {"seq": "i8", "known_at": "i8", "event": "i4"}
        ),
    ),
    "issues": _TableShape(
        _ISSUE_COLUMNS,
        key=("issue", "event"),
        groups={"issue": ("issue",), "event": ("event",)},
        read_types=_create_read_types(_ISSUE_COLUMNS),
    ),
}


def _check_places(count: int, name: str) -> None:
    """더 큰 자리는 조용히 다른 숫자가 되므로 여기서 멈춘다."""
    if count > _MAX_PLACES:
        raise GraphError(
            f"{name}: expected at most {_MAX_PLACES} but got {count}"
        )


def _create_items[Item](
    kind: type[Item], rows: TableRows | None
) -> list[Item]:
    return [kind(**record) for record in _create_records(rows)]


def _create_records(rows: TableRows | None) -> list[dict[str, Any]]:
    if rows is None:
        return []
    return [dict(zip(rows.names, row, strict=True)) for row in rows.rows]


def _split_columns(
    rows: TableRows | None, types: Mapping[str, str]
) -> dict[str, np.ndarray]:
    if rows is None or not rows.rows:
        return {name: np.empty(0, dtype) for name, dtype in types.items()}
    values = zip(*rows.rows, strict=True)
    columns = dict(zip(rows.names, values, strict=True))
    return {
        name: np.array(columns[name], dtype) for name, dtype in types.items()
    }


def _fill_missing_columns(
    columns: Mapping[str, np.ndarray],
) -> dict[str, np.ndarray]:
    """기간이 따로 없는 줄은 안 때부터 다음 줄이 올 때까지 답이다."""
    count = len(columns["seq"])
    return {
        "starts_at": columns["known_at"],
        "ends_at": np.full(count, FOREVER, np.int64),
        "is_active": np.ones(count, bool),
        **columns,
    }
