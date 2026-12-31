"""시장을 뺀 등락률.

"시장"은 어디서나 같은 시장(코스피나 코스닥) 종목들의 등락률을 단순 평균한
값이다. 지수는 큰 회사 몇 곳에 끌려가서 쓰지 않는다(명세 7.7).
"""

import warnings
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from knowledge_graph.graph.nodes import Company
from knowledge_graph.prices.daily_prices import DailyPrices

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarketMoves:
    """줄은 거래일, 칸은 회사의 자리다. 모르는 값은 NaN이다."""

    days: tuple[date, ...]
    changes: np.ndarray
    excess: np.ndarray
    traded_values: np.ndarray

    def find_first_day(self, day: date) -> int:
        """그날이거나 그 뒤인 첫 거래일이 몇 번째 줄인지."""
        return bisect_left(self.days, day)

    def cut(self, first: int, last: int) -> "MarketMoves":
        """`first`번째 줄부터 `last`번째 줄 앞까지."""
        return MarketMoves(
            days=self.days[first:last],
            changes=self.changes[first:last],
            excess=self.excess[first:last],
            traded_values=self.traded_values[first:last],
        )


def create_market_moves(
    prices: DailyPrices, companies: Sequence[Company]
) -> MarketMoves:
    """우리 목록에 없는 종목은 시장 평균에도 넣지 않는다."""
    changes = arrange_by_company(prices, prices.changes, companies)
    excess = np.full(changes.shape, np.nan)
    markets = np.array([company.market or "" for company in companies])
    for market in set(markets.tolist()) - {""}:
        is_member = markets == market
        excess[:, is_member] = changes[:, is_member] - _average(
            changes[:, is_member]
        )
    return MarketMoves(
        days=prices.days,
        changes=changes,
        excess=excess,
        traded_values=arrange_by_company(
            prices, prices.traded_values, companies
        ),
    )


def arrange_by_company(
    prices: DailyPrices, values: np.ndarray, companies: Sequence[Company]
) -> np.ndarray:
    """종목코드 순서의 표를 회사의 자리 순서로 옮긴다. 없으면 NaN이다."""
    arranged = np.full((len(prices.days), len(companies)), np.nan)
    columns = {code: i for i, code in enumerate(prices.codes)}
    for place, company in enumerate(companies):
        column = columns.get(company.code or "")
        if column is not None:
            arranged[:, place] = values[:, column]
    return arranged


def find_traded_values(moves: MarketMoves, day: date) -> dict[int, float]:
    """그날보다 앞선 마지막 거래일의 거래대금. 순위가 같을 때만 쓴다."""
    row = moves.find_first_day(day) - 1
    if row < 0:
        return {}
    values = moves.traded_values[row]
    known = np.flatnonzero(~np.isnan(values))
    return {int(place): float(values[place]) for place in known}


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _average(changes: np.ndarray) -> np.ndarray:
    """그날 값을 아는 종목만의 평균. 하나도 없는 날은 NaN이다."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(changes, axis=1, keepdims=True)
