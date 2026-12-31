"""사건의 모습을 붙어 있는 기사와 공시로 셈한다(명세 5.4, 5.8).

붙이든 떼든 고치든 늘 이 함수로 처음부터 다시 셈한다. 그래서 잘못 붙은 것을
떼면 그것이 남긴 흔적도 함께 없어진다 (검증 8, 23, 27).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from knowledge_graph.kinds import STAGES
from knowledge_graph.readings import (
    READ_DISCLOSURE,
    READ_LEVELS,
    READ_TITLE,
    Reading,
)
from knowledge_graph.storage.event_rows import EventSource, LinkValues

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EventState:
    """`checked_by`가 None이면 제목만 읽은 "확인 중"이다."""

    checked_by: str | None
    reading: Reading


def combine_sources(sources: Sequence[EventSource]) -> EventState:
    """가장 높은 확인을 쓴다. 공시, 본문, 요약, 제목 순서다.

    `sources`는 나온 순서이고 비어 있으면 안 된다. 공시가 있으면 마지막
    공시가 사건의 중심이다. 비어 있는 칸만 다른 글로 채운다.
    """
    originals = [item for item in sources if item.duplicate_of is None]
    ordered = sorted(
        originals or sources, key=lambda item: _find_level(item.read_from)
    )
    level = _find_best_level(ordered)
    best = [item.reading for item in ordered if item.read_from == level]
    if level == READ_DISCLOSURE:
        best = best[-1:]
    others = [item.reading for item in ordered if item.reading not in best]
    return EventState(
        checked_by=None if level == READ_TITLE else level,
        reading=_combine_readings(best, [*best, *others]),
    )


def create_links(sources: Sequence[EventSource]) -> list[LinkValues]:
    """글마다 이은 회사와 테마. 베낀 기사는 원래 기사로 이어져 있어서 뺀다.

    가장 높은 확인이 말하는 회사만 주인공이다. 공시가 있으면 공시를 낸
    회사다. 덜 확인한 글이 주인공이라고 한 다른 회사는 이름만 나온 회사로
    친다. 계약 상대는 공급 관계로만 이어진다.
    """
    originals = [item for item in sources if item.duplicate_of is None]
    if not originals:
        return []
    level = _find_best_level(originals)
    best = [item for item in originals if item.read_from == level]
    centers = {name.number for item in best for name in item.reading.subjects}
    partners = {
        number for item in originals for number in item.reading.partners
    }
    companies = [
        link
        for source in originals
        for link in _link_companies(source, centers, partners)
    ]
    return [*companies, *(link for item in best for link in _link_themes(item))]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_level(read_from: str) -> int:
    return READ_LEVELS.index(read_from)


def _find_best_level(sources: Sequence[EventSource]) -> str:
    return min((item.read_from for item in sources), key=_find_level)


def _combine_readings(
    best: Sequence[Reading], ordered: Sequence[Reading]
) -> Reading:
    first = best[0]
    amount = _find_first(ordered, lambda item: item.amount is not None)
    earlier = {event for item in ordered for event in item.earlier_events}
    return Reading(
        kind=first.kind,
        # 같은 만큼 확인한 글끼리는 더 나아간 단계가 새 소식이다
        stage=max((item.stage for item in best), key=STAGES.index),
        summary=first.summary,
        evidence=first.evidence,
        partners=_find_value(ordered, "partners") or (),
        people=_find_value(ordered, "people") or (),
        unlisted_names=first.unlisted_names,
        happened_on=_find_value(ordered, "happened_on"),
        amount=amount and amount.amount,
        amount_unit=amount and amount.amount_unit,
        currency=amount and amount.currency,
        counterparty=_find_value(ordered, "counterparty"),
        subject_name=_find_value(ordered, "subject_name"),
        earlier_events=tuple(sorted(earlier)),
        is_unsure=all(item.is_unsure for item in best),
    )


def _find_first(
    readings: Sequence[Reading], is_filled: Callable[[Reading], bool]
) -> Reading | None:
    return next((item for item in readings if is_filled(item)), None)


def _find_value(readings: Sequence[Reading], name: str) -> Any:
    """그 칸이 채워진 첫 글의 값."""
    found = _find_first(readings, lambda item: bool(getattr(item, name)))
    return None if found is None else getattr(found, name)


def _link_companies(
    source: EventSource, centers: set[int], partners: set[int]
) -> list[LinkValues]:
    subjects = {name.number: name for name in source.reading.subjects}
    others = {name.number: name for name in source.reading.mentioned}
    names = {**others, **subjects}
    return [
        LinkValues(
            role="subject" if number in centers else "mentioned",
            source=source.reference,
            evidence=name.evidence,
            company=number,
        )
        for number, name in names.items()
        if number in centers or number not in partners
    ]


def _link_themes(source: EventSource) -> list[LinkValues]:
    return [
        LinkValues(
            "subject", source.reference, name.evidence, theme=name.number
        )
        for name in source.reading.themes
    ]
