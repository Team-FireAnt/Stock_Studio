"""글에 적힌 금액을 읽고 견준다 (검증 7, 22)."""

import re
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WrittenAmount:
    """`unit`은 적힌 마지막 자리다. "9조 3천억"이면 1천억이다."""

    value: Decimal
    unit: Decimal
    currency: str


def find_amounts(text: str) -> tuple[WrittenAmount, ...]:
    """글에 적힌 금액 전부. 통화가 안 적힌 "21조"는 원으로 본다."""
    found = []
    for match in _AMOUNT.finditer(text):
        number, currency = match.group("number", "currency")
        is_large = "조" in number or "억" in number
        if currency is None and not is_large:
            continue
        value, unit = _read_terms(number)
        found.append(
            WrittenAmount(value, unit, _CURRENCIES[currency or "원"])
        )
    return tuple(found)


def is_same_amount(
    first: Decimal, first_unit: Decimal, second: Decimal, second_unit: Decimal
) -> bool:
    """더 거칠게 적힌 쪽의 자리까지만 견준다.

    버린 값과 반올림한 값 가운데 하나만 맞아도 같다.
    """
    unit = max(first_unit, second_unit)
    return not _cut(first, unit).isdisjoint(_cut(second, unit))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_CURRENCIES = {
    "원": "KRW",
    "달러": "USD",
    "유로": "EUR",
    "엔": "JPY",
    "위안": "CNY",
}
_TERM = r"\d[\d,]*(?:\.\d+)?\s*[천백십]?\s*[조억만]?"
# 뒤에 세는 말이 붙으면 돈이 아니다. "3억 명", "20만 대"
_AMOUNT = re.compile(
    rf"(?P<number>{_TERM}(?:\s*{_TERM})*)"
    r"\s*(?P<currency>원|달러|유로|엔|위안)?"
    r"(?!\s*(?:명|대|주(?!식)|개|건|톤|배럴|평|배|㎡|km))"
)
_TERM_PARTS = re.compile(
    r"(?P<digits>\d[\d,]*)(?:\.(?P<decimals>\d+))?"
    r"\s*(?P<small>[천백십])?\s*(?P<large>[조억만])?"
)
_SMALL_UNITS = {None: 1, "십": 10, "백": 100, "천": 1_000}
_LARGE_UNITS = {None: 1, "만": 10**4, "억": 10**8, "조": 10**12}


def _read_terms(text: str) -> tuple[Decimal, Decimal]:
    """"9조 3천억"처럼 이어 적은 것을 더한다."""
    total, unit = Decimal(0), Decimal(1)
    for term in _TERM_PARTS.finditer(text):
        decimals = term.group("decimals") or ""
        digits = Decimal(term.group("digits").replace(",", "") + decimals)
        small = _SMALL_UNITS[term.group("small")]
        large = _LARGE_UNITS[term.group("large")]
        unit = Decimal(small * large) / 10 ** len(decimals)
        total += digits * unit
    return total, unit


def _cut(value: Decimal, unit: Decimal) -> set[Decimal]:
    share = value / unit
    return {
        share.to_integral_value(ROUND_FLOOR),
        share.to_integral_value(ROUND_HALF_UP),
    }
