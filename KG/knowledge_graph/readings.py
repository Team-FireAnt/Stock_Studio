"""기사나 공시 하나에서 읽은 일 하나 (검증 3).

사건의 모습은 그 사건에 붙어 있는 읽기들로 늘 다시 셈한다. 그래서 읽기를
그대로 `지식.event_sources`에 적어 둔다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

READ_DISCLOSURE = "disclosure"
READ_BODY = "body"
READ_SUMMARY = "summary"
READ_TITLE = "title"
# 믿을 만한 것부터다. 제목만 읽은 것은 "확인 중"이다.
READ_LEVELS = (READ_DISCLOSURE, READ_BODY, READ_SUMMARY, READ_TITLE)


@dataclass(frozen=True)
class FoundName:
    """글에서 찾은 회사나 테마의 번호와, 그 이름이 적힌 문장."""

    number: int
    evidence: str


@dataclass(frozen=True)
class Reading:
    """적혀 있지 않은 칸은 None이다. `kind`는 종류의 이름이다.

    `partners`는 계약 상대인 회사다. 공급 관계의 굵기로만 이어지게, 주인공이나
    이름만 나온 회사로는 잇지 않는다. `unlisted_names`는 주인공인데 우리
    목록에 없는 이름이다. `amount_unit`은 금액이 어느 자리까지 적혀 있는지다.
    "2,018억 원"이면 1억이다. `earlier_events`는 글에 직접 적혀 있는 앞의
    사건의 번호다. 해지 공시라면 해지된 계약이다.
    """

    kind: str
    stage: str
    summary: str
    evidence: str
    subjects: tuple[FoundName, ...] = ()
    mentioned: tuple[FoundName, ...] = ()
    themes: tuple[FoundName, ...] = ()
    partners: tuple[int, ...] = ()
    unlisted_names: tuple[str, ...] = ()
    people: tuple[str, ...] = ()
    happened_on: date | None = None
    amount: Decimal | None = None
    amount_unit: Decimal | None = None
    currency: str | None = None
    counterparty: str | None = None
    subject_name: str | None = None
    earlier_events: tuple[int, ...] = ()
    is_unsure: bool = False

    @property
    def has_subject(self) -> bool:
        return bool(self.subjects or self.unlisted_names)


def format_reading(reading: Reading) -> dict[str, Any]:
    """JSON으로 적을 모양. 금액은 자릿수를 잃지 않게 글자로 적는다."""
    return {
        "kind": reading.kind,
        "stage": reading.stage,
        "summary": reading.summary,
        "evidence": reading.evidence,
        "subjects": _format_names(reading.subjects),
        "mentioned": _format_names(reading.mentioned),
        "themes": _format_names(reading.themes),
        "partners": list(reading.partners),
        "unlisted_names": list(reading.unlisted_names),
        "people": list(reading.people),
        "happened_on": _format_text(reading.happened_on),
        "amount": _format_text(reading.amount),
        "amount_unit": _format_text(reading.amount_unit),
        "currency": reading.currency,
        "counterparty": reading.counterparty,
        "subject_name": reading.subject_name,
        "earlier_events": list(reading.earlier_events),
        "is_unsure": reading.is_unsure,
    }


def parse_reading(record: Mapping[str, Any]) -> Reading:
    happened_on = record["happened_on"]
    return Reading(
        kind=record["kind"],
        stage=record["stage"],
        summary=record["summary"],
        evidence=record["evidence"],
        subjects=_parse_names(record["subjects"]),
        mentioned=_parse_names(record["mentioned"]),
        themes=_parse_names(record["themes"]),
        partners=tuple(record["partners"]),
        unlisted_names=tuple(record["unlisted_names"]),
        people=tuple(record["people"]),
        happened_on=happened_on and date.fromisoformat(happened_on),
        amount=_parse_number(record["amount"]),
        amount_unit=_parse_number(record["amount_unit"]),
        currency=record["currency"],
        counterparty=record["counterparty"],
        subject_name=record["subject_name"],
        earlier_events=tuple(record["earlier_events"]),
        is_unsure=record["is_unsure"],
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _format_names(names: Sequence[FoundName]) -> list[list[Any]]:
    return [[name.number, name.evidence] for name in names]


def _format_text(value: date | Decimal | None) -> str | None:
    return None if value is None else str(value)


def _parse_names(records: Sequence[Sequence[Any]]) -> tuple[FoundName, ...]:
    return tuple(FoundName(*record) for record in records)


def _parse_number(text: str | None) -> Decimal | None:
    return None if text is None else Decimal(text)
