"""사건과 그 근거, 이은 회사의 줄 (검증 2, 3, 23).

줄 하나가 그때의 모습 전체다. 고칠 때는 마지막 줄을 읽어 바꾼 칸만 다른 새
줄을 더한다.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from knowledge_graph.errors import GraphError
from knowledge_graph.readings import Reading, format_reading, parse_reading
from knowledge_graph.storage.change_writer import ChangeBatch

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EventValues:
    """적혀 있지 않은 칸은 None이다. `kind`는 종류의 번호다."""

    kind: int
    stage: str
    summary: str
    checked_by: str | None
    is_live: bool
    is_unsure: bool = False
    is_active: bool = True
    merged_into: int | None = None
    happened_on: date | None = None
    amount: Decimal | None = None
    currency: str | None = None
    counterparty: str | None = None
    subject_name: str | None = None
    people: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class SourceReference:
    """기사나 공시 하나. 둘 가운데 하나만 채운다."""

    article: int | None = None
    disclosure: str | None = None


@dataclass(frozen=True)
class EventSource:
    """사건에 붙은 기사나 공시 하나와 거기서 읽은 것.

    `read_from`은 무엇을 읽었는지다. 베낀 기사면 `duplicate_of`에 원래
    기사의 번호가 있다.
    """

    reference: SourceReference
    read_from: str
    reading: Reading
    duplicate_of: int | None = None

    def is_from(self, reference: SourceReference) -> bool:
        """그 글이거나, 그 글을 베낀 기사인가."""
        is_copy = self.duplicate_of is not None and (
            self.duplicate_of == reference.article
        )
        return self.reference == reference or is_copy


@dataclass(frozen=True)
class LinkValues:
    """회사나 테마의 번호 가운데 하나만 채운다."""

    role: str
    source: SourceReference
    evidence: str
    company: int | None = None
    theme: int | None = None
    is_active: bool = True


def create_event(
    batch: ChangeBatch, known_at: int, event: EventValues
) -> int:
    return batch.create("events", _create_event_columns(known_at, event))


def append_event(
    batch: ChangeBatch, number: int, known_at: int, event: EventValues
) -> None:
    batch.append("events", number, _create_event_columns(known_at, event))


def append_event_source(
    batch: ChangeBatch,
    number: int,
    known_at: int,
    source: EventSource,
    is_active: bool = True,
) -> None:
    values = {
        "known_at": known_at,
        "article_id": source.reference.article,
        "disclosure_id": source.reference.disclosure,
        "duplicate_of": source.duplicate_of,
        "evidence": source.reading.evidence,
        "read_from": source.read_from,
        "reading": format_reading(source.reading),
        "status": _format_status(is_active),
    }
    batch.append("event_sources", number, values)


def append_event_link(
    batch: ChangeBatch, number: int, known_at: int, link: LinkValues
) -> None:
    values = {
        "known_at": known_at,
        "company_id": link.company,
        "theme_id": link.theme,
        "role": link.role,
        "article_id": link.source.article,
        "disclosure_id": link.source.disclosure,
        "evidence": link.evidence,
        "status": _format_status(link.is_active),
    }
    batch.append("event_links", number, values)


def read_event_sources(
    connection: Connection, number: int
) -> list[EventSource]:
    """지금 붙어 있는 기사와 공시. 나온 순서다."""
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT latest.* FROM ("
        "  SELECT DISTINCT ON (article_id, disclosure_id) *"
        "  FROM 지식.event_sources WHERE event_id = %s"
        "  ORDER BY article_id, disclosure_id, seq DESC"
        ") AS latest "
        "LEFT JOIN 원본.articles a ON a.id = latest.article_id "
        "LEFT JOIN 원본.disclosures d ON d.id = latest.disclosure_id "
        "WHERE latest.status = 'active' "
        "ORDER BY coalesce(a.published_at, d.published_at), latest.seq",
        [number],
    ).fetchall()
    return [_create_event_source(row) for row in rows]


def find_source_events(
    connection: Connection, reference: SourceReference
) -> list[int]:
    """이 기사나 공시가 지금 붙어 있는 사건."""
    rows = connection.execute(
        "SELECT event_id FROM ("
        "  SELECT DISTINCT ON (event_id) event_id, status"
        "  FROM 지식.event_sources"
        "  WHERE article_id = %s OR disclosure_id = %s"
        "  ORDER BY event_id, seq DESC"
        ") AS latest WHERE status = 'active' ORDER BY event_id",
        [reference.article, reference.disclosure],
    ).fetchall()
    return [row[0] for row in rows]


def read_event_links(
    connection: Connection, number: int
) -> list[LinkValues]:
    """지금 이어져 있는 회사와 테마. 이은 기사나 공시마다 한 줄이다."""
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT * FROM ("
        "  SELECT DISTINCT ON"
        "    (company_id, theme_id, article_id, disclosure_id) *"
        "  FROM 지식.event_links WHERE event_id = %s"
        "  ORDER BY company_id, theme_id, article_id, disclosure_id,"
        "    seq DESC"
        ") AS latest WHERE status = 'active' ORDER BY seq",
        [number],
    ).fetchall()
    return [_create_link(row) for row in rows]


def read_event(connection: Connection, number: int) -> EventValues:
    """마지막 줄. 없는 번호면 에러다."""
    cursor = connection.cursor(row_factory=dict_row)
    row = cursor.execute(
        "SELECT * FROM 지식.events WHERE event_id = %s "
        "ORDER BY seq DESC LIMIT 1",
        [number],
    ).fetchone()
    if row is None:
        raise GraphError(f"event {number}: expected a row but found none")
    return _create_event_values(row)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_event_columns(
    known_at: int, event: EventValues
) -> dict[str, Any]:
    return {
        "known_at": known_at,
        "kind_id": event.kind,
        "stage": event.stage,
        "checked": event.checked_by is not None,
        "checked_by": event.checked_by,
        "summary": event.summary,
        "status": _format_status(event.is_active),
        "merged_into": event.merged_into,
        "live": event.is_live,
        "happened_on": event.happened_on,
        "amount": event.amount,
        "currency": event.currency,
        "counterparty": event.counterparty,
        "subject_name": event.subject_name,
        "people": list(event.people) or None,
        "unsure": event.is_unsure,
    }


def _create_event_source(row: Mapping[str, Any]) -> EventSource:
    return EventSource(
        reference=SourceReference(row["article_id"], row["disclosure_id"]),
        read_from=row["read_from"],
        reading=parse_reading(row["reading"]),
        duplicate_of=row["duplicate_of"],
    )


def _create_link(row: Mapping[str, Any]) -> LinkValues:
    return LinkValues(
        role=row["role"],
        source=SourceReference(row["article_id"], row["disclosure_id"]),
        evidence=row["evidence"],
        company=row["company_id"],
        theme=row["theme_id"],
    )


def _format_status(is_active: bool) -> str:
    return "active" if is_active else "removed"


def _create_event_values(row: Mapping[str, Any]) -> EventValues:
    return EventValues(
        kind=row["kind_id"],
        stage=row["stage"],
        summary=row["summary"],
        checked_by=row["checked_by"],
        is_live=row["live"],
        is_unsure=row["unsure"],
        is_active=row["status"] == "active",
        merged_into=row["merged_into"],
        happened_on=row["happened_on"],
        amount=row["amount"],
        currency=row["currency"],
        counterparty=row["counterparty"],
        subject_name=row["subject_name"],
        people=tuple(row["people"] or ()),
    )
