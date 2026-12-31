"""정정이나 해지가 어느 계약 것인지 찾는다. 짐작하지 않는다. (검증 7, 9)"""

from collections.abc import Collection, Iterable
from datetime import date

from knowledge_graph.supply.contract_comparison import (
    MatchFailure,
    choose_contract,
    find_closest_contract,
    find_contract_ids,
    find_latest_entries,
    is_same_buyer,
    is_same_content,
    is_same_end,
    is_same_signed_day,
    narrow_to_one,
)
from knowledge_graph.supply.contract_history import ContractEntry
from knowledge_graph.supply.counterparty import CounterpartyResult
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.name_cleaning import clean_name

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_buyer_key(
    disclosure: Disclosure, found: CounterpartyResult
) -> frozenset[str]:
    """상장사를 못 찾았으면 적힌 이름으로 비교한다. 비공개면 비어 있다."""
    if found.buyers:
        return frozenset(buyer.company.corp_code for buyer in found.buyers)
    name = clean_name(disclosure.counterparty)
    return frozenset({name}) if name else frozenset()


def find_corrected_contract(
    entries: Iterable[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
    data_start: date,
) -> str | MatchFailure:
    """entries는 같은 회사의 공시다. 고치는 공시의 계약 번호를 돌려준다.

    적힌 날짜가 틀릴 수 있어서, 후보가 하나여도 같은 계약인지 확인한다.
    고치는 공시가 data_start보다 앞이라 우리에게 없으면 이 정정 공시가
    그 계약의 첫 공시가 된다.
    """
    if not disclosure.pointed_days:
        return MatchFailure.NO_DATE
    entries = list(entries)
    found = find_closest_contract(
        _select_contracts(entries, disclosure.pointed_days),
        disclosure, buyer_key,
    )
    if found is not MatchFailure.NO_CONTRACT:
        return found
    corrected_on = disclosure.corrected_on
    if corrected_on is None or corrected_on >= data_start:
        return MatchFailure.NO_CONTRACT
    return _find_old_contract(entries, disclosure, buyer_key)


def find_cancelled_contract(
    entries: Iterable[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
) -> str | MatchFailure:
    """해지 공시의 "관련공시" 날짜에 낸 공시의 계약을 찾는다.

    그날의 공시가 우리에게 없으면 잇지 않는다. 종료일만 같은 다른 계약을
    해지할 수 있다.
    """
    if not disclosure.related_on:
        return MatchFailure.NO_RELATED_DAY
    related = find_latest_entries(
        _select_contracts(list(entries), disclosure.related_on)
    )
    if not related:
        return MatchFailure.NO_DISCLOSURE
    same_buyer = [
        entry for entry in related
        if is_same_buyer(entry, disclosure, buyer_key)
    ]
    if not same_buyer:
        return MatchFailure.OTHER_BUYER
    return narrow_to_one(
        same_buyer, disclosure, buyer_key, _CANCELLATION_CHECKS
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 계약한 날은 해지 공시에 적히지 않는다.
_CANCELLATION_CHECKS = (is_same_end, is_same_content)


def _select_contracts(
    entries: list[ContractEntry], days: Collection[date]
) -> list[ContractEntry]:
    """그 날짜들에 공시한 계약의 공시를 모두 고른다. 다른 날 것도 낀다."""
    contract_ids = find_contract_ids(
        entry for entry in entries if entry.disclosure.disclosed_on in days
    )
    return [entry for entry in entries if entry.contract_id in contract_ids]


def _find_old_contract(
    entries: list[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
) -> str | MatchFailure:
    # 같은 옛날 공시를 고친 다른 정정이 이미 있으면 그 계약일 수 있다.
    # 날짜만 같은 다른 계약일 수도 있어서 내용까지 같아야 잇는다.
    siblings = [
        entry for entry in entries
        if entry.disclosure.corrected_on == disclosure.corrected_on
    ]
    found = _find_same_contract(siblings, disclosure, buyer_key)
    if found is MatchFailure.NO_CONTRACT:
        return disclosure.disclosure_id
    return found


def _find_same_contract(
    entries: Iterable[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
) -> str | MatchFailure:
    candidates = [
        entry for entry in find_latest_entries(entries)
        if is_same_buyer(entry, disclosure, buyer_key)
    ]
    both = [
        entry for entry in candidates
        if is_same_signed_day(entry, disclosure, buyer_key)
        and is_same_content(entry, disclosure, buyer_key)
    ]
    either = [
        entry for entry in candidates
        if is_same_signed_day(entry, disclosure, buyer_key)
        or is_same_content(entry, disclosure, buyer_key)
    ]
    return choose_contract(both or either)
