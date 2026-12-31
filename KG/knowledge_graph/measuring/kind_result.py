"""관계의 종류마다 잰 결과와 판정(명세 7.7)."""

from collections.abc import Iterable
from dataclasses import dataclass

from knowledge_graph.kinds import KIND_CHECKING, KIND_FAILED, KIND_PASSED
from knowledge_graph.measuring.partners import (
    ONLY,
    Groups,
    add_single_groups,
    find_partners,
)
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.relation_gap import (
    GapSummary,
    Records,
    collect_event_gaps,
    summarize_gaps,
)
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PeriodResult:
    """한 구간의 값. 판정은 `same_day`로만 하고 나머지는 함께 보여 준다.

    `only`가 붙은 것은 관계가 그 종류 하나뿐인 짝만 센 것이다.
    """

    period: Period
    same_day: GapSummary
    next_day: GapSummary
    same_day_only: GapSummary
    next_day_only: GapSummary


@dataclass(frozen=True)
class KindResult:
    """`practice`는 앞쪽, `mock`은 뒤쪽 구간이다."""

    kind: str
    practice: PeriodResult
    mock: PeriodResult
    status: str


def measure_kinds(
    records: Records, period: Period, kinds: Iterable[str], width: float
) -> dict[str, PeriodResult]:
    """종류마다 한 구간의 값. 달라고 한 종류만 센다."""
    names = [name for kind in kinds for name in (kind, f"{kind}{ONLY}")]

    def find_groups(company: int, at: int) -> Groups:
        found = add_single_groups(find_partners(records.graph, company, at))
        return {name: found[name] for name in names if name in found}

    same = collect_event_gaps(records, period, find_groups)
    later = collect_event_gaps(records, period, find_groups, day_offset=1)
    return {
        kind: PeriodResult(
            period=period,
            same_day=summarize_gaps(same.get(kind, ()), width),
            next_day=summarize_gaps(later.get(kind, ()), width),
            same_day_only=summarize_gaps(same.get(f"{kind}{ONLY}", ()), width),
            next_day_only=summarize_gaps(
                later.get(f"{kind}{ONLY}", ()), width
            ),
        )
        for kind in kinds
    }


def judge_relation(
    summaries: Iterable[GapSummary], parameters: Parameters
) -> str:
    """합격은 모든 구간에서 셋 다 넘어야 한다.

    한 구간이라도 높게 잡은 값이 합격 점수가 안 되면 더 세어도 합격할 수 없어
    탈락이다. 몇 번 세지 않고 떨어뜨리지 않게, 이때도 사건 수는 채워야 한다.
    """
    counted = list(summaries)
    if all(is_passing(summary, parameters) for summary in counted):
        return KIND_PASSED
    if any(_is_failing(summary, parameters) for summary in counted):
        return KIND_FAILED
    return KIND_CHECKING


def is_passing(summary: GapSummary, parameters: Parameters) -> bool:
    if summary.gap is None or summary.low is None:
        return False
    return (
        summary.gap >= parameters.relation_pass_gap
        and summary.count >= parameters.relation_pass_count
        and summary.low > 0
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _is_failing(summary: GapSummary, parameters: Parameters) -> bool:
    if summary.high is None or summary.count < parameters.relation_pass_count:
        return False
    return summary.high < parameters.relation_pass_gap
