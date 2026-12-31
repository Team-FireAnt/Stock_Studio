"""이어 붙이지 못한 것. 짐작하지 않고 남겨 두면 사람이 본다."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from knowledge_graph.errors import GraphError
from knowledge_graph.moments import convert_datetime, convert_moment
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.event_rows import SourceReference

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

UNRESOLVED_NAME = "이름"
UNRESOLVED_CORRECTION = "정정"
UNRESOLVED_TERMINATION = "해지"
UNRESOLVED_END = "종료일 없음"
UNRESOLVED_TABLE = "표"


@dataclass(frozen=True)
class Unresolved:
    """짐작해서 잇지 않고 남긴 것. `text`는 적혀 있던 그대로다."""

    what: str
    text: str
    reason: str


@dataclass(frozen=True)
class OpenItem:
    """아직 사람이 보지 않은 것. 같은 이름은 여러 글에 나와도 하나로 모은다.

    `number`와 `source`는 그 가운데 마지막 줄의 것이다.
    """

    number: int
    count: int
    last_at: int
    source: SourceReference
    item: Unresolved


@dataclass(frozen=True)
class ResolvedItem:
    """사람이 확인했다고 적은 것."""

    source: SourceReference
    item: Unresolved
    resolved_at: int


def save_unresolved(
    batch: ChangeBatch, at: int, source: SourceReference, item: Unresolved
) -> None:
    values = {
        "saved_at": at,
        "article_id": source.article,
        "disclosure_id": source.disclosure,
        "what": item.what,
        "text": item.text,
        "reason": item.reason,
    }
    batch.save_record("unresolved", values)


def read_open_items(connection: Connection) -> list[OpenItem]:
    """많이 나온 것부터. 이름이 아니면 글마다 따로다."""
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT DISTINCT ON (what, text, reason, place) *,"
        " count(*) OVER (PARTITION BY what, text, reason, place) AS count "
        "FROM (SELECT *, CASE WHEN what <> %s THEN"
        "  coalesce(disclosure_id, article_id::text) END AS place"
        "  FROM 지식.unresolved WHERE resolved_at IS NULL) AS open "
        "ORDER BY what, text, reason, place, id DESC",
        [UNRESOLVED_NAME],
    ).fetchall()
    items = [_create_open_item(row) for row in rows]
    return sorted(items, key=lambda item: (-item.count, -item.number))


def resolve_item(connection: Connection, number: int, at: int) -> int:
    """그 번호까지의 같은 것에 모두 적고, 몇 줄이었는지 돌려준다.

    줄은 지우지 않는다. 그 뒤에 또 나오면 다시 보여 준다.
    """
    count = connection.execute(
        "UPDATE 지식.unresolved AS u SET resolved_at = %s "
        "FROM 지식.unresolved AS chosen "
        "WHERE chosen.id = %s AND u.id <= chosen.id"
        " AND chosen.resolved_at IS NULL AND u.resolved_at IS NULL"
        " AND (u.what, u.text, u.reason)"
        "   = (chosen.what, chosen.text, chosen.reason)"
        " AND (u.what = %s OR (u.disclosure_id, u.article_id)"
        "   IS NOT DISTINCT FROM (chosen.disclosure_id, chosen.article_id))",
        [convert_moment(at), number, UNRESOLVED_NAME],
    ).rowcount
    if not count:
        raise GraphError(
            f"지식.unresolved {number}: expected a number from the list "
            "but found no open row"
        )
    return count


def read_resolved_items(connection: Connection) -> list[ResolvedItem]:
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT * FROM 지식.unresolved WHERE resolved_at IS NOT NULL"
    ).fetchall()
    return [
        ResolvedItem(
            source=_create_source(row),
            item=_create_item(row),
            resolved_at=convert_datetime(row["resolved_at"]),
        )
        for row in rows
    ]


def restore_resolved_items(
    connection: Connection, items: Sequence[ResolvedItem]
) -> None:
    """다시 지은 뒤에 부른다. 같은 글의 같은 것을 또 묻지 않는다."""
    connection.execute(
        "UPDATE 지식.unresolved AS u SET resolved_at = known.resolved_at "
        "FROM unnest(%s::bigint[], %s::text[], %s::text[], %s::text[],"
        " %s::timestamptz[])"
        " AS known (article, disclosure, what, text, resolved_at) "
        "WHERE u.resolved_at IS NULL"
        " AND coalesce(u.article_id, 0) = known.article"
        " AND coalesce(u.disclosure_id, '') = known.disclosure"
        " AND u.what = known.what AND u.text = known.text",
        [
            [item.source.article or 0 for item in items],
            [item.source.disclosure or "" for item in items],
            [item.item.what for item in items],
            [item.item.text for item in items],
            [convert_moment(item.resolved_at) for item in items],
        ],
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_open_item(row: Mapping[str, Any]) -> OpenItem:
    return OpenItem(
        number=row["id"],
        count=row["count"],
        last_at=convert_datetime(row["saved_at"]),
        source=_create_source(row),
        item=_create_item(row),
    )


def _create_source(row: Mapping[str, Any]) -> SourceReference:
    return SourceReference(row["article_id"], row["disclosure_id"])


def _create_item(row: Mapping[str, Any]) -> Unresolved:
    return Unresolved(row["what"], row["text"], row["reason"])
