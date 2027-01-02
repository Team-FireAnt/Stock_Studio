"""공급계약 공시에서 사건과 공급 관계를 만든다 (검증 2, 3, 18, 28)."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from knowledge_graph.building.contract_book import (
    ContractBook,
    mark_terminated,
    read_first_day,
    renew_contract,
)
from knowledge_graph.building.correction_finder import find_corrected_event
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.company_names import NameMatch
from knowledge_graph.disclosures.contract_links import (
    ContractLink,
    ContractLinker,
    KnownContract,
)
from knowledge_graph.disclosures.supply_contract import (
    ContractTerms,
    calculate_strengths,
    parse_contract,
)
from knowledge_graph.disclosures.titles import DisclosureTitle
from knowledge_graph.kinds import STAGE_CANCELLED, SUPPLY
from knowledge_graph.moments import find_day_start
from knowledge_graph.readings import FoundName, Reading
from knowledge_graph.source_rows import Disclosure
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.event_rows import SourceReference
from knowledge_graph.storage.relation_rows import (
    RelationValues,
    append_relation,
    create_relation,
    read_relation,
)
from knowledge_graph.storage.review_rows import (
    UNRESOLVED_CORRECTION,
    UNRESOLVED_END,
    UNRESOLVED_NAME,
    UNRESOLVED_TERMINATION,
    Unresolved,
    save_unresolved,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ContractDisclosure:
    """공급계약 공시 하나와, 거기서 읽은 것. `seller`는 회사의 번호다."""

    disclosure: Disclosure
    title: DisclosureTitle
    terms: ContractTerms
    seller: int

    @property
    def source(self) -> SourceReference:
        return SourceReference(disclosure=self.disclosure.id)


@dataclass(frozen=True)
class ContractPlan:
    """무엇을 할지. DB에 쓰기 전에 정한다.

    `event`는 정정할 사건이고 None이면 새 사건이다. `contract`는 고치거나 끝낼
    계약이다. `problem`은 어느 계약인지 정하지 못한 까닭이다.
    """

    item: ContractDisclosure
    reading: Reading
    event: int | None = None
    contract: KnownContract | None = None
    problem: Unresolved | None = None


class ContractBuilder:
    def __init__(self, workspace: Workspace, book: ContractBook) -> None:
        self._workspace = workspace
        self._book = book
        self._first_day: date | None = None

    def create_plan(
        self, disclosure: Disclosure, title: DisclosureTitle, seller: int
    ) -> ContractPlan:
        """표를 읽지 못하면 DisclosureError다."""
        terms = parse_contract(disclosure)
        item = ContractDisclosure(disclosure, title, terms, seller)
        reading = self._create_reading(item)
        if title.stage != STAGE_CANCELLED:
            return self._plan_contract(item, reading)
        if title.is_correction:
            return self._plan_corrected_end(item, reading)
        return self._plan_end(item, reading)

    def save_relations(
        self,
        batch: ChangeBatch,
        plan: ContractPlan,
        event: int,
        known_at: int,
    ) -> None:
        """공급 관계를 만들거나 고치거나 끝낸다."""
        title, known = plan.item.title, plan.contract
        if title.stage == STAGE_CANCELLED:
            # 해지 공시의 정정은 이미 끝낸 관계를 바꾸지 않는다
            if known is not None and not title.is_correction:
                self._end_contract(batch, plan.item, known, known_at)
            return
        relations: Mapping[int, int] = {}
        if known is None or not known.is_terminated:
            relations = self._save_supply(batch, plan.item, known, known_at)
        terms = plan.item.terms
        self._book.save(renew_contract(known, event, terms, relations))

    def _create_reading(self, item: ContractDisclosure) -> Reading:
        """표에 있는 것만 적는다. 계약 상대는 우리 목록에 있을 때만 잇는다."""
        terms, title = item.terms, item.disclosure.title
        amount = None if terms.amount is None else Decimal(terms.amount)
        return Reading(
            kind=item.title.kind,
            stage=item.title.stage,
            summary=_format_summary(item),
            evidence=terms.content or title,
            subjects=(FoundName(item.seller, title),),
            partners=self._find_partners(item).companies,
            happened_on=terms.contracted_on or terms.disclosed_on,
            amount=amount,
            amount_unit=None if amount is None else Decimal(1),
            currency=None if amount is None else "KRW",
            counterparty=terms.buyer_text,
            subject_name=terms.content,
        )

    def _find_partners(self, item: ContractDisclosure) -> NameMatch:
        """파는 회사 자신은 뺀다."""
        match = self._workspace.directory.find_all(item.terms.buyer_text or "")
        if item.seller not in match.companies:
            return match
        buyers = tuple(
            buyer for buyer in match.companies if buyer != item.seller
        )
        reason = None if buyers else "파는 회사와 사는 회사가 같음"
        return NameMatch(buyers, reason, has_others=True)

    def _create_linker(self) -> ContractLinker:
        """자료의 첫날은 공시가 많으면 찾는 데 오래 걸려 한 번만 읽는다."""
        if self._first_day is None:
            self._first_day = read_first_day(self._workspace.connection)
        return ContractLinker(self._workspace.directory, self._first_day)

    def _plan_contract(
        self, item: ContractDisclosure, reading: Reading
    ) -> ContractPlan:
        if not item.title.is_correction:
            return ContractPlan(item, reading)
        contracts = self._book.find_by_seller(item.terms.seller_code)
        link = self._create_linker().find_corrected(item.terms, contracts)
        if link.contract is None and link.reason is None:
            return ContractPlan(item, reading)
        if link.contract is None:
            problem = _create_problem(item, UNRESOLVED_CORRECTION, link)
            return ContractPlan(item, reading, problem=problem)
        return ContractPlan(
            item, reading, link.contract.event, contract=link.contract
        )

    def _plan_corrected_end(
        self, item: ContractDisclosure, reading: Reading
    ) -> ContractPlan:
        connection = self._workspace.connection
        event, reason = find_corrected_event(connection, item.disclosure)
        if event is None:
            link = ContractLink(None, reason)
            problem = _create_problem(item, UNRESOLVED_CORRECTION, link)
            return ContractPlan(item, reading, problem=problem)
        return ContractPlan(item, reading, event)

    def _plan_end(
        self, item: ContractDisclosure, reading: Reading
    ) -> ContractPlan:
        """해지는 새 사건이다. 해지된 계약의 사건과 이슈로 이어진다."""
        contracts = self._book.find_by_seller(item.terms.seller_code)
        link = self._create_linker().find_terminated(item.terms, contracts)
        if link.contract is None:
            problem = _create_problem(item, UNRESOLVED_TERMINATION, link)
            return ContractPlan(item, reading, problem=problem)
        linked = replace(reading, earlier_events=(link.contract.event,))
        return ContractPlan(item, linked, contract=link.contract)

    def _end_contract(
        self,
        batch: ChangeBatch,
        item: ContractDisclosure,
        contract: KnownContract,
        known_at: int,
    ) -> None:
        for relation in contract.relations.values():
            self._end_relation(batch, item, relation, known_at)
        self._book.save(mark_terminated(contract))

    def _end_relation(
        self,
        batch: ChangeBatch,
        item: ContractDisclosure,
        relation: int,
        known_at: int,
    ) -> None:
        last = read_relation(self._workspace.connection, relation)
        ended = replace(
            last,
            is_active=False,
            evidence=_format_evidence(item),
            link=item.disclosure.link,
            disclosure=item.disclosure.id,
        )
        append_relation(batch, relation, known_at, ended)

    def _save_supply(
        self,
        batch: ChangeBatch,
        item: ContractDisclosure,
        known: KnownContract | None,
        known_at: int,
    ) -> dict[int, int]:
        """사는 회사마다 한 줄. 정정에서 빠진 회사는 끝낸다."""
        buyers = self._find_buyers(batch, item, known_at)
        existing = {} if known is None else known.relations
        for buyer, relation in existing.items():
            if buyer not in buyers.companies:
                self._end_relation(batch, item, relation, known_at)
        return {
            buyer: self._save_buyer(
                batch, item, buyers, buyer, existing, known_at
            )
            for buyer in buyers.companies
        }

    def _find_buyers(
        self, batch: ChangeBatch, item: ContractDisclosure, known_at: int
    ) -> NameMatch:
        """이을 수 없으면 까닭을 남기고 `companies`가 비어 있다."""
        if item.terms.ends_on is None:
            text = item.terms.content or item.disclosure.title
            reason = "계약 종료일이 적혀 있지 않음"
            unresolved = Unresolved(UNRESOLVED_END, text, reason)
            save_unresolved(batch, known_at, item.source, unresolved)
            return NameMatch((), reason)
        buyers = self._find_partners(item)
        if not buyers.companies:
            text, reason = item.terms.buyer_text or "", buyers.reason or ""
            unresolved = Unresolved(UNRESOLVED_NAME, text, reason)
            save_unresolved(batch, known_at, item.source, unresolved)
        return buyers

    def _save_buyer(
        self,
        batch: ChangeBatch,
        item: ContractDisclosure,
        buyers: NameMatch,
        buyer: int,
        existing: Mapping[int, int],
        known_at: int,
    ) -> int:
        is_only = len(buyers.companies) == 1 and not buyers.has_others
        values = self._create_relation_values(item, buyer, is_only, known_at)
        relation = existing.get(buyer)
        if relation is None:
            return create_relation(batch, known_at, values)
        first = read_relation(self._workspace.connection, relation)
        values = replace(values, starts_at=first.starts_at)
        append_relation(batch, relation, known_at, values)
        return relation

    def _create_relation_values(
        self,
        item: ContractDisclosure,
        buyer: int,
        is_only_buyer: bool,
        known_at: int,
    ) -> RelationValues:
        terms = item.terms
        parameters = self._workspace.graph.parameters.find(known_at)
        strengths = calculate_strengths(
            terms, parameters.supply_strength_scale, is_only_buyer
        )
        return RelationValues(
            kind=self._workspace.find_relation_kind(SUPPLY),
            from_company=item.seller,
            to_company=buyer,
            starts_at=known_at,
            ends_at=_find_end(terms),
            strength=strengths.to_buyer,
            strength_back=strengths.to_seller,
            label=terms.content,
            evidence=_format_evidence(item),
            link=item.disclosure.link,
            disclosure=item.disclosure.id,
        )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _format_summary(item: ContractDisclosure) -> str:
    ending = " 해지" if item.title.stage == STAGE_CANCELLED else ""
    # "추가 공급"처럼 끝나는 내용이면 "공급"을 두 번 적지 않는다
    content = (item.terms.content or "").removesuffix("공급").strip()
    return f"{content} 공급계약{ending}".strip()


def _create_problem(
    item: ContractDisclosure, what: str, link: ContractLink
) -> Unresolved:
    text = item.terms.content or item.disclosure.title
    return Unresolved(what, text, link.reason or "")


def _format_evidence(item: ContractDisclosure) -> str:
    text = f"계약상대방 {item.terms.buyer_text or '적혀 있지 않음'}"
    if item.title.is_from_subsidiary:
        return f"자회사가 맺은 계약. {text}"
    return text


def _find_end(terms: ContractTerms) -> int | None:
    """종료일까지 살아 있고 다음 날 0시부터 끝난다."""
    if terms.ends_on is None:
        return None
    return find_day_start(terms.ends_on + timedelta(days=1))
