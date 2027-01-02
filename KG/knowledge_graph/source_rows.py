"""`원본`의 한 줄. 수집기가 쓰고 나머지는 읽기만 한다."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class ListedCompany:
    """상장사 목록의 한 줄.

    `market`은 KOSPI나 KOSDAQ이다. 코넥스나 상장이 끝난 회사면 None이다.
    """

    code: str
    name: str
    name_en: str | None
    market: str | None


@dataclass(frozen=True)
class Article:
    """`id`는 저장할 때 정해진다. 저장하기 전에는 0이다."""

    source: str
    source_id: str
    published_at: int
    received_at: int
    title: str
    summary: str | None
    press: str | None
    link: str | None
    codes: tuple[str, ...]
    is_live: bool
    language: str = "ko"
    country: str = "KR"
    body: str | None = None
    id: int = 0


@dataclass(frozen=True)
class Disclosure:
    """`fields`가 None이면 제목만 떴고 표는 아직 없다."""

    id: str
    source: str
    company_code: str
    title: str
    published_at: int
    received_at: int
    fields: tuple[tuple[str, str], ...] | None
    link: str
    is_live: bool
    is_time_known: bool = True


@dataclass(frozen=True)
class FiledDisclosure:
    """공시 하나가 나온 때. 시각을 모르면 `published_at`은 그날 0시다.

    18시가 지나 낸 것은 `accepted_on`(접수일)이 나온 날보다 늦다.
    """

    id: str
    accepted_on: date
    published_at: int
    is_time_known: bool
    is_live: bool


@dataclass(frozen=True)
class Holder:
    """지분 보고서의 한 줄. 가진 쪽과 그 회사를 뒤집지 않는다."""

    disclosure_id: str
    line_no: int
    report: str
    reporter_code: str
    holder_name: str
    target_name: str
    relation: str | None
    percent: float | None
    as_of: date


@dataclass(frozen=True)
class ThemeMember:
    day: date
    theme_code: str
    theme_name: str
    stock: str
    source: str
    received_at: int
