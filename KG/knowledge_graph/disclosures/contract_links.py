"""정정과 해지 공시가 어느 계약의 것인지 찾는다(명세 7.2) (검증 2, 18).

하나로 정해지지 않으면 고르지 않고 까닭을 돌려준다.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from knowledge_graph.company_names import simplify_name
from knowledge_graph.disclosures.supply_contract import ContractTerms

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnownContract:
    """지금까지 안 계약 하나. `terms`는 정정까지 반영한 마지막 모습이다.

    `relations`는 사는 회사의 번호와 살아 있는 공급 관계의 번호다.
    """

    event: int
    terms: ContractTerms
    disclosed_days: tuple[date, ...]
    relations: Mapping[int, int]
    is_terminated: bool = False


@dataclass(frozen=True)
class ContractLink:
    """찾았으면 `contract`, 못 찾았으면 `reason`에 까닭이 있다."""

    contract: KnownContract | None
    reason: str | None


def find_corrected_contract(
    correction: ContractTerms, contracts: Sequence[KnownContract]
) -> ContractLink:
    """후보가 하나여도 같은 계약인지 확인한다."""
    days = (*correction.corrected_days, *correction.related_days)
    candidates = _find_disclosed_on(contracts, days)
    if not candidates:
        return ContractLink(None, "고치는 공시의 날짜에 낸 계약이 없음")
    matches = [
        contract
        for contract in candidates
        if _is_same_contract(correction, contract.terms)
    ]
    return _choose_only_one(matches)


def find_terminated_contract(
    termination: ContractTerms, contracts: Sequence[KnownContract]
) -> ContractLink:
    """여럿이면 종료일, 내용을 차례로 견준다."""
    candidates = _find_disclosed_on(contracts, termination.related_days)
    matches = [
        contract
        for contract in candidates
        if _is_same_buyer(termination, contract.terms)
    ]
    for is_same in (_is_same_end, _is_same_content):
        if len(matches) > 1:
            matches = _keep_same(termination, matches, is_same)
    return _choose_only_one(matches)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_disclosed_on(
    contracts: Sequence[KnownContract], days: Sequence[date]
) -> list[KnownContract]:
    wanted = set(days)
    return [
        contract
        for contract in contracts
        if wanted.intersection(contract.disclosed_days)
    ]


def _is_same_contract(first: ContractTerms, second: ContractTerms) -> bool:
    is_same_day = (
        first.contracted_on is not None
        and first.contracted_on == second.contracted_on
    )
    if is_same_day:
        return True
    return _is_same_buyer(first, second) and _is_same_content(first, second)


def _is_same_buyer(first: ContractTerms, second: ContractTerms) -> bool:
    return _is_same_text(first.buyer_text, second.buyer_text)


def _is_same_content(first: ContractTerms, second: ContractTerms) -> bool:
    return _is_same_text(first.content, second.content)


def _is_same_end(first: ContractTerms, second: ContractTerms) -> bool:
    return first.ends_on is not None and first.ends_on == second.ends_on


def _is_same_text(first: str | None, second: str | None) -> bool:
    if first is None or second is None:
        return False
    return simplify_name(first) == simplify_name(second)


def _choose_only_one(matches: Sequence[KnownContract]) -> ContractLink:
    if not matches:
        return ContractLink(None, "후보 가운데 같은 계약이 없음")
    if len(matches) > 1:
        return ContractLink(None, f"같은 계약이 {len(matches)}건이라 못 정함")
    return ContractLink(matches[0], None)


def _keep_same(
    wanted: ContractTerms,
    matches: Sequence[KnownContract],
    is_same: Callable[[ContractTerms, ContractTerms], bool],
) -> list[KnownContract]:
    """하나도 같지 않으면 그 칸으로는 가르지 못한 것이라 그대로 둔다."""
    same = [match for match in matches if is_same(wanted, match.terms)]
    return same or list(matches)
