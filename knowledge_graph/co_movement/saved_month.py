"""저장할 선을 고르고, 저장해도 되는지 확인한다. (검증 60, 61)"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time

from knowledge_graph.co_movement.link_check import find_rise_days
from knowledge_graph.co_movement.link_score import Link
from knowledge_graph.co_movement.monthly_links import create_monthly_links
from knowledge_graph.co_movement.parameter_history import (
    ParameterRecord,
    find_record,
)
from knowledge_graph.co_movement.stock_moves import StockMoves
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.relation import Relation

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RiseDays:
    """한쪽이 3% 이상 오른 날. 안 맞은 날을 빼면 늘 맞는 것처럼 보인다."""

    hits: list[date] = field(default_factory=list)
    misses: list[date] = field(default_factory=list)


@dataclass(frozen=True)
class SavedLink:
    """점수의 근거로, 점수를 매긴 기간의 날짜를 함께 담는다.

    seller_days는 사는 회사가 오른 날을 파는 회사도 시장 평균보다 더 오른
    날과 아닌 날로 나눈 것이고, buyer_days는 그 반대다. 화면에서 어느 쪽을
    가운데에 놓아도 보여 줄 수 있어야 한다.
    """

    link: Link
    seller_days: RiseDays
    buyer_days: RiseDays


@dataclass(frozen=True)
class SavedMonth:
    """is_backfilled면 그때 자료로 고른 값으로 나중에 계산한 것이다."""

    started_on: date
    links: list[SavedLink]
    known_at: datetime
    is_backfilled: bool
    parameter_no: int


def create_saved_months(
    relations: Sequence[Relation],
    moves: Mapping[str, StockMoves],
    trading_days: Sequence[date],
    first_day: date,
    history: Sequence[ParameterRecord],
    now: datetime,
) -> list[SavedMonth]:
    """달마다 그 달의 첫 거래일에 쓰던 값으로 긋는다."""
    starts = {day: i for i, day in enumerate(trading_days)}
    months = []
    # 값이 같은 해가 많아서 값마다 한 번만 긋는다.
    for parameters in {record.parameters for record in history}:
        for month in create_monthly_links(
            relations, moves, trading_days, first_day, parameters
        ):
            record = find_record(history, month.started_on)
            if record.parameters == parameters:
                start = starts[month.started_on]
                days = range(start - parameters.window, start)
                links = [
                    _create_link(link, moves, trading_days, days)
                    for link in month.links
                ]
                months.append(
                    _create_month(month.started_on, links, record, now)
                )
    return sorted(months, key=lambda month: month.started_on)


def check_months(
    months: Iterable[SavedMonth], old_shares: Iterable[float]
) -> None:
    """점수를 모르는 짝이 갑자기 많으면 PriceError.

    가격을 덜 받은 채로 저장하면 고칠 수 없는 줄이 남는다. old_shares는 이미
    저장한 달마다 모르는 짝의 비율이고, 오래된 달부터 준다.
    """
    shares = list(old_shares)
    for month in months:
        share = calculate_unknown_share(month.links)
        limit = _find_limit(shares)
        if share > limit:
            raise PriceError(
                f"{month.started_on}: expected at most {limit:.1%} links"
                f" without a score but got {share:.1%}"
            )
        shares.append(share)


def calculate_unknown_share(links: Sequence[SavedLink]) -> float:
    """짝이 하나도 없으면 모두 모르는 것으로 본다."""
    if not links:
        return 1.0
    return sum(item.link.score is None for item in links) / len(links)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_RECENT_MONTHS = 6
# 평소에 모르는 짝이 적으면 한두 짝만 늘어도 두 배가 된다.
_LOWEST_LIMIT = 0.2


def _create_link(
    link: Link,
    moves: Mapping[str, StockMoves],
    trading_days: Sequence[date],
    days: range,
) -> SavedLink:
    # 점수를 모르면 본 날도 모자라서 날짜를 보여 주지 않는다.
    if link.score is None:
        return SavedLink(link, RiseDays(), RiseDays())

    def find_days(follower: str, leader: str) -> RiseDays:
        hits, misses = find_rise_days(moves[follower], moves[leader], days)
        return RiseDays(
            [trading_days[i] for i in hits],
            [trading_days[i] for i in misses],
        )

    return SavedLink(
        link, find_days(link.seller, link.buyer),
        find_days(link.buyer, link.seller),
    )


def _create_month(
    started_on: date,
    links: list[SavedLink],
    record: ParameterRecord,
    now: datetime,
) -> SavedMonth:
    start = datetime.combine(started_on, time(), KOREA_TIME)
    is_backfilled = started_on < record.decided_on
    # 제때 그은 선은 실제로 저장한 시각부터 안다. 옛날 달은 저장한 시각을
    # 적으면 백테스트에서 쓸 수 없어서 그달 첫날로 하고 표시를 남긴다.
    known_at = start if is_backfilled else max(start, now)
    return SavedMonth(
        started_on, links, known_at, is_backfilled, record.number
    )


def _find_limit(shares: Sequence[float]) -> float:
    recent = shares[-_RECENT_MONTHS:]
    if not recent:
        return _LOWEST_LIMIT
    return max(_LOWEST_LIMIT, 2 * sum(recent) / len(recent))
