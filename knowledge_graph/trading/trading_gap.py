"""회사마다 거래가 끊긴 날과 다시 열린 날을 찾는다. (검증 21, 22, 23)"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HaltEvent:
    """거래정지 목록에 들어오거나(is_start) 빠진 일.

    halted_on은 증권사가 적은 정지 날짜다. 빠질 때는 없다.
    """

    stock_code: str
    is_start: bool
    noticed_on: date
    halted_on: date | None


@dataclass(frozen=True)
class ClosedCompany:
    """상장폐지됐거나 우리가 가격을 받지 않는 회사."""

    stock_code: str
    closed_on: date
    reason: str


@dataclass(frozen=True)
class TradingGap:
    """closed_on부터 reopened_on 전날까지 거래가 없다. None이면 아직이다."""

    stock_code: str
    closed_on: date
    reopened_on: date | None
    reason: str


def find_gaps(
    halts: Iterable[HaltEvent],
    closed_companies: Iterable[ClosedCompany],
    tick_days: Mapping[str, Sequence[date]],
) -> list[TradingGap]:
    """halts는 일어난 순서여야 한다. tick_days는 틱이 있던 날이다."""
    starts = [*_find_halt_starts(halts, tick_days), *closed_companies]
    gaps: list[TradingGap] = []
    for start in sorted(
        starts, key=lambda item: (item.stock_code, item.closed_on)
    ):
        if gaps and _covers(gaps[-1], start):
            continue
        gaps.append(TradingGap(
            start.stock_code,
            start.closed_on,
            _find_reopened_on(start, tick_days),
            start.reason,
        ))
    return gaps


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_HALT_REASON = "거래정지"


def _find_halt_starts(
    halts: Iterable[HaltEvent], tick_days: Mapping[str, Sequence[date]]
) -> list[ClosedCompany]:
    events: dict[str, list[HaltEvent]] = defaultdict(list)
    for event in halts:
        events[event.stock_code].append(event)
    return [
        ClosedCompany(
            stock_code,
            _find_closed_on(event, tick_days.get(stock_code, ())),
            _HALT_REASON,
        )
        for stock_code, history in events.items()
        for event, following in zip(history, [*history[1:], None])
        if event.is_start and not _ends_same_day(event, following)
    ]


def _ends_same_day(event: HaltEvent, following: HaltEvent | None) -> bool:
    # 공시 때문에 30분만 멈추는 일이 있다. 그런 날까지 숨기지 않는다.
    return (
        following is not None
        and not following.is_start
        and following.noticed_on == event.noticed_on
    )


def _find_closed_on(event: HaltEvent, days: Sequence[date]) -> date:
    # 증권사가 옛 정지 날짜를 그대로 줄 때가 있다. 그 뒤에 거래가 있었으면
    # 틀린 날짜이므로 우리가 목록에서 본 날을 쓴다.
    if event.halted_on is None or any(
        event.halted_on < day < event.noticed_on for day in days
    ):
        return event.noticed_on
    return event.halted_on


def _covers(gap: TradingGap, start: ClosedCompany) -> bool:
    return gap.stock_code == start.stock_code and (
        gap.reopened_on is None or start.closed_on < gap.reopened_on
    )


def _find_reopened_on(
    start: ClosedCompany, tick_days: Mapping[str, Sequence[date]]
) -> date | None:
    # 멈춘 날에는 멈추기 전의 틱이 있을 수 있어서 다음 날부터 본다.
    days = tick_days.get(start.stock_code, ())
    return min((day for day in days if day > start.closed_on), default=None)
