"""지금까지 안 계약의 장부. 정정과 해지를 이을 때 찾아본다.

프로그램을 다시 켜면 `원본`의 공시를 처음과 같은 규칙으로 다시 읽어 똑같은
장부를 만든다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date

from psycopg import Connection

from knowledge_graph.company_names import CompanyDirectory
from knowledge_graph.disclosures.contract_links import (
    ContractLinker,
    KnownContract,
)
from knowledge_graph.disclosures.supply_contract import (
    ContractTerms,
    parse_contract,
)
from knowledge_graph.disclosures.titles import parse_title
from knowledge_graph.errors import DisclosureError
from knowledge_graph.kinds import STAGE_CANCELLED, SUPPLY
from knowledge_graph.source_rows import Disclosure
from knowledge_graph.storage.source_reader import read_disclosures

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ContractBook:
    def __init__(self) -> None:
        self._contracts: dict[str, dict[int, KnownContract]] = {}

    def find_by_seller(self, code: str) -> Sequence[KnownContract]:
        return tuple(self._contracts.get(code, {}).values())

    def find_by_event(self, event: int) -> KnownContract | None:
        for contracts in self._contracts.values():
            if event in contracts:
                return contracts[event]
        return None

    def save(self, contract: KnownContract) -> None:
        """같은 사건의 계약이 있으면 새 모습으로 바꾼다."""
        contracts = self._contracts.setdefault(contract.terms.seller_code, {})
        contracts[contract.event] = contract

    def list_contracts(self) -> list[KnownContract]:
        return [
            contract
            for contracts in self._contracts.values()
            for contract in contracts.values()
        ]


def renew_contract(
    known: KnownContract | None,
    event: int,
    terms: ContractTerms,
    relations: Mapping[int, int],
) -> KnownContract:
    """계약 공시 하나를 더한 모습. 정정하기 전의 모습도 남겨 둔다."""
    if known is None:
        return KnownContract(event, terms, (terms.disclosed_on,), relations)
    return replace(
        known,
        terms=terms,
        disclosed_days=(*known.disclosed_days, terms.disclosed_on),
        relations=relations,
        past_terms=known.all_terms,
    )


def mark_terminated(contract: KnownContract) -> KnownContract:
    """해지된 계약은 정정이 나와도 되살리지 않는다."""
    return replace(contract, relations={}, is_terminated=True)


def read_first_day(connection: Connection) -> date:
    """우리 자료의 첫 공시 날짜. 공시가 없으면 가장 이른 날이다."""
    row = connection.execute(
        "SELECT min(published_at AT TIME ZONE 'Asia/Seoul')::date "
        "FROM 원본.disclosures"
    ).fetchone()
    return date.min if row is None or row[0] is None else row[0]


def read_contract_book(
    connection: Connection, directory: CompanyDirectory
) -> ContractBook:
    """DB에 있는 사건과 관계의 번호로 장부를 다시 만든다."""
    linker = ContractLinker(directory, read_first_day(connection))
    book = ContractBook()
    events = _read_event_numbers(connection)
    relations = _read_live_relations(connection)
    disclosures = {
        disclosure.id: disclosure
        for disclosure in read_disclosures(connection, list(events))
    }
    for disclosure_id, event in events.items():
        disclosure = disclosures[disclosure_id]
        title = parse_title(disclosure.title)
        if title is None or not title.is_supply_contract:
            continue
        terms = _read_terms(disclosure)
        if terms is None:
            continue
        if title.stage != STAGE_CANCELLED:
            _save_terms(book, event, terms, relations)
        elif not title.is_correction:
            _save_termination(book, linker, terms)
    return book


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_event_numbers(connection: Connection) -> dict[str, int]:
    """공시마다 그것이 붙은 사건. 붙인 순서대로다."""
    rows = connection.execute(
        "SELECT disclosure_id, event_id FROM 지식.event_sources "
        "WHERE disclosure_id IS NOT NULL AND status = 'active' ORDER BY seq"
    ).fetchall()
    return dict(rows)


def _read_live_relations(
    connection: Connection,
) -> dict[str, dict[int, int]]:
    """마지막 공시마다, 사는 회사와 끝나지 않은 관계의 번호."""
    rows = connection.execute(
        "SELECT disclosure_id, to_company_id, relation_id FROM ("
        "  SELECT DISTINCT ON (relation_id) r.* FROM 지식.relations r"
        "  JOIN 지식.relation_kinds k ON k.id = r.kind_id AND k.id = k.seq"
        "  WHERE k.name = %s ORDER BY relation_id, r.seq DESC"
        ") AS latest WHERE status = 'active'",
        [SUPPLY],
    ).fetchall()
    relations: dict[str, dict[int, int]] = {}
    for disclosure_id, buyer, relation in rows:
        relations.setdefault(disclosure_id, {})[buyer] = relation
    return relations


def _read_terms(disclosure: Disclosure) -> ContractTerms | None:
    """제목만 있거나 표를 읽지 못한 공시는 장부에도 없었다."""
    if disclosure.fields is None:
        return None
    try:
        return parse_contract(disclosure)
    except DisclosureError:
        return None


def _save_terms(
    book: ContractBook,
    event: int,
    terms: ContractTerms,
    relations: Mapping[str, Mapping[int, int]],
) -> None:
    live = relations.get(terms.disclosure_id, {})
    book.save(renew_contract(book.find_by_event(event), event, terms, live))


def _save_termination(
    book: ContractBook, linker: ContractLinker, terms: ContractTerms
) -> None:
    contracts = book.find_by_seller(terms.seller_code)
    contract = linker.find_terminated(terms, contracts).contract
    if contract is not None:
        book.save(mark_terminated(contract))
