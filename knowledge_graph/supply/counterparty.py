"""공시에 적힌 계약상대 글자에서 사는 회사들을 찾는다. (검증 5)"""

import re
from dataclasses import dataclass

from knowledge_graph.supply.company_lookup import (
    Company,
    CompanyIndex,
    UnmatchedReason,
    find_company,
)
from knowledge_graph.supply.name_cleaning import (
    ENGLISH_COMPANY_WORDS,
    has_company_word,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Buyer:
    """written_name은 공시에 적힌 그대로다."""

    written_name: str
    company: Company


@dataclass(frozen=True)
class UnmatchedName:
    written_name: str
    reason: UnmatchedReason


@dataclass(frozen=True)
class CounterpartyResult:
    buyers: tuple[Buyer, ...]
    unmatched: tuple[UnmatchedName, ...]


def find_buyers(index: CompanyIndex, counterparty: str) -> CounterpartyResult:
    """전체를 한 이름으로 먼저 찾고, 못 찾을 때만 나눠서 찾는다.

    나눈 조각이 모두 회사로 보일 때만 나눈 결과를 쓴다. 아니면 전체를
    못 바꾼 이름으로 돌려준다.
    """
    whole = _match_names(index, (counterparty.strip(),))
    if whole.buyers or not _can_split(counterparty):
        return whole
    split = _match_names(index, _split_names(counterparty))
    return split if _has_only_companies(split) else whole


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# "삼성전자, 베트남 법인"을 나누면 본사로 잘못 이어진다.
_BRANCH_WORD = re.compile(r"법인|지사|지점|공장|사업부|사업장")
# "Co., Ltd."의 쉼표에서는 나누지 않는다.
_SEPARATOR = re.compile(
    rf",(?!\s*(?:{ENGLISH_COMPANY_WORDS})\b)|[/;\n]|\s및\s",
    re.IGNORECASE,
)
_OTHERS = re.compile(r"\s+외\s*(?:\d+\s*\S*|다수)\s*$")


def _match_names(
    index: CompanyIndex, names: tuple[str, ...]
) -> CounterpartyResult:
    buyers: dict[str, Buyer] = {}
    unmatched: list[UnmatchedName] = []
    for name in names:
        found = find_company(index, name)
        if isinstance(found, UnmatchedReason):
            unmatched.append(UnmatchedName(name, found))
        else:
            buyers.setdefault(found.corp_code, Buyer(name, found))
    return CounterpartyResult(tuple(buyers.values()), tuple(unmatched))


def _can_split(counterparty: str) -> bool:
    return _BRANCH_WORD.search(counterparty) is None


def _split_names(counterparty: str) -> tuple[str, ...]:
    text = _OTHERS.sub("", counterparty)
    parts = (part.strip() for part in _SEPARATOR.split(text))
    return tuple(part for part in parts if part)


def _has_only_companies(split: CounterpartyResult) -> bool:
    # "삼성전자, Vietnam"의 Vietnam은 회사가 아니라 앞 이름의 일부다.
    # 어디까지가 한 이름인지 모르므로 삼성전자도 잇지 않는다.
    return bool(split.buyers) and all(
        name.reason is not UnmatchedReason.UNKNOWN
        or has_company_word(name.written_name)
        for name in split.unmatched
    )
