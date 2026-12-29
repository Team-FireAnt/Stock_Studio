"""한 종목의 공시마다 한 줄을 만들고, 공시가 없던 날을 센다. (검증 42, 45)"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from knowledge_graph.price_reaction.contract_facts import (
    ContractFacts,
    combine_facts,
)
from knowledge_graph.price_reaction.disclosure_days import (
    Role,
    StockDisclosures,
)
from knowledge_graph.price_reaction.event_features import (
    EventFeatures,
    count_past_events,
    find_usual_value,
    sum_past_excess,
)
from knowledge_graph.price_reaction.excess_return import (
    DayMove,
    MissingReason,
    create_day_moves,
)
from knowledge_graph.price_reaction.price_files import RawPrices
from knowledge_graph.price_reaction.regular_close import (
    create_regular_closes,
)
from knowledge_graph.price_reaction.usual_range import (
    MoveSize,
    UsualRange,
    compare_with_usual,
    create_usual_ranges,
    get_quiet_excesses,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

MIXED_DAY = "같은 하루에 정정이나 해지도 나옴"
NO_TIME = "공시가 나온 시각을 모름"


@dataclass(frozen=True)
class Event:
    """새 계약 공시가 들어간 하루. start_day 종가에서 end_day 종가까지다."""

    stock_code: str
    role: Role
    disclosure_ids: tuple[str, ...]
    start_day: date
    end_day: date
    start_close: float
    end_close: float
    move: DayMove
    usual: UsualRange | None
    features: EventFeatures

    @property
    def size(self) -> MoveSize:
        return compare_with_usual(self.move.excess, self.usual)


@dataclass(frozen=True)
class StockResult:
    """quiet_days는 공시가 없던 날, quiet_ups는 그중 시장보다 오른 날이다.

    quiet_sizes는 공시가 없던 날에도 같은 기준을 적용한 결과다.
    """

    stock_code: str
    market: str
    events: tuple[Event, ...]
    skipped: Counter[tuple[Role, str]]
    quiet_days: int
    quiet_ups: int
    quiet_sizes: Counter[MoveSize]


def create_stock_result(
    prices: RawPrices,
    market: str,
    index: Mapping[date, float],
    disclosures: StockDisclosures,
    facts: Mapping[str, ContractFacts],
) -> StockResult:
    trading_days = tuple(sorted(index))
    closes = create_regular_closes(prices)
    moves = create_day_moves(closes, index, trading_days)
    quiet = get_quiet_excesses(moves, disclosures.blocked_positions)
    usual_ranges = create_usual_ranges(quiet)
    events: list[Event] = []
    skipped: Counter[tuple[Role, str]] = Counter({
        (role, NO_TIME): count
        for role, count in disclosures.untimed.items() if count
    })
    for role, contracts in disclosures.new_contracts.items():
        for position, disclosure_ids in sorted(contracts.items()):
            reason = _find_skip_reason(disclosures, moves, position)
            if reason is not None:
                skipped[role, reason] += 1
                continue
            start_day, end_day = trading_days[position:position + 2]
            events.append(Event(
                prices.stock_code, role, tuple(disclosure_ids),
                start_day, end_day, closes[start_day], closes[end_day],
                moves[position],
                usual_ranges[position],
                EventFeatures(
                    combine_facts(facts, disclosure_ids),
                    count_past_events(trading_days, contracts, position),
                    sum_past_excess(moves, position),
                    find_usual_value(
                        prices.daily_bars, trading_days, position
                    ),
                ),
            ))
    known = [excess for excess in quiet if excess is not None]
    return StockResult(
        prices.stock_code, market, tuple(events), skipped,
        len(known), sum(excess > 0 for excess in known),
        _count_quiet_sizes(quiet, usual_ranges),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_skip_reason(
    disclosures: StockDisclosures,
    moves: Sequence[DayMove | MissingReason],
    position: int,
) -> str | None:
    if position in disclosures.other_positions:
        return MIXED_DAY
    move = moves[position]
    return move.value if isinstance(move, MissingReason) else None


def _count_quiet_sizes(
    quiet_excesses: Sequence[float | None],
    usual_ranges: Sequence[UsualRange | None],
) -> Counter[MoveSize]:
    return Counter(
        compare_with_usual(excess, usual)
        for excess, usual in zip(quiet_excesses, usual_ranges)
        if excess is not None
    )
