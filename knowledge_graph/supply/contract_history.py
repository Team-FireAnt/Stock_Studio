"""지금까지 처리한 공시와 계약을 기억한다."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.relation import Relation, RelationStatus


@dataclass(frozen=True)
class ContractEntry:
    """계약 하나를 말하는 공시 하나.

    buyer_key는 사는 쪽을 비교할 때만 쓴다. 비공개면 비어 있다.
    """

    contract_id: str
    disclosure: Disclosure
    buyer_key: frozenset[str]


class ContractHistory:
    """상장사를 못 찾은 계약도 기억한다. 나중에 정정될 수 있다."""

    def __init__(self) -> None:
        self._processed_ids: set[str] = set()
        self._cancelled_ids: set[str] = set()
        self._entries: dict[str, list[ContractEntry]] = defaultdict(list)
        self._latest: dict[str, dict[str, Relation]] = defaultdict(dict)

    def has_disclosure(self, disclosure_id: str) -> bool:
        return disclosure_id in self._processed_ids

    def is_cancelled(self, contract_id: str) -> bool:
        return contract_id in self._cancelled_ids

    def find_entries(self, seller_corp_code: str) -> list[ContractEntry]:
        """그 회사가 판 계약의 공시. 처리한 순서대로 나온다."""
        return list(self._entries.get(seller_corp_code, ()))

    def find_active_relations(self, contract_id: str) -> list[Relation]:
        """사는 회사마다 가장 늦은 줄 중 해지되지 않은 것."""
        latest = self._latest.get(contract_id, {})
        return [
            relation for relation in latest.values()
            if relation.status is RelationStatus.ACTIVE
        ]

    def add_disclosure(self, disclosure_id: str) -> None:
        self._processed_ids.add(disclosure_id)

    def add_entry(self, entry: ContractEntry) -> None:
        seller = entry.disclosure.seller_corp_code
        self._entries[seller].append(entry)

    def add_relations(self, relations: Iterable[Relation]) -> None:
        for relation in relations:
            self._latest[relation.contract_id][relation.to_id] = relation

    def add_cancellation(self, contract_id: str) -> None:
        self._cancelled_ids.add(contract_id)
