"""관계 한 줄의 모양. 한번 만든 줄은 고치지 않는다."""

from dataclasses import dataclass, fields
from datetime import date, datetime
from enum import Enum

from knowledge_graph.supply.errors import SupplyError


class RelationType(Enum):
    SUPPLY = "supply"


class RelationStatus(Enum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Relation:
    """from_id가 파는 쪽, to_id가 사는 쪽이다.

    지금은 둘 다 종목코드다. 나중에 테마나 사건이 올 수 있어서 이름에
    회사라고 적지 않는다. 빈 칸이 있으면 SupplyError.
    """

    relation_id: str
    relation_type: RelationType
    from_id: str
    to_id: str
    contract_id: str
    status: RelationStatus
    known_at: datetime
    valid_until: date
    evidence: str
    source_url: str

    def __post_init__(self) -> None:
        # 근거가 없는 관계는 만들지 않는다.
        for field in fields(self):
            if getattr(self, field.name) in (None, ""):
                raise SupplyError(
                    f"relation {self.relation_id!r}:"
                    f" expected {field.name} but it is empty"
                )
