"""PostgreSQL에 붙고, 표를 만들고, 비운다."""

from pathlib import Path

import psycopg
from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.settings import SQL_FOLDER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


# DB/postgres/kg에 맨 나중에 더한 칸. 이것이 있으면 앞의 것도 모두 있다.
LAST_COLUMN = ("지식", "relation_kinds", "approved_by")


def connect_database(url: str) -> Connection:
    """묶음(transaction)은 쓰는 쪽이 직접 연다. 닫는 것도 쓰는 쪽이 한다."""
    return psycopg.connect(url, autocommit=True, connect_timeout=5)


def create_tables(connection: Connection, folder: Path = SQL_FOLDER) -> None:
    """여러 번 불러도 된다."""
    files = sorted(folder.glob("*.sql"))
    if not files:
        raise GraphError(f"tables: expected .sql files in {folder}")
    with connection.transaction():
        connection.execute(
            "SELECT pg_advisory_xact_lock(%s)", [_CREATE_TABLES_LOCK]
        )
        connection.execute("SET LOCAL client_min_messages = warning")
        for file in files:
            connection.execute(file.read_bytes())


def update_tables(connection: Connection) -> None:
    """표가 없거나 옛 모양일 때만 만든다.

    create_tables는 표를 모두 잠근다. 다른 프로그램이 쓰고 있을 때 부르면 서로
    기다리다 멈출 수 있다.
    """
    row = connection.execute(
        "SELECT EXISTS (SELECT FROM information_schema.columns "
        "WHERE (table_schema, table_name, column_name) = (%s, %s, %s))",
        LAST_COLUMN,
    ).fetchone()
    if row is None or not row[0]:
        create_tables(connection)


def clear_graph(connection: Connection) -> None:
    """원본에서 다시 만들 것만 비운다.

    사람이 승인한 파라미터와 종류, 계산법, 시험의 기록은 다시 만들 수 없어서
    남긴다. AI의 답도 남겨 같은 질문을 다시 하지 않는다.
    """
    names = ", ".join(f"지식.{table}" for table in _REBUILT_TABLES)
    with connection.transaction():
        connection.execute("SET LOCAL knowledge_graph.rebuild = 'on'")
        connection.execute(f"TRUNCATE {names}")
        connection.execute(
            'DELETE FROM 지식.changes WHERE "table" = ANY(%s)',
            [list(_REBUILT_TABLES)],
        )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 두 프로그램이 한꺼번에 표를 만들지 않게 거는 잠금의 번호
_CREATE_TABLES_LOCK = 20261231
_REBUILT_TABLES = (
    "events",
    "issues",
    "event_sources",
    "event_links",
    "event_scores",
    "relations",
    "coverage",
    "trading_gaps",
    "themes",
    "companies",
    "article_decisions",
    "unresolved",
)
