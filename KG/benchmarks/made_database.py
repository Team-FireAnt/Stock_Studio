"""지어낸 자료를 시험용 DB에 넣는다 (검증 20).

`storage/graph_rows.py`가 DB에서 읽는 것을 거꾸로 한다. 줄을 임시 표에 그대로
붓고, 거기서 DB의 칸으로 바꿔 옮긴다. 글자가 들어가는 칸은 시험 자료의 줄과
크기를 비슷하게 채운다.
"""

import os
from collections.abc import Iterable, Mapping
from dataclasses import replace
from urllib.parse import urlsplit, urlunsplit

from psycopg import Connection
from psycopg.types.json import Jsonb

from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import STAGES
from knowledge_graph.moments import FOREVER
from knowledge_graph.settings import load_environment, read_database_url
from knowledge_graph.storage.database import create_tables
from knowledge_graph.storage.graph_rows import (
    CHECKED_BY,
    ROLES,
    SITES,
    GraphRows,
    TableRows,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def read_test_url() -> str:
    """개발용 DB의 주소에서 이름만 바꾼다. 통째로 비우므로 꼭 적게 한다."""
    name = os.environ.get("KG_TEST_DATABASE", "")
    if not name.endswith("_test"):
        raise GraphError(
            "KG_TEST_DATABASE: expected the name of a database that can be "
            f"emptied and ends with _test but got {name!r}"
        )
    load_environment()
    parts = urlsplit(read_database_url())
    return urlunsplit(parts._replace(path=f"/{name}"))


def empty_database(connection: Connection) -> None:
    """표를 모두 지우고 새로 만든다. 이름이 `_test`로 끝나는 DB만 비운다."""
    row = connection.execute("SELECT current_database()").fetchone()
    if row is None or not row[0].endswith("_test"):
        raise GraphError(f"expected a database for tests but got {row}")
    for schema in ("지식", "원본"):
        connection.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    create_tables(connection)


def fill_database(connection: Connection, rows: GraphRows) -> None:
    """처음에 한꺼번에. 줄이 많아 서로 가리키는지는 살피지 않는다."""
    with connection.transaction():
        connection.execute("SET LOCAL session_replication_role = replica")
        _write_tables(connection, rows)
    connection.execute("ANALYZE")


def write_change(connection: Connection, rows: GraphRows) -> None:
    """짓는 프로그램처럼 한 묶음으로 넣는다. 끝나면 신호가 나간다."""
    with connection.transaction():
        _write_tables(connection, rows)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_moment(column: str) -> str:
    moment = f"timestamptz 'epoch' + {column} * interval '1 microsecond'"
    return f"CASE WHEN {column} < {FOREVER} THEN {moment} END"


def _pick(names: Iterable[str], column: str) -> str:
    """자리를 이름으로. -1이면 null이다."""
    listed = ", ".join(f"'{name}'" for name in names)
    return f"(ARRAY[{listed}])[{column} + 1]"


def _pick_status(other: str) -> str:
    return f"CASE WHEN is_active THEN 'active' ELSE '{other}' END"


_KNOWN_AT = {"known_at": _read_moment("known_at")}
_STARTS_AT = {"starts_at": _read_moment("starts_at")}
_PERIOD = {**_STARTS_AT, "ends_at": _read_moment("ends_at")}
_EVIDENCE = "'가상회사가 새 계약을 맺었다'"
_SOURCE = {
    "article_id": "CASE WHEN is_article THEN source END",
    "disclosure_id": "CASE WHEN NOT is_article THEN 'D' || source END",
    "evidence": _EVIDENCE,
}
_KIND = {"id": "number", "seq": "seq", "name": "name", "status": "status"}
# 표마다 DB의 칸과, 임시 표에서 그 칸을 만드는 SQL. 맨 앞이 그 표의 번호다.
_COLUMNS: dict[str, dict[str, str]] = {
    "companies": {
        "id": "number",
        "seq": "number",
        "name": "name",
        "name_en": "name_en",
        "code": "code",
        "market": "market",
        "country": "country",
    },
    "themes": {
        "id": "number",
        "seq": "number",
        "code": "code",
        "name": "name",
        "source": "source",
        "starts_at": "timestamptz '2015-01-01'",
    },
    "methods": {
        "method_no": "method_no",
        # 파라미터의 번호와 관계 종류의 번호 사이에 비어 있는 것
        "seq": "100",
        "what": "'지어낸 계산법'",
        "reason": "'지어낸 자료'",
        **_STARTS_AT,
    },
    "parameters": {
        "seq": "seq",
        "name": "name",
        "value": "value",
        "reason": "'시작값'",
        "approved_by": "'지어낸 자료'",
        **_STARTS_AT,
    },
    "relation_kinds": {**_KIND, **_STARTS_AT},
    "event_kinds": {**_KIND, "meaning": "'지어낸 뜻'", **_STARTS_AT},
    "coverage": {
        "coverage_id": "number",
        "seq": "seq",
        "company_id": "company",
        "data": "data",
        "source": "source",
        "complete": "is_complete",
        **_KNOWN_AT,
        **_PERIOD,
    },
    "trading_gaps": {
        "gap_id": "number",
        "seq": "seq",
        "company_id": "company",
        "stopped_at": _read_moment("stopped_at"),
        "reason": "'지어낸 까닭'",
        **_KNOWN_AT,
    },
    "events": {
        "event_id": "event",
        "seq": "seq",
        "kind_id": "kind",
        "stage": _pick(STAGES, "stage"),
        "checked": "is_checked",
        "checked_by": _pick(CHECKED_BY, "checked_by"),
        "summary": _EVIDENCE,
        "status": _pick_status("removed"),
        "merged_into": "nullif(merged_into, -1)",
        "live": "is_live",
        "unsure": "is_unsure",
        **_KNOWN_AT,
    },
    "event_sources": {
        "event_id": "event",
        "seq": "seq",
        "duplicate_of": "CASE WHEN is_article THEN nullif(origin, source) END",
        "read_from": (
            "CASE WHEN is_article THEN 'title' ELSE 'disclosure' END"
        ),
        "reading": "jsonb_build_object('summary', repeat('가상 ', 75))",
        "status": _pick_status("removed"),
        **_SOURCE,
        **_KNOWN_AT,
    },
    "event_links": {
        "event_id": "event",
        "seq": "seq",
        "company_id": "nullif(company, -1)",
        "theme_id": "nullif(theme, -1)",
        "role": _pick(ROLES, "role"),
        "status": _pick_status("removed"),
        **_SOURCE,
        **_KNOWN_AT,
    },
    "relations": {
        "relation_id": "relation",
        "seq": "seq",
        "kind_id": "kind",
        "from_company_id": "from_company",
        "to_company_id": "nullif(to_company, -1)",
        "to_theme_id": "nullif(to_theme, -1)",
        "status": _pick_status("ended"),
        "strength": "nullif(strength, 'NaN')",
        "strength_back": "nullif(strength_back, 'NaN')",
        "label": "'가상부품'",
        "evidence": _EVIDENCE,
        **_KNOWN_AT,
        **_PERIOD,
    },
    "issues": {
        "issue_id": "issue",
        "seq": "seq",
        "name": "'가상회사의 새 소식'",
        "event_id": "event",
        '"order"': '"order"',
        "status": _pick_status("removed"),
        **_KNOWN_AT,
    },
    "event_scores": {
        "event_id": "event",
        "seq": "seq",
        "company_id": "company",
        "score": "score",
        "rank": "rank",
        "rank_without_subject": "nullif(rank_without_subject, -1)",
        "hops": "hops",
        "reasons": "jsonb_build_object('paths', repeat('가상 ', 14))",
        "method_no": "1",
        **_KNOWN_AT,
    },
}
# 근거와 이은 회사가 가리키는 원본. 같은 글이 두 표에 나온다.
_SAVE_ARTICLES = f"""
INSERT INTO 원본.articles
    (id, source, source_id, published_at, received_at, title, live)
SELECT DISTINCT ON (made.source) source, {_pick(SITES, "site")}, source::text,
    {_read_moment("published_at")}, {_read_moment("known_at")},
    '가상 기사의 제목', true
FROM made WHERE is_article ON CONFLICT DO NOTHING
"""
_SAVE_DISCLOSURES = f"""
INSERT INTO 원본.disclosures (id, source, company_code, title, published_at,
    received_at, link, live)
SELECT DISTINCT ON (made.source) 'D' || source, {_pick(SITES, "site")},
    '990000', '가상 공시의 제목', {_read_moment("published_at")},
    {_read_moment("known_at")}, '', false
FROM made WHERE NOT is_article ON CONFLICT DO NOTHING
"""
_SQL_TYPES: Mapping[type, str] = {
    bool: "boolean",
    int: "bigint",
    float: "double precision",
    str: "text",
    Jsonb: "jsonb",
}


def _write_tables(connection: Connection, rows: GraphRows) -> None:
    """가리켜지는 표가 앞에 온다."""
    for name in (name for name in _COLUMNS if name in rows.tables):
        _copy_rows(connection, _prepare_rows(name, rows.tables[name]))
        if name in ("event_sources", "event_links"):
            connection.execute(_SAVE_ARTICLES)
            connection.execute(_SAVE_DISCLOSURES)
        _move_rows(connection, name)


def _prepare_rows(name: str, table: TableRows) -> TableRows:
    """파라미터의 값은 숫자, 목록, 묶음이 섞여 있다."""
    if name != "parameters":
        return table
    place = table.names.index("value")
    rows = [
        (*row[:place], Jsonb(row[place]), *row[place + 1 :])
        for row in table.rows
    ]
    return replace(table, rows=rows)


def _copy_rows(connection: Connection, table: TableRows) -> None:
    """임시 표 `made`에 그대로 붓는다."""
    columns = ", ".join(
        f'"{name}" {_find_type(table, place)}'
        for place, name in enumerate(table.names)
    )
    connection.execute("DROP TABLE IF EXISTS made")
    connection.execute(f"CREATE TEMP TABLE made ({columns})")
    with connection.cursor().copy("COPY made FROM STDIN") as copy:
        for row in table.rows:
            copy.write_row(row)


def _find_type(table: TableRows, place: int) -> str:
    """모두 null이면 글자로 둔다."""
    known = (row[place] for row in table.rows if row[place] is not None)
    return _SQL_TYPES[type(next(known, ""))]


def _move_rows(connection: Connection, name: str) -> None:
    """번호를 `지식.changes`에 먼저 적어야 표에 넣을 수 있다."""
    columns = _COLUMNS[name]
    number = next(iter(columns.values()))
    connection.execute(
        'INSERT INTO 지식.changes (seq, saved_at, "table", id) '
        f"SELECT DISTINCT {columns['seq']}, now(), '{name}', "
        f"{number}::bigint FROM made"
    )
    connection.execute(
        f"INSERT INTO 지식.{name} ({', '.join(columns)}) "
        f"SELECT {', '.join(columns.values())} FROM made"
    )
