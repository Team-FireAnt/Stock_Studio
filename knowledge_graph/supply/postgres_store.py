"""그래프를 PostgreSQL에 저장한다. (검증 31~35)"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path

import psycopg

from knowledge_graph.supply.build_result import BuildResult
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.keyword_finder import (
    KEYWORD_PATH,
    find_keywords,
    read_keyword_rules,
)
from knowledge_graph.supply.relation import Relation
from knowledge_graph.supply.relation_lines import find_content
from knowledge_graph.supply.supply_graph import SupplyGraph

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# graph_server/src/watcher.rs가 같은 이름으로 기다린다.
CHANGE_CHANNEL = "graph_changed"

Results = Sequence[tuple[Disclosure, BuildResult]]


def lock_graph(connection: psycopg.Connection) -> None:
    """트랜잭션이 끝날 때까지 다른 프로그램이 관계를 저장하지 못한다."""
    connection.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))
    connection.execute(
        "LOCK TABLE processed_disclosures IN SHARE ROW EXCLUSIVE MODE"
    )


def read_saved_times(
    connection: psycopg.Connection,
) -> dict[str, datetime | None]:
    """처리한 공시 번호 → 저장된 시각. 한꺼번에 넣은 공시는 None이다."""
    return dict(connection.execute(
        "SELECT disclosure_id, saved_at FROM processed_disclosures"
    ).fetchall())


def read_graph_info(
    connection: psycopg.Connection,
) -> tuple[date, datetime] | None:
    """데이터 시작일과 통째로 바꾼 시각. 한 번도 안 넣었으면 None이다."""
    return connection.execute(
        "SELECT data_start, built_at FROM graph_info"
    ).fetchone()


def append_results(
    connection: psycopg.Connection, results: Results, saved_at: datetime
) -> None:
    """새 공시를 더한다. 관계가 바뀌었을 때만 그래프 서버에 알린다."""
    saved_times = {item.disclosure_id: saved_at for item, _ in results}
    rows = _create_result_rows(results, saved_times)
    for table, table_rows in rows.items():
        _copy_rows(connection, table, table_rows)
    if rows["relations"]:
        connection.execute(f"NOTIFY {CHANGE_CHANNEL}")


def replace_graph(
    connection: psycopg.Connection,
    graph: SupplyGraph,
    saved_times: Mapping[str, datetime | None],
) -> None:
    """저장된 그래프를 통째로 바꾸고, 그래프 서버에 바뀌었다고 알린다.

    중간에 실패하면 옛것이 남고 알리지 않는다.
    발표 전에는 규칙과 별명이 자주 바뀌어서 공시 전체를 다시 처리한다.
    """
    with connection.transaction():
        _delete_all(connection)
        for table, rows in _create_rows(graph, saved_times).items():
            _copy_rows(connection, table, rows)
        # 신호는 저장이 끝나야 나간다.
        connection.execute(f"NOTIFY {CHANGE_CHANNEL}")


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# 표와 칸. 다른 표가 가리키는 표를 먼저 넣는다.
_COLUMNS = {
    "graph_info": "data_start",
    "stocks": "stock_code, company_name",
    "processed_disclosures": (
        "disclosure_id, disclosed_on, contract_id, saved_at"
    ),
    "disclosure_issues": "disclosure_id, reason, detail",
    "unmatched_names": "disclosure_id, written_name, reason",
    "relations": (
        "relation_id, relation_type, from_id, to_id, contract_id, status,"
        " known_at, valid_until, evidence, source_url"
    ),
    "relation_keywords": "relation_id, position, keyword",
}


def _delete_all(connection: psycopg.Connection) -> None:
    # TRUNCATE와 달리 그래프 서버가 읽는 중이어도 기다리지 않는다.
    for table in reversed(_COLUMNS):
        connection.execute(f"DELETE FROM {table}")


def _create_rows(
    graph: SupplyGraph, saved_times: Mapping[str, datetime | None]
) -> dict[str, list[tuple]]:
    # 같은 종목코드가 두 번 있어도 종목은 하나다.
    names = {item.stock_code: item.corp_name for item in graph.companies}
    return {
        "graph_info": [(graph.data_start,)],
        "stocks": list(names.items()),
        **_create_result_rows(graph.results, saved_times),
    }


def _create_result_rows(
    results: Results, saved_times: Mapping[str, datetime | None]
) -> dict[str, list[tuple]]:
    relations = [
        relation for _, result in results for relation in result.relations
    ]
    return {
        "processed_disclosures": [
            (item.disclosure_id, item.disclosed_on, result.contract_id,
             saved_times.get(item.disclosure_id))
            for item, result in results
        ],
        "disclosure_issues": [
            (item.disclosure_id, issue.reason.value, issue.detail)
            for item, result in results for issue in result.issues
        ],
        "unmatched_names": [
            (item.disclosure_id, name.written_name, name.reason.value)
            for item, result in results for name in result.unmatched
        ],
        "relations": [_create_relation_row(item) for item in relations],
        "relation_keywords": _create_keyword_rows(relations),
    }


def _create_relation_row(relation: Relation) -> tuple:
    return (
        relation.relation_id,
        relation.relation_type.value,
        relation.from_id,
        relation.to_id,
        relation.contract_id,
        relation.status.value,
        relation.known_at,
        relation.valid_until,
        relation.evidence,
        relation.source_url,
    )


def _create_keyword_rows(relations: Iterable[Relation]) -> list[tuple]:
    rules = read_keyword_rules(KEYWORD_PATH)
    return [
        (relation.relation_id, position, keyword)
        for relation in relations
        for position, keyword in enumerate(
            find_keywords(find_content(relation) or "", rules)
        )
    ]


def _copy_rows(
    connection: psycopg.Connection, table: str, rows: Iterable[tuple]
) -> None:
    query = f"COPY {table} ({_COLUMNS[table]}) FROM STDIN"
    with connection.cursor().copy(query) as copy:
        for row in rows:
            copy.write_row(row)
