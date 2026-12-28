"""공시 하나를 새 관계 줄로 바꾼다. (검증 3, 7, 9)

과거 공시를 한꺼번에 넣을 때와 장중에 하나씩 넣을 때 같은 함수를 쓴다.
"""

from dataclasses import replace
from datetime import date, datetime

from knowledge_graph.supply.build_result import (
    BuildResult,
    DisclosureIssue,
    IssueReason,
    create_issue_result,
)
from knowledge_graph.supply.company_lookup import CompanyIndex
from knowledge_graph.supply.contract_history import (
    ContractEntry,
    ContractHistory,
)
from knowledge_graph.supply.contract_matching import (
    MatchFailure,
    create_buyer_key,
    find_cancelled_contract,
    find_corrected_contract,
)
from knowledge_graph.supply.contract_period import (
    calculate_known_at,
    create_contract_period,
)
from knowledge_graph.supply.counterparty import (
    CounterpartyResult,
    find_buyers,
)
from knowledge_graph.supply.disclosure import Disclosure, DisclosureKind
from knowledge_graph.supply.relation_lines import (
    create_active_relations,
    create_cancelled_relations,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class RelationBuilder:
    """data_start는 우리 데이터의 첫 공시 날짜다."""

    def __init__(self, index: CompanyIndex, data_start: date) -> None:
        self._index = index
        self._data_start = data_start
        self._history = ContractHistory()

    def process_disclosure(
        self, disclosure: Disclosure, known_at: datetime | None = None
    ) -> BuildResult:
        """이미 처리한 공시면 빈 결과다.

        장중에 받은 공시는 저장된 시각을 known_at으로 넘긴다. 없으면 과거
        공시로 보고 다음 날 0시로 한다.
        """
        if self._history.has_disclosure(disclosure.disclosure_id):
            return BuildResult()
        self._history.add_disclosure(disclosure.disclosure_id)
        reason = _find_unusable_reason(disclosure)
        if reason is not None:
            return create_issue_result(disclosure, reason)
        if known_at is None:
            known_at = calculate_known_at(disclosure.disclosed_on)
        found = find_buyers(self._index, disclosure.counterparty)
        if disclosure.kind is DisclosureKind.CANCELLED:
            result = self._cancel_contract(disclosure, found, known_at)
        else:
            result = self._sign_contract(disclosure, found, known_at)
        self._history.add_relations(result.relations)
        return replace(
            result, buyers=found.buyers, unmatched=found.unmatched
        )

    def _sign_contract(
        self,
        disclosure: Disclosure,
        found: CounterpartyResult,
        known_at: datetime,
    ) -> BuildResult:
        buyer_key = create_buyer_key(disclosure, found)
        contract_id = self._find_contract_id(disclosure, buyer_key)
        if isinstance(contract_id, MatchFailure):
            return create_issue_result(
                disclosure, IssueReason.UNKNOWN_CORRECTION, contract_id.value
            )
        entry = ContractEntry(contract_id, disclosure, buyer_key)
        self._history.add_entry(entry)
        if self._history.is_cancelled(contract_id):
            return create_issue_result(
                disclosure, IssueReason.CORRECTION_AFTER_CANCEL
            )
        result = _create_active_result(
            disclosure, found, contract_id, known_at
        )
        result = replace(result, contract_id=contract_id)
        return self._remove_old_buyers(result, disclosure, entry, known_at)

    def _find_contract_id(
        self, disclosure: Disclosure, buyer_key: frozenset[str]
    ) -> str | MatchFailure:
        if not disclosure.is_correction:
            return disclosure.disclosure_id
        entries = self._history.find_entries(disclosure.seller_corp_code)
        return find_corrected_contract(
            entries, disclosure, buyer_key, self._data_start
        )

    def _remove_old_buyers(
        self,
        result: BuildResult,
        disclosure: Disclosure,
        entry: ContractEntry,
        known_at: datetime,
    ) -> BuildResult:
        new_ids = {relation.to_id for relation in result.relations}
        removed = [
            old for old
            in self._history.find_active_relations(entry.contract_id)
            if old.to_id not in new_ids
        ]
        cancelled = create_cancelled_relations(
            disclosure, removed, known_at, "정정으로 빠짐"
        )
        return replace(result, relations=(*cancelled, *result.relations))

    def _cancel_contract(
        self,
        disclosure: Disclosure,
        found: CounterpartyResult,
        known_at: datetime,
    ) -> BuildResult:
        # 오타를 고친 것인지 해지를 취소한 것인지 알 수 없다.
        if disclosure.is_correction:
            return create_issue_result(
                disclosure, IssueReason.CORRECTED_CANCELLATION
            )
        entries = [
            entry for entry
            in self._history.find_entries(disclosure.seller_corp_code)
            if not self._history.is_cancelled(entry.contract_id)
        ]
        contract_id = find_cancelled_contract(
            entries, disclosure, create_buyer_key(disclosure, found)
        )
        if isinstance(contract_id, MatchFailure):
            return create_issue_result(
                disclosure, _get_cancellation_reason(contract_id),
                contract_id.value,
            )
        self._history.add_cancellation(contract_id)
        old_relations = self._history.find_active_relations(contract_id)
        return BuildResult(create_cancelled_relations(
            disclosure, old_relations, known_at, "계약 해지"
        ), contract_id=contract_id)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_unusable_reason(disclosure: Disclosure) -> IssueReason | None:
    if not disclosure.is_readable:
        return IssueReason.UNREADABLE
    if not disclosure.seller_stock_code:
        return IssueReason.NO_SELLER_CODE
    return None


def _get_cancellation_reason(failure: MatchFailure) -> IssueReason:
    if failure is MatchFailure.NO_SIGNED_DAY:
        return IssueReason.CANCELLATION_WITHOUT_DAY
    return IssueReason.UNKNOWN_CANCELLATION


def _create_active_result(
    disclosure: Disclosure,
    found: CounterpartyResult,
    contract_id: str,
    known_at: datetime,
) -> BuildResult:
    period = create_contract_period(known_at, disclosure.contract_end)
    if period is None:
        return create_issue_result(disclosure, IssueReason.NO_END_DATE)
    others = [
        buyer for buyer in found.buyers
        if buyer.company.stock_code != disclosure.seller_stock_code
    ]
    relations = create_active_relations(
        disclosure, others, contract_id, period
    )
    if len(others) == len(found.buyers):
        return BuildResult(relations)
    issue = DisclosureIssue(disclosure, IssueReason.SAME_COMPANY)
    return BuildResult(relations, issues=(issue,))
