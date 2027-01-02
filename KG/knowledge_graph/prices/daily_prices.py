"""하루 봉의 표와, 그것을 주는 곳의 약속 (검증 4).

값을 모르는 날은 0이 아니라 NaN이다.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Protocol

import numpy as np

from knowledge_graph.errors import PriceError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DailyRow:
    """종목 하나의 하루. 앞날 종가를 모르면 `prev_close`가 None이다."""

    code: str
    day: date
    close: int
    prev_close: int | None
    volume: int
    traded_value: int


@dataclass(frozen=True)
class DailyPrices:
    """줄은 거래일, 칸은 종목이다. `changes`는 하루 등락률(%)이다."""

    days: tuple[date, ...]
    codes: tuple[str, ...]
    changes: np.ndarray
    traded_values: np.ndarray
    closes: np.ndarray


class PriceSource(Protocol):
    def read_daily(self, first: date, last: date) -> DailyPrices:
        """양끝을 넣는다. 자료가 없으면 줄이 없는 표다."""
        ...


class StockSource(PriceSource, Protocol):
    """관계의 쓸모를 잴 때는 주식 수도 있어야 한다."""

    def read_listed_shares(self) -> Mapping[str, int]:
        """종목코드마다 지금의 상장 주식 수. 모르는 종목은 들어 있지 않다."""
        ...

    def read_evening_codes(self) -> frozenset[str]:
        """하루 봉의 종가에 넥스트레이드의 저녁 거래가 든 종목.

        그때 거래할 수 있던 종목의 공식 명단과 다르다. 나중에 빠진 종목은
        거래되던 때의 봉에도 KRX의 값만 들어 있다.
        """
        ...


class FixedPrices:
    """정해 둔 값을 주는 곳. 시험에 쓴다."""

    def __init__(
        self,
        rows: Sequence[DailyRow] = (),
        listed_shares: Mapping[str, int] = MappingProxyType({}),
        evening_codes: frozenset[str] = frozenset(),
    ) -> None:
        self._rows = tuple(rows)
        self._listed_shares = listed_shares
        self._evening_codes = evening_codes

    def read_daily(self, first: date, last: date) -> DailyPrices:
        rows = [row for row in self._rows if first <= row.day <= last]
        return create_daily_prices(rows)

    def read_listed_shares(self) -> Mapping[str, int]:
        return self._listed_shares

    def read_evening_codes(self) -> frozenset[str]:
        return self._evening_codes


def create_daily_prices(rows: Sequence[DailyRow]) -> DailyPrices:
    days = tuple(sorted({row.day for row in rows}))
    codes = tuple(sorted({row.code for row in rows}))
    day_places = {day: i for i, day in enumerate(days)}
    code_places = {code: i for i, code in enumerate(codes)}
    changes, traded_values, closes = np.full(
        (3, len(days), len(codes)), np.nan
    )
    for row in rows:
        cell = day_places[row.day], code_places[row.code]
        changes[cell] = calculate_change(row)
        traded_values[cell] = row.traded_value
        closes[cell] = row.close
    return DailyPrices(days, codes, changes, traded_values, closes)


def read_known_prices(
    source: PriceSource, first: date, last: date
) -> DailyPrices:
    """읽지 못하면 빈 표다. 주가로 계산하는 것만 "모름"이 된다."""
    try:
        return source.read_daily(first, last)
    except PriceError as error:
        _LOGGER.warning("prices: %s. leaving them unknown", error)
        return create_daily_prices([])


def calculate_change(row: DailyRow) -> float:
    """하루 등락률(%). 앞날 종가를 모르거나 거래가 없던 날은 NaN이다."""
    if not row.prev_close or row.volume == 0:
        return float("nan")
    return (row.close / row.prev_close - 1) * 100


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
