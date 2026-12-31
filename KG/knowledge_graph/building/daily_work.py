"""하루에 한 번, 한 달에 한 번 하는 일 (검증 1, 4).

실시간으로 돌 때 쓴다. 통째로 다시 지을 때는 `timeline`이 같은 일을 정해진
시각에 한 것으로 넣는다.
"""

import logging
from collections.abc import Mapping
from datetime import date, timedelta

from knowledge_graph.building.known_time import KnownClock
from knowledge_graph.building.mention_builder import save_all_mentions
from knowledge_graph.building.price_builder import (
    PriceMonth,
    find_price_months,
    read_price_months,
    save_price_month,
)
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.errors import PriceError
from knowledge_graph.moments import (
    HOUR,
    convert_seconds,
    find_day,
    find_day_start,
)
from knowledge_graph.prices.daily_prices import PriceSource
from knowledge_graph.prices.market_moves import (
    MarketMoves,
    create_market_moves,
    find_traded_values,
)
from knowledge_graph.trading_calendar import read_trading_calendar

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class DailyWork:
    """주가를 못 읽으면 적어 두고 조금 뒤에 다시 해 본다."""

    def __init__(self, workspace: Workspace, prices: PriceSource) -> None:
        self._workspace = workspace
        self._prices = prices
        self._mention_day: date | None = None
        self._price_day: date | None = None
        self._retry_at = 0
        self.traded_values: Mapping[int, float] = {}

    def run_due(self, at: int, clock: KnownClock) -> None:
        """아직 하지 않은 것만 한다. 여러 번 불러도 된다."""
        today = find_day(at)
        parameters = self._workspace.graph.parameters.find(at)
        work_at = find_day_start(today) + parameters.daily_work_hour * HOUR
        if self._mention_day != today and work_at <= at:
            save_all_mentions(self._workspace, clock())
            self._mention_day = today
        if self._price_day != today and self._retry_at <= at:
            wait = convert_seconds(parameters.price_refresh_seconds)
            self._retry_at = at + wait
            self._work_on_prices(today, clock)

    def _work_on_prices(self, today: date, clock: KnownClock) -> None:
        """전날까지의 하루 봉이 다 있어야 한다."""
        try:
            moves = self._read_moves(today)
        except PriceError as error:
            _LOGGER.warning("daily prices: %s. trying again later", error)
            return
        self.traded_values = find_traded_values(moves, today)
        for month in self._find_new_months(moves, today, clock):
            save_price_month(self._workspace, moves, month)
        self._price_day = today

    def _read_moves(self, today: date) -> MarketMoves:
        """마지막으로 계산한 달부터 이어서 계산할 만큼 읽는다."""
        parameters = self._workspace.graph.parameters.find(
            find_day_start(today)
        )
        computed = read_price_months(self._workspace.connection)
        start = max(computed, default=today)
        day_count = parameters.co_movement_days * _DAYS_PER_TRADING_DAY
        first, last = start - timedelta(days=day_count), _find_day_before(today)
        prices = self._prices.read_daily(first, last)
        if not prices.days or prices.days[-1] < last:
            newest = prices.days[-1] if prices.days else None
            raise PriceError(
                f"candles_day: expected rows up to {last} but got {newest}"
            )
        return create_market_moves(
            prices, self._workspace.graph.companies.nodes
        )

    def _find_new_months(
        self, moves: MarketMoves, today: date, clock: KnownClock
    ) -> list[PriceMonth]:
        """이번 달은 지금 안 것이고, 놓친 달은 나중에 계산한 것이다."""
        parameters = self._workspace.graph.parameters.find(clock())
        computed = read_price_months(self._workspace.connection)
        found = find_price_months(
            moves.days, today, parameters.co_movement_days
        )
        this_month = today.replace(day=1)
        return [
            PriceMonth(
                first_day=day,
                known_at=(
                    clock() if day >= this_month else find_day_start(day)
                ),
                is_computed_later=day < this_month,
            )
            for day in found
            if day not in computed and day > max(computed, default=date.min)
        ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
# 쉬는 날이 몰린 때에도 모자라지 않게 넉넉히 읽는다
_DAYS_PER_TRADING_DAY = 2


def _find_day_before(today: date) -> date:
    return read_trading_calendar().find_previous_day(today)
