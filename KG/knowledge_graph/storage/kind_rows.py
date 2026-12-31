"""사건의 종류. 새 종류는 AI가 내고 사람이 고른다(명세 5.3)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from knowledge_graph.moments import convert_datetime, convert_moment
from knowledge_graph.storage.change_writer import ChangeBatch

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

KIND_CONFIRMED = "확인됨"
KIND_NEW = "새 종류"
KIND_MERGED = "합침"
KIND_DROPPED = "버림"


@dataclass(frozen=True)
class KindValues:
    """`approved_by`가 None이면 사람이 고른 것이 아니다."""

    name: str
    meaning: str
    status: str
    starts_at: int
    merged_into: int | None = None
    reason: str | None = None
    approved_by: str | None = None


@dataclass(frozen=True)
class NumberedKind:
    """종류의 번호와, 가장 늦게 시작하는 줄."""

    number: int
    values: KindValues


def create_event_kind(batch: ChangeBatch, values: KindValues) -> int:
    return batch.create("event_kinds", _create_columns(values))


def append_event_kind(
    batch: ChangeBatch, number: int, values: KindValues
) -> None:
    batch.append("event_kinds", number, _create_columns(values))


def read_event_kinds(connection: Connection) -> list[NumberedKind]:
    """만든 순서. 아직 시작하지 않은 줄도 그 종류의 모습으로 친다."""
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT DISTINCT ON (id) * FROM 지식.event_kinds "
        "ORDER BY id, starts_at DESC, seq DESC"
    ).fetchall()
    return [NumberedKind(row["id"], _create_values(row)) for row in rows]


def read_confirmed_kinds(
    connection: Connection, at: int
) -> list[tuple[str, str]]:
    """그 시각에 사람이 확인해 둔 종류의 이름과 뜻."""
    return connection.execute(
        "SELECT name, meaning FROM ("
        "  SELECT DISTINCT ON (id) * FROM 지식.event_kinds"
        "  WHERE starts_at <= %s ORDER BY id, starts_at DESC, seq DESC"
        ") AS latest WHERE status = %s ORDER BY id",
        [convert_moment(at), KIND_CONFIRMED],
    ).fetchall()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_columns(values: KindValues) -> dict[str, object]:
    return {
        "name": values.name,
        "meaning": values.meaning,
        "status": values.status,
        "merged_into": values.merged_into,
        "starts_at": values.starts_at,
        "reason": values.reason,
        "approved_by": values.approved_by,
    }


def _create_values(row: Mapping[str, Any]) -> KindValues:
    return KindValues(
        name=row["name"],
        meaning=row["meaning"],
        status=row["status"],
        starts_at=convert_datetime(row["starts_at"]),
        merged_into=row["merged_into"],
        reason=row["reason"],
        approved_by=row["approved_by"],
    )
