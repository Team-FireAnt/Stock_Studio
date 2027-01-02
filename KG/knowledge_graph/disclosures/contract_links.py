"""정정과 해지 공시가 어느 계약의 것인지 찾는다(명세 7.2) (검증 2, 18).

하나로 정해지지 않으면 고르지 않고 까닭을 돌려준다.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from knowledge_graph.company_names import CompanyDirectory
from knowledge_graph.disclosures.supply_contract import ContractTerms

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnownContract:
    """지금까지 안 계약 하나. `terms`는 정정까지 반영한 마지막 모습이다.

    `past_terms`는 정정하기 전의 모습들이다. `relations`는 사는 회사의 번호와
    살아 있는 공급 관계의 번호다.
    """

    event: int
    terms: ContractTerms
    disclosed_days: tuple[date, ...]
    relations: Mapping[int, int]
    is_terminated: bool = False
    past_terms: tuple[ContractTerms, ...] = ()

    @property
    def all_terms(self) -> tuple[ContractTerms, ...]:
        return (*self.past_terms, self.terms)


@dataclass(frozen=True)
class ContractLink:
    """찾았으면 `contract`, 못 찾았으면 `reason`에 까닭이 있다.

    둘 다 None이면 첫 공시가 우리 자료보다 오래된 계약이다. 그때는 이 정정
    공시를 그 계약의 첫 공시로 쓴다.
    """

    contract: KnownContract | None
    reason: str | None


class ContractLinker:
    """`first_day`는 우리 자료의 첫 공시 날짜다."""

    def __init__(self, directory: CompanyDirectory, first_day: date) -> None:
        self._directory = directory
        self._first_day = first_day

    def find_corrected(
        self, correction: ContractTerms, contracts: Sequence[KnownContract]
    ) -> ContractLink:
        """적힌 날짜가 틀릴 수 있어서, 후보가 하나여도 확인한다.

        계약한 날이 같은 것을 먼저, 그다음 사는 회사와 내용이 더 많이 같은
        것을 고른다. 정정하기 전의 모습과도 견준다.
        """
        days = (*correction.corrected_days, *correction.related_days)
        if not days:
            return ContractLink(None, "고치는 공시의 날짜가 적혀 있지 않음")
        candidates = _find_disclosed_on(contracts, days)
        ranks = {
            contract.event: self._find_closeness(correction, contract)
            for contract in candidates
        }
        best = max(ranks.values(), default=_NOT_SAME)
        if best != _NOT_SAME:
            return _choose_only_one(
                [item for item in candidates if ranks[item.event] == best]
            )
        if self._is_older_than_data(correction):
            return self._find_old_contract(correction, contracts)
        if not candidates:
            return ContractLink(None, "고치는 공시의 날짜에 낸 계약이 없음")
        return _NO_SAME_CONTRACT

    def find_terminated(
        self, termination: ContractTerms, contracts: Sequence[KnownContract]
    ) -> ContractLink:
        """여럿이면 종료일, 내용을 차례로 견준다."""
        alive = [item for item in contracts if not item.is_terminated]
        matches = [
            contract
            for contract in _find_disclosed_on(alive, termination.related_days)
            if self._is_same_buyer(termination, contract.terms)
        ]
        for is_same in (_is_same_end, _is_same_content):
            if len(matches) > 1:
                matches = _keep_same(termination, matches, is_same)
        return _choose_only_one(matches)

    def _find_closeness(
        self, correction: ContractTerms, contract: KnownContract
    ) -> tuple[bool, int]:
        return max(
            self._measure_closeness(correction, terms)
            for terms in contract.all_terms
        )

    def _measure_closeness(
        self, first: ContractTerms, second: ContractTerms
    ) -> tuple[bool, int]:
        """계약한 날이 같은지와, 사는 회사와 내용 가운데 몇이 같은지.

        하나만 같은 다른 계약은 흔해서 같지 않은 것으로 본다.
        """
        is_same_day = _is_same_contracted_day(first, second)
        is_same_buyer = self._is_same_buyer(first, second)
        same_count = is_same_buyer + _is_same_content(first, second)
        is_same = is_same_day or same_count == 2
        return (is_same_day, same_count) if is_same else _NOT_SAME

    def _is_same_buyer(
        self, first: ContractTerms, second: ContractTerms
    ) -> bool:
        key = self._directory.find_key(first.buyer_text)
        return bool(key) and key == self._directory.find_key(second.buyer_text)

    def _is_older_than_data(self, correction: ContractTerms) -> bool:
        days = correction.corrected_days
        return bool(days) and max(days) < self._first_day

    def _find_old_contract(
        self, correction: ContractTerms, contracts: Sequence[KnownContract]
    ) -> ContractLink:
        """같은 옛 공시를 고친 정정이 먼저 있었으면 그 계약일 수 있다."""
        wanted = set(correction.corrected_days)
        siblings = [
            contract
            for contract in contracts
            if any(
                wanted.intersection(terms.corrected_days)
                for terms in contract.all_terms
            )
            and self._is_same_buyer(correction, contract.terms)
        ]
        counts = {
            item.event: _is_same_contracted_day(correction, item.terms)
            + _is_same_content(correction, item.terms)
            for item in siblings
        }
        best = max(counts.values(), default=0)
        if best == 0:
            return ContractLink(None, None)
        return _choose_only_one(
            [item for item in siblings if counts[item.event] == best]
        )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_NOT_SAME = (False, 0)
_NO_SAME_CONTRACT = ContractLink(None, "후보 가운데 같은 계약이 없음")


def _find_disclosed_on(
    contracts: Iterable[KnownContract], days: Sequence[date]
) -> list[KnownContract]:
    wanted = set(days)
    return [
        contract
        for contract in contracts
        if wanted.intersection(contract.disclosed_days)
    ]


def _is_same_contracted_day(
    first: ContractTerms, second: ContractTerms
) -> bool:
    return (
        first.contracted_on is not None
        and first.contracted_on == second.contracted_on
    )


def _is_same_content(first: ContractTerms, second: ContractTerms) -> bool:
    content = "".join((first.content or "").split())
    return bool(content) and content == "".join((second.content or "").split())


def _is_same_end(first: ContractTerms, second: ContractTerms) -> bool:
    return first.ends_on is not None and first.ends_on == second.ends_on


def _choose_only_one(matches: Sequence[KnownContract]) -> ContractLink:
    if not matches:
        return _NO_SAME_CONTRACT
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
