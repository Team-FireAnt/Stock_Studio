"""선과 성적을 PostgreSQL에 더하고 읽는다. (검증 59, 60, 62)

있던 줄은 고치지도 지우지도 않는다.
"""

from collections.abc import Iterable
from datetime import date
from pathlib import Path

import psycopg

from knowledge_graph.co_movement.link_check import LinkResult
from knowledge_graph.co_movement.link_score import Link
from knowledge_graph.co_movement.parameter_history import ParameterRecord
from knowledge_graph.co_movement.saved_month import SavedMonth
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.postgres_store import CHANGE_CHANNEL

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def prepare_tables(
    connection: psycopg.Connection, history: Iterable[ParameterRecord]
) -> None:
    """표가 없으면 만들고 새 값을 더한다. 있던 값이 바뀌었으면 PriceError."""
    connection.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))
    # 두 번 켜져도 같은 달을 함께 저장하지 않게, 끝날 때까지 혼자 쓴다.
    connection.execute("LOCK TABLE co_movements IN EXCLUSIVE MODE")
    saved = {
        row[0]: row
        for row in connection.execute("SELECT * FROM co_movement_parameters")
    }
    rows = {record.number: _create_parameter_row(record) for record in history}
    for number, row in saved.items():
        if rows.get(number) != row:
            raise PriceError(
                f"parameter {number}: expected the saved values {row}"
                f" but got {rows.get(number)}"
            )
    _insert_rows(
        connection, "co_movement_parameters",
        [row for number, row in rows.items() if number not in saved],
    )


def read_unknown_shares(
    connection: psycopg.Connection,
) -> dict[date, float]:
    """저장한 달 → 점수를 모르는 짝의 비율. 오래된 달부터."""
    return dict(connection.execute(
        "SELECT started_on, avg((score IS NULL)::int)::float8"
        " FROM co_movements GROUP BY started_on ORDER BY started_on"
    ))


def append_months(
    connection: psycopg.Connection, months: Iterable[SavedMonth]
) -> None:
    _insert_rows(connection, "co_movements", [
        (
            month.started_on,
            item.link.seller, item.link.buyer, item.link.score,
            item.seller_days.hits, item.seller_days.misses,
            item.buyer_days.hits, item.buyer_days.misses,
            month.known_at, month.is_backfilled, month.parameter_no,
        )
        for month in months for item in month.links
    ])
    # 새 선이 있으면 그래프 서버가 다시 읽게 한다.
    connection.execute(f"NOTIFY {CHANGE_CHANNEL}")


def read_unchecked_months(
    connection: psycopg.Connection,
) -> dict[date, tuple[list[Link], float]]:
    """성적이 없는 달 → (저장한 선, 그때의 기준값)."""
    months: dict[date, tuple[list[Link], float]] = {}
    for started_on, seller, buyer, score, threshold in connection.execute(
        "SELECT started_on, seller, buyer, score, threshold"
        " FROM co_movements JOIN co_movement_parameters USING (parameter_no)"
        " WHERE started_on NOT IN (SELECT started_on FROM co_movement_scores)"
        " ORDER BY started_on, seller, buyer"
    ):
        links, _ = months.setdefault(started_on, ([], threshold))
        links.append(Link(seller, buyer, score))
    return months


def append_result(
    connection: psycopg.Connection, started_on: date, result: LinkResult
) -> None:
    _insert_rows(connection, "co_movement_scores", [(
        started_on,
        result.linked.hits, result.linked.total,
        result.unlinked.hits, result.unlinked.total,
        result.linked_pairs, result.unlinked_pairs, result.unknown_pairs,
    )])


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def _create_parameter_row(record: ParameterRecord) -> tuple:
    return (
        record.number, record.parameters.window, record.parameters.threshold,
        record.chosen_until, record.effective_on, record.decided_on,
    )


def _insert_rows(
    connection: psycopg.Connection, table: str, rows: list[tuple]
) -> None:
    with connection.cursor().copy(f"COPY {table} FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)
