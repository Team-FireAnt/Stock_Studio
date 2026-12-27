"""하루치 시장 전체를 [종목 × 분] 배열로 들고 있는다.

순위, 지수, 추이 그림처럼 전 종목을 한꺼번에 보는 계산을 ClickHouse 에 매번 묻지 않고 여기서 한다.
분은 09:00 부터 0, 15:30 종가 단일가가 390 이다.
"""
from __future__ import annotations

import threading
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from ..contracts import MICRO, MarketName
from ..db import side_by_side
from . import rules
from .files import DayFiles
from .store import GRACE_S, Store, sym

MINUTES = 391
STORE_WAIT_S = 10  # 끝난 지 이만큼 지나지 않은 분은 다음에 다시 읽는다. 저장이 몇 초 늦은 체결이 더 들어올 수 있다
MARKETS: tuple[MarketName, ...] = ("KOSPI", "KOSDAQ")
PRICES, AMOUNTS = ("open", "high", "low", "close"), ("volume", "value", "buy", "sell")  # 배열마다의 이름. 1분봉의 열과 같다


class DayMatrix:
    """그날의 분별 값. `load`로 채우고, 장중에는 `update`로 최근 몇 분을 새로 계산한 값으로 바꾼다."""

    def __init__(self, store: Store, day: date):
        self.day = day
        self.open_at = rules.at(day, rules.REGULAR_OPEN)
        self._store = store
        self.symbols: list[str] = []
        self.index: dict[str, int] = {}
        self.prev = np.zeros(0)  # 직전 거래일 종가. 모르면 nan
        self.open, self.high, self.low, self.close = (np.zeros((0, MINUTES), "f4") for _ in range(4))  # 체결 없는 분은 nan
        self.volume, self.value, self.buy, self.sell = (np.zeros((0, MINUTES), "i8") for _ in range(4))

    def load(self) -> DayMatrix:
        self.update(self._store.session_bars(None, self.day))
        return self

    def update(self, bars: np.ndarray) -> None:
        """bars 에 있는 (종목, 분)을 새 값으로 바꾼다."""
        if not len(bars):
            return
        names, where = np.unique(bars["symbol"], return_inverse=True)
        rows = self._rows([sym(n) for n in names])[where]
        minutes = (bars["t"].astype("i8") - self.open_at) // 60
        ok = (minutes >= 0) & (minutes < MINUTES)
        rows, minutes, bars = rows[ok], minutes[ok], bars[ok]
        for name in PRICES + AMOUNTS:
            getattr(self, name)[rows, minutes] = bars[name]

    def _rows(self, symbols: list[str]) -> np.ndarray:
        """종목들의 줄 번호. 처음 보는 종목은 한꺼번에 줄을 늘린다."""
        new = [s for s in symbols if s not in self.index]
        if new:
            prev = self._store.prev_closes(self.day, need=new)  # DB 를 읽다 실패할 수 있어서 다른 값을 바꾸기 전에 부른다
            self.index |= {s: len(self.symbols) + i for i, s in enumerate(new)}
            self.symbols += new
            self.prev = np.append(self.prev, [prev.get(s, np.nan) for s in new])
            for name in PRICES:
                setattr(self, name, np.vstack([getattr(self, name), np.full((len(new), MINUTES), np.nan, "f4")]))
            for name in AMOUNTS:
                setattr(self, name, np.vstack([getattr(self, name), np.zeros((len(new), MINUTES), "i8")]))
        return np.array([self.index[s] for s in symbols])

    def last_close(self, minute: int) -> np.ndarray:
        """그 분까지의 마지막 종가. 아직 체결이 없으면 nan."""
        return fill_forward(self.close[:, : minute + 1])[:, -1] if minute >= 0 else np.full(len(self.symbols), np.nan)


def fill_forward(values: np.ndarray) -> np.ndarray:
    """줄마다 nan 을 바로 앞의 값으로 채운다."""
    where = np.where(np.isnan(values), 0, np.arange(values.shape[1]))
    np.maximum.accumulate(where, axis=1, out=where)
    return np.take_along_axis(values, where, axis=1)


def index_change(store: Store, day: date, symbols: list[str], close: np.ndarray,
                 prev: np.ndarray) -> dict[MarketName, np.ndarray]:
    """시장별 등락률을 분마다 계산한다. 비율이고 길이는 close 의 분 수와 같다.

    지수 값은 수집하지 않으므로, 수집한 보통주의 등락률을 전일 시가총액으로 가중 평균한다. 공식 지수와 다를 수 있어 화면에는
    "수집 종목 기준"이라고 적는다. 첫 체결 전인 종목은 거래소 지수처럼 0% 로 본다. 어떤 종목을 세는지가 나중에 온 체결에 따라
    달라지면 실시간과 재생의 값이 어긋나므로, 앞 거래일에 체결이 있던 종목은 처음부터 세고 나머지는 첫 체결이 있던 분부터 센다.
    """
    base, known = store.prev_closes(day), store.collected_before(day)
    filled = fill_forward(close.astype("f8"))
    ratio = np.nan_to_num(filled / prev[:, None] - 1, nan=0.0)
    out: dict[MarketName, np.ndarray] = {}
    for market in MARKETS:
        def weight(symbol: str, price: float) -> float:
            stock = store.universe.get(symbol)
            counted = stock and stock.market == market and stock.is_common and price == price  # 모르는 가격은 nan 이다
            return stock.shares * price if counted else 0.0

        mine = np.array([weight(s, p) for s, p in zip(symbols, prev.tolist())])
        late = np.array([s not in known for s in symbols], dtype=bool)
        total = sum(weight(s, base[s]) for s in known if s in base) + mine[late] @ ~np.isnan(filled[late])
        out[market] = np.divide(mine @ ratio, total, out=np.zeros(close.shape[1]), where=total > 0)
    return out


def closing_change(store: Store, day: date) -> dict[MarketName, float]:
    """끝난 날 종가의 시장별 등락률. 분마다의 값을 모두 계산하면 전 종목이 거래된 날에는 몇 초가 걸려서 종가만 본다."""
    closes, _ = store.last_closes(day)
    prev = store.prev_closes(day, need=closes)
    symbols = list(closes)
    lines = index_change(store, day, symbols, np.array([[closes[s]] for s in symbols], "f8").reshape(-1, 1),
                         np.array([prev.get(s, np.nan) for s in symbols]))
    return {m: float(line[-1]) for m, line in lines.items()}


UNKNOWN: dict[MarketName, np.ndarray] = {m: np.full(MINUTES, np.nan) for m in MARKETS}


class IndexHistory:
    """전략이 보는 시장 등락률. 봉과 똑같이 "끝나고 2초 안에 도착한 체결"만으로 계산한다. 종목이 몇 개뿐인 저장소에서는 모르는 값이다.

    그래야 같은 날을 실시간, 재생, 백테스트로 돌렸을 때 `kospi.change_from_prev_close_pct` 가 같다. 끝난 날은 메모리와 파일에
    남겨 두고, 그날의 체결이 나중에 바뀌면 다시 계산한다. 오늘은 새로 끝난 분만 이어서 계산한다. 여러 스레드가 함께 써도 된다.
    """

    def __init__(self, store: Store, cache_dir: Path):
        self._store = store
        self._files = DayFiles(cache_dir)
        self._done: dict[date, tuple[Any, dict[MarketName, np.ndarray]]] = {}  # 날 → (무엇으로 계산했는지, 등락률)
        self._live: tuple[DayMatrix, int] | None = None  # 오늘의 배열과 다음에 계산할 분
        self._locks: dict[date, threading.Lock] = {}

    def at(self, day: date, minute: int) -> dict[MarketName, int | None]:
        """그 분이 끝났을 때의 등락률(MICRO 배 정수). 모르면 None."""
        found = {m: float(series[min(minute, MINUTES - 1)]) for m, series in self.day(day, minute).items()}
        return {m: None if np.isnan(v) else round(v * MICRO) for m, v in found.items()}

    def day(self, day: date, minute: int = MINUTES - 1) -> dict[MarketName, np.ndarray]:
        """하루의 분별 등락률. 오늘이면 이미 끝난 분까지만 뜻이 있다. 모르는 값은 nan 이다."""
        if not self._store.has.index:
            return UNKNOWN
        with self._locks.setdefault(day, threading.Lock()):  # 여러 곳에서 같은 날을 물어도 한 번만 계산한다
            ended = rules.now_kst().timestamp() > rules.at(day, rules.REGULAR_DATA_END) + 600
            return self._finished(day) if ended else self._today(day, minute)

    def warm(self, days: list[date]) -> None:
        """여러 날을 미리 계산한다. 백테스트를 시작할 때 부른다."""
        side_by_side(self.day, days, workers=3)

    def _finished(self, day: date) -> dict[MarketName, np.ndarray]:
        made_from = self._store.made_from(day)
        kept = self._done.get(day)
        if kept and kept[0] == made_from:
            return kept[1]
        if saved := self._files.read("index", day, made_from):
            series = {m: np.array(saved[m]) for m in MARKETS}
        else:
            bars = self._store.session_bars(None, day, frozen=True)
            matrix = DayMatrix(self._store, day)
            matrix.update(bars)
            series = index_change(self._store, day, matrix.symbols, matrix.close, matrix.prev)
            closed = len(bars) > 0 and int(bars["t"].max()) >= rules.at(day, rules.REGULAR_CLOSE)
            if closed and day < rules.now_kst().date():  # 모으다 만 날과 아직 시세가 더 올 수 있는 오늘은 남기지 않는다
                self._files.write("index", day, made_from, {m: series[m].tolist() for m in MARKETS})
        self._done[day] = made_from, series
        return series

    def _today(self, day: date, minute: int) -> dict[MarketName, np.ndarray]:
        if not self._live or self._live[0].day != day:
            self._live = (DayMatrix(self._store, day), 0)
        matrix, done = self._live
        past = rules.now_kst().timestamp() - GRACE_S - matrix.open_at
        minute = min(minute, int(past) // 60 - 1, MINUTES - 1)  # 이미 확정된 분까지만
        if minute >= done:
            matrix.update(self._store.minute_bars(None, matrix.open_at + done * 60, matrix.open_at + (minute + 1) * 60, frozen=True))
            self._live = matrix, max(done, min(minute + 1, int(past - STORE_WAIT_S) // 60))
        return index_change(self._store, day, matrix.symbols, matrix.close, matrix.prev)
