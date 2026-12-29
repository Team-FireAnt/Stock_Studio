"""공급계약 공시 하나의 모양."""

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import Enum


class DisclosureKind(Enum):
    SIGNED = "signed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Disclosure:
    """수집기 표의 한 줄. 글자는 없으면 빈 문자열, 날짜는 없으면 None이다.

    corrected_on은 정정 공시가 고치는 공시의 날짜다. 처음 공시한 날이
    아니라 바로 앞 정정 공시의 날짜일 수 있다.
    related_on은 정정이나 해지 공시의 "관련공시" 칸에 적힌 날짜다. 그 계약을
    처음 공시한 날과 정정한 날들이다. 가끔 다른 공시의 날짜도 섞인다.
    disclosed_time은 공시가 나온 시각이고 분까지만 안다. 모르면 None이다.
    received_at은 수집기가 나오자마자 받은 시각이다. 나중에 받았으면 None이다.
    """

    disclosure_id: str
    disclosed_on: date
    report_name: str
    kind: DisclosureKind
    is_readable: bool
    seller_corp_code: str
    seller_name: str
    seller_stock_code: str
    counterparty: str
    subsidiary: str
    item: str
    detail: str
    signed_on: date | None
    contract_end: date | None
    corrected_on: date | None
    related_on: tuple[date, ...]
    disclosed_time: time | None = None
    received_at: datetime | None = None

    @property
    def is_correction(self) -> bool:
        # [기재정정], [첨부추가]처럼 머리말이 붙으면 새 계약이 아니다.
        return self.corrected_on is not None or (
            self.report_name.lstrip().startswith("[")
        )

    @property
    def pointed_days(self) -> frozenset[date]:
        """정정 공시가 가리키는 앞 공시의 날짜. 틀린 날짜도 섞일 수 있다."""
        days = frozenset(self.related_on)
        if self.corrected_on is None:
            return days
        return days | {self.corrected_on}

    @property
    def content(self) -> str:
        """계약 내용. 서식에 따라 세부 내용 칸이 없을 수 있다."""
        return self.detail or self.item

    @property
    def source_url(self) -> str:
        return (
            "https://dart.fss.or.kr/dsaf001/main.do"
            f"?rcpNo={self.disclosure_id}"
        )
