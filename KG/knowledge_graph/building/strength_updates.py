"""굵기의 기준이 바뀌면 살아 있는 계약의 굵기를 다시 매긴다 (검증 17, 28).

공급의 굵기는 관계의 줄에 적혀 있어서, 값을 바꿔도 저절로 달라지지 않는다.
"""

from dataclasses import replace

from knowledge_graph.building.contract_book import ContractBook
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.disclosures.supply_contract import (
    SupplyStrengths,
    calculate_strengths,
)
from knowledge_graph.kinds import SUPPLY
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.relation_rows import (
    RelationValues,
    append_relation,
    read_live_relations,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

SUPPLY_SCALE = "supply_strength_scale"


def update_supply_strengths(
    workspace: Workspace, batch: ChangeBatch, book: ContractBook, known_at: int
) -> None:
    """`known_at`에 쓰는 기준으로. 앞 줄은 그대로라 옛 답은 바뀌지 않는다."""
    scale = workspace.graph.parameters.find(known_at).supply_strength_scale
    kind = workspace.find_relation_kind(SUPPLY)
    live = read_live_relations(workspace.connection, kind)
    for contract in book.list_contracts():
        terms = contract.terms
        match = workspace.directory.find_all(terms.buyer_text or "")
        is_only_buyer = len(contract.relations) == 1 and not match.has_others
        strengths = calculate_strengths(terms, scale, is_only_buyer)
        for relation in contract.relations.values():
            last = live[relation]
            _update_strength(batch, relation, last, strengths, known_at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _update_strength(
    batch: ChangeBatch,
    relation: int,
    last: RelationValues,
    strengths: SupplyStrengths,
    known_at: int,
) -> None:
    """기간이 끝난 계약은 두고, 달라진 것만 새 줄을 더한다."""
    if last.ends_at is not None and last.ends_at <= known_at:
        return
    changed = replace(
        last,
        strength=strengths.to_buyer,
        strength_back=strengths.to_seller,
    )
    if changed != last:
        append_relation(batch, relation, known_at, changed)
