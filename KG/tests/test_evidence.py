"""근거와 가리키는 줄이 반드시 있다 (검증 3, 19)."""

import psycopg
import pytest
from busy_day import run_busy_day
from kit import BuildKit
from psycopg import Connection

from knowledge_graph.storage.database import connect_database

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

EVIDENCE_TABLES = ("event_sources", "event_links")


def test_v3_sample_has_evidence_word_for_word(sample_url: str) -> None:
    with connect_database(sample_url) as connection:
        _check_all_evidence(connection)


def test_v3_busy_day_has_evidence_word_for_word(kit: BuildKit) -> None:
    list(run_busy_day(kit))
    _check_all_evidence(kit.connection)


@pytest.mark.parametrize("table", ("event_sources", "relations"))
def test_v3_database_refuses_row_without_evidence(
    kit: BuildKit, table: str
) -> None:
    list(run_busy_day(kit))
    names = _find_columns(kit.connection, table)
    values = ["''" if name == "evidence" else name for name in names]
    with pytest.raises(psycopg.errors.CheckViolation):
        kit.connection.execute(
            f"INSERT INTO 지식.{table} ({', '.join(names)}) "
            f"SELECT {', '.join(values)} FROM 지식.{table} LIMIT 1"
        )


def test_v19_has_twenty_seven_tables(sample_url: str) -> None:
    with connect_database(sample_url) as connection:
        rows = connection.execute(
            "SELECT schemaname, count(*) FROM pg_tables "
            "WHERE schemaname IN ('원본', '지식') GROUP BY 1"
        ).fetchall()
    assert dict(rows) == {"원본": 8, "지식": 19}


def test_v19_every_number_column_has_foreign_key(sample_url: str) -> None:
    """번호를 적는 칸이 늘었는데 가리키는 줄을 확인하지 않으면 실패한다."""
    with connect_database(sample_url) as connection:
        columns = set(connection.execute(_NUMBER_COLUMNS).fetchall())
        checked = set(connection.execute(_CHECKED_COLUMNS).fetchall())
    assert ("지식", "event_links", "company_id") in columns
    assert columns - checked == set()


def test_v19_every_referenced_row_exists(sample_url: str) -> None:
    """외래 키를 껐다 켠 적이 있어도 드러나게 하나씩 센다."""
    with connect_database(sample_url) as connection:
        keys = connection.execute(_FOREIGN_KEYS).fetchall()
        missing = {key: _count_missing(connection, *key) for key in keys}
    assert len(keys) > 30
    assert [key for key, count in missing.items() if count] == []


def test_v19_every_change_number_has_its_row(kit: BuildKit) -> None:
    list(run_busy_day(kit))
    changes = kit.fetch_rows('SELECT "table", seq FROM 지식.changes')
    found = {
        (table, seq)
        for table in {table for table, _ in changes}
        for (seq,) in kit.fetch_rows(f"SELECT seq FROM 지식.{table}")
    }
    assert set(changes) == found
    numbers = sorted(seq for _, seq in changes)
    assert numbers == list(range(1, len(numbers) + 1))


def test_v19_refuses_number_that_points_nowhere(kit: BuildKit) -> None:
    list(run_busy_day(kit))
    names = _find_columns(kit.connection, "event_links")
    values = ["999999" if name == "company_id" else name for name in names]
    values[names.index("seq")] = "1"
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        kit.connection.execute(
            f"INSERT INTO 지식.event_links ({', '.join(names)}) "
            f"SELECT {', '.join(values)} FROM 지식.event_links "
            "WHERE company_id IS NOT NULL LIMIT 1"
        )


def test_v19_refuses_change_without_its_row(kit: BuildKit) -> None:
    with pytest.raises(psycopg.errors.RaiseException, match="expected a row"):
        kit.connection.execute(
            "INSERT INTO 지식.changes VALUES (999999, now(), 'events', 1)"
        )


@pytest.mark.parametrize("statement", ("UPDATE", "DELETE", "TRUNCATE"))
def test_v19_old_rows_can_not_be_changed(
    kit: BuildKit, statement: str
) -> None:
    query = {
        "UPDATE": "UPDATE 지식.companies SET name = 'x'",
        "DELETE": "DELETE FROM 지식.companies",
        "TRUNCATE": "TRUNCATE 지식.companies CASCADE",
    }[statement]
    with pytest.raises(psycopg.errors.RaiseException, match="only new rows"):
        kit.connection.execute(query)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SOURCE_TEXT = """
SELECT t.seq, t.evidence, a.title, a.summary, b.body, d.title, d.fields
FROM 지식.{table} t
LEFT JOIN 원본.articles a ON a.id = t.article_id
LEFT JOIN 원본.article_bodies b ON b.article_id = t.article_id
LEFT JOIN 원본.disclosures d ON d.id = t.disclosure_id
"""
# 바깥의 번호(source_id)와, 번호를 새로 붙이는 두 표는 가리키는 것이 아니다
_NUMBER_COLUMNS = """
SELECT table_schema, table_name, column_name FROM information_schema.columns
WHERE table_schema IN ('원본', '지식') AND (
    column_name LIKE '%\\_id'
    OR column_name IN ('merged_into', 'duplicate_of', 'method_no', 'seq')
) AND column_name <> 'source_id'
AND table_name <> 'changes'
AND (table_name, column_name) <> ('methods', 'method_no')
"""
_CHECKED_COLUMNS = """
SELECT n.nspname, t.relname, a.attname
FROM pg_constraint k
JOIN pg_class t ON t.oid = k.conrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY(k.conkey)
WHERE k.contype = 'f' AND k.convalidated
"""
_FOREIGN_KEYS = """
SELECT k.conrelid::regclass::text, k.confrelid::regclass::text,
    (SELECT array_agg(a.attname ORDER BY o) FROM unnest(k.conkey)
        WITH ORDINALITY u(n, o) JOIN pg_attribute a
        ON a.attrelid = k.conrelid AND a.attnum = u.n)::text,
    (SELECT array_agg(a.attname ORDER BY o) FROM unnest(k.confkey)
        WITH ORDINALITY u(n, o) JOIN pg_attribute a
        ON a.attrelid = k.confrelid AND a.attnum = u.n)::text
FROM pg_constraint k
JOIN pg_namespace n ON n.oid = k.connamespace
WHERE k.contype = 'f' AND n.nspname IN ('원본', '지식')
"""


def _check_all_evidence(connection: Connection) -> None:
    """사건의 근거는 글에 그대로 있고, 관계는 모두 근거가 있다."""
    assert _find_bare_events(connection) == []
    for table in EVIDENCE_TABLES:
        rows = connection.execute(_SOURCE_TEXT.format(table=table)).fetchall()
        assert rows
        for seq, evidence, *texts in rows:
            assert _is_written(evidence, texts), (table, seq, evidence)
    rows = connection.execute(
        "SELECT count(*), count(*) FILTER (WHERE trim(evidence) = '') "
        "FROM 지식.relations"
    ).fetchone()
    assert rows[0] > 0
    assert rows[1] == 0


def _find_bare_events(connection: Connection) -> list[tuple]:
    return connection.execute(
        "SELECT event_id FROM 지식.events EXCEPT "
        "SELECT event_id FROM 지식.event_sources"
    ).fetchall()


def _is_written(evidence: str, texts: list) -> bool:
    *plain, fields = texts
    values = [value for field in fields or () for value in field]
    return any(evidence in text for text in (*plain, *values) if text)


def _find_columns(connection: Connection, table: str) -> list[str]:
    rows = connection.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = '지식' AND table_name = %s "
        "ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [f'"{row[0]}"' if row[0] == "order" else row[0] for row in rows]


def _count_missing(
    connection: Connection,
    table: str,
    target: str,
    columns: str,
    target_columns: str,
) -> int:
    """빈칸이 하나라도 있으면 가리키지 않는 것이다."""
    names = columns.strip("{}").split(",")
    target_names = target_columns.strip("{}").split(",")
    pairs = zip(names, target_names, strict=True)
    joined = " AND ".join(f"r.{name} = t.{other}" for name, other in pairs)
    filled = " AND ".join(f"r.{name} IS NOT NULL" for name in names)
    row = connection.execute(
        f"SELECT count(*) FROM {table} r WHERE {filled} AND NOT EXISTS "
        f"(SELECT FROM {target} t WHERE {joined})"
    ).fetchone()
    return row[0]
