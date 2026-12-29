"""공시를 조건에 따라 몇 묶음으로 나눈다. (검증 52, 53)"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from knowledge_graph.price_reaction.event_builder import Event

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 경계는 이날까지의 자료로만 찾는다. 뒤의 자료는 확인할 때 한 번만 본다.
SEARCH_END = date(2021, 12, 31)


class Condition(Enum):
    CONTRACT_SIZE = "계약 크기 (매출의 몇 %)"
    USUAL_VALUE = "평소 거래대금 (하루, 억 원)"
    PAST_MOVE = "공시 전 5거래일의 초과 등락률 (%)"


@dataclass(frozen=True)
class EventGroup:
    """low 이상 high 미만인 공시. 끝이 없으면 None이다.

    is_unknown이면 값을 모르는 공시의 묶음이다.
    """

    low: float | None
    high: float | None
    events: tuple[Event, ...]
    is_unknown: bool = False


def split_events(
    events: Iterable[Event], condition: Condition
) -> list[EventGroup]:
    """한 공시는 한 묶음에만 들어간다. 모르는 공시의 묶음이 마지막이다."""
    pairs = [(_get_value(event, condition), event) for event in events]
    known = [(value, event) for value, event in pairs if value is not None]
    bounds = (
        _SIZE_BOUNDS if condition is Condition.CONTRACT_SIZE
        else _find_thirds(sorted(value for value, _ in known))
    )
    groups = [
        EventGroup(low, high, tuple(
            event for value, event in known
            if (low is None or value >= low)
            and (high is None or value < high)
        ))
        for low, high in zip((None, *bounds), (*bounds, None))
    ]
    unknown = tuple(event for value, event in pairs if value is None)
    return [*groups, EventGroup(None, None, unknown, is_unknown=True)]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 사람이 고른 첫 경계다. 자료로 찾은 값이 아니다.
_SIZE_BOUNDS = (5.0, 10.0, 30.0)

# LS증권의 거래대금은 백만 원 단위다.
_MILLIONS_IN_UNIT = 100


def _get_value(event: Event, condition: Condition) -> float | None:
    features = event.features
    if condition is Condition.CONTRACT_SIZE:
        return features.contract.sales_ratio
    if condition is Condition.USUAL_VALUE:
        value = features.usual_value
        return None if value is None else value / _MILLIONS_IN_UNIT
    value = features.past_excess
    return None if value is None else value * 100


def _find_thirds(ordered: Sequence[float]) -> tuple[float, ...]:
    """공시 수가 비슷하게 셋으로 나뉘는 두 값."""
    if len(ordered) < 3:
        return ()
    return ordered[len(ordered) // 3], ordered[len(ordered) * 2 // 3]
