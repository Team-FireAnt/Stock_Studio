"""엔진이 시장에 대해 알 수 있는 것 전부.

세션은 시세를 여기서만 읽는다. 읽는 함수는 모두 "언제까지 도착한 것인지"를 함께 받으므로, 그 뒤에 도착한 체결과 호가를
미리 볼 길이 없다. 시각은 도착 시각(recv_ts)이고 단위는 마이크로초다. 봉의 분은 09:00 이 0, 종가 단일가가 390 이다.

저장소에 체결이 없으면(store.Has) 1분봉으로 같은 물음에 답한다(closed_bars.py). 그때의 도착 시각은 봉이 끝난 때다.
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from functools import partial
from typing import Any, Protocol

import numpy as np

from ..contracts import MICRO, Bar, MarketName, Side
from ..db import side_by_side
from ..market import rules
from ..market.matrix import MARKETS, MINUTES
from ..market.store import GRACE_S, LATE_S, TRADE, Store, sym
from .closed_bars import ClosedBars

US = 1_000_000
STORE_LAG_S = 2  # 체결이 저장되고 조회되기까지. 지금보다 이만큼 앞선 시각까지만 읽는다
WAIT_S = 10  # 모의투자는 저장이 늦으면 시계를 이만큼까지 늦춰 기다린다
OVERLAP_S = 20  # 모의투자는 읽을 때마다 이만큼 앞서 도착한 것부터 다시 읽어, 뒤늦게 저장된 체결을 찾는다
ASK_AGAIN_US = 10 * US  # 모르는 전일 종가와 가격 제한폭을 다시 물어보는 간격
BOOK_MAX_AGE_S = 60  # 이보다 오래된 호가로는 체결을 계산하지 않는다
VOLUME_WINDOW_US = 60 * US  # 호가가 없을 때 체결 수량의 한도로 쓰는 직전 거래량

BarTuple = tuple[int, int, int, int, int, int, int]  # types.ts 의 BarTuple


class Index(Protocol):
    """날마다의 분별 시장 등락률. 비율이고, 오늘은 이미 끝난 분까지만 뜻이 있다. 모르는 값은 nan 이다."""

    def day(self, day: date, minute: int) -> dict[MarketName, np.ndarray]: ...
    def warm(self, days: list[date]) -> None: ...


def horizon(now: float) -> int:
    """now(초)에 읽을 수 있는 체결의 마지막 도착 시각. 1분봉만 읽을 때의 모의투자는 늦게 저장되는 것이 없어서 now 까지 간다."""
    return int((now - STORE_LAG_S) * US)


class Ticks:
    """한 종목의 하루 정규장 체결. 도착한 순서다.

    누적 거래량이 앞서 받은 체결보다 작으면 뒤늦게 온 옛 체결이거나 같은 체결이 두 번 온 것이다. 그런 체결은 지금 가격이
    아니므로 `recv·price·volumes`에서 뺀다. 뒤늦게 온 체결은 `rows`에만 남겨 차트의 봉을 만들 때 쓴다.
    """

    def __init__(self, until: int):
        self.until = until  # 여기까지 도착한 체결은 모두 들어 있다
        self.rows = np.zeros(0, TRADE)
        self.recv = np.zeros(0, "i8")
        self.price = np.zeros(0, "i8")
        self.volumes = np.zeros(0, "i8")
        self._cum = 0
        self._ts = 0

    def __len__(self) -> int:
        return len(self.price)

    def add(self, rows: np.ndarray, until: int) -> None:
        self.until = until
        if not len(rows):
            return
        fresh = _in_turn(rows, self._cum, self._ts)
        again = ~fresh & (rows["cum"] > 0) & np.isin(rows["cum"], self.rows["cum"])
        self._cum, self._ts = max(self._cum, int(rows["cum"].max())), max(self._ts, int(rows["ts"].max()))
        self.rows = np.concatenate([self.rows, rows[~again]])
        self.recv = np.concatenate([self.recv, rows["recv"][fresh]])
        self.price = np.concatenate([self.price, rows["price"][fresh]])
        self.volumes = np.concatenate([self.volumes, rows["volume"][fresh]])

    def between(self, after: int, until: int) -> slice:
        """after 뒤부터 until 까지 도착한 체결의 자리."""
        a, b = np.searchsorted(self.recv, (after, until), side="right")
        return slice(int(a), int(b))

    def last(self, at: int) -> int | None:
        """at 의 가격. 아직 체결이 없으면 None."""
        n = int(np.searchsorted(self.recv, at, side="right"))
        return int(self.price[n - 1]) if n else None

    def touch(self, after: int, until: int, above: int | None, below: int | None,
              due: int | None) -> tuple[int, int, int] | None:
        """가격이 위아래 선에 닿았거나 기한(due)이 지난 첫 체결의 (도착 시각, 닿은 가격, 그때의 지금 가격)."""
        part = self.between(after, until)
        price = self.price[part]
        hit = np.zeros(len(price), bool)
        if above is not None:
            hit |= price >= above
        if below is not None:
            hit |= price <= below
        if due is not None:
            hit |= self.recv[part] >= due
        if not hit.any():
            return None
        i = int(hit.argmax())
        return int(self.recv[part][i]), int(price[i]), int(price[i])

    def passing(self, after: int, until: int, side: Side, limit: int) -> tuple[int, int] | None:
        """걸어 둔 주문보다 불리한 가격에 처음 체결된 (도착 시각, 수량). 같은 순간에 도착한 것은 한 번에 센다."""
        part = self.between(after, until)
        through = self.price[part] < limit if side == "buy" else self.price[part] > limit
        if not through.any():
            return None
        recv = self.recv[part]
        at = int(recv[through.argmax()])
        return at, int(self.volumes[part][through & (recv == at)].sum())

    def volume(self, after: int, until: int) -> int:
        """after 뒤부터 until 까지의 거래량."""
        return int(self.volumes[self.between(after, until)].sum())

    def candles(self, start: int, until: int) -> list[BarTuple]:
        """start(초)부터 until 까지 도착한 체결로 만든 1분봉. 마지막 봉은 아직 자라는 중일 수 있다."""
        rows = self.rows[: np.searchsorted(self.rows["recv"], until, side="right")]
        rows = rows[rows["ts"] >= start]
        rows = rows[np.lexsort((rows["cum"], rows["ts"]))]
        out: list[BarTuple] = []
        for part in np.split(rows, np.flatnonzero(np.diff(rows["ts"].astype("i8") // 60)) + 1) if len(rows) else []:
            price, volume = part["price"].astype("i8"), part["volume"].astype("i8")
            minute = int(part["ts"][0]) // 60 * 60
            out.append((minute, int(price[0]), int(price.max()), int(price.min()), int(price[-1]),
                        int(volume.sum()), int((price * volume).sum())))
        return out


def _in_turn(rows: np.ndarray, cum: int, ts: int) -> np.ndarray:
    """앞에 온 것보다 새로운 체결인지. cum 과 ts 는 rows 앞에서 본 가장 큰 누적 거래량과 체결 시각이다."""
    def before(start: int, values: np.ndarray) -> np.ndarray:
        return np.maximum.accumulate(np.concatenate([[start], values]))[:-1]

    cums, times = rows["cum"].astype("i8"), rows["ts"].astype("i8")
    return np.where(cums > 0, cums > before(cum, cums), times >= before(ts, times))  # 누적 거래량을 모르면(0) 거래소 시각으로 본다


class LiveTicks(Ticks):
    """모의투자가 읽는 하루 체결. 도착한 지 한참 지나서야 저장된 체결은 우리가 찾은 순간에 도착한 것으로 친다.

    그래야 손절, 걸어 둔 주문, 차트의 봉이 그 체결을 보고, 이미 판단한 일은 바뀌지 않는다. 진짜 도착 시각은 `arrived`에 남긴다.
    사기 전에 있었던 가격 때문에 파는 일을 막는 데 쓴다.
    """

    def __init__(self, until: int):
        super().__init__(until)
        self.arrived = np.zeros(0, "i8")
        self._now = np.zeros(0, "i8")  # 그 체결까지 보았을 때의 지금 가격. 늦게 찾은 옛 체결은 지금 가격을 바꾸지 않는다
        self._read = np.zeros(0, "i8")  # 바로 전에 읽은 것의 _key
        self._any_late = False

    def add(self, rows: np.ndarray, until: int) -> None:
        """rows 는 지난번에 읽은 데보다 OVERLAP_S 앞에서부터 도착한 순서다. 처음 보는 것만 더한다."""
        found, self.until = self.until + 1, until
        key = np.where(rows["cum"] > 0, rows["cum"].astype("i8"), -rows["recv"])  # 종목 하나의 하루 안에서 체결을 가려낸다
        new = ~np.isin(key, self._read)
        self._read = key
        if not new.any():
            return
        if (rows["cum"][new] <= self._cum).any():  # 같은 체결이 두 번 왔을 수도 있다
            new &= (rows["cum"] == 0) | ~np.isin(rows["cum"], self.rows["cum"])
        before = self.rows[: np.searchsorted(self.rows["recv"], rows["recv"][0])]
        counted = _in_turn(rows, int(before["cum"].max(initial=0)), int(before["ts"].max(initial=0)))[new]

        rows = rows[new]  # 고른 것은 원본과 떨어진 새 배열이라 고쳐도 된다
        arrived = rows["recv"].copy()
        rows["recv"] = np.maximum(arrived, found)
        latest = np.where(_in_turn(rows, self._cum, self._ts), np.arange(len(rows)), -1)
        latest = np.maximum.accumulate(latest)
        price = rows["price"].astype("i8")
        now = np.where(latest >= 0, price[latest], self._now[-1] if len(self._now) else price)

        self._any_late |= bool((arrived < found).any())
        self._cum, self._ts = max(self._cum, int(rows["cum"].max())), max(self._ts, int(rows["ts"].max()))
        self.rows = np.concatenate([self.rows, rows])
        self.recv = np.concatenate([self.recv, rows["recv"][counted]])
        self.price = np.concatenate([self.price, price[counted]])
        self.volumes = np.concatenate([self.volumes, rows["volume"][counted]])
        self.arrived = np.concatenate([self.arrived, arrived[counted]])
        self._now = np.concatenate([self._now, now[counted]])

    def between(self, after: int, until: int) -> slice | np.ndarray:
        """늦게 찾은 체결은 진짜로 도착한 때도 after 뒤여야 한다."""
        part = super().between(after, until)
        return np.flatnonzero(self.arrived[part] > after) + part.start if self._any_late else part

    def last(self, at: int) -> int | None:
        n = int(np.searchsorted(self.recv, at, side="right"))
        return int(self._now[n - 1]) if n else None


class DayTape:
    """하루의 시세. 필요한 종목의 것만 처음 물을 때 읽어 둔다."""

    live = False

    def __init__(self, store: Store, index: Index, day: date, horizon: Callable[[], int]):
        self.day = day
        self.open_s = rules.at(day, rules.REGULAR_OPEN)
        self.auction_us = rules.at(day, rules.CLOSING_AUCTION) * US
        self._end_s = rules.at(day, rules.REGULAR_DATA_END)
        self._last_us = (self._end_s + LATE_S) * US  # 이 뒤에는 더 읽을 체결이 없다
        self._store = store
        self._history = index
        self._horizon = horizon
        self._prev = store.prev_closes(day)
        self._older: dict[str, int | None] = {}  # 전일 종가를 모르는 종목 → 저장된 마지막 체결가
        self._based: set[str] = set()  # 그날의 체결을 보고 전일 종가를 확인한 종목
        self._bands: dict[str, tuple[int, int]] = {}
        self._asked: dict[tuple[str, str], int] = {}  # (무엇, 종목) → 물었지만 아직 모른다는 답을 들은 때
        self._minutes: list[dict[str, Bar]] = [{} for _ in range(MINUTES)]
        self._loaded: dict[str, int] = {}  # 종목 → 봉을 읽어 둔 분의 수
        self._ticks: dict[str, Ticks | ClosedBars] = {}
        self._kind = ClosedBars if not store.has.trades else LiveTicks if self.live else Ticks
        self._index: dict[MarketName, list[int | None]] = {}
        self._index_minutes = 0

    def decided_at(self, minute: int) -> int:
        """앞에서 minute 개의 분이 모두 확정되는 시각. 이때 조건을 판단한다."""
        return (self.open_s + minute * 60 + GRACE_S) * US

    def _known(self) -> int:
        """지금 읽을 수 있는, 이미 확정된 분의 수."""
        return self._ended(self._horizon())

    def prepare(self, symbols: Iterable[str], until: int) -> None:
        """until 까지의 일을 처리하는 데 필요한 봉, 체결, 시장 등락률을 미리 읽는다.

        실시간에서는 이것을 먼저 부른다. DB 가 잠시 끊겨도 아직 아무 일도 처리하지 않은 때라서, 다음에 그대로 다시 하면 된다.
        """
        symbols = list(symbols)
        self.load_bars(symbols)
        self.load_ticks(symbols, until)
        self.index_change("KOSPI", self._known() - 1)
        self._check_bases(symbols)
        for s in symbols:
            self.before_open(s)
            self.price_limits(s)

    # ---- 봉 ---------------------------------------------------------------

    def bars(self, symbols: Sequence[str], start: int, end: int) -> dict[str, Bar]:
        """[start, end) 분을 하나로 묶은 확정 봉. 체결이 없던 종목은 빠진다."""
        self.load_bars(symbols, end)
        if end - start == 1:
            minute = self._minutes[start]
            return {s: minute[s] for s in symbols if s in minute}
        out = {}
        for s in symbols:
            if parts := [m[s] for m in self._minutes[start:end] if s in m]:
                out[s] = Bar(s, self.open_s + start * 60, parts[0].open, max(b.high for b in parts),
                             min(b.low for b in parts), parts[-1].close,
                             sum(b.volume for b in parts), sum(b.value for b in parts))
        return out

    def load_bars(self, symbols: Sequence[str], minutes: int = MINUTES) -> None:
        """앞에서 minutes 분까지의 확정 봉을 읽어 둔다. 이미 확정된 분은 한꺼번에 읽는다."""
        late = [s for s in symbols if self._loaded.get(s, 0) < minutes]
        start = min((self._loaded.get(s, 0) for s in late), default=0)
        known = self._known()
        if not late or known <= start:
            return
        rows = self._store.minute_bars(late, self.open_s + start * 60, self.open_s + known * 60, frozen=True)
        for name, t, *numbers in rows[["symbol", "t", "open", "high", "low", "close", "volume", "value"]].tolist():
            self._minutes[(t - self.open_s) // 60][sym(name)] = Bar(sym(name), t, *numbers)
        self._loaded |= dict.fromkeys(late, known)

    # ---- 체결 --------------------------------------------------------------

    def load_ticks(self, symbols: Iterable[str], until: int) -> None:
        """until 까지 도착한 체결(없으면 끝난 봉)을 읽어 둔다. 여러 종목을 한 번에, 지난 날은 하루를 통째로 읽어 조회 횟수를 줄인다."""
        until = min(until, self._last_us)
        target = max(until, min(self._last_us, self._horizon()))
        groups: dict[int, list[str]] = defaultdict(list)  # 어디까지 읽었는지가 같은 종목끼리
        for s in symbols:
            ticks = self._ticks.setdefault(s, self._kind((self.open_s - 60) * US))
            if ticks.until < until:
                groups[ticks.until].append(s)
        for after, group in groups.items():
            rows = self._arrived(group, after, target)
            for s in group:
                self._ticks[s].add(rows[rows["symbol"] == s.encode()], target)

    def _arrived(self, symbols: Sequence[str], after: int, until: int) -> np.ndarray:
        """after 뒤부터 until 까지 도착한 체결. 체결이 없는 저장소면 그사이에 끝난 1분봉."""
        if self._kind is ClosedBars:
            return self._store.minute_bars(symbols, max(self.open_s, after // US - 59), min(self._end_s, until // US - 59))
        after -= OVERLAP_S * US if self.live else 0
        return self._store.trades(symbols, max(self.open_s, after // US - LATE_S), min(self._end_s, until // US + 2),
                                  recv_after=after, recv_until=until, regular=True)

    def _ticks_of(self, symbol: str, until: int) -> Ticks | ClosedBars:
        ticks = self._ticks.get(symbol)
        if ticks is None or ticks.until < min(until, self._last_us):
            self.load_ticks([symbol], until)
        return self._ticks[symbol]

    def traded_price(self, symbol: str, at: int) -> int | None:
        """그 순간까지 오늘 마지막으로 체결된 가격. 아직 체결이 없으면 None."""
        return self._ticks_of(symbol, at).last(at)

    def last_price(self, symbol: str, at: int) -> int | None:
        """그 순간의 가격. 오늘 아직 체결이 없으면 전일 종가."""
        return self.traded_price(symbol, at) or self.prev_close(symbol)

    def touch(self, symbol: str, after: int, until: int, above: int | None, below: int | None,
              due: int | None) -> tuple[int, int, int] | None:
        """가격이 위아래 선에 닿았거나 기한(due)이 지난 첫 (시각, 닿은 가격, 그때의 지금 가격)."""
        return self._ticks_of(symbol, until).touch(after, until, above, below, due)

    def passing(self, symbol: str, after: int, until: int, side: Side, limit: int) -> tuple[int, int] | None:
        """걸어 둔 주문보다 불리한 가격에 처음 거래된 (시각, 수량)."""
        return self._ticks_of(symbol, until).passing(after, until, side, limit)

    def recent_volume(self, symbol: str, at: int) -> int:
        """직전 1분 동안의 거래량."""
        return self._ticks_of(symbol, at).volume(at - VOLUME_WINDOW_US, at)

    def can_guess(self, symbol: str, at: int) -> bool:
        """지금 가격에 낸 주문이 체결될 수 있는지. 호가를 모르면 직전 1분에 거래된 것이 있어야 한다."""
        return self._store.has.book or self.recent_volume(symbol, at) > 0

    def candles(self, symbol: str, start: int, until: int) -> list[BarTuple]:
        """화면에 보낼 1분봉. start(초)가 든 분부터 until 까지."""
        return self._ticks_of(symbol, until).candles(start // 60 * 60, until)

    # ---- 호가와 그날의 기준 ----------------------------------------------------

    def book(self, symbol: str, at: int) -> dict[str, Any] | None:
        """그 순간에 알고 있던 호가. 1분 넘게 지난 것은 쓰지 않는다."""
        return self._store.book_asof(symbol, at, max_age_s=BOOK_MAX_AGE_S)

    def prev_close(self, symbol: str) -> int | None:
        """그날 등락률을 재는 전일 종가. 앞 거래일이 저장돼 있지 않으면 그날 첫 체결이 와야 알 수 있다."""
        if symbol not in self._prev and self._may_ask("전일 종가", symbol):
            self._prev = self._store.prev_closes(self.day, need=[symbol])
            self._asked["전일 종가", symbol] = self._horizon()
        return self._prev.get(symbol)

    def before_open(self, symbol: str) -> int | None:
        """갖고 있는 종목을 오늘 첫 체결 전에 평가하는 가격. 전일 종가를 모르면 저장된 마지막 체결가다.

        앞 거래일을 끝까지 모으지 못하면 그렇게 된다. 며칠 전의 것일 수 있어서 등락률과 주문에는 쓰지 않는다.
        """
        if known := self.prev_close(symbol):
            return known
        if self._may_ask("마지막 체결가", symbol):
            self._older[symbol] = self._store.last_price_before(self.day, symbol)
            self._asked["마지막 체결가", symbol] = self._horizon()
        return self._older.get(symbol)

    def _may_ask(self, what: str, symbol: str) -> bool:
        """모른다는 답을 들은 지 얼마 안 됐으면 다시 묻지 않는다. 봉마다, 체결마다 물으면 DB 가 바빠진다."""
        asked = self._asked.get((what, symbol))
        return asked is None or self._horizon() - asked >= ASK_AGAIN_US

    def _check_bases(self, symbols: Iterable[str]) -> None:
        """오늘 첫 체결이 온 종목의 전일 종가를 한 번 다시 묻는다. 분할이나 권리락이 있는 날은 장이 열리기 전에 읽은 값과 다르다."""
        first = [s for s in symbols if s not in self._based and len(self._ticks[s])]
        if first:
            self._prev = self._store.prev_closes(self.day, need=first)
            self._based.update(first)
            for s in first:
                self._bands.pop(s, None)
                self._asked.pop(("가격 제한폭", s), None)  # 바로 다시 묻는다. 그동안 상한가와 하한가를 모르면 안 된다

    def price_limits(self, symbol: str) -> tuple[int, int] | None:
        """(하한가, 상한가). 모르면 None."""
        if symbol not in self._bands and self._may_ask("가격 제한폭", symbol):
            if band := self._store.price_limits(self.day, symbol):
                self._bands[symbol] = band
            self._asked["가격 제한폭", symbol] = self._horizon()
        return self._bands.get(symbol)

    # ---- 시장 등락률 -----------------------------------------------------------

    def index_change(self, market: MarketName, minute: int) -> int | None:
        """그 분이 끝났을 때의 시장 등락률(MICRO 배). 아직 끝난 분이 없거나 지수를 모르면 None."""
        if minute < 0:
            return None
        if minute >= self._index_minutes:
            known = self._known()
            series = self._history.day(self.day, known - 1)
            self._index = {m: [None if v != v else round(v * MICRO) for v in series[m][:known].tolist()] for m in MARKETS}
            self._index_minutes = known
        return self._index[market][minute]

    def market_change(self, market: MarketName, at: int) -> int | None:
        """그 순간에 알 수 있던 시장 등락률(MICRO 배)."""
        return self.index_change(market, self._ended(at) - 1)

    def index_until(self, market: MarketName, at: int) -> list[tuple[int, int]]:
        """그 순간까지 1분마다의 (분이 끝난 시각(초), 등락률). 지수를 모르면 비어 있다."""
        found = ((self.open_s + 60 * (m + 1), self.index_change(market, m)) for m in range(self._ended(at)))
        return [(t, change) for t, change in found if change is not None]

    def _ended(self, at: int) -> int:
        """그 순간까지 확정된 분의 수."""
        return max(0, min((at // US - GRACE_S - self.open_s) // 60, MINUTES))


class Tape:
    def __init__(self, store: Store, index: Index, now: Callable[[], float] = rules.now):
        self._store = store
        self._index = index
        self._now = now
        self._days: dict[date, DayTape] = {}

    def horizon(self) -> int:
        return horizon(self._now())

    def day(self, day: date) -> DayTape:
        if day not in self._days:
            self._days[day] = self._new_day(day)
        return self._days[day]

    def _new_day(self, day: date) -> DayTape:
        return DayTape(self._store, self._index, day, self.horizon)

    def forget(self, day: date) -> None:
        self._days.pop(day, None)

    def prepare(self, symbols: Sequence[str], days: Sequence[date]) -> None:
        """여러 날의 봉과 지수를 나란히 읽어 둔다. 하루씩 읽으면 백테스트 시간의 대부분이 조회를 기다리는 시간이 된다."""
        self._index.warm(list(days))
        side_by_side(lambda d: self.day(d).load_bars(symbols), days, workers=4)

    def before(self, day: date, bars: int, interval: int) -> list[date]:
        """지표가 값을 내는 데 필요한 봉이 들어 있는, day 앞의 거래일들. 거래가 뜸한 종목이 있으므로 하루를 더 본다."""
        if not bars:
            return []
        needed = math.ceil(bars * interval / 390) + 1
        return [d for d in self._store.days() if d < day][-needed:]

    def live(self) -> LiveTape:
        """같은 시세를 모의투자의 방식으로 읽는 테이프."""
        return LiveTape(self._store, self._index, self._now)


# ---- 모의투자의 시세 ------------------------------------------------------------


def _may_trade(now: int) -> bool:
    """정규장 체결이 들어올 수 있는 시간인지. 마지막 봉이 확정될 때(15:31:02)까지를 포함한다."""
    day = rules.day_of(now)
    first, last = rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_DATA_END)
    return rules.is_trading_day(day) and first <= now < last + 60


class Unread(Exception):
    """아직 읽지 않은 시세를 물었다. `read`를 부르면 DB 에서 읽어 두고, 그 뒤에 다시 물으면 답이 있다."""

    def __init__(self, read: Callable[[], None]):
        super().__init__("아직 읽지 않은 시세예요.")
        self.read = read


class LiveDay(DayTape):
    """모의투자가 읽는 오늘. `prepare`한 시각까지만 읽고, 그 사이에 다른 요청이 시계를 옮겨도 하던 일이 보는 시세는 그대로다."""

    live = True

    def __init__(self, store: Store, index: Index, day: date):
        self._at = 0
        self._preparing = False
        super().__init__(store, index, day, lambda: self._at)

    def prepare(self, symbols: Iterable[str], until: int) -> None:
        self._at = max(self._at, until)
        self._preparing = True
        try:
            super().prepare(symbols, until)
        finally:
            self._preparing = False

    def _may_ask(self, what: str, symbol: str) -> bool:
        """모른다는 답을 들은 것은 prepare 에서만 다시 묻는다. 계좌를 보는 일이 그 답을 기다리지 않게 한다."""
        return super()._may_ask(what, symbol) and (self._preparing or (what, symbol) not in self._asked)


class Asking:
    """DB 를 읽는 객체를 감싸서, 기다려야 하는 질문에는 답 대신 Unread 를 낸다.

    모의투자의 시계는 계좌의 자물쇠를 쥐고 움직인다. 그 안에서 DB 를 기다리면 계좌를 보거나 실행을 멈추는 일까지 함께 기다린다.
    """

    def __init__(self, source: Any):
        self._source = source
        self._answers: dict[tuple[str, str, str], Any] = {}

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._source, name)
        return partial(self._ask, name, found) if callable(found) else found

    def _ask(self, name: str, found: Callable[..., Any], *args: Any, **options: Any) -> Any:
        question = name, repr(args), repr(options)
        if question in self._answers:
            return self._answers.pop(question)

        def read() -> None:
            self._answers[question] = found(*args, **options)

        raise Unread(read)

    def forget(self) -> None:
        """묻고 나서 사정이 바뀌어 쓰지 않은 답을 버린다."""
        self._answers.clear()


class LiveTape(Tape):
    """시계가 저장된 시세를 따라가는 테이프. 읽는 함수는 DB 를 기다리지 않고 Unread 를 낸다. DB 에 바로 묻는 것은 `follow`뿐이다."""

    def __init__(self, store: Store, index: Index, now: Callable[[], float] = rules.now):
        super().__init__(Asking(store), Asking(index), now)  # type: ignore[arg-type]
        self._direct = store
        self._lag = STORE_LAG_S * US if store.has.trades else 0  # 봉은 끝나자마자 읽을 수 있다
        self._arrival = 0  # 저장된 정규장 시세가 마지막으로 도착한 시각
        self._asked_at = 0
        self._clock = 0
        self.ended = False  # 파일에 있는 정규장의 봉을 모두 읽어서 더 판단할 것이 없다

    def follow(self) -> int:
        """시계를 어디까지 옮겨도 되는지 새로 정한다.

        저장된 마지막 체결까지만 간다. 수집기의 시계가 몇 초 느리거나 저장이 늦어도 봉과 손절이 체결을 놓치지 않는다. 다만 거래가
        뜸하거나 끊겼을 때도 시간은 가야 하므로 WAIT_S 넘게 기다리지는 않는다. 봉만 있는 저장소는 기다리지 않고 지금까지 간다. 늦게
        가면 새 봉의 가격이 화면에 뜬 뒤에도 앞 봉의 가격에 체결된다.
        """
        self._store.forget()  # type: ignore[attr-defined]
        self._index.forget()  # type: ignore[attr-defined]
        now = int(self._now() * US)
        self.ended = self._direct.ended(now / US, all_hours=False)
        until = now - self._lag
        if _may_trade(now // US):
            self._arrival = max(self._arrival, self._direct.last_arrival(now, self._arrival))
            if self._direct.has.trades:
                until = min(until, max(self._arrival, now - WAIT_S * US))
        self._asked_at, self._clock = now, max(self._clock, until)
        return self._clock

    def horizon(self) -> int:
        return self._clock

    def quiet_us(self, since: int) -> int:
        """since 뒤로 새 시세가 얼마 동안 없었는지. 봉은 1분에 한 번 오므로 다음 봉이 와야 할 때부터 센다."""
        wait = 0 if self._direct.has.trades else 60 * US
        return self._asked_at - self._lag - max(self._arrival, since) - wait

    def _new_day(self, day: date) -> DayTape:
        return LiveDay(self._store, self._index, day)
