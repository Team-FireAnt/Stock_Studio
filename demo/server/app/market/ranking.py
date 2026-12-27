"""순위: 전 종목을 numpy 배열로 한꺼번에 거르고 정렬한다. 2,700종목이어도 몇 밀리초면 끝난다."""
from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from .matrix import MINUTES, DayMatrix, fill_forward
from .quotes import Board

SORTS = ("value", "volume", "up", "down", "surge", "volume_surge", "watch")
SPARK_POINTS = 40


@dataclass(frozen=True, slots=True)
class Filters:
    """거르는 조건. None 이면 거르지 않는다. 등락률은 %, 금액과 가격은 원."""

    market: str | None = None
    members: Collection[str] | None = None  # 이 종목들 가운데서만
    min_change: float | None = None
    max_change: float | None = None
    min_value: int | None = None
    min_price: int | None = None
    max_price: int | None = None

    def mask(self, board: Board) -> np.ndarray:
        """조건에 맞는 줄. 등락률을 모르는 종목은 등락률 조건에 맞지 않는 것으로 본다."""
        keep = board.market != ""  # 이름과 시장을 모르는 종목은 보여 주지 않는다
        if self.market is not None:
            keep &= board.market == self.market
        if self.members is not None:
            keep &= np.isin(board.symbols, np.array(sorted(self.members), "U6"))
        for values, low, high in ((board.change_pct, self.min_change, self.max_change),
                                  (board.value, self.min_value, None), (board.price, self.min_price, self.max_price)):
            if low is not None:
                keep &= values >= low
            if high is not None:
                keep &= values <= high
        return keep


def rank(board: Board, ratio: np.ndarray, sort: str, filters: Filters, watched: Sequence[str]) -> list[str]:
    """조건에 맞는 종목코드를 순위대로. ratio 는 board 와 줄 순서가 같은 거래량 배수다(모르면 nan)."""
    keep = filters.mask(board)
    if sort == "watch":  # 담은 순서대로. 오늘 체결이 없는 종목도 거르는 조건이 없으면 보여 준다
        return [s for s in watched if (keep[board.index[s]] if s in board.index else filters == Filters())]
    key = {"value": board.value, "volume": board.volume, "up": board.change_pct, "down": -board.change_pct,
           "surge": np.abs(board.surge_pct), "volume_surge": ratio}[sort]
    rows = np.flatnonzero(keep & (key > 0))  # 상승률 순위에 내린 종목이, 급등락 순위에 안 움직인 종목이 섞이지 않게 한다
    order = np.lexsort((board.symbols[rows], -board.value[rows], -key[rows]))  # 값이 같으면 거래대금, 그다음 종목코드
    return board.symbols[rows[order]].tolist()


def sparks(closes: np.ndarray, prev: np.ndarray) -> list[list[float]]:
    """종목마다 분별 종가를 40칸 안팎의 등락률(%)로 줄인다. 첫 체결 전은 전일 종가 그대로라 0 이다."""
    if not closes.size:
        return [[] for _ in closes]
    points = np.unique(np.linspace(0, closes.shape[1] - 1, SPARK_POINTS).round().astype(int))
    lines = np.round(np.nan_to_num(fill_forward(closes)[:, points] / prev[:, None] - 1) * 100, 2)
    return [[] if np.isnan(p) else line for p, line in zip(prev, lines.tolist())]


class UsualVolume:
    """지난 며칠의 분마다 누적 거래량 평균. 거래량이 평소의 몇 배인지 잴 때 쓴다.

    상장 전이거나 거래가 멈춰 체결이 하나도 없던 날은 그 종목의 평균에서 뺀다. 시세를 모으다 끊긴 날은 끊기기 전까지만 넣는다.
    past 는 (그날의 배열, 빠짐없이 모은 분의 수)다.
    """

    def __init__(self, day: date, made_from: tuple, past: Sequence[tuple[DayMatrix, int]]):
        self.day = day  # 이 날의 거래량과 견준다
        self.made_from = made_from
        self._index = {s: i for i, s in enumerate(sorted({s for m, _ in past for s in m.symbols}))}
        self.symbols = self._index.keys()
        total, days = np.zeros((len(self._index), MINUTES)), np.zeros((len(self._index), MINUTES))
        for m, whole in past:
            rows = [self._index[s] for s in m.symbols]
            total[rows, :whole] += np.cumsum(m.volume[:, :whole], axis=1)
            days[rows, :whole] += 1
        self._average = np.divide(total, days, out=np.zeros_like(total), where=days > 0)

    def ratio(self, board: Board) -> np.ndarray:
        """board 의 종목마다 끝난 분까지의 거래량이 평소의 몇 배인지. 견줄 것이 없으면 nan."""
        out = np.full(len(board.symbols), np.nan)
        if board.done < 0 or not self._index:
            return out
        rows = np.array([self._index.get(s, -1) for s in board.symbols.tolist()], dtype=int)
        usual = np.where(rows >= 0, self._average[rows, board.done], 0)
        np.divide(board.done_volume, usual, out=out, where=usual > 0)
        return np.round(out, 2)
