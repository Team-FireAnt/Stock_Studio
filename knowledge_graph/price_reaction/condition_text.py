"""조건마다 나눠 센 결과를 표로 쓴다. (검증 49, 52)"""

from collections.abc import Sequence
from statistics import median

from knowledge_graph.price_reaction.condition_groups import (
    SEARCH_END,
    Condition,
    EventGroup,
    split_events,
)
from knowledge_graph.price_reaction.disclosure_days import Role
from knowledge_graph.price_reaction.event_builder import StockResult
from knowledge_graph.price_reaction.reaction_count import (
    Tally,
    count_reactions,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_condition_report(results: Sequence[StockResult]) -> list[str]:
    lines = [
        f"== 조건마다 나눠 세기 ({SEARCH_END}까지) ==",
        "괄호 안은 공시가 없던 날의 비율이에요. *는 우연만으로는 드문"
        " 차이예요.",
        "여러 칸을 함께 보면 우연히 *가 붙는 칸도 생겨요. 뒤의 자료로"
        " 확인하기 전에는 경향이라고 말할 수 없어요.",
    ]
    for role in Role:
        events = [
            event for result in results for event in result.events
            if event.role is role
        ]
        for condition in Condition:
            lines += ["", f"[{role.value}] {condition.value}", _HEADER]
            lines += [
                _format_group(results, role, group)
                for group in split_events(events, condition)
                if group.events
            ]
    return lines


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_HEADER = "묶음 | 횟수 | 시장보다 더 오름 | 크게 오름 | 크게 내림 | 가운데 값"
_FEW_EVENTS = 20


def _format_group(
    results: Sequence[StockResult], role: Role, group: EventGroup
) -> str:
    count = count_reactions(results, role, group.events)
    middle = median(event.move.excess for event in group.events)
    few = " (적음)" if count.ups.total < _FEW_EVENTS else ""
    return " | ".join((
        _format_range(group), f"{count.ups.total:,}번{few}",
        *map(_format_tally, (count.ups, count.big_ups, count.big_downs)),
        f"{middle:+.2%}",
    ))


def _format_range(group: EventGroup) -> str:
    if group.is_unknown:
        return "모름"
    if group.low is None and group.high is None:
        return "전체"
    if group.low is None:
        return f"{group.high:,.1f} 미만"
    if group.high is None:
        return f"{group.low:,.1f} 이상"
    return f"{group.low:,.1f} ~ {group.high:,.1f}"


def _format_tally(tally: Tally) -> str:
    if tally.total == 0:
        return "모름"
    mark = "" if tally.is_common_by_chance else "*"
    return (
        f"{tally.hits:,}/{tally.total:,} {tally.hits / tally.total:.1%}{mark}"
        f" ({tally.expected / tally.total:.1%})"
    )
