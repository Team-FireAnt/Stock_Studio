"""관계 줄을 저장하고 읽는다. 지금은 파일이고 나중에 PostgreSQL로 바꾼다."""

import json
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation import (
    Relation,
    RelationStatus,
    RelationType,
)
from knowledge_graph.supply.text_file import replace_lines

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def write_relations(path: Path, relations: Iterable[Relation]) -> None:
    """넣은 순서대로 쓴다. 같은 번호의 줄이 둘이면 SupplyError."""
    relations = list(relations)
    _check_unique_ids(relations)
    replace_lines(path, (_format_relation(item) for item in relations))


def read_relations(path: Path) -> list[Relation]:
    with path.open(encoding="utf-8") as file:
        return [_parse_relation(line) for line in file]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _check_unique_ids(relations: list[Relation]) -> None:
    seen: set[str] = set()
    for relation in relations:
        if relation.relation_id in seen:
            raise SupplyError(
                "relation store: expected unique ids"
                f" but got {relation.relation_id!r} twice"
            )
        seen.add(relation.relation_id)


def _format_relation(relation: Relation) -> str:
    return json.dumps({
        "relation_id": relation.relation_id,
        "type": relation.relation_type.value,
        "from": relation.from_id,
        "to": relation.to_id,
        "contract_id": relation.contract_id,
        "status": relation.status.value,
        "known_at": relation.known_at.isoformat(),
        "valid_until": relation.valid_until.isoformat(),
        "evidence": relation.evidence,
        "source_url": relation.source_url,
    }, ensure_ascii=False)


def _parse_relation(line: str) -> Relation:
    row = json.loads(line)
    return Relation(
        relation_id=row["relation_id"],
        relation_type=RelationType(row["type"]),
        from_id=row["from"],
        to_id=row["to"],
        contract_id=row["contract_id"],
        status=RelationStatus(row["status"]),
        known_at=datetime.fromisoformat(row["known_at"]),
        valid_until=date.fromisoformat(row["valid_until"]),
        evidence=row["evidence"],
        source_url=row["source_url"],
    )
