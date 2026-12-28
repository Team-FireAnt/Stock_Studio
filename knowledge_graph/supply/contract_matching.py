"""정정이나 해지가 어느 계약 것인지 찾는다. 짐작하지 않는다. (검증 7, 9)"""

from collections.abc import Callable, Iterable
from datetime import date
from enum import Enum

from knowledge_graph.supply.contract_history import ContractEntry
from knowledge_graph.supply.counterparty import CounterpartyResult
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.name_cleaning import clean_name

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class MatchFailure(Enum):
    NO_DATE = "고치는 공시의 날짜가 없음"
    NO_SIGNED_DAY = "계약한 날이 비어 있어 비교할 수 없음"
    NO_CONTRACT = "맞는 계약이 없음"
    MANY_CONTRACTS = "맞는 계약이 둘 이상"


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

    고치는 공시가 data_start보다 앞이라 우리에게 없으면 이 정정 공시가
    그 계약의 첫 공시가 된다.
    """
    if disclosure.corrected_on is None:
        return MatchFailure.NO_DATE
    entries = list(entries)
    same_day = [
        entry for entry in entries
        if entry.disclosure.disclosed_on == disclosure.corrected_on
    ]
    if same_day:
        return _narrow_to_one(same_day, disclosure, buyer_key)
    if disclosure.corrected_on >= data_start:
        return MatchFailure.NO_CONTRACT
    return _find_old_contract(entries, disclosure, buyer_key)


def find_cancelled_contract(
    entries: Iterable[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
) -> str | MatchFailure:
    """사는 회사와 계약한 날이 같은 계약을 찾는다.

    내용만 같으면 잇지 않는다. 같은 장비를 여러 번 파는 회사가 있다.
    """
    candidates = [
        entry for entry in _find_latest_entries(entries)
        if _is_same_buyer(entry, disclosure, buyer_key)
    ]
    same_day = [
        entry for entry in candidates
        if _is_same_signed_day(entry, disclosure, buyer_key)
    ]
    if same_day:
        return _narrow_to_one(same_day, disclosure, buyer_key)
    signed_days = [entry.disclosure.signed_on for entry in candidates]
    if candidates and None in (disclosure.signed_on, *signed_days):
        return MatchFailure.NO_SIGNED_DAY
    return MatchFailure.NO_CONTRACT


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_latest_entries(
    entries: Iterable[ContractEntry],
) -> list[ContractEntry]:
    """계약마다 마지막으로 정정된 내용만 남긴다."""
    return list({entry.contract_id: entry for entry in entries}.values())


def _narrow_to_one(
    candidates: list[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
) -> str | MatchFailure:
    checks: tuple[Callable[..., bool], ...] = (
        _is_same_buyer, _is_same_signed_day, _is_same_content
    )
    for is_same in checks:
        if len(_find_contract_ids(candidates)) == 1:
            break
        same = [
            entry for entry in candidates
            if is_same(entry, disclosure, buyer_key)
        ]
        # 바로 그 값이 정정됐을 수 있으니, 모두 다르면 다음 값으로 비교한다.
        candidates = same or candidates
    return _choose_contract(candidates)


def _is_same_buyer(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    return bool(buyer_key) and entry.buyer_key == buyer_key


def _is_same_signed_day(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    return (
        disclosure.signed_on is not None
        and entry.disclosure.signed_on == disclosure.signed_on
    )


def _is_same_content(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    content = "".join(disclosure.content.split())
    return bool(content) and content == "".join(
        entry.disclosure.content.split()
    )


def _find_contract_ids(entries: Iterable[ContractEntry]) -> set[str]:
    return {entry.contract_id for entry in entries}


def _choose_contract(
    candidates: Iterable[ContractEntry],
) -> str | MatchFailure:
    contract_ids = _find_contract_ids(candidates)
    if not contract_ids:
        return MatchFailure.NO_CONTRACT
    if len(contract_ids) > 1:
        return MatchFailure.MANY_CONTRACTS
    return contract_ids.pop()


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
        entry for entry in _find_latest_entries(entries)
        if _is_same_buyer(entry, disclosure, buyer_key)
    ]
    both = [
        entry for entry in candidates
        if _is_same_signed_day(entry, disclosure, buyer_key)
        and _is_same_content(entry, disclosure, buyer_key)
    ]
    either = [
        entry for entry in candidates
        if _is_same_signed_day(entry, disclosure, buyer_key)
        or _is_same_content(entry, disclosure, buyer_key)
    ]
    return _choose_contract(both or either)
