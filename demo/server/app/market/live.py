"""장중에 새로 저장된 시세를 읽어, 보고 있는 화면에 보낸다.

새로 온 체결만 더해 나가면 늦게 저장되거나 두 번 저장된 체결 때문에 저장된 값과 보여 주는 값이 조금씩 어긋난다. 그래서 약 0.7초마다
최근 2분의 1분봉을 전 종목 통째로 다시 읽어 바꿔 넣는다. 맞춰 둘 위치가 없으므로 서버를 껐다 켜도 같은 값이 나온다.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import deque
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
from clickhouse_connect.driver.exceptions import ClickHouseError

from ..db import patient
from ..hub import Hub
from . import rules
from .candles import MINUTES_OF, OFF_HOURS, BarTuple, day_bar, in_regular, resample, tuples
from .matrix import AMOUNTS, PRICES, DayMatrix
from .quotes import CLOCK_SLACK_S, Board, in_order, shown_books, ticks
from .store import MIN_BAR, SETTLE_S, Store

log = logging.getLogger("stock-studio.market")

RECENT_S, DEEP_S, DEEP_EVERY_S = 60, 600, 30  # 이번 분과 바로 앞 분을 읽고, 30초마다 10분 전부터 다시 읽는다
PERIOD_S, IDLE_PERIOD_S, INDEX_PERIOD_S = 0.7, 1.0, 2.0
STALE_S = 30  # 정규장에서 이만큼 새 체결이 없으면 끊긴 것으로 본다
QUIET_S = 900  # 그 밖의 시간에는 체결이 뜸하고, 15:20~15:40 에는 거의 없다
BAR_S = 60  # 봉만 있는 저장소에서는 새 시세가 1분에 한 번 온다
TRADED_PHASES = ("regular", "auction")  # 이때가 아니면 오래 조용해도 이상한 일이 아니다
WAIT_MAX_S = 15
ROUND_GAP_S = 0.02
# 오래 끊겼다 이어지면 새 체결은 수만 건, 새 봉은 수백 개가 한꺼번에 생긴다. 그때는 최근 것만 보내고 나머지는 화면이 REST 로 읽는다
TRADES_MAX = 1_000
BARS_MAX = 12  # 10분 전부터 다시 읽을 때 달라질 수 있는 1분봉의 수
CLOSED_PHASES = ("pre", "closed", "holiday")
_COLUMNS = PRICES + AMOUNTS


class LiveDay:
    """지금 보여 주는 날의 시세. 고치는 스레드는 하나(LiveFeed)이고 읽는 스레드는 여럿이다."""

    def __init__(self, store: Store):
        self._store = store
        self._lock = threading.Lock()  # 배열을 고치는 동안 다른 스레드가 반쯤 바뀐 값을 읽지 않게 한다
        now = rules.now_kst()
        days = store.days()
        self._show(DayMatrix(store, days[-1] if days else now.date()).load(), now)

    def _show(self, matrix: DayMatrix, now: datetime) -> None:
        board = Board(matrix, self._store)  # DB 를 읽다 실패할 수 있어서 다른 값을 바꾸기 전에 만든다
        self._closes_at = rules.at(matrix.day, rules.REGULAR_DATA_END)
        self._read_at = self._deep_at = int(now.timestamp())
        self._final = self._read_at >= self._closes_at + SETTLE_S
        self._changes = self._store.changes(matrix.day)
        with self._lock:
            self._matrix, self.board = matrix, board

    # ---- 고치기 ----

    def refresh(self, now: datetime) -> bool:
        """그사이 저장된 시세를 반영한다. 시세를 읽었으면 True."""
        today, t = now.date(), int(now.timestamp())
        ended = t >= self._closes_at + SETTLE_S
        # 장이 끝나면 10분 넘게 늦게 저장된 체결까지 여기서 맞춘다. 그 뒤에 다시 넣은 시세가 있으면 한 번 더 읽는다
        if ended and (not self._final or self._store.changes(self.board.day) != self._changes):
            with patient():
                self._show(DayMatrix(self._store, self.board.day).load(), now)
        elif today > self.board.day and rules.is_trading_day(today) and t >= rules.at(today, rules.REGULAR_OPEN):
            self._try_next_day(now)
        elif not self._final and t >= self.board.open_at:
            self._reread(t)
        else:
            return False
        return True

    def _try_next_day(self, now: datetime) -> None:
        """새 거래일의 첫 정규장 체결이 저장됐으면 그날로 넘어간다."""
        bars = self._store.session_bars(None, now.date())
        if len(bars) and now.date() in self._store.days(refresh=True):
            matrix = DayMatrix(self._store, now.date())
            matrix.update(bars)
            self._show(matrix, now)

    def _reread(self, t: int) -> None:
        deep = t - self._deep_at >= DEEP_EVERY_S
        start = min(t, self._read_at) - (DEEP_S if deep else RECENT_S)  # 한동안 못 읽었으면 마지막으로 읽은 때부터
        start = max(self.board.open_at, min(start // 60 * 60, self._closes_at - 120))
        bars = self._store.minute_bars(None, start, min(t // 60 * 60 + 120, self._closes_at))
        if len(bars):
            with self._lock:
                self._matrix.update(bars)
            self.board = Board(self._matrix, self._store)
        self._read_at = t
        if deep:
            self._deep_at = t

    # ---- 읽기 ----

    def matrix(self) -> DayMatrix:
        """지금까지의 배열을 그대로 떠낸 것. 계속 바뀌는 원본은 밖으로 내보내지 않는다."""
        with self._lock:
            m = self._matrix
            copy = DayMatrix(self._store, m.day)
            copy.symbols, copy.index, copy.prev = list(m.symbols), dict(m.index), m.prev
            for name in _COLUMNS:
                setattr(copy, name, getattr(m, name).copy())
        return copy

    def bars(self, symbol: str, day: date) -> np.ndarray | None:
        """그날 정규장의 1분봉. store.minute_bars 와 같은 모양이다. 지금 보여 주는 날이 아니면 None."""
        with self._lock:
            m = self._matrix
            if m.day != day:
                return None
            i = m.index.get(symbol)
            minutes = np.flatnonzero(~np.isnan(m.close[i])) if i is not None else np.zeros(0, int)
            out = np.zeros(len(minutes), MIN_BAR)
            out["symbol"], out["t"] = symbol, m.open_at + minutes * 60
            for name in _COLUMNS if len(minutes) else ():
                out[name] = getattr(m, name)[i, minutes]
        return out

    def closes(self, symbols: Sequence[str], minute: int) -> np.ndarray:
        """종목마다 minute 까지의 분별 종가. 체결이 없던 분은 nan."""
        out = np.full((len(symbols), minute + 1), np.nan)
        with self._lock:
            rows = [(i, self._matrix.index[s]) for i, s in enumerate(symbols) if s in self._matrix.index]
            if rows:
                to, where = map(list, zip(*rows))
                out[to] = self._matrix.close[where, : minute + 1]
        return out


class OffHours:
    """보고 있는 종목의 정규장 밖 1분봉. 정규장의 것은 LiveDay 에 있다."""

    def __init__(self, store: Store):
        self._store = store
        self._opened = 0  # 지금 모으고 있는 시간(장 시작 전이나 장 마감 뒤)이 시작한 때
        self._bars: dict[str, np.ndarray] = {}
        self._read_at = 0

    def read(self, symbols: set[str], now: datetime) -> dict[str, np.ndarray]:
        """종목마다 지금 열려 있는 시간의 1분봉. 정규장 동안과 하루가 끝난 뒤에는 비어 있다."""
        day, t = now.date(), int(now.timestamp())
        part = next((p for p in OFF_HOURS if rules.at(day, p[0]) <= t < rules.at(day, p[2])), None)
        if part is None or not symbols or not rules.is_trading_day(day):
            return {}
        shown, opened = rules.at(day, part[0]), rules.at(day, part[1])
        if opened != self._opened:
            self._opened, self._bars = opened, {}
        # 처음 보는 종목은 모두 읽고, 보던 종목은 최근 것만 다시 읽는다. 다만 첫 봉과 마지막 봉에는 그 밖의 시각에 찍힌 체결도 들어 있어서
        # (store.minute_bars) 중간부터 읽으면 값이 줄어든다
        recent = min((self._read_at - RECENT_S) // 60 * 60, rules.at(day, rules.AFTER_CLOSE) - 60)
        if recent <= shown:
            recent = opened
        kept, self._bars = self._bars, {}
        for some, start in ((symbols - kept.keys(), opened), (symbols & kept.keys(), recent)):
            rows = self._store.minute_bars(sorted(some), start, t + CLOCK_SLACK_S, all_hours=True)
            rows = rows[~in_regular(rows, day)]
            for s in some:
                before = kept.get(s, rows[:0])
                self._bars[s] = np.concatenate([before[before["t"] < start], rows[rows["symbol"] == s.encode()]])
        self._read_at = t
        return self._bars


class NewTrades:
    """새로 들어온 체결만 골라낸다.

    체결은 도착한 순서와 다르게 저장되기도 한다. 수집기가 저장에 실패하면 잠시 뒤 다시 넣기 때문이다. 그래서 지금까지 본 가장 늦은
    수신 시각보다 조금 앞부터 다시 읽고, 이미 본 것은 뺀다.
    """

    OVERLAP_S = 20
    _KEY = np.dtype([("symbol", "S6"), ("nxt", "u1"), ("side", "u1"), ("ts", "<u4"), ("price", "<u4"),
                     ("volume", "<u4"), ("cum", "<u8"), ("recv", "<i8")])

    def __init__(self, store: Store):
        self._store = store
        self._seen: set[bytes] = set()
        self._symbols: set[str] = set()
        self.last_recv = 0  # 지금까지 본 가장 늦은 수신 시각(마이크로초)

    def read(self, symbols: Iterable[str], since: int, until: int) -> np.ndarray:
        """지난번 뒤로 들어온 체결. 처음 보는 종목은 이미 저장된 것을 모두 본 것으로 친다.

        since 는 처음 읽을 때의 시작 시각이다. 그다음부터는 마지막으로 본 때의 10분 전에 체결된 것부터 찾는다.
        """
        symbols = set(symbols)
        start = self.last_recv // 1_000_000 - DEEP_S if self.last_recv else since
        rows = self._store.trades(symbols, start, until, recv_after=max(self.last_recv - self.OVERLAP_S * 1_000_000, 0))
        keys = self._keys(rows)
        known = np.isin(rows["symbol"], np.array(sorted(symbols & self._symbols), "S6"))
        fresh = known & np.fromiter((k not in self._seen for k in keys), bool, len(keys))
        self._seen, self._symbols = set(keys), symbols
        self.last_recv = max(self.last_recv, int(rows["recv"].max(initial=0)))
        return rows[fresh]

    def _keys(self, rows: np.ndarray) -> list[bytes]:
        """같은 체결이면 같은 값. store 가 중복을 가리는 기준과 같다."""
        packed = np.zeros(len(rows), self._KEY)
        for name in self._KEY.names:
            packed[name] = rows[name]
        packed["recv"][rows["cum"] > 0] = 0
        raw, size = packed.tobytes(), self._KEY.itemsize
        return [raw[i : i + size] for i in range(0, len(raw), size)]


class LiveFeed:
    """새 시세를 읽고, 보고 있는 채널에 달라진 값을 보내는 일을 되풀이한다."""

    PROBES = 8  # 거래가 많은 종목 몇 개는 늘 읽어서 시세가 끊기지 않았는지, 얼마나 늦게 오는지 잰다

    def __init__(self, store: Store, hub: Hub, today: LiveDay):
        self._store = store
        self._hub = hub
        self._today = today
        self._new = NewTrades(store)
        self._off_hours = OffHours(store)
        self._sent: dict[str, Any] = {}  # 채널 → 마지막으로 보낸 값
        self._bars: dict[str, dict[int, BarTuple]] = {}  # "종목:봉" → 시작 시각마다 마지막으로 보낸 봉
        self._index_at = 0.0
        self._last_recv = 0  # 저장된 시세가 마지막으로 도착한 시각(마이크로초)
        self._failing = False
        self._took_ms: deque[float] = deque(maxlen=1_000)
        self._lag_s: deque[float] = deque(maxlen=1_000)

    async def run(self) -> None:
        fails = 0
        while True:
            began = time.perf_counter()
            try:
                rounds = await self._store.run(self.tick)
            except Exception as e:  # 어떤 까닭으로 실패하든 서버가 켜져 있는 동안에는 다시 해 본다
                self._failing, wait = True, min(2**fails, WAIT_MAX_S)
                fails += 1
                ours = fails == 1 and not isinstance(e, ClickHouseError)  # DB 가 꺼진 것이 아니면 어디서 났는지도 적는다
                log.warning("시세를 읽지 못해 %d초 뒤에 다시 읽습니다(%d번째): %.200r", wait, fails, e, exc_info=ours)
                await asyncio.sleep(wait)
                continue
            if fails:
                log.info("시세를 다시 읽기 시작했습니다")
                self._failing, fails = False, 0
            for i, messages in enumerate(rounds):
                if i:
                    await asyncio.sleep(ROUND_GAP_S)
                for channel, data in messages.items():
                    self._hub.publish(channel, data)
            took = time.perf_counter() - began
            period = IDLE_PERIOD_S if rules.phase(rules.now_kst()) in CLOSED_PHASES else PERIOD_S
            await asyncio.sleep(max(period - took, took / 2))  # 느리면 겹쳐 부르지 않고 쉬는 시간을 늘린다

    def tick(self) -> list[dict[str, Any]]:
        """한 번 읽고 채널마다 보낼 값을 만든다. DB 를 읽으므로 이벤트 루프가 아닌 스레드에서 부른다.

        허브는 같은 채널에 밀린 값이 있으면 마지막 것만 보낸다. 분이 바뀌는 순간에는 끝난 봉과 새 봉을 모두 보내야 하므로, 한 채널에
        보낼 것이 여럿이면 몇 차례로 나눠 준다.
        """
        began = time.perf_counter()
        now = rules.now_kst()
        t = int(now.timestamp())
        # 20:00 이 지나도 그때 체결된 것이 도착할 때까지는 읽는다
        trading = any(rules.phase(at) not in CLOSED_PHASES for at in (now, now - timedelta(seconds=SETTLE_S)))

        # DB 를 읽는 일을 모두 먼저 한다. 보낸 것으로 적어 둔 뒤에 조회가 실패하면 그 값은 영영 보내지 못한다
        read = self._today.refresh(now)
        board = self._today.board
        books = self._books(t) if trading else {}
        trades = self._new_trades(board, t) if trading or not self._last_recv else {}  # 마지막 수신 시각은 장이 닫혀 있어도 알아 둔다
        charts = self._charts()
        off = self._off_hours.read({symbol for symbol, tf in charts.values() if tf in MINUTES_OF}, now)

        rounds = [self._changed(self._quotes(board) | books) | trades]
        for channel, bars in self._changed_bars(charts, board, off, now.date()).items():
            rounds += [{} for _ in range(len(bars) - len(rounds))]
            for messages, bar in zip(rounds, bars):
                messages[channel] = {"bar": bar}
        if read:
            self._took_ms.append((time.perf_counter() - began) * 1000)
        return rounds

    # ---- 채널마다 보낼 값 ----

    def _watched(self, prefix: str) -> set[str]:
        """prefix 채널에서 보고 있는 종목. 화면이 보낸 이름을 그대로 믿지 않고 아는 종목만 남긴다."""
        return {s for s in self._hub.wanted(prefix) if s in self._store.universe}

    def _changed(self, values: dict[str, Any]) -> dict[str, Any]:
        """마지막으로 보낸 것과 달라진 값만. values 는 지금 보고 있는 채널의 값 전부다."""
        changed = {c: v for c, v in values.items() if v != self._sent.get(c)}
        if "index" in changed:
            self._index_at = time.monotonic()
        self._sent = values
        return changed

    def _quotes(self, board: Board) -> dict[str, Any]:
        values: dict[str, Any] = {f"quote:{s}": board.quote(s) for s in self._watched("quote:")}
        if self._hub.wanted("index"):
            due = time.monotonic() - self._index_at >= INDEX_PERIOD_S
            values["index"] = board.indices if due else self._sent.get("index")
        return values

    def _books(self, t: int) -> dict[str, Any]:
        watched = self._watched("book:")
        books = self._store.books_latest(watched, t - RECENT_S) if watched else []
        return {f"book:{b['symbol']}": b for b in shown_books(self._store, books, t + CLOCK_SLACK_S)}

    def _charts(self) -> dict[str, tuple[str, str]]:
        """보고 있는 봉 채널의 이름 → (종목, 봉 길이). 분봉과 일봉만 있다. 주·월·년 봉은 화면이 일봉으로 만들고, 틱은 체결로 만든다."""
        names = {name: name.partition(":")[::2] for name in self._hub.wanted("candle:")}
        return {name: (symbol, tf) for name, (symbol, tf) in names.items()
                if (tf in MINUTES_OF or tf == "1d") and symbol in self._store.universe}

    def _changed_bars(self, charts: dict[str, tuple[str, str]], board: Board, off: dict[str, np.ndarray],
                      today: date) -> dict[str, list[BarTuple]]:
        """새로 생기거나 달라진 봉. 처음 보는 채널에는 지금 봉만 보낸다.

        분봉에는 정규장 밖의 봉(off)도 있다. 정규장만 보는 차트는 받아서 버린다.
        """
        out, now = {}, {}
        for name, (symbol, tf) in charts.items():
            rows, day = self._today.bars(symbol, board.day), board.day
            if tf in MINUTES_OF and len(more := off.get(symbol, ())):
                # 장 마감 뒤에는 그날 봉에 이어진다. 장 시작 전에는 화면이 아직 어제를 보여 주는 때라 오늘 봉만 따로 있다
                rows, day = (np.concatenate([rows, more]), day) if day == today else (more, today)
            if not len(rows):
                continue
            bars = now[name] = {b[0]: b for b in tuples(resample(rows, day, MINUTES_OF[tf]) if tf in MINUTES_OF else day_bar(rows, day))}
            before = self._bars.get(name)
            if before and max(bars) < max(before):  # 09:00 은 지났고 정규장의 첫 체결은 아직이다. 어제 봉을 다시 보내지 않는다
                now[name] = before
                continue
            changed = [b for t, b in bars.items() if before.get(t) != b] if before else [bars[max(bars)]]
            if changed:
                out[f"candle:{name}"] = changed[-BARS_MAX:]
        self._bars = now
        return out

    def _new_trades(self, board: Board, t: int) -> dict[str, Any]:
        """보고 있는 종목의 새 체결. 최신부터다. 봉만 있는 저장소면 마지막 봉이 언제 끝났는지만 적어 둔다."""
        if not self._store.has.trades:
            self._last_recv = self._store.last_arrival(t * 1_000_000, all_hours=True)
            return {}
        watched = self._watched("trades:")
        fresh = self._new.read(watched | set(board.busiest(self.PROBES)), (board.at or t) - RECENT_S, t + CLOCK_SLACK_S)
        self._last_recv = self._new.last_recv
        if not len(fresh):
            return {}
        self._lag_s.append(float(np.median(rules.now_kst().timestamp() - fresh["ts"])))
        out = {}
        for s in watched:
            mine = in_order(fresh[fresh["symbol"] == s.encode()])[::-1][:TRADES_MAX]
            if len(mine):
                out[f"trades:{s}"] = ticks(mine, lambda day: self._store.prev_closes(day).get(s))
        return out

    # ---- 상태 ----

    def state(self, now: datetime) -> dict[str, Any]:
        """types.ts 의 Status.feed."""
        phase, last = rules.phase(now), self._last_recv / 1_000_000
        opened = rules.NXT_OPEN if phase == "nxt_pre" else rules.REGULAR_OPEN
        quiet = now.timestamp() - max(last, rules.at(now.date(), opened)) - (0 if self._store.has.trades else BAR_S)
        silent = quiet > (STALE_S if phase == "regular" else QUIET_S)
        if self._store.ended(now.timestamp()):
            state = "ended"
        elif phase in CLOSED_PHASES or silent and phase not in TRADED_PHASES and not self._failing:
            state = "closed"
        else:
            state = "stale" if self._failing or silent else "live"
        return {"state": state, "last_recv": round(last, 3) if last else None,
                "lag_s": round(self._lag_s[-1], 2) if self._lag_s else None,
                "poll_ms": round(self._took_ms[-1], 1) if self._took_ms else None}

    def poll_stats(self) -> dict[str, Any]:
        """types.ts 의 Pipeline.poll. 최근 1,000번의 기록이다."""
        took, lag = list(self._took_ms), list(self._lag_s)
        return {"ms_p50": round(float(np.percentile(took, 50)), 1) if took else None,
                "ms_p99": round(float(np.percentile(took, 99)), 1) if took else None,
                "lag_s_p50": round(float(np.percentile(lag, 50)), 2) if lag else None, "count": len(took)}
