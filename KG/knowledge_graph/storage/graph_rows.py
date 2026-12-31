"""메모리에 올릴 줄을 `지식`에서 읽는다 (검증 10).

글자는 읽지 않고 숫자만 읽는다. 처음 켤 때도, 바뀐 것만 받을 때도 같은
함수를 쓴다. 그래야 두 길의 결과가 같다.
"""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

from psycopg import Connection, IsolationLevel

from knowledge_graph.kinds import STAGES
from knowledge_graph.moments import FOREVER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

CHECKED_BY = ("body", "summary", "disclosure")
ROLES = ("subject", "mentioned")
# 받는 곳. 같은 자료를 여러 곳에서 받으면 앞에 있는 곳이 그 자료를 맡는다.
SITES = ("ls", "naver", "sample", "dart")
NO_NUMBER = -1


@dataclass(frozen=True)
class TableRows:
    names: tuple[str, ...]
    rows: Sequence[tuple]


@dataclass(frozen=True)
class GraphRows:
    """`after` 다음부터 `last_change`까지의 줄. 표마다 seq 순서다."""

    last_change: int
    tables: Mapping[str, TableRows]


@contextmanager
def open_snapshot(connection: Connection) -> Iterator[None]:
    """한 순간의 모습으로 읽는다. 읽는 동안 들어온 것은 다음에 받는다."""
    connection.isolation_level = IsolationLevel.REPEATABLE_READ
    try:
        with connection.transaction():
            yield
    finally:
        connection.isolation_level = None


def read_graph_rows(connection: Connection, after: int = 0) -> GraphRows:
    with open_snapshot(connection):
        return read_own_rows(connection, after)


def read_generation(connection: Connection) -> int:
    """통째로 다시 지을 때마다 커지는 번호. 아직 짓지 않았으면 0.

    회사가 늘 맨 먼저 들어가고 번호는 이어서 커지므로 첫 회사의 번호를 쓴다.
    """
    row = connection.execute("SELECT min(id) FROM 지식.companies").fetchone()
    return 0 if row is None or row[0] is None else row[0]


def read_own_rows(connection: Connection, after: int) -> GraphRows:
    """이미 연 묶음 안에서, 방금 자기가 넣은 줄까지 읽는다."""
    changed = connection.execute(
        'SELECT "table", max(seq) FROM 지식.changes WHERE seq > %s GROUP BY 1',
        [after],
    ).fetchall()
    names = {table for table, _ in changed} & set(_COLUMNS)
    last_change = max((seq for _, seq in changed), default=after)
    tables = {name: _read_table(connection, name, after) for name in names}
    return GraphRows(last_change, tables)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _count_micros(column: str) -> str:
    return f"(extract(epoch FROM {column}) * 1000000)::bigint"


def _find_position(names: Sequence[str], column: str) -> str:
    listed = ", ".join(f"'{name}'" for name in names)
    return f"coalesce(array_position(ARRAY[{listed}], {column}) - 1, -1)"


# 공시의 접수번호는 글자라서 견줄 수 있게 0보다 큰 숫자로 바꾼다
_SOURCE_NUMBER = (
    "coalesce(article_id, "
    "hashtextextended(disclosure_id, 0) & 9223372036854775807)"
)
_KNOWN_AT = _count_micros("known_at")
_STARTS_AT = _count_micros("starts_at")
_ENDS_AT = f"coalesce({_count_micros('ends_at')}, {FOREVER})"

# 표마다 읽을 칸. 앞이 메모리에서 쓰는 이름, 뒤가 SQL이다.
_COLUMNS: dict[str, dict[str, str]] = {
    "methods": {
        "method_no": "method_no",
        "starts_at": _STARTS_AT,
    },
    "parameters": {
        "seq": "seq",
        "name": "name",
        "value": "value",
        "starts_at": _STARTS_AT,
    },
    "event_kinds": {
        "number": "id",
        "seq": "seq",
        "name": "name",
        "status": "status",
        "merged_into": "coalesce(merged_into, -1)",
        "starts_at": _STARTS_AT,
    },
    "relation_kinds": {
        "number": "id",
        "seq": "seq",
        "name": "name",
        "status": "status",
        "gap": "gap",
        "starts_at": _STARTS_AT,
    },
    "companies": {
        "number": "id",
        "name": "name",
        "name_en": "name_en",
        "code": "code",
        "market": "market",
        "country": "country",
    },
    "themes": {
        "number": "id",
        "code": "code",
        "name": "name",
        "source": "source",
    },
    "coverage": {
        "number": "coverage_id",
        "seq": "seq",
        "known_at": _KNOWN_AT,
        "company": "company_id",
        "theme": "theme_id",
        "data": "data",
        "source": "source",
        "starts_at": _STARTS_AT,
        "ends_at": _ENDS_AT,
        "is_complete": "complete",
    },
    "trading_gaps": {
        "number": "gap_id",
        "seq": "seq",
        "known_at": _KNOWN_AT,
        "company": "company_id",
        "stopped_at": _count_micros("stopped_at"),
        "resumed_at": f"coalesce({_count_micros('resumed_at')}, {FOREVER})",
    },
    "events": {
        "seq": "seq",
        "event": "event_id",
        "known_at": _KNOWN_AT,
        "kind": "kind_id",
        "stage": _find_position(STAGES, "stage"),
        "is_checked": "checked",
        "checked_by": _find_position(CHECKED_BY, "checked_by"),
        "is_active": "status = 'active'",
        "merged_into": "coalesce(merged_into, -1)",
        "is_live": "live",
        "is_unsure": "unsure",
    },
    "event_sources": {
        "seq": "seq",
        "event": "event_id",
        "known_at": _KNOWN_AT,
        "source": _SOURCE_NUMBER,
        "origin": f"coalesce(duplicate_of, {_SOURCE_NUMBER})",
        "is_article": "article_id IS NOT NULL",
        "published_at": _count_micros(
            "coalesce(a.published_at, d.published_at)"
        ),
        "site": _find_position(SITES, "coalesce(a.source, d.source)"),
        "is_active": "status = 'active'",
    },
    "event_links": {
        "seq": "seq",
        "event": "event_id",
        "known_at": _KNOWN_AT,
        "company": "coalesce(company_id, -1)",
        "theme": "coalesce(theme_id, -1)",
        "role": _find_position(ROLES, "role"),
        "source": _SOURCE_NUMBER,
        "is_article": "article_id IS NOT NULL",
        "published_at": _count_micros(
            "coalesce(a.published_at, d.published_at)"
        ),
        "site": _find_position(SITES, "coalesce(a.source, d.source)"),
        "is_active": "status = 'active'",
    },
    "event_scores": {
        "seq": "seq",
        "event": "event_id",
        "known_at": _KNOWN_AT,
        "company": "company_id",
        "score": "score",
        "rank": "rank",
        "rank_without_subject": "coalesce(rank_without_subject, -1)",
        "hops": "hops",
    },
    "issues": {
        "seq": "seq",
        "issue": "issue_id",
        "known_at": _KNOWN_AT,
        "event": "event_id",
        "order": '"order"',
        "is_active": "status = 'active'",
    },
    "relations": {
        "seq": "seq",
        "relation": "relation_id",
        "known_at": _KNOWN_AT,
        "kind": "kind_id",
        "from_company": "from_company_id",
        "to_company": "coalesce(to_company_id, -1)",
        "to_theme": "coalesce(to_theme_id, -1)",
        "starts_at": _STARTS_AT,
        "ends_at": _ENDS_AT,
        "is_active": "status = 'active'",
        "strength": "coalesce(strength, 'NaN')",
        "strength_back": "coalesce(strength_back, 'NaN')",
    },
}
_TABLES = {
    "event_sources": (
        "지식.event_sources s "
        "LEFT JOIN 원본.articles a ON a.id = s.article_id "
        "LEFT JOIN 원본.disclosures d ON d.id = s.disclosure_id"
    ),
    "event_links": (
        "지식.event_links l "
        "LEFT JOIN 원본.articles a ON a.id = l.article_id "
        "LEFT JOIN 원본.disclosures d ON d.id = l.disclosure_id"
    ),
}
# 한 번호로 함께 넣은 점수는 순위 순서로 읽는다
_ORDERS = {"event_scores": "seq, rank, company_id"}


def _read_table(connection: Connection, table: str, after: int) -> TableRows:
    columns = _COLUMNS[table]
    selected = ", ".join(columns.values())
    source = _TABLES.get(table, f"지식.{table}")
    # 숫자를 글자로 바꾸지 않고 받아야 수십만 줄을 빨리 읽는다
    cursor = connection.cursor(binary=True)
    order = _ORDERS.get(table, "seq")
    cursor.execute(
        f"SELECT {selected} FROM {source} WHERE seq > %s ORDER BY {order}",
        [after],
    )
    return TableRows(tuple(columns), cursor.fetchall())
