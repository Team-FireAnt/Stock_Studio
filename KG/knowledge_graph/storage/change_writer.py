"""`지식`에 쓰는 하나뿐인 길 (검증 2, 10, 19).

바뀐 것의 번호는 여기서만, 한 프로그램만 붙인다. 여러 곳에서 붙이면 늦게
저장된 번호를 받는 쪽이 건너뛸 수 있다(명세 9.2).
"""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from psycopg import Connection, sql
from psycopg.types.json import Jsonb

from knowledge_graph.errors import SecondWriterError
from knowledge_graph.moments import convert_moment

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ChangeBatch:
    """한 묶음에 넣는 줄들. 통째로 들어가거나 통째로 빠진다."""

    def __init__(
        self, connection: Connection, last_change: int, saved_at: int
    ) -> None:
        self._connection = connection
        self._saved_at = saved_at
        self.last_change = last_change

    def create(self, table: str, values: Mapping[str, Any]) -> int:
        """새로 생긴 것의 첫 줄. 그 줄의 seq가 그것의 번호가 된다."""
        number = self._take_number(table, None)
        self._insert(table, number, number, values)
        return number

    def append(
        self, table: str, number: int, values: Mapping[str, Any]
    ) -> int:
        """이미 있는 것의 새 줄. 옛 줄은 그대로 둔다."""
        seq = self._take_number(table, number)
        self._insert(table, number, seq, values)
        return seq

    def append_together(
        self, table: str, number: int, rows: Sequence[Mapping[str, Any]]
    ) -> None:
        """한 번에 계산한 줄들을 한 번호로 넣는다. 빈 목록은 넣지 않는다."""
        if not rows:
            return
        seq = self._take_number(table, number)
        for values in rows:
            self._insert(table, number, seq, values)

    def save_record(self, table: str, values: Mapping[str, Any]) -> None:
        """번호를 붙이지 않는 기록(AI의 답, 뺀 이유, 못 이은 것, 시험)."""
        _insert_row(self._connection, table, values)

    def _take_number(self, table: str, number: int | None) -> int:
        self.last_change += 1
        change = {
            "seq": self.last_change,
            "saved_at": self._saved_at,
            "table": table,
            "id": self.last_change if number is None else number,
        }
        _insert_row(self._connection, "changes", change)
        return self.last_change

    def _insert(
        self, table: str, number: int, seq: int, values: Mapping[str, Any]
    ) -> None:
        column = _NUMBER_COLUMNS.get(table)
        own_number = {} if column is None else {column: number}
        _insert_row(
            self._connection, table, {**own_number, "seq": seq, **values}
        )


class ChangeWriter:
    """번호를 붙이는 프로그램. 이미 하나 돌고 있으면 만들어지지 않는다."""

    def __init__(self, connection: Connection) -> None:
        _take_writer_lock(connection)
        self._connection = connection
        self._last_change = read_last_change(connection)

    @contextmanager
    def open_batch(self, saved_at: int) -> Iterator[ChangeBatch]:
        """실패하면 번호도 되돌아가서 빈 번호가 생기지 않는다."""
        batch = ChangeBatch(self._connection, self._last_change, saved_at)
        with self._connection.pipeline(), self._connection.transaction():
            yield batch
        self._last_change = batch.last_change

    def close(self) -> None:
        self._connection.execute(
            "SELECT pg_advisory_unlock(%s)", [_WRITER_LOCK]
        )


def read_last_change(connection: Connection) -> int:
    """아직 하나도 없으면 0."""
    row = connection.execute("SELECT max(seq) FROM 지식.changes").fetchone()
    return 0 if row is None or row[0] is None else row[0]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_WRITER_LOCK = 20261230
_NUMBER_COLUMNS = {
    "companies": "id",
    "coverage": "coverage_id",
    "event_kinds": "id",
    "event_links": "event_id",
    "event_scores": "event_id",
    "event_sources": "event_id",
    "events": "event_id",
    "issues": "issue_id",
    "relation_kinds": "id",
    "relations": "relation_id",
    "themes": "id",
    "trading_gaps": "gap_id",
}
_TIME_COLUMNS = frozenset(
    {
        "asked_at",
        "decided_at",
        "ends_at",
        "known_at",
        "ran_at",
        "resumed_at",
        "saved_at",
        "starts_at",
        "stopped_at",
    }
)
_JSON_COLUMNS = frozenset(
    {"reading", "reasons", "result", "value", "values"}
)


def _insert_row(
    connection: Connection, table: str, values: Mapping[str, Any]
) -> None:
    statement = sql.SQL("INSERT INTO 지식.{} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(name) for name in values),
        sql.SQL(", ").join(sql.Placeholder() for _ in values),
    )
    row = [_convert_value(name, value) for name, value in values.items()]
    connection.execute(statement, row)


def _convert_value(column: str, value: Any) -> Any:
    if value is None:
        return None
    if column in _TIME_COLUMNS:
        return convert_moment(value)
    if column in _JSON_COLUMNS:
        return Jsonb(value)
    return value


def _take_writer_lock(connection: Connection) -> None:
    row = connection.execute(
        "SELECT pg_try_advisory_lock(%s)", [_WRITER_LOCK]
    ).fetchone()
    if row is None or not row[0]:
        raise SecondWriterError(
            "지식.changes: expected to be the only writer "
            "but another program is already numbering changes"
        )
