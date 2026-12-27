"""시세 테이프: 세션이 그 순간까지 도착한 것만 보는지. 다른 엔진 테스트가 함께 쓰는 손으로 만든 시장도 여기에 있다."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, time

import numpy as np
import pytest

from app.contracts import MICRO, Bar, Guards, Intent, StepResult
from app.engine.tape import US, Tape, Unread
from app.market import rules
from app.market.store import LATE_S, MIN_BAR, TRADE, Has
from app.market.universe import load_bundled

HYNIX, HANMI, JUSUNG = "000660", "042700", "036930"  # 앞의 둘은 코스피, 주성엔지니어링은 코스닥
MONDAY, DAY, NEXT = date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)  # 이어진 세 거래일
STOCKS = load_bundled()


def at(clock: str, day: date = DAY) -> float:
    """"10:07:02.3" → epoch 초."""
    hour, minute, second = clock.split(":") if clock.count(":") == 2 else (*clock.split(":"), "0")
    return rules.at(day, time(int(hour), int(minute))) + float(second)


def us(clock: str, day: date = DAY) -> int:
    return round(at(clock, day) * US)


class HandMade:
    """손으로 만든 체결과 호가. 진짜 Store 가 SQL 로 하는 일을 같은 뜻으로 한다."""

    has = Has(trades=True, book=True, index=True, news=True, filings=True)

    def __init__(self, prev: Mapping[str, int], days: Iterable[date] = (DAY,)):
        self.universe = STOCKS
        self._days = sorted(days)
        self._prev = dict(prev)
        self._trades: list[tuple[float, tuple]] = []  # (체결 시각, TRADE 한 줄)
        self._sorted: np.ndarray | None = None
        self._books: list[tuple[int, dict]] = []
        self.queries = 0

    def trade(self, symbol: str, clock: str, price: int, volume: int = 1, *, late: float = 0.05, day: date = DAY,
              cum: int | None = None, nxt: bool = False) -> None:
        """clock 에 체결돼 late 초 뒤에 도착한 체결. 누적 거래량은 거래소처럼 체결된 순서로 센다. cum 으로 직접 정할 수도 있다."""
        when = at(clock, day)
        self._trades.append((when, (symbol, int(when), round((when + late) * US), nxt, price, volume, 1, cum or 0)))
        self._sorted = None

    def book(self, symbol: str, clock: str, asks: list[tuple[int, int]], bids: list[tuple[int, int]], *,
             day: date = DAY) -> None:
        when = at(clock, day)
        self._books.append((round(when * US), {"symbol": symbol, "t": int(when), "asks": [list(a) for a in asks],
                                               "bids": [list(b) for b in bids]}))

    @property
    def rows(self) -> np.ndarray:
        """도착한 순서의 모든 체결."""
        if self._sorted is None:
            rows = np.array([row for _, row in sorted(self._trades, key=lambda x: x[0])], TRADE)
            for symbol in np.unique(rows["symbol"]):
                mine = rows["symbol"] == symbol
                rows["cum"][mine] = np.where(rows["cum"][mine] > 0, rows["cum"][mine], np.cumsum(rows["volume"][mine]))
            self._sorted = rows[np.argsort(rows["recv"], kind="stable")]
        return self._sorted

    # ---- Store 와 같은 함수 ----

    def days(self) -> list[date]:
        return self._days

    def prev_closes(self, day: date, need=()) -> dict[str, int]:
        """앞날의 체결이 있으면 그 마지막 가격, 없으면 처음에 정한 값."""
        out = dict(self._prev)
        for r in self.rows:
            if r["ts"] < rules.at(day, rules.REGULAR_OPEN):
                out[r["symbol"].decode()] = int(r["price"])
        return out

    def last_price_before(self, day: date, symbol: str) -> int | None:
        rows = self.rows
        rows = rows[(rows["symbol"] == symbol.encode()) & (rows["ts"] < rules.day_start(day)) & self.regular(rows)]
        return int(rows["price"][np.lexsort((rows["cum"], rows["ts"]))[-1]]) if len(rows) else None

    def price_limits(self, day: date, symbol: str) -> tuple[int, int] | None:
        base = self.prev_closes(day).get(symbol)
        return rules.price_limits(base) if base else None

    @staticmethod
    def regular(rows: np.ndarray) -> np.ndarray:
        """정규장의 체결인지. KRX 는 15:30 대까지, NXT 는 15:20 앞까지다."""
        minute = (rows["ts"] + 9 * 3_600) % 86_400 // 60
        return (minute >= 540) & (minute <= np.where(rows["nxt"], 919, 930))

    def trades(self, symbols, start, end, *, recv_after=0, recv_until=None, regular=False, limit=0,
               newest_first=False) -> np.ndarray:
        self.queries += 1
        rows = self.rows
        rows = rows[np.isin(rows["symbol"], [s.encode() for s in symbols]) & (rows["recv"] > recv_after)]
        rows = rows[(rows["ts"] >= start) & (rows["ts"] < end)]
        rows = rows[rows["recv"] <= recv_until] if recv_until is not None else rows
        rows = rows[self.regular(rows)] if regular else rows
        _, first = np.unique(rows[["symbol", "ts", "cum", "price", "volume"]], return_index=True)  # 같은 체결은 먼저 도착한 것만
        rows = rows[np.sort(first)]
        rows = rows[::-1] if newest_first else rows
        return rows[:limit] if limit else rows

    def last_arrival(self, now_us: int, after_us: int = 0) -> int:
        busy = sorted(self.universe.by_symbol.values(), key=lambda s: -s.market_cap)[:20]
        rows = self.trades([s.symbol for s in busy], now_us // US - LATE_S, now_us // US + 2, recv_after=after_us, recv_until=now_us,
                           regular=True, newest_first=True, limit=1)
        return int(rows["recv"][0]) if len(rows) else 0

    def ended(self, now: float, *, all_hours: bool = True) -> bool:
        return False

    def minute_bars(self, symbols, start, end, *, frozen=False) -> np.ndarray:
        self.queries += 1
        groups: dict[tuple[bytes, int], list] = {}
        for r in self.rows[self.regular(self.rows)]:
            minute = int(r["ts"]) // 60 * 60
            in_time = not frozen or r["recv"] < (minute + 62) * US
            if r["symbol"].decode() in symbols and start <= r["ts"] < end and in_time:
                groups.setdefault((r["symbol"], minute), []).append(r)
        out = []
        for (symbol, minute), rows in sorted(groups.items()):
            rows.sort(key=lambda r: (r["ts"], r["cum"]))
            prices, volumes = [int(r["price"]) for r in rows], [int(r["volume"]) for r in rows]
            out.append((symbol, minute, prices[0], max(prices), min(prices), prices[-1], sum(volumes),
                        sum(p * v for p, v in zip(prices, volumes)), sum(volumes), 0))
        return np.array(out, MIN_BAR) if out else np.zeros(0, MIN_BAR)

    def book_asof(self, symbol: str, recv_until: int, max_age_s: int = 600) -> dict | None:
        known = [b for t, b in sorted(self._books, key=lambda x: x[0])
                 if b["symbol"] == symbol and recv_until - max_age_s * US <= t <= recv_until]
        return known[-1] if known else None


class CutShort(HandMade):
    """DAY 를 끝까지 모으지 못한 시장. 다음 거래일의 전일 종가는, 그날 첫 체결이 저장된 종목만 거래소의 기준가(official)로 안다."""

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.official: dict[str, int] = {}
        self.clock: Callable[[], float] = lambda: 0.0

    def prev_closes(self, day: date, need=()) -> dict[str, int]:
        if day <= DAY:
            return super().prev_closes(day)
        rows = self.rows
        traded = rows["symbol"][(rows["ts"] >= rules.at(day, rules.REGULAR_OPEN)) & (rows["recv"] <= self.clock() * US)]
        return {s: price for s, price in self.official.items() if s.encode() in traded}


class FlatIndex:
    """날마다 정한 만큼 변한 (코스피, 코스닥). 값 하나면 하루 내내 같고, 391개면 분마다의 값이다. 적지 않은 날은 0% 다."""

    def __init__(self, change: Mapping[date, tuple[float | np.ndarray, float | np.ndarray]] | None = None):
        self.change = dict(change or {})

    def day(self, day: date, minute: int = 390) -> dict[str, np.ndarray]:
        kospi, kosdaq = self.change.get(day, (0.0, 0.0))
        return {"KOSPI": np.broadcast_to(kospi, 391), "KOSDAQ": np.broadcast_to(kosdaq, 391)}

    def warm(self, days) -> None: ...


# ---- 글로 적은 전략 ----


@dataclass
class Script:
    """컴파일러 없이 엔진만 시험하는 프로그램. 봉마다 부를 함수를 그대로 준다."""

    act: Callable[[int, Mapping[str, Bar], object], list[Intent]] = lambda t, bars, ctx: []
    trade_symbols: tuple[str, ...] = (HANMI,)
    symbols: tuple[str, ...] = (HANMI,)
    interval: int = 1
    exits: tuple = ()
    guards: Guards = field(default_factory=Guards)
    since: Mapping[str, date] = field(default_factory=dict)
    warmup_bars: int = 0
    name: str = "시험 전략"
    source: str = ""
    uses_index: bool = False
    watches: tuple = ()
    plots: tuple = ()


class ScriptVM:
    def __init__(self, program: Script):
        self.program = program
        self.seen: list[tuple[int, dict[str, Bar], frozenset[str]]] = []

    def step(self, close_t, bars, ctx, active, trace=False) -> StepResult:
        self.seen.append((close_t, dict(bars), active))
        return StepResult(close_t, [i for i in self.program.act(close_t, bars, ctx) if i.symbol in active])


def buy(symbol: str, price: int, quantity: int = 10, *, slip: float = 0.005, amount: int | None = None) -> Intent:
    return Intent("buy", symbol, price, round(slip * MICRO), "b1", 7, quantity=None if amount else quantity,
                  amount=amount)


# ---- 테이프 ----


@pytest.fixture
def market() -> HandMade:
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "09:00:10", 80_500, 3)
    m.trade(HANMI, "09:00:50", 81_000, 2)
    m.trade(HANMI, "09:00:55", 80_900, 5, late=9)  # 확정된 뒤에야 도착한 체결
    m.trade(HANMI, "09:01:20", 81_200, 4)
    m.trade(HANMI, "09:03:05", 81_100, 6)
    return m


def test_price_and_volume_only_count_what_has_arrived(market):
    day = Tape(market, FlatIndex()).day(DAY)
    assert day.last_price(HANMI, us("09:00:05")) == 80_000  # 아직 체결이 없으면 전일 종가
    assert (day.traded_price(HANMI, us("09:00:05")), day.traded_price(HANMI, us("09:00:15"))) == (None, 80_500)
    assert day.last_price(HANMI, us("09:00:50.04")) == 80_500  # 81,000원 체결은 0.05초 뒤에 도착한다
    assert day.last_price(HANMI, us("09:00:50.05")) == 81_000
    assert day.recent_volume(HANMI, us("09:01:00")) == 3 + 2
    assert day.recent_volume(HANMI, us("09:01:30")) == 2 + 5 + 4
    assert day.recent_volume(HANMI, us("09:03:00")) == 0


def test_trades_of_both_exchanges_count_until_the_closing_auction():
    """전략은 두 거래소를 합친 시세를 본다. 15:20 뒤에 NXT 에서 체결된 것은 정규장이 아니라서 종가를 바꾸지 않는다."""
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "15:19:10", 81_000, 3)
    m.trade(HANMI, "15:19:20", 81_300, 4, nxt=True)
    m.trade(HANMI, "15:25:00", 79_000, 9, nxt=True)
    m.trade(HANMI, "15:30:08", 81_100, 5)
    day = Tape(m, FlatIndex()).day(DAY)
    assert day.last_price(HANMI, us("15:19:30")) == 81_300
    assert day.touch(HANMI, us("15:19:00"), us("15:29:00"), 81_300, 80_000, None) == (us("15:19:20.05"), 81_300, 81_300)
    assert day.last_price(HANMI, us("15:28:00")) == 81_300 and day.recent_volume(HANMI, us("15:25:30")) == 0
    assert [(c[4], c[5]) for c in day.candles(HANMI, int(at("15:19")), us("15:31:00"))] == [(81_300, 7), (81_100, 5)]


def test_late_and_repeated_trades_are_not_the_current_price():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "09:10:01", 80_100, 1, cum=100)
    m.trade(HANMI, "09:10:00", 70_000, 1, cum=99, late=40)  # 먼저 체결됐지만 40초 뒤에 도착했다
    m.trade(HANMI, "09:10:02", 80_200, 1, cum=101)
    m.trade(HANMI, "09:10:01", 80_100, 1, cum=100, late=20)  # 다시 접속하며 같은 체결이 또 들어왔다
    day = Tape(m, FlatIndex()).day(DAY)
    assert day.last_price(HANMI, us("09:11:00")) == 80_200
    assert day.touch(HANMI, us("09:10:00"), us("09:12:00"), None, 75_000, None) is None
    # 차트의 봉에는 늦게 온 체결도 넣고, 두 번 온 것은 한 번만 센다
    [candle] = day.candles(HANMI, int(at("09:10")), us("09:12:00"))
    assert candle == (int(at("09:10")), 70_000, 80_200, 70_000, 80_200, 3, 70_000 + 80_100 + 80_200)


def test_repeated_trade_is_dropped_even_when_it_comes_in_a_later_read():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "09:10:01", 80_100, 7, cum=100)
    m.trade(HANMI, "09:10:01", 80_100, 7, cum=100, late=5)
    clock = [at("09:10:05")]
    day = Tape(m, FlatIndex(), now=lambda: clock[0]).day(DAY)
    assert day.candles(HANMI, int(at("09:10")), us("09:10:03"))[0][5] == 7
    clock[0] = at("09:10:10")
    assert day.candles(HANMI, int(at("09:10")), us("09:10:08"))[0][5] == 7


def test_touch_is_the_first_trade_past_a_line_or_after_the_deadline(market):
    day = Tape(market, FlatIndex()).day(DAY)
    start, end = us("09:00:00"), us("09:05:00")
    assert day.touch(HANMI, start, end, 81_000, None, None) == (us("09:00:50.05"), 81_000, 81_000)
    assert day.touch(HANMI, us("09:00:50.05"), end, 81_000, None, None) == (us("09:01:20.05"), 81_200, 81_200)  # after 는 뺀다
    assert day.touch(HANMI, start, us("09:01:20.04"), 81_200, None, None) is None  # 아직 도착하지 않았다
    assert day.touch(HANMI, start, end, None, None, us("09:01:21")) == (us("09:03:05.05"), 81_100, 81_100)
    assert day.touch(HANMI, start, end, 99_000, 80_500, None) == (us("09:00:10.05"), 80_500, 80_500)


def test_passing_counts_only_better_prices_and_merges_the_same_instant():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "09:10:01", 81_000, 50)
    m.trade(HANMI, "09:10:02", 80_900, 3)
    m.trade(HANMI, "09:10:02", 80_800, 4)
    m.trade(HANMI, "09:10:02", 81_000, 9)
    m.trade(HANMI, "09:10:03", 81_100, 5)
    day = Tape(m, FlatIndex()).day(DAY)
    start, end = us("09:10:00"), us("09:11:00")
    assert day.passing(HANMI, start, end, "buy", 81_000) == (us("09:10:02.05"), 3 + 4)
    assert day.passing(HANMI, us("09:10:02.05"), end, "buy", 81_000) is None
    assert day.passing(HANMI, start, end, "sell", 81_000) == (us("09:10:03.05"), 5)


def test_bars_are_frozen_two_seconds_after_the_minute_and_grouped_from_the_open(market):
    day = Tape(market, FlatIndex()).day(DAY)
    first = day.bars([HANMI, HYNIX], 0, 1)
    assert first == {HANMI: Bar(HANMI, int(at("09:00")), 80_500, 81_000, 80_500, 81_000, 5, 3 * 80_500 + 2 * 81_000)}
    assert day.bars([HANMI], 2, 3) == {}  # 체결이 없던 분에는 봉이 없다
    grouped = day.bars([HANMI], 0, 5)[HANMI]
    assert (grouped.t, grouped.volume) == (int(at("09:00")), 15)
    assert (grouped.open, grouped.high, grouped.low, grouped.close) == (80_500, 81_200, 80_500, 81_100)


def test_today_reads_only_minutes_that_are_already_final(market):
    clock = [at("09:04:03.9")]  # 09:03 봉은 09:04:02 에 확정되지만, 저장되는 시간까지 쳐서 09:04:04 부터 읽는다
    day = Tape(market, FlatIndex(), now=lambda: clock[0]).day(DAY)
    assert day.bars([HANMI], 3, 4) == {}
    assert day.bars([HANMI], 0, 3)[HANMI].volume == 5 + 4
    clock[0] = at("09:04:04")
    assert day.bars([HANMI], 3, 4)[HANMI].volume == 6


def test_a_past_day_is_read_with_one_query(market):
    day = Tape(market, FlatIndex()).day(DAY)
    assert [day.last_price(HANMI, us(t)) for t in ("09:00:30", "09:02", "13:00", "15:34", "18:00")] == [
        80_500, 81_200, 81_100, 81_100, 81_100]
    assert market.queries == 1


def test_market_change_waits_for_the_minute_to_end():
    day = Tape(HandMade({}), FlatIndex({DAY: (-0.0123, 0.004)})).day(DAY)
    assert day.market_change("KOSPI", us("09:01:01.9")) is None
    assert day.market_change("KOSPI", us("09:01:02")) == -12_300
    assert day.market_change("KOSDAQ", us("15:40:00")) == 4_000


def test_previous_close_is_asked_again_until_it_is_known():
    """앞 거래일이 저장돼 있지 않으면 그날 첫 체결이 와야 전일 종가를 안다. 장이 열리기 전에 만든 테이프도 그 뒤에는 안다."""
    market = HandMade({})
    clock = [at("08:59:55")]
    day = Tape(market, FlatIndex(), now=lambda: clock[0]).day(DAY)
    assert (day.prev_close(HANMI), day.price_limits(HANMI)) == (None, None)
    market._prev[HANMI] = 80_000
    clock[0] += 5
    assert day.price_limits(HANMI) is None  # 방금 모른다는 답을 들었다. 물을 때마다 DB 를 읽지는 않는다
    clock[0] += 5
    assert (day.prev_close(HANMI), day.price_limits(HANMI)) == (80_000, (56_000, 104_000))


def test_without_a_previous_close_a_holding_is_valued_at_the_last_stored_price():
    """앞 거래일을 끝까지 모으지 못했으면 등락률의 기준은 모르지만, 마지막으로 거래된 가격은 안다. 며칠 전의 것이어도 그렇다."""
    market = CutShort({})
    market.trade(HANMI, "15:19:00", 80_500, day=MONDAY)
    market.trade(HYNIX, "10:45:00", 201_000)
    market.trade(HYNIX, "09:00:05", 199_000, day=NEXT)
    clock = [at("08:50", NEXT)]
    day = Tape(market, FlatIndex(), now=lambda: clock[0]).day(NEXT)
    assert (day.prev_close(HANMI), day.last_price(HANMI, us("08:49", NEXT))) == (None, None)
    assert [day.before_open(s) for s in (HANMI, HYNIX, JUSUNG)] == [80_500, 201_000, None]
    market.official, market.clock, clock[0] = {HYNIX: 200_500}, lambda: clock[0], at("09:00:10", NEXT)
    assert (day.before_open(HYNIX), day.before_open(HANMI)) == (200_500, 80_500)  # 기준가를 알게 되면 그것이 먼저다


def test_a_base_price_that_differs_from_the_last_close_is_seen_once_the_day_has_a_trade():
    """권리락이나 분할이 있는 날. 장이 열리기 전에는 어제 종가밖에 모르고, 그날 첫 체결에 거래소의 기준가가 적혀 온다."""
    clock = [at("08:50")]

    class ExRights(HandMade):
        def prev_closes(self, day, need=()):
            told = HANMI in need and clock[0] > at("09:00:03")
            return super().prev_closes(day) | ({HANMI: 40_000} if told else {})

        def price_limits(self, day, symbol):
            return rules.price_limits(self.prev_closes(day, [symbol])[symbol])

    market = ExRights({HANMI: 80_000, HYNIX: 200_000})
    market.trade(HANMI, "09:00:03", 41_000)
    market.trade(HANMI, "09:02:03", 41_500)
    tape = Tape(market, FlatIndex(), now=lambda: clock[0]).live()

    def seen(until: str) -> tuple[int | None, tuple[int, int] | None]:
        clock[0] = at(until) + 2
        until_us = tape.follow()
        while True:
            try:
                day = tape.day(DAY)
                day.prepare([HANMI, HYNIX], until_us)
                return day.prev_close(HANMI), day.price_limits(HANMI)
            except Unread as e:
                e.read()

    assert seen("08:59:00") == (80_000, (56_000, 104_000))
    assert seen("09:00:20") == (40_000, (28_000, 52_000))
    asked = market.queries
    seen("09:01:00")
    assert tape.day(DAY).prev_close(HYNIX) == 200_000 and market.queries - asked <= 3  # 이미 확인한 종목은 다시 묻지 않는다


def test_warm_up_days_cover_the_needed_bars():
    tape = Tape(HandMade({}, [date(2026, 12, d) for d in (14, 15, 16, 17, 18, 21, 22)]), FlatIndex())
    assert tape.before(DAY, 0, 1) == []
    assert tape.before(DAY, 21, 1) == [date(2026, 12, 18), MONDAY]
    assert len(tape.before(DAY, 20, 60)) == 5  # 60분봉은 하루에 7개뿐이다
