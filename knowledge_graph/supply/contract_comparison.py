"""계약 공시끼리 같은 계약인지 비교해 하나로 좁힌다. (검증 7, 9)"""

from collections.abc import Callable, Iterable
from enum import Enum

from knowledge_graph.supply.contract_history import ContractEntry
from knowledge_graph.supply.disclosure import Disclosure

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class MatchFailure(Enum):
    NO_DATE = "고치는 공시의 날짜가 없음"
    NO_RELATED_DAY = "관련공시의 날짜가 없음"
    NO_DISCLOSURE = "관련공시의 날짜에 낸 계약 공시가 없음"
    OTHER_BUYER = "관련공시의 계약과 사는 회사가 다름"
    NO_CONTRACT = "맞는 계약이 없음"
    MANY_CONTRACTS = "맞는 계약이 둘 이상"


def find_latest_entries(
    entries: Iterable[ContractEntry],
) -> list[ContractEntry]:
    """계약마다 마지막으로 정정된 내용만 남긴다."""
    return list({entry.contract_id: entry for entry in entries}.values())


def narrow_to_one(
    candidates: list[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
    checks: Iterable[Callable[..., bool]],
) -> str | MatchFailure:
    for is_same in checks:
        if len(find_contract_ids(candidates)) == 1:
            break
        same = [
            entry for entry in candidates
            if is_same(entry, disclosure, buyer_key)
        ]
        # 바로 그 값이 정정됐을 수 있으니, 모두 다르면 다음 값으로 비교한다.
        candidates = same or candidates
    return choose_contract(candidates)


def find_closest_contract(
    entries: Iterable[ContractEntry],
    disclosure: Disclosure,
    buyer_key: frozenset[str],
) -> str | MatchFailure:
    """계약한 날이 같거나, 사는 회사와 내용이 둘 다 같은 계약을 찾는다.

    여럿이면 계약한 날이 같은 것, 나머지가 더 많이 같은 것 순서로 고른다.
    """
    ranked = [
        (_measure_closeness(entry, disclosure, buyer_key), entry)
        for entry in entries
    ]
    closest = max((closeness for closeness, _ in ranked), default=_NOT_SAME)
    if closest == _NOT_SAME:
        return MatchFailure.NO_CONTRACT
    return choose_contract([
        entry for closeness, entry in ranked if closeness == closest
    ])


def is_same_buyer(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    return bool(buyer_key) and entry.buyer_key == buyer_key


def is_same_signed_day(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    return (
        disclosure.signed_on is not None
        and entry.disclosure.signed_on == disclosure.signed_on
    )


def is_same_end(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    return (
        disclosure.contract_end is not None
        and entry.disclosure.contract_end == disclosure.contract_end
    )


def is_same_content(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> bool:
    content = "".join(disclosure.content.split())
    return bool(content) and content == "".join(
        entry.disclosure.content.split()
    )


def find_contract_ids(entries: Iterable[ContractEntry]) -> set[str]:
    return {entry.contract_id for entry in entries}


def choose_contract(
    candidates: Iterable[ContractEntry],
) -> str | MatchFailure:
    contract_ids = find_contract_ids(candidates)
    if not contract_ids:
        return MatchFailure.NO_CONTRACT
    if len(contract_ids) > 1:
        return MatchFailure.MANY_CONTRACTS
    return contract_ids.pop()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# (계약한 날이 같은가, 사는 회사와 내용 중 몇 개가 같은가)
_NOT_SAME = (False, 0)


def _measure_closeness(
    entry: ContractEntry, disclosure: Disclosure, buyer_key: frozenset[str]
) -> tuple[bool, int]:
    has_same_day = is_same_signed_day(entry, disclosure, buyer_key)
    same_count = sum((
        is_same_buyer(entry, disclosure, buyer_key),
        is_same_content(entry, disclosure, buyer_key),
    ))
    # 사는 회사나 내용 하나만 같은 다른 계약은 흔하다.
    if has_same_day or same_count == 2:
        return has_same_day, same_count
    return _NOT_SAME
