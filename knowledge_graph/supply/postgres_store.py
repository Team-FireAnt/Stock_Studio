"""그래프를 PostgreSQL에 저장한다."""

from collections.abc import Iterable
from pathlib import Path

import psycopg

from knowledge_graph.supply.relation import Relation
from knowledge_graph.supply.supply_graph import SupplyGraph

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def replace_graph(connection: psycopg.Connection, graph: SupplyGraph) -> None:
    """저장된 그래프를 통째로 바꾸고, 그래프 서버에 바뀌었다고 알린다.

    중간에 실패하면 옛것이 남고 알리지 않는다.
    발표 전에는 규칙과 별명이 자주 바뀌어서 공시 전체를 다시 처리한다.
    """
    with connection.transaction():
        connection.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))
        _delete_all(connection)
        for table, rows in _create_rows(graph).items():
            _copy_rows(connection, table, rows)
        # 신호는 저장이 끝나야 나간다.
        connection.execute(f"NOTIFY {_CHANGE_CHANNEL}")


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# graph_server/src/watcher.rs가 같은 이름으로 기다린다.
_CHANGE_CHANNEL = "graph_changed"

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# 표와 칸. 다른 표가 가리키는 processed_disclosures를 먼저 넣는다.
_COLUMNS = {
    "graph_info": "data_start",
    "stocks": "stock_code, company_name",
    "processed_disclosures": "disclosure_id, disclosed_on, contract_id",
    "disclosure_issues": "disclosure_id, reason, detail",
    "unmatched_names": "disclosure_id, written_name, reason",
    "relations": (
        "relation_id, relation_type, from_id, to_id, contract_id, status,"
        " known_at, valid_until, evidence, source_url"
    ),
}


def _delete_all(connection: psycopg.Connection) -> None:
    # TRUNCATE와 달리 그래프 서버가 읽는 중이어도 기다리지 않는다.
    for table in reversed(_COLUMNS):
        connection.execute(f"DELETE FROM {table}")


def _create_rows(graph: SupplyGraph) -> dict[str, list[tuple]]:
    # 같은 종목코드가 두 번 있어도 종목은 하나다.
    names = {item.stock_code: item.corp_name for item in graph.companies}
    return {
        "graph_info": [(graph.data_start,)],
        "stocks": list(names.items()),
        "processed_disclosures": [
            (item.disclosure_id, item.disclosed_on, result.contract_id)
            for item, result in graph.results
        ],
        "disclosure_issues": [
            (item.disclosure_id, issue.reason.value, issue.detail)
            for item, result in graph.results for issue in result.issues
        ],
        "unmatched_names": [
            (item.disclosure_id, name.written_name, name.reason.value)
            for item, result in graph.results for name in result.unmatched
        ],
        "relations": [_create_relation_row(item) for item in graph.relations],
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


def _copy_rows(
    connection: psycopg.Connection, table: str, rows: Iterable[tuple]
) -> None:
    query = f"COPY {table} ({_COLUMNS[table]}) FROM STDIN"
    with connection.cursor().copy(query) as copy:
        for row in rows:
            copy.write_row(row)
