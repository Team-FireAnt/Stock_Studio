"""회사 이름 하나로 상장사를 찾는다. 짐작해서 고르지 않는다. (검증 5)"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.name_cleaning import (
    clean_name,
    split_bracketed_name,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Company:
    """회사 목록의 한 줄. 상장한 적이 없으면 stock_code가 빈 문자열이다."""

    corp_code: str
    corp_name: str
    english_name: str
    stock_code: str


class UnmatchedReason(Enum):
    UNDISCLOSED = "비공개"
    UNKNOWN = "목록에 없음"
    UNLISTED = "종목코드 없음"
    AMBIGUOUS = "후보가 둘 이상"


@dataclass(frozen=True)
class CompanyIndex:
    """비교용 이름으로 회사를 찾는 표. 별명은 회사 하나로 정해져 있다."""

    companies_by_name: Mapping[str, tuple[Company, ...]]
    companies_by_alias: Mapping[str, Company]


def create_company_index(
    companies: Iterable[Company], aliases: Mapping[str, str]
) -> CompanyIndex:
    """aliases는 별명 → 종목코드다. 없는 종목코드가 있으면 SupplyError."""
    companies = tuple(companies)
    return CompanyIndex(
        companies_by_name=_group_by_name(companies),
        companies_by_alias=_resolve_aliases(companies, aliases),
    )


def find_company(index: CompanyIndex, name: str) -> Company | UnmatchedReason:
    """상장사 하나로 정해지면 그 회사, 아니면 못 찾은 이유를 돌려준다."""
    found = _find_whole_name(index, name)
    if found is not UnmatchedReason.UNKNOWN:
        return found
    return _find_bracketed_name(index, name)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _group_by_name(
    companies: tuple[Company, ...],
) -> dict[str, tuple[Company, ...]]:
    groups: dict[str, list[Company]] = {}
    for company in companies:
        # 한글 이름과 영어 이름이 같아져도 한 회사는 한 번만 넣는다.
        names = {clean_name(company.corp_name),
                 clean_name(company.english_name)}
        for name in names - {""}:
            groups.setdefault(name, []).append(company)
    return {name: tuple(group) for name, group in groups.items()}


def _resolve_aliases(
    companies: tuple[Company, ...], aliases: Mapping[str, str]
) -> dict[str, Company]:
    by_stock_code = {
        company.stock_code: company
        for company in companies
        if company.stock_code
    }
    resolved: dict[str, Company] = {}
    for alias, stock_code in aliases.items():
        if stock_code not in by_stock_code:
            raise SupplyError(
                f"alias {alias!r}: expected a stock code in the company list"
                f" but got {stock_code!r}"
            )
        company = by_stock_code[stock_code]
        if resolved.setdefault(clean_name(alias), company) != company:
            raise SupplyError(
                f"alias {alias!r}: expected one company but got two"
            )
    return resolved


def _find_whole_name(
    index: CompanyIndex, name: str
) -> Company | UnmatchedReason:
    cleaned = clean_name(name)
    if not cleaned:
        return UnmatchedReason.UNDISCLOSED
    if cleaned in index.companies_by_alias:
        return index.companies_by_alias[cleaned]
    return _choose_company(index.companies_by_name.get(cleaned, ()))


def _choose_company(
    candidates: tuple[Company, ...],
) -> Company | UnmatchedReason:
    if not candidates:
        return UnmatchedReason.UNKNOWN
    if not any(company.stock_code for company in candidates):
        return UnmatchedReason.UNLISTED
    # 상장사가 하나뿐이어도 이름이 같은 비상장사가 있으면 고르지 않는다.
    if len(candidates) > 1:
        return UnmatchedReason.AMBIGUOUS
    return candidates[0]


def _find_bracketed_name(
    index: CompanyIndex, name: str
) -> Company | UnmatchedReason:
    # "SK하이닉스(SK hynix Inc.)"는 잇고 "삼성전자(Vietnam)"은 잇지 않는다.
    names = split_bracketed_name(name)
    if names is None:
        return UnmatchedReason.UNKNOWN
    outside, inside = (_find_whole_name(index, part) for part in names)
    return outside if outside == inside else UnmatchedReason.UNKNOWN
