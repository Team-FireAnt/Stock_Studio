"""크게 움직인 날과, 그날 비슷했던 회사의 묶음(명세 7.7) (검증 1, 4).

둘 다 그 전날까지의 자료로 정한다. 값을 모르면 짐작하지 않고 "모름"으로 둔다.
"""

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from functools import partial

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from knowledge_graph.graph.nodes import Company
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import DailyPrices
from knowledge_graph.prices.market_moves import (
    MarketMoves,
    arrange_by_company,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StockRow:
    """소식 하나를 잴 때 쓰는 것. 칸은 회사의 자리이고 뜻은 `StockDays`와 같다."""

    big_moves: np.ndarray
    bundles: np.ndarray


@dataclass(frozen=True)
class StockDays:
    """줄은 거래일, 칸은 회사의 자리다.

    `big_moves`는 크게 움직였으면 1, 아니면 0, 모르면 NaN이다. `bundles`는
    시장, 시가총액, 움직임의 폭이 비슷한 묶음의 번호이고 모르면 -1이다.
    """

    days: tuple[date, ...]
    big_moves: np.ndarray
    bundles: np.ndarray

    def pick_row(self, days: np.ndarray) -> StockRow:
        """`days`는 회사마다 잴 날이다.

        서로 다른 날에 잰 회사끼리 견주지 않게 묶음을 날마다 나눈다.
        """
        everyone = np.arange(len(days))
        bundles = self.bundles[days, everyone]
        count = max(0, int(bundles.max())) + 1
        apart = bundles + (days - days.min()) * count
        return StockRow(
            big_moves=self.big_moves[days, everyone],
            bundles=np.where(bundles < 0, bundles, apart),
        )


def create_stock_days(
    moves: MarketMoves,
    market_caps: np.ndarray,
    companies: Sequence[Company],
    parameters: Parameters,
) -> StockDays:
    """`market_caps`는 그날 종가로 셈한 시가총액이다. 모르면 NaN이다."""
    find_moves = partial(
        _find_moves,
        day_count=parameters.big_move_days,
        edge=_count_edge_days(parameters),
    )
    with ThreadPoolExecutor() as pool:
        found = list(pool.map(find_moves, moves.excess.T))
    return StockDays(
        days=moves.days,
        big_moves=np.column_stack([big_moves for big_moves, _ in found]),
        bundles=_find_bundles(
            _shift_one_day(market_caps),
            np.column_stack([widths for _, widths in found]),
            [company.market for company in companies],
            parameters.match_groups,
        ),
    )


def calculate_market_caps(
    prices: DailyPrices,
    listed_shares: Mapping[str, int],
    companies: Sequence[Company],
) -> np.ndarray:
    """지금의 주식 수로 셈한다. 그날의 주식 수는 받는 곳이 없다."""
    closes = arrange_by_company(prices, prices.closes, companies)
    shares = [
        listed_shares.get(company.code or "", np.nan) for company in companies
    ]
    return closes * np.array(shares, float)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _count_edge_days(parameters: Parameters) -> int:
    """240일의 5%면 위로 12일, 아래로 12일이다. 적어도 하루다."""
    return max(1, round(parameters.big_move_days * parameters.big_move_tail))


def _find_moves(
    excess: np.ndarray, day_count: int, edge: int
) -> tuple[np.ndarray, np.ndarray]:
    """종목 하나의 큰 움직임과, 그 앞 `day_count`거래일의 폭.

    거래가 없던 날은 세지 않는다. 그 종목이 거래된 앞의 날들과 견준다.
    """
    big_moves, widths = np.full((2, len(excess)), np.nan)
    rows = np.flatnonzero(~np.isnan(excess))
    if len(rows) <= day_count:
        return big_moves, widths
    values = excess[rows]
    windows = sliding_window_view(values, day_count)[:-1]
    ordered = np.partition(windows, (edge - 1, day_count - edge), axis=1)
    lowest, highest = ordered[:, edge - 1], ordered[:, day_count - edge]
    today = values[day_count:]
    big_moves[rows[day_count:]] = (today < lowest) | (today > highest)
    widths[rows[day_count:]] = windows.std(axis=1)
    return big_moves, widths


def _shift_one_day(values: np.ndarray) -> np.ndarray:
    """전날 값. 첫날은 모른다."""
    shifted = np.full(values.shape, np.nan)
    shifted[1:] = values[:-1]
    return shifted


def _find_bundles(
    market_caps: np.ndarray,
    widths: np.ndarray,
    markets: Sequence[str | None],
    group_count: int,
) -> np.ndarray:
    """시장마다 따로 나눈다. 큰 시장의 큰 회사와 섞이지 않는다."""
    bundles = np.full(widths.shape, -1, np.int32)
    is_known = ~np.isnan(market_caps) & ~np.isnan(widths)
    for number, market in enumerate(sorted(set(markets) - {None})):
        is_member = is_known & np.array([item == market for item in markets])
        for row in np.flatnonzero(is_member.any(axis=1)):
            places = np.flatnonzero(is_member[row])
            caps = _split_evenly(market_caps[row, places], group_count)
            moved = _split_evenly(widths[row, places], group_count)
            first = number * group_count**2
            bundles[row, places] = first + caps * group_count + moved
    return bundles


def _split_evenly(values: np.ndarray, group_count: int) -> np.ndarray:
    """작은 것부터 같은 수로 나눈 묶음의 번호."""
    groups = np.empty(len(values), np.int32)
    order = np.argsort(values, kind="stable")
    groups[order] = np.arange(len(values)) * group_count // len(values)
    return groups
