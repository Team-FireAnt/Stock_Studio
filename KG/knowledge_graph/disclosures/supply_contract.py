"""단일판매ㆍ공급계약 공시의 표를 읽는다 (검증 28)."""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from knowledge_graph.disclosures.disclosure_table import DisclosureTable
from knowledge_graph.moments import find_day
from knowledge_graph.source_rows import Disclosure

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 유가증권시장과 코스닥의 서식이 달라서 같은 칸의 이름이 여럿이다. 앞의
# 것부터 찾는다. "구분"에는 "공사수주"처럼 넓은 말만 적혀서 맨 뒤다.
CONTENT_ITEMS = (
    "판매ㆍ공급계약 내용",
    "판매ㆍ공급계약 해지내용",
    "체결계약명",
    "해지계약명",
    "세부내용",
    "판매ㆍ공급계약 구분",
    "판매ㆍ공급계약 해지구분",
)
DETAIL_ITEM = "세부내용"
BUYER_ITEMS = ("계약상대방", "계약상대")
# 조건이 붙은 계약은 총액과 확정된 금액을 따로 적는다
AMOUNT_ITEMS = (
    "계약금액 총액(원)",
    "계약금액(원)",
    "확정 계약금액",
    "해지금액(원)",
)
CONTRACTED_DAY_ITEMS = ("계약(수주)일자", "계약(수주)일")


@dataclass(frozen=True)
class ContractTerms:
    """공시 하나에 적힌 계약. 적혀 있지 않은 칸은 None이다."""

    disclosure_id: str
    seller_code: str
    disclosed_on: date
    content: str | None
    buyer_text: str | None
    amount: int | None
    seller_revenue: int | None
    buyer_revenue: int | None
    contracted_on: date | None
    starts_on: date | None
    ends_on: date | None
    corrected_days: tuple[date, ...]
    related_days: tuple[date, ...]


@dataclass(frozen=True)
class SupplyStrengths:
    """소식이 사는 회사로 갈 때와 파는 회사로 갈 때의 굵기. 모르면 None."""

    to_buyer: float | None
    to_seller: float | None


def parse_contract(disclosure: Disclosure) -> ContractTerms:
    """체결, 정정, 해지가 모두 같은 표를 쓴다."""
    table = DisclosureTable(disclosure.id, disclosure.fields or ())
    return ContractTerms(
        disclosure_id=disclosure.id,
        seller_code=disclosure.company_code,
        disclosed_on=find_day(disclosure.published_at),
        content=table.find_text(table.choose_name(CONTENT_ITEMS)),
        buyer_text=table.find_text(table.choose_name(BUYER_ITEMS)),
        amount=table.find_number(table.choose_name(AMOUNT_ITEMS)),
        # "최근 매출액"은 두 번 나온다. 앞이 파는 회사, 뒤가 사는 회사다.
        seller_revenue=table.find_number("최근 매출액(원)", 0),
        buyer_revenue=table.find_number("최근 매출액(원)", 1),
        contracted_on=table.find_day(table.choose_name(CONTRACTED_DAY_ITEMS)),
        starts_on=table.find_day("시작일"),
        ends_on=table.find_day("종료일"),
        corrected_days=table.find_days("정정관련 공시서류제출일"),
        related_days=table.find_days("관련공시"),
    )


def calculate_yearly_amount(terms: ContractTerms) -> float | None:
    """한 해 금액. 1년보다 짧은 계약은 금액 그대로다."""
    if terms.amount is None or terms.ends_on is None:
        return None
    first = terms.starts_on or terms.contracted_on or terms.disclosed_on
    return terms.amount / max(1.0, _count_years(first, terms.ends_on))


def calculate_strengths(
    terms: ContractTerms, scale: float, is_only_buyer: bool = True
) -> SupplyStrengths:
    """여러 곳이 함께 산 계약은 저마다 얼마인지 알 수 없어 둘 다 모른다."""
    yearly = calculate_yearly_amount(terms) if is_only_buyer else None
    return SupplyStrengths(
        to_buyer=calculate_strength(yearly, terms.buyer_revenue, scale),
        to_seller=calculate_strength(yearly, terms.seller_revenue, scale),
    )


def calculate_strength(
    yearly_amount: float | None, revenue: int | None, scale: float
) -> float | None:
    """소식을 받는 회사의 매출로 나눈 굵기(0~1). 모르면 None."""
    if yearly_amount is None or not revenue:
        return None
    return min(1.0, yearly_amount / revenue / scale)


def find_contract_words(disclosure: Disclosure) -> tuple[str, ...]:
    """계약을 묶어 보여 줄 공시의 말. 세부내용이 없으면 내용의 낱말이다."""
    table = DisclosureTable(disclosure.id, disclosure.fields or ())
    details = table.find_text(DETAIL_ITEM)
    if details is not None:
        return _split_words(_DETAIL_SEPARATOR, details)
    content = table.find_text(table.choose_name(CONTENT_ITEMS)) or ""
    words = _split_words(_WORD_SEPARATOR, content)
    return tuple(word for word in words if word not in _COMMON_WORDS)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DETAIL_SEPARATOR = re.compile(r"[,;/\n]")
_WORD_SEPARATOR = re.compile(r"[\s,;/()]+")
# 거의 모든 계약에 나와서 묶는 말이 되지 못한다
_COMMON_WORDS = frozenset(
    {"공급", "계약", "공급계약", "판매", "체결", "추가", "및", "등", "관련"}
)


def _count_years(first: date, last: date) -> float:
    """마지막 날까지 넣어 센다. 1월 1일부터 12월 31일까지가 1년이다."""
    after = last + timedelta(days=1)
    whole = after.year - first.year
    if _add_years(first, whole) > after:
        whole -= 1
    passed = _add_years(first, whole)
    next_passed = _add_years(first, whole + 1)
    return whole + (after - passed).days / (next_passed - passed).days


def _add_years(day: date, years: int) -> date:
    is_leap_day = day.month == 2 and day.day == 29
    kept = day.replace(day=28) if is_leap_day else day
    return kept.replace(year=day.year + years)


def _split_words(separator: re.Pattern[str], text: str) -> tuple[str, ...]:
    words = [word.strip() for word in separator.split(text)]
    return tuple(dict.fromkeys(word for word in words if word))
