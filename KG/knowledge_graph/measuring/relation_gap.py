"""관계 점수. 이어진 회사가 비슷한 회사보다 얼마나 더 자주 크게 움직였나.

명세 7.7의 1~4단계다 (검증 1, 4). 있었던 일을 센 것이고, 앞으로도 그럴 것이라는
뜻이나 관계 때문이라는 뜻이 아니다.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.measuring.news_days import NewsDays
from knowledge_graph.measuring.partners import (
    Groups,
    find_partners,
    join_groups,
)
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.stock_days import StockDays
from knowledge_graph.trading_calendar import find_regular_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 회사의 자리와 시각을 주면, 따로 잴 묶음마다 상대 회사를 돌려준다
type GroupFinder = Callable[[int, int], Groups]


@dataclass(frozen=True)
class Records:
    """재는 데 쓰는 것. 셋이 같은 회사 자리를 쓴다."""

    graph: Graph
    stock_days: StockDays
    news_days: NewsDays


@dataclass(frozen=True)
class Trigger:
    """공시를 내고 크게 움직인 회사와 그날. `day`는 몇 번째 거래일인지다."""

    company: int
    day: int


@dataclass(frozen=True)
class EventGap:
    """사건 하나의 값(%). 상대가 여럿이면 그 평균이다."""

    day: int
    linked_rate: float
    other_rate: float


@dataclass(frozen=True)
class GapSummary:
    """`gap`이 관계 점수(점)다. 셀 사건이 없으면 모두 None이다.

    `low`와 `high`는 우연을 감안해 낮게, 높게 잡은 값이다. 사건이 하루에 몰려
    있으면 흔들림을 잴 수 없어 None이다.
    """

    count: int
    linked_rate: float | None = None
    other_rate: float | None = None
    gap: float | None = None
    low: float | None = None
    high: float | None = None


def find_triggers(
    records: Records, period: Period, day_offset: int = 0
) -> list[Trigger]:
    """1단계. 하루에 공시를 여러 번 내도 한 번이다. 앞선 날부터 준다.

    재는 날(`day_offset`거래일 뒤)까지 그 구간 안에 있는 것만 준다. 다음
    구간의 주가를 미리 보지 않게 한다.
    """
    stock_days = records.stock_days
    days, last_place = stock_days.days, len(stock_days.days) - day_offset
    is_trigger = records.news_days.has_disclosed & (stock_days.big_moves == 1)
    return [
        Trigger(company, day)
        for day, company in np.argwhere(is_trigger[:last_place]).tolist()
        if period.first_day <= days[day]
        and days[day + day_offset] <= period.last_day
    ]


def collect_event_gaps(
    records: Records,
    period: Period,
    find_groups: GroupFinder,
    day_offset: int = 0,
) -> dict[str, list[EventGap]]:
    """2~4단계를 사건마다. `day_offset`이 1이면 다음 거래일을 본다."""
    gaps: dict[str, list[EventGap]] = {}
    for trigger in find_triggers(records, period, day_offset):
        measured = _measure_trigger(records, trigger, find_groups, day_offset)
        for name, gap in measured:
            gaps.setdefault(name, []).append(gap)
    return gaps


def find_other_rates(
    stock_days: StockDays, day: int, excluded: np.ndarray
) -> np.ndarray:
    """묶음마다, 뺄 회사를 뺀 전부가 크게 움직인 비율. 없으면 NaN이다."""
    big_moves, bundles = stock_days.big_moves[day], stock_days.bundles[day]
    is_other = ~excluded & ~np.isnan(big_moves) & (bundles >= 0)
    count = max(0, int(bundles.max())) + 1
    totals = np.bincount(bundles[is_other], minlength=count)
    moved = np.bincount(bundles[is_other], big_moves[is_other], count)
    return np.divide(
        moved, totals, out=np.full(count, np.nan), where=totals > 0
    )


def compare_partners(
    stock_days: StockDays,
    day: int,
    partners: np.ndarray,
    other_rates: np.ndarray,
) -> EventGap | None:
    """상대마다 같은 묶음의 비율과 견준다.

    움직임이나 견줄 무리를 모르는 상대는 세지 않고, 아무도 안 남으면 None이다.
    """
    big_moves = stock_days.big_moves[day, partners]
    bundles = stock_days.bundles[day, partners]
    # 묶음을 모르면 -1이라 마지막 묶음의 비율을 꺼내지만 아래에서 버린다
    rates = other_rates[bundles]
    is_known = ~np.isnan(big_moves) & (bundles >= 0) & ~np.isnan(rates)
    if not is_known.any():
        return None
    return EventGap(
        day=day,
        linked_rate=100 * float(big_moves[is_known].mean()),
        other_rate=100 * float(rates[is_known].mean()),
    )


def summarize_gaps(gaps: Sequence[EventGap], width: float) -> GapSummary:
    """횟수는 짝이 아니라 사건이다. `width`는 표준오차의 몇 배까지 볼지다."""
    if not gaps:
        return GapSummary(0)
    linked = np.array([gap.linked_rate for gap in gaps])
    others = np.array([gap.other_rate for gap in gaps])
    differences = linked - others
    gap = float(differences.mean())
    error = _find_error(differences, np.array([gap.day for gap in gaps]))
    return GapSummary(
        count=len(gaps),
        linked_rate=float(linked.mean()),
        other_rate=float(others.mean()),
        gap=gap,
        low=None if error is None else gap - width * error,
        high=None if error is None else gap + width * error,
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _measure_trigger(
    records: Records,
    trigger: Trigger,
    find_groups: GroupFinder,
    day_offset: int,
) -> Iterator[tuple[str, EventGap]]:
    """그날의 소식이 나오기 전에 알려진 관계만 쓴다.

    앞 거래일의 장이 끝난 뒤에 나온 것부터 그날의 소식이다. 상대에게 그날(다음
    날을 재면 이틀 가운데) 자기 소식이 있으면 뺀다. 그날 새로 이어진 회사는
    이어진 쪽에도, 안 이어진 쪽에도 넣지 않는다.
    """
    days, company = records.stock_days.days, trigger.company
    day = trigger.day + day_offset
    before = find_regular_close(days[trigger.day - 1]) - 1
    groups = find_groups(company, before)
    excluded = np.zeros(len(records.graph.companies), bool)
    excluded[company] = True
    excluded[join_groups(groups)] = True
    for at in (before, find_regular_close(days[day])):
        partners = find_partners(records.graph, company, at)
        excluded[join_groups(partners)] = True
    other_rates = find_other_rates(records.stock_days, day, excluded)
    news = records.news_days.has_news[trigger.day : day + 1].any(axis=0)
    for name, partners in groups.items():
        quiet = partners[~news[partners]]
        gap = compare_partners(records.stock_days, day, quiet, other_rates)
        if gap is not None:
            yield name, gap


def _find_error(differences: np.ndarray, days: np.ndarray) -> float | None:
    """평균이 우연히 흔들리는 폭(표준오차).

    같은 날의 사건들은 함께 움직이기 쉽다. 저마다 따로라고 보고 잰 폭과,
    날끼리 묶어 잰 폭 가운데 넓은 쪽을 쓴다.
    """
    _, places = np.unique(days, return_inverse=True)
    count, day_count = len(differences), int(places.max()) + 1
    if day_count < 2:
        return None
    rest = differences - differences.mean()
    by_event = (rest**2).sum() / (count - 1) / count
    day_sums = np.bincount(places, rest)
    by_day = (day_sums**2).sum() * day_count / (day_count - 1) / count**2
    return float(np.sqrt(max(by_event, by_day)))
