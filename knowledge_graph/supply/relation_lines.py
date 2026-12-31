"""공시에 적힌 값으로 새 관계 줄을 만든다."""

from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime

from knowledge_graph.supply.contract_period import ContractPeriod
from knowledge_graph.supply.counterparty import Buyer
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.relation import (
    Relation,
    RelationStatus,
    RelationType,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_active_relations(
    disclosure: Disclosure,
    buyers: Iterable[Buyer],
    contract_id: str,
    period: ContractPeriod,
) -> tuple[Relation, ...]:
    seller = disclosure.seller_stock_code
    return tuple(
        Relation(
            relation_id=_create_relation_id(
                disclosure, seller, buyer.company.stock_code
            ),
            relation_type=RelationType.SUPPLY,
            from_id=seller,
            to_id=buyer.company.stock_code,
            contract_id=contract_id,
            status=RelationStatus.ACTIVE,
            known_at=period.known_at,
            valid_until=period.valid_until,
            evidence=_create_evidence(disclosure, buyer.written_name),
            source_url=disclosure.source_url,
        )
        for buyer in buyers
    )


def create_cancelled_relations(
    disclosure: Disclosure,
    old_relations: Iterable[Relation],
    known_at: datetime,
    reason: str,
) -> tuple[Relation, ...]:
    """옛 줄은 그대로 두고, 끝났다고 적은 새 줄을 만든다."""
    return tuple(
        replace(
            old,
            relation_id=_create_relation_id(
                disclosure, old.from_id, old.to_id
            ),
            status=RelationStatus.CANCELLED,
            known_at=known_at,
            evidence=f"{disclosure.disclosed_on} 공시, {reason}",
            source_url=disclosure.source_url,
        )
        for old in old_relations
    )


def find_content(relation: Relation) -> str | None:
    """근거 문장에 적은 계약 내용. 공시에 적혀 있지 않으면 None이다."""
    _, found, content = relation.evidence.partition(_CONTENT_START)
    if not found:
        return None
    before, found, owner = content.rpartition(_OWNER_START)
    return before if found and owner.endswith(_OWNER_END) else content


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# graph_server/src/relation.rs의 find_content도 이 글자로 자른다.
_CONTENT_START = ", 내용: "
_OWNER_START = ", 자회사 "
_OWNER_END = "의 계약"


def _create_relation_id(
    disclosure: Disclosure, from_id: str, to_id: str
) -> str:
    relation_type = RelationType.SUPPLY.value
    return f"{disclosure.disclosure_id}:{relation_type}:{from_id}:{to_id}"


def _create_evidence(disclosure: Disclosure, buyer_name: str) -> str:
    # graph_server/src/relation.rs가 "내용: " 뒤를 잘라 화면에 보여 준다.
    parts = [
        f"{disclosure.disclosed_on} 공시",
        f"파는 회사: {disclosure.seller_name}",
        f"사는 회사: {buyer_name}",
    ]
    if disclosure.content:
        parts.append(f"내용: {disclosure.content}")
    if disclosure.subsidiary:
        parts.append(f"자회사 {disclosure.subsidiary}의 계약")
    return ", ".join(parts)
