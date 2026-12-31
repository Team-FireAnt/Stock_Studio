"""관계의 줄. 종류가 늘어도 같은 표에 적는다 (검증 2, 3)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from knowledge_graph.errors import GraphError
from knowledge_graph.moments import convert_datetime
from knowledge_graph.storage.change_writer import ChangeBatch

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RelationValues:
    """회사와 테마는 번호다. 굵기를 모르면 None이다."""

    kind: int
    from_company: int
    starts_at: int
    evidence: str
    to_company: int | None = None
    to_theme: int | None = None
    ends_at: int | None = None
    is_active: bool = True
    strength: float | None = None
    strength_back: float | None = None
    label: str | None = None
    link: str | None = None
    disclosure: str | None = None
    article: int | None = None
    is_computed_later: bool = False


def create_relation(
    batch: ChangeBatch, known_at: int, relation: RelationValues
) -> int:
    return batch.create("relations", _create_columns(known_at, relation))


def append_relation(
    batch: ChangeBatch, number: int, known_at: int, relation: RelationValues
) -> None:
    batch.append("relations", number, _create_columns(known_at, relation))


def read_relation(connection: Connection, number: int) -> RelationValues:
    """마지막 줄. 없는 번호면 에러다."""
    cursor = connection.cursor(row_factory=dict_row)
    row = cursor.execute(
        "SELECT * FROM 지식.relations WHERE relation_id = %s "
        "ORDER BY seq DESC LIMIT 1",
        [number],
    ).fetchone()
    if row is None:
        raise GraphError(f"relation {number}: expected a row but found none")
    return _create_values(row)


def read_live_relations(
    connection: Connection, kind: int
) -> dict[int, RelationValues]:
    """그 종류에서 아직 끝나지 않은 관계의 마지막 줄. 번호마다 하나다."""
    cursor = connection.cursor(row_factory=dict_row)
    rows = cursor.execute(
        "SELECT * FROM ("
        "  SELECT DISTINCT ON (relation_id) * FROM 지식.relations"
        "  WHERE kind_id = %s ORDER BY relation_id, seq DESC"
        ") AS latest WHERE status = 'active' ORDER BY relation_id",
        [kind],
    ).fetchall()
    return {row["relation_id"]: _create_values(row) for row in rows}


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_columns(
    known_at: int, relation: RelationValues
) -> dict[str, Any]:
    return {
        "known_at": known_at,
        "kind_id": relation.kind,
        "from_company_id": relation.from_company,
        "to_company_id": relation.to_company,
        "to_theme_id": relation.to_theme,
        "starts_at": relation.starts_at,
        "ends_at": relation.ends_at,
        "status": "active" if relation.is_active else "ended",
        "strength": relation.strength,
        "strength_back": relation.strength_back,
        "label": relation.label,
        "evidence": relation.evidence,
        "link": relation.link,
        "disclosure_id": relation.disclosure,
        "article_id": relation.article,
        "computed_later": relation.is_computed_later,
    }


def _create_values(row: Mapping[str, Any]) -> RelationValues:
    ends_at = row["ends_at"]
    return RelationValues(
        kind=row["kind_id"],
        from_company=row["from_company_id"],
        to_company=row["to_company_id"],
        to_theme=row["to_theme_id"],
        starts_at=convert_datetime(row["starts_at"]),
        ends_at=None if ends_at is None else convert_datetime(ends_at),
        is_active=row["status"] == "active",
        strength=row["strength"],
        strength_back=row["strength_back"],
        label=row["label"],
        evidence=row["evidence"],
        link=row["link"],
        disclosure=row["disclosure_id"],
        article=row["article_id"],
        is_computed_later=row["computed_later"],
    )
