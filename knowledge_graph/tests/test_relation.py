from dataclasses import FrozenInstanceError, replace
from datetime import date

import pytest

from knowledge_graph.supply.contract_period import calculate_known_at
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation import (
    Relation,
    RelationStatus,
    RelationType,
)


@pytest.fixture
def relation() -> Relation:
    return Relation(
        relation_id="20260114800028:supply:042700:000660",
        relation_type=RelationType.SUPPLY,
        from_id="042700",
        to_id="000660",
        contract_id="20260114800028",
        status=RelationStatus.ACTIVE,
        known_at=calculate_known_at(date(2026, 1, 14)),
        valid_until=date(2026, 4, 1),
        evidence="계약상대: SK하이닉스(SK Hynix Inc.)",
        source_url="https://dart.fss.or.kr/dsaf001/main.do"
        "?rcpNo=20260114800028",
    )


def test_v7_relation_cannot_be_changed(relation):
    with pytest.raises(FrozenInstanceError):
        relation.valid_until = date(2026, 5, 1)


@pytest.mark.parametrize("name", ["evidence", "source_url", "known_at"])
def test_relation_without_evidence_is_an_error(relation, name):
    with pytest.raises(SupplyError, match=name):
        replace(relation, **{name: None})
