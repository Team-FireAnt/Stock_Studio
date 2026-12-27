"""장중의 움직임. 시계를 손으로 돌리면서 수집기처럼 행을 넣고, 읽은 값과 보낸 값을 본다."""
import asyncio
import dataclasses
import json
import logging
import random
from datetime import date, time
from functools import partial

import pytest
from clickhouse_connect.driver.exceptions import OperationalError

from app.graph.relations import RelationBook
from app.hub import Hub
from app.market import live, rules, universe
from app.market.matrix import MINUTES, IndexHistory
from app.market.service import MarketService
from app.market.store import Store
from app.saved import Saved
from conftest import collector_settings
from test_market import HANMI, HYNIX, SAMSUNG, Trade, first_copies, insert, insert_book

TODAY, BEFORE = date(2026, 12, 22), date(2026, 12, 21)


def at(hour: int, minute: int = 0, second: float = 0, day: date = TODAY) -> float:
    return rules.at(day, time(hour, minute)) + second


async def until(done) -> None:
    """done() 이 참이 될 때까지 기다린다. 컴퓨터가 바빠도 괜찮게 넉넉히 기다리고, 10초가 지나면 실패다."""
    async with asyncio.timeout(10):
        while not done():
            await asyncio.sleep(0.01)


class FakeHub:
    """누가 무엇을 보고 있는지 손으로 정하고, 보낸 것을 모아 둔다."""

    clients = 1

    def __init__(self) -> None:
        self.channels: set[str] = set()
        self.sent: list[tuple[str, object]] = []

    def wanted(self, prefix: str) -> set[str]:
        return {c.removeprefix(prefix) for c in self.channels if c.startswith(prefix)}

    def publish(self, channel: str, data: object) -> None:
        json.dumps(data, allow_nan=False)
        self.sent.append((channel, data))


class World:
    """시계와 DB. 넣은 체결을 모두 기억해 정답을 계산한다."""

    def __init__(self, writer, db, folder) -> None:
        self.now = at(9)
        self.hub = FakeHub()
        self.trades: list[Trade] = []
        self._writer, self._db, self._folder = writer, db, folder
        self._cum: dict[tuple[str, date], int] = {}

    def empty(self) -> None:
        for table in ("ticks_trade", "ticks_orderbook"):
            self._writer.command(f"TRUNCATE TABLE {self._writer.database}.{table}")
        self.trades.clear()

    def trade(self, symbol: str, ts: float, price: int, volume: int = 1, *, late: float = 0.3, venue: str = "KRX",
              side: str = "buy") -> Trade:
        """ts 에 체결돼 late 초 뒤에 도착한 체결을 저장한다."""
        key = symbol, rules.day_of(ts)
        self._cum[key] = self._cum.get(key, 0) + volume
        made = Trade(symbol, int(ts), int(ts) + late, venue, price, volume, side, self._cum[key])
        self.store(made)
        return made

    def store(self, *trades: Trade) -> None:
        self.trades += trades
        insert(self._writer, list(trades))

    def fill(self, day: date, end: int = 380) -> None:
        """수집이 끊기지 않은 것으로 보이게, 9시부터 end 분 앞까지 4분마다 거래량 1 짜리 체결을 넣는다."""
        times = [(m, at(9, 0, 30, day) + m * 60) for m in range(0, end, 4)]
        self.store(*(Trade(HYNIX, int(t), t + 0.2, "KRX", 100_000, 1, "buy", 1_000 + m) for m, t in times))

    def book(self, symbol: str, ts: float, ask: int) -> None:
        insert_book(self._writer, symbol, ts, ts + 0.1, ask)

    def market(self, **settings) -> MarketService:
        made = dataclasses.replace(collector_settings(self._db.name, self._folder), **settings)
        store = Store(self._db, universe.load_bundled())
        return MarketService(made, store, Saved(":memory:"), self.hub, RelationBook([], []), IndexHistory(store, self._folder))

    def tick(self, market: MarketService, now: float) -> list[dict]:
        self.now = now
        return market._feed.tick()

    def volume(self, symbol: str, day: date = TODAY) -> int:
        """지금까지 저장된 정규장 거래량. 두 번 저장된 것은 한 번만 센다."""
        return sum(t.volume for t in first_copies([t for t in self.trades if t.symbol == symbol])
                   if at(9, day=day) <= t.ts < at(*((15, 31) if t.venue == "KRX" else (15, 20)), day=day))


@pytest.fixture
def world(scratch_db, tmp_path, monkeypatch) -> World:
    made = World(*scratch_db, tmp_path)
    made.empty()
    monkeypatch.setattr(rules, "now_kst", lambda: rules.kst(made.now))
    for symbol, price in ((HYNIX, 100_000), (SAMSUNG, 50_000)):
        made.trade(symbol, at(9, 0, 1, BEFORE), price - 1_000, 5)
        made.trade(symbol, at(15, 30, 5, BEFORE), price, 10)
    return made


# ---- 읽기 --------------------------------------------------------------------


def test_the_day_moves_on_with_the_first_trade_of_the_regular_session(world):
    world.now = at(8, 5)
    market = world.market()
    candle = f"candle:{HYNIX}:1m"
    world.hub.channels = {candle}
    [sent] = world.tick(market, at(8, 5))
    assert sent[candle]["bar"][0] == at(15, 30, day=BEFORE)  # 아직 오늘 체결이 없으면 차트의 지금 봉은 어제의 마지막 봉이다
    world.trade(HYNIX, at(8, 10), 104_000, venue="NXT")
    [sent] = world.tick(market, at(8, 30))
    assert sent[candle]["bar"][:2] == (at(8, 10), 104_000)
    assert world.tick(market, at(9, 0, 2)) == [{}]  # 9시가 지나도 정규장의 체결이 없으면 어제 시세다. 어제 봉을 다시 보내지는 않는다
    assert market.day == BEFORE and market.quote(HYNIX)["price"] == 100_000
    assert market.pages.detail(HYNIX)["off_hours"] == {"price": 104_000, "change_pct": 4.0, "t": at(8, 10)}

    world.trade(HYNIX, at(9, 0, 1), 103_000, 7)
    bar = (at(9), 103_000, 103_000, 103_000, 103_000, 7, 721_000)
    assert world.tick(market, at(9, 0, 3)) == [{candle: {"bar": bar}}]
    assert market.day == TODAY and market.status()["days"] == ["2026-12-21", "2026-12-22"]
    quote = market.quote(HYNIX)
    assert (quote["price"], quote["prev_close"], quote["change_pct"], quote["volume"]) == (103_000, 100_000, 3.0, 7)
    assert market.quote(SAMSUNG)["price"] == 50_000 and market.quote(SAMSUNG)["change_pct"] is None
    assert market.matrix(BEFORE).last_close(MINUTES - 1)[0] in (100_000, 50_000)


def test_late_and_repeated_rows_end_up_right(world):
    first = [world.trade(HYNIX, at(9, m, 10), 101_000 + m * 100, 10) for m in range(20)]
    world.now = at(9, 20)
    market = world.market()
    assert market.quote(HYNIX)["volume"] == 200

    world.trade(HYNIX, at(9, 20, 5), 103_000, 4)
    world.store(first[-1]._replace(recv=at(9, 20, 6)))  # 같은 체결이 한 번 더 저장됐다
    world.tick(market, at(9, 20, 7))
    assert (market.quote(HYNIX)["price"], market.quote(HYNIX)["volume"]) == (103_000, 204)

    world.trade(HYNIX, at(9, 13, 30), 99_000, 50, late=410)  # 7분 전 체결이 이제야 저장됐다
    world.tick(market, at(9, 20, 21))
    assert market.quote(HYNIX)["volume"] == 204  # 최근 2분만 다시 읽었으므로 아직 모른다
    world.tick(market, at(9, 20, 40))  # 30초마다 10분 전부터 다시 읽는다
    assert market.quote(HYNIX)["volume"] == 254 == world.volume(HYNIX)
    assert market.quote(HYNIX)["low"] == 99_000 and market.quote(HYNIX)["price"] == 103_000  # 늦게 온 것이 지금 가격은 아니다


def test_the_whole_day_is_read_again_after_the_close(world):
    world.trade(HYNIX, at(9, 5), 101_000, 10)
    world.now = at(15, 29)
    market = world.market()
    world.trade(HYNIX, at(9, 6), 102_000, 20, late=6 * 3600)
    world.trade(HYNIX, at(15, 30, 4), 105_000, 300)  # 종가 단일가
    world.tick(market, at(15, 30, 6))
    assert (market.quote(HYNIX)["price"], market.quote(HYNIX)["volume"]) == (105_000, 310)
    world.tick(market, at(15, 36, 1))
    assert market.quote(HYNIX)["volume"] == 330 == world.volume(HYNIX)

    asked = []
    market._store.minute_bars = lambda *a, **k: asked.append(a)
    for now in (at(15, 37), at(18), at(23), at(12, day=date(2026, 12, 26))):  # 끝난 날과 주말에는 봉을 다시 읽지 않는다
        world.tick(market, now)
    assert asked == []


def test_nothing_is_lost_while_the_database_is_away(world):
    world.trade(HYNIX, at(10), 101_000, 1)
    world.now = at(10, 0, 5)
    market = world.market()
    world.hub.channels = {f"quote:{HYNIX}", f"trades:{HYNIX}"}
    world.tick(market, at(10, 0, 6))

    real = market._store.trades
    market._store.trades = lambda *a, **k: 1 / 0
    world.trade(HYNIX, at(10, 0, 7), 102_000, 2)
    with pytest.raises(ZeroDivisionError):  # 봉은 읽었지만 체결을 읽다가 실패했다
        world.tick(market, at(10, 0, 8))
    for m in range(1, 14):
        world.trade(HYNIX, at(10, m), 102_000 + m, 3)
    market._store.trades = real
    sent = world.tick(market, at(10, 14))[0]
    assert market.quote(HYNIX)["volume"] == 1 + 2 + 39 == world.volume(HYNIX)
    assert sent[f"quote:{HYNIX}"]["price"] == 102_013
    assert [t["price"] for t in sent[f"trades:{HYNIX}"]] == [*range(102_013, 102_000, -1), 102_000]


@pytest.mark.parametrize("first_day", [False, True], ids=["어제가 있는 날", "처음 모은 날"])
def test_any_query_may_fail(world, monkeypatch, first_day):
    """한 번 읽을 때 조회는 여럿이다. 날이 바뀔 때든 하루를 다시 읽을 때든, 어느 것이 실패해도 다음 번에 모두 맞춰진다."""
    if first_day:
        world.empty()
    world.now = at(8, 59)
    market = world.market()
    asked, breaks_at = [], [0]

    def flaky(real, *args, **kwargs):
        asked.append(real)
        if len(asked) == breaks_at[0]:
            raise ConnectionError
        return real(*args, **kwargs)

    for name in ("rows", "array"):
        monkeypatch.setattr(market._store.db, name, partial(flaky, getattr(market._store.db, name)))

    def read(now):
        """처음에는 첫 조회가, 다음에는 둘째 조회가 실패한다. 실패 없이 끝날 때까지 되풀이한다."""
        for breaks_at[0] in range(1, 20):
            asked.clear()
            try:
                return world.tick(market, now)
            except ConnectionError:
                assert len(asked) == breaks_at[0]

    world.trade(HYNIX, at(9, 0, 1), 103_000, 7)
    read(at(9, 0, 3))
    assert breaks_at[0] > 2 and market.day == TODAY
    assert (market.quote(HYNIX)["price"], market.quote(HYNIX)["volume"]) == (103_000, 7)

    world.trade(HYNIX, at(9, 1), 104_000, 8, late=6 * 3600)
    world.trade(HYNIX, at(15, 30, 4), 105_000, 300)
    read(at(15, 36, 1))
    assert (market.quote(HYNIX)["price"], market.quote(HYNIX)["volume"]) == (105_000, 315)


def test_the_very_first_day_starts_empty(world, monkeypatch):
    """아직 아무것도 모으지 않은 DB 로 켜도 화면이 열리고, 첫 체결이 오면 그때부터 보인다."""
    monkeypatch.setattr("app.market.service.STATUS_PERIOD_S", 0.02)
    world.empty()
    world.now = at(9, 0, 5)
    market = world.market()
    assert (market.day, market.status()["days"], market.status()["symbols"]) == (TODAY, [], 0)
    assert market.ranking()["rows"] == market.pages.candles(HYNIX, "1m", 100, None)["bars"] == []
    assert market.pages.detail(HYNIX)["price"] is market.index_pct()["KOSPI"] is market.volume_ratio(HYNIX) is None
    assert [c["line"] for c in market.indices()["items"]] == [[], []]
    assert market.pages.snapshot(HYNIX, at(9))["quote"]["price"] is None and market.reasons(HYNIX) == []

    async def play():
        """저장된 날이 없으면 상태를 만들 때도 DB 를 읽는다. 그때 DB 가 끊겨도 상태는 다시 나간다."""
        real, failed = market._store.days, []
        market._store.days = lambda *a, **k: failed.append(1) or 1 / 0
        sending = asyncio.create_task(market._send_status())
        await until(lambda: len(failed) > 1)
        assert world.hub.sent == []
        market._store.days = real
        await until(lambda: world.hub.sent)
        sending.cancel()

    asyncio.run(play())

    world.trade(HYNIX, at(9, 0, 6), 101_000, 3)
    world.tick(market, at(9, 0, 7))
    assert (market.quote(HYNIX)["price"], market.status()["days"]) == (101_000, ["2026-12-22"])


def test_a_matrix_given_out_does_not_change_later(world):
    world.trade(HYNIX, at(9, 1), 101_000)
    world.now = at(9, 1, 5)
    market = world.market()
    given = market.matrix(TODAY)
    world.trade(HYNIX, at(9, 1, 10), 109_000)
    world.tick(market, at(9, 1, 12))
    assert given.close[0, 1] == 101_000 and market.matrix(TODAY).close[0, 1] == 109_000
    world.trade(HANMI, at(9, 1, 20), 70_000)  # 새 종목이 오늘 처음 거래됐다
    world.tick(market, at(9, 1, 22))
    assert given.symbols == [HYNIX] and sorted(market.matrix(TODAY).symbols) == [HYNIX, HANMI]


# ---- 보내기 -------------------------------------------------------------------


def test_only_watched_and_changed_values_are_sent(world):
    world.trade(HYNIX, at(9, 10), 101_000)
    world.book(HYNIX, at(9, 10), 101_100)
    world.now = at(9, 10, 2)
    market = world.market()
    assert world.tick(market, at(9, 10, 2)) == [{}]  # 아무도 보지 않는다

    moving = {f"quote:{HYNIX}", f"candle:{HYNIX}:1m", f"candle:{HYNIX}:1d", f"trades:{HYNIX}"}
    channels = moving | {f"book:{HYNIX}", "index"}
    # 화면이 엉뚱한 이름을 보내도 다른 화면의 시세가 멈추지 않는다
    strange = {"quote:삼성", "candle:삼성:1m", f"candle:{HYNIX}:2m", "candle:", "trades:999999", "book:' OR 1"}
    world.hub.channels = channels | strange
    [first] = world.tick(market, at(9, 10, 3))
    assert set(first) == channels - {f"trades:{HYNIX}"}  # 이미 저장돼 있던 체결은 화면이 REST 로 읽었다
    assert first[f"quote:{HYNIX}"] == market.quote(HYNIX) and first["index"] == market.indices()
    assert first[f"candle:{HYNIX}:1m"] == {"bar": (at(9, 10), 101_000, 101_000, 101_000, 101_000, 1, 101_000)}
    assert first[f"book:{HYNIX}"] == market.pages.orderbook(HYNIX)
    assert world.tick(market, at(9, 10, 4)) == [{}]

    world.trade(SAMSUNG, at(9, 10, 5), 51_000)  # 보지 않는 종목
    [second] = world.tick(market, at(9, 10, 6))
    assert set(second) <= {"index"}
    world.trade(HYNIX, at(9, 10, 7), 102_000, 2, side="sell")
    [third] = world.tick(market, at(9, 10, 8))
    assert set(third) - {"index"} == moving
    assert third[f"candle:{HYNIX}:1d"]["bar"] == (at(9), 101_000, 102_000, 101_000, 102_000, 3, 305_000)
    assert third[f"trades:{HYNIX}"] == [
        {"t": at(9, 10, 7), "price": 102_000, "volume": 2, "side": "sell", "change_pct": 2.0}]


def test_a_chart_of_all_hours_follows_the_day_from_eight_to_eight(world):
    """처음에 읽은 봉에 실시간 봉을 합쳐 나간 것이, 하루가 끝난 뒤 통째로 읽은 봉과 같다. 체결은 30초까지 늦게 온다."""
    rnd = random.Random(7)
    spans = [(at(8), at(8, 8)), (at(8, 44), at(9, 4)), (at(15, 14), at(15, 48)), (at(19, 53), at(20, 1))]
    coming, cum = [], 0
    for start, end in spans:
        for ts in sorted(rnd.choices(range(int(start), int(end)), k=int(end - start) // 12)):
            venue = "NXT" if ts < at(9) or at(15, 20) <= ts < at(16) else rnd.choice(("KRX", "NXT"))
            if at(8, 50) <= ts < at(9) or at(15, 20) <= ts < at(15, 31) or ts > at(20):
                venue = "KRX"
                ts = {8: at(9, 0, 1), 15: at(15, 30, 5), 20: at(20)}[rules.kst(ts).hour]  # 단일가로 한꺼번에 체결된다
            cum += 1
            coming.append(Trade(HYNIX, int(ts), int(ts) + rnd.uniform(0.1, 30), venue, 100_000 + rnd.randrange(-20, 20) * 100, 1, "buy", cum))
    coming.sort(key=lambda t: t.recv)

    world.now = at(8)
    market, seen = world.market(), {}
    frames = "1m", "5m", "60m"
    world.hub.channels = {f"candle:{HYNIX}:{tf}" for tf in frames}

    def whole(tf: str) -> dict:
        return {b[0]: b for b in market.pages.candles(HYNIX, tf, 1_000, None, all_hours=True)["bars"]}

    for tf in frames:
        seen[tf] = whole(tf)
    for start, end in spans:
        now = start
        while now < end + 40:
            world.store(*[t for t in coming if now - 20 < t.recv <= now])
            for messages in world.tick(market, now):
                for channel, message in messages.items():
                    bar = message["bar"]
                    seen[channel.rsplit(":", 1)[1]][bar[0]] = bar
            assert max(b[0] for b in seen["1m"].values()) <= now
            now += 20
    assert len(seen["1m"]) > 35 and {f"{rules.kst(t):%H:%M}" for t in seen["60m"]} >= {"08:00", "09:00", "15:00", "15:40", "19:00"}
    for tf in frames:
        assert seen[tf] == whole(tf)


def test_a_book_outside_the_regular_session_carries_the_last_price(world):
    """화면의 현재가는 정규장의 것이라, 장 마감 뒤의 호가에는 그때 마지막으로 체결된 가격을 붙인다."""
    world.trade(HYNIX, at(15, 30, 5), 101_000)
    world.book(HYNIX, at(15, 30, 6), 101_000)
    world.now = at(15, 30, 8)
    market, book = world.market(), f"book:{HYNIX}"
    world.hub.channels = {book}

    def seen(moment: int | None = None) -> tuple:
        found = market.pages.orderbook(HYNIX, moment)
        return found["asks"][0][0], found["session"], found["price"]

    assert seen() == (101_000, "regular", None)
    world.book(HYNIX, at(16, 10), 102_000)
    world.now = at(16, 10, 2)
    assert seen() == (102_000, "after", 101_000)  # 아직 정규장의 종가가 마지막 체결이다
    world.trade(HYNIX, at(16, 10, 3), 103_000, venue="NXT")
    [sent] = world.tick(market, at(16, 10, 5))
    assert sent[book] == market.pages.orderbook(HYNIX) and seen() == (102_000, "after", 103_000)
    world.trade(HYNIX, at(16, 10, 6), 102_500)  # 호가가 그대로여도 새로 체결되면 다시 보낸다
    [sent] = world.tick(market, at(16, 10, 8))
    assert sent[book]["price"] == 102_500
    assert seen(int(at(16, 10, 2))) == (102_000, "after", 101_000)  # 지난 순간에는 그때까지 도착한 체결만 안다
    assert seen(int(at(16, 10, 5))) == (102_000, "after", 103_000)


def test_a_book_before_the_open_belongs_to_the_new_day(world):
    world.book(HYNIX, at(8, 30), 99_500)
    world.now = at(8, 30, 1)
    market = world.market()
    before = market.pages.orderbook(HYNIX)
    assert (before["session"], before["price"]) == ("pre", None)  # 어제의 체결을 오늘 아침의 가격이라고 하지 않는다
    # 시세는 아직 앞 거래일의 것이라, 오늘의 기준가와 상한가, 하한가는 호가에 따로 온다
    assert before["base"] == {"prev_close": 100_000, "upper_limit": 130_000, "lower_limit": 70_000}
    world.trade(HYNIX, at(8, 30, 2), 99_400, venue="NXT")
    world.now = at(8, 30, 4)
    assert market.pages.orderbook(HYNIX)["price"] == 99_400


def weighted(**changes: float) -> float:
    """SK하이닉스와 삼성전자의 등락률(%)을 전일 시가총액으로 가중 평균한 코스피."""
    stocks = universe.load_bundled()
    weights = {"hynix": stocks.get(HYNIX).shares * 100_000, "samsung": stocks.get(SAMSUNG).shares * 50_000}
    return pytest.approx(sum(weights[k] * v for k, v in changes.items()) / sum(weights.values()), abs=0.00051)


def test_the_index_is_the_same_live_and_afterwards(world):
    """아직 체결이 없는 종목도 0% 로 센다. 나중에 체결됐다고 앞선 순간의 지수가 바뀌지 않는다."""
    world.trade(HYNIX, at(9, 0, 1), 103_000)
    world.now = at(9, 1, 2)
    market = world.market()
    live_then = market.index_pct()["KOSPI"]
    assert live_then == market.index_pct(at(9, 1, 2))["KOSPI"] == weighted(hynix=3)
    world.trade(SAMSUNG, at(9, 3, 1), 51_000)
    world.trade(HANMI, at(9, 4, 1), 60_000)  # 어제까지 모으지 않던 종목
    world.tick(market, at(9, 5, 2))
    assert market.index_pct(at(9, 1, 2))["KOSPI"] == live_then
    assert market.index_pct(at(9, 4, 2))["KOSPI"] == weighted(hynix=3, samsung=2)
    assert market.index_pct(at(9, 4, 2))["KOSPI"] == market._index.at(TODAY, 3)["KOSPI"] / 10_000  # 디버거가 전략에게서 받는 값
    world.now = at(9, 0, 5, date(2026, 12, 23))
    world.trade(HYNIX, at(9, 0, 1, date(2026, 12, 23)), 103_000)
    assert world.market().index_pct(at(9, 1, 2))["KOSPI"] == live_then  # 다음 날 다시 보아도 같다


def test_a_minute_read_too_early_is_read_again(world, tmp_path):
    """저장이 몇 초 늦으면 막 끝난 분의 체결이 덜 들어와 있다. 그때 다른 화면이 먼저 읽었어도 전략은 나중에 온 것까지 센다."""
    world.trade(HYNIX, at(9, 0, 1), 103_000)
    index = IndexHistory(Store(world._db, universe.load_bundled()), tmp_path)

    def first_minute(now: float) -> float:
        world.now = now
        return round(float(index.day(TODAY, 0)["KOSPI"][0]) * 100, 3)

    assert first_minute(at(9, 1, 3)) == weighted(hynix=3)
    world.trade(HYNIX, at(9, 0, 59), 104_000)  # 9시 59초에 도착했지만 5초 늦게 저장됐다
    assert first_minute(at(9, 1, 8)) == weighted(hynix=4)
    assert first_minute(at(9, 1, 13)) == weighted(hynix=4)
    world.trade(HYNIX, at(9, 0, 59.5), 105_000)  # 굳힌 뒤에는 다시 읽지 않는다
    assert first_minute(at(9, 1, 20)) == weighted(hynix=4)


def test_the_closing_price_enters_the_index_when_a_strategy_could_know_it(world):
    world.trade(HYNIX, at(9, 0, 1), 103_000)
    world.trade(HYNIX, at(15, 30, 5), 104_000)
    world.now = at(20)
    market = world.market()
    assert market.index_pct(at(15, 31, 1))["KOSPI"] == weighted(hynix=3)
    assert market.index_pct(at(15, 31, 2))["KOSPI"] == market.index_pct()["KOSPI"] == weighted(hynix=4)


def test_the_saved_index_follows_trades_stored_later(world, tmp_path):
    """끝난 날의 지수는 파일로 남긴다. 나중에 채워 넣은 체결이 있으면 다시 계산하고, 덜 모은 날과 오늘은 남기지 않는다."""
    half, whole = TODAY, date(2026, 12, 23)
    world.trade(HYNIX, at(9, 0, 1), 103_000)
    world.now = at(20)
    folder = tmp_path / "index"

    def last(day: date) -> float:
        store = Store(world._db, universe.load_bundled())
        return round(float(IndexHistory(store, folder).day(day)["KOSPI"][-1]) * 100, 3)

    assert last(half) == weighted(hynix=3)
    world.now = at(20, day=whole)
    world.trade(HYNIX, at(15, 30, 5, whole), 103_000)
    last(half), last(whole)
    assert not folder.exists()  # 하나는 종가까지 모으지 못했고, 하나는 오늘이다
    world.trade(HYNIX, at(15, 30, 5), 102_000)
    assert last(half) == weighted(hynix=2) and [f.name for f in folder.iterdir()] == [f"index-{half}.json"]
    world.trade(HYNIX, at(15, 30, 9), 101_000)
    assert last(half) == weighted(hynix=1)


def test_a_day_with_a_hole_is_not_the_usual_volume(world):
    """월요일은 10시부터 수집이 끊겼다. 10시 전은 두 날의 평균과, 그 뒤는 화요일하고만 견준다."""
    monday, tuesday = date(2026, 12, 21), date(2026, 12, 22)
    today = date(2026, 12, 23)
    world.empty()
    world.fill(monday, end=60)
    world.fill(tuesday)
    world.trade(HYNIX, at(9, 1, 0, tuesday), 100_000, 20)
    world.trade(HYNIX, at(9, 1, 0, today), 100_000, 60)
    early, late = at(9, 40, 1, today), at(11, 0, 1, today)
    # 4분마다 1주이고 화요일에는 20주가 더 있다. 오늘은 아직 끝나지 않은 분의 1주를 빼고 센다
    want = {early: round(60 / ((10 + 30) / 2), 2), late: round(61 / (30 + 20), 2)}
    for now in (early, late):
        world.trade(HYNIX, now - 1, 100_000)
        world.now = now
        market = world.market()
        market._usual = market._usual_for(market.day)
        assert market.volume_ratio(HYNIX) == market.volume_ratio(HYNIX, now) == want[now]


def test_replayed_trades_reach_a_running_server(world):
    """장이 끝나고 다시 넣은 체결이 있으면, 서버를 다시 켜지 않아도 시세가 바뀐다."""
    world.trade(HYNIX, at(15, 30, 5), 101_000)
    world.now = at(16)
    market = world.market()
    market._store.recheck()
    world.tick(market, at(16, 0, 1))
    world.trade(HYNIX, at(15, 30, 9), 102_000)
    world.tick(market, at(16, 20))
    market._store.recheck()
    world.tick(market, at(16, 20, 1))
    assert market.quote(HYNIX)["price"] == 102_000


def test_the_index_is_sent_at_most_every_two_seconds(world, monkeypatch):
    clock = [1_000.0]
    monkeypatch.setattr(live.time, "monotonic", lambda: clock[0])
    world.trade(HYNIX, at(9, 10), 101_000)
    world.now = at(9, 10, 1)
    market = world.market()
    world.hub.channels = {"index"}
    sent = []
    for i in range(1, 9):  # 0.7초마다 값이 바뀐다
        world.trade(HYNIX, at(9, 10, 1 + i), 101_000 + i * 100)
        sent += ["index" in world.tick(market, at(9, 10, 1.5 + i))[0]]
        clock[0] += 0.7
    assert sent == [True, False, False, True, False, False, True, False]
    clock[0] += 2
    assert world.tick(market, at(9, 10, 20))[0]["index"] == market.indices()  # 마지막 값은 늦더라도 간다


def test_new_trades_are_sent_exactly_once(world):
    world.trade(HYNIX, at(9, 10), 101_000)
    world.now = at(9, 10, 1)
    market = world.market()
    world.hub.channels = {f"trades:{HYNIX}"}

    def sent(now: float) -> list[tuple]:
        return [(t["price"], t["volume"]) for t in world.tick(market, now)[0].get(f"trades:{HYNIX}", [])]

    assert sent(at(9, 10, 2)) == []
    a = world.trade(HYNIX, at(9, 10, 3), 102_000, 5)
    b = world.trade(HYNIX, at(9, 10, 3), 102_100, 5, venue="NXT")  # 다른 거래소의 체결도 도착한 자리에 섞여 온다
    c = world.trade(HYNIX, at(9, 10, 3), 102_000, 5)  # 값이 모두 같아도 누적 거래량이 다르면 다른 체결이다
    assert sent(at(9, 10, 4)) == [(102_000, 5), (102_100, 5), (102_000, 5)]
    world.store(a._replace(recv=a.recv + 2), b._replace(recv=b.recv + 5))  # 이미 보낸 것이 또 저장됐다
    assert sent(at(9, 10, 9)) == []
    d = world.trade(HYNIX, at(9, 10, 12), 103_000, 1)
    assert sent(at(9, 10, 13)) == [(103_000, 1)]
    world.store(Trade(HYNIX, c.ts + 4, c.recv + 4, "KRX", 102_500, 9, "buy", c.cum))  # 먼저 도착했지만 저장이 늦었다
    assert d.recv > c.recv + 4 and sent(at(9, 10, 14)) == [(102_500, 9)]
    assert sent(at(9, 10, 15)) == []


def test_only_the_latest_part_is_sent_after_a_long_gap(world, monkeypatch):
    """컴퓨터가 잠들었다 깨면 그사이의 봉과 체결이 한꺼번에 생긴다."""
    monkeypatch.setattr(live, "TRADES_MAX", 3)
    world.trade(HYNIX, at(9, 10), 101_000)
    world.now = at(9, 10, 1)
    market = world.market()
    world.hub.channels = {f"trades:{HYNIX}", f"candle:{HYNIX}:1m"}
    world.tick(market, at(9, 10, 2))
    for m in range(11, 51):
        world.trade(HYNIX, at(9, m), 101_000 + m * 100)
    rounds = world.tick(market, at(9, 50, 5))
    assert [t["price"] for t in rounds[0][f"trades:{HYNIX}"]] == [106_000, 105_900, 105_800]
    assert [r[f"candle:{HYNIX}:1m"]["bar"][0] for r in rounds] == [at(9, m) for m in range(39, 51)]
    assert len(market.pages.candles(HYNIX, "1m", 100, at(16))["bars"]) == 2 + 41  # 나머지는 REST 에 있다


def minute_change(world: World) -> MarketService:
    """09:10 봉의 마지막 체결과 09:11 봉의 첫 체결이 한 번에 저장된 상태."""
    world.trade(HYNIX, at(9, 10), 101_000)
    world.now = at(9, 10, 50)
    market = world.market()
    world.hub.channels = {f"candle:{HYNIX}:1m", f"candle:{HYNIX}:5m", f"quote:{HYNIX}"}
    world.tick(market, at(9, 10, 50))
    world.trade(HYNIX, at(9, 10, 59), 105_000, 3)
    world.trade(HYNIX, at(9, 11), 104_000, 2)
    return market


def test_a_finished_bar_is_sent_before_the_new_one(world):
    market = minute_change(world)
    first, second = world.tick(market, at(9, 11, 1))
    assert first[f"candle:{HYNIX}:1m"] == {"bar": (at(9, 10), 101_000, 105_000, 101_000, 105_000, 4, 416_000)}
    assert second == {f"candle:{HYNIX}:1m": {"bar": (at(9, 11), 104_000, 104_000, 104_000, 104_000, 2, 208_000)}}
    assert first[f"candle:{HYNIX}:5m"]["bar"][:5] == (at(9, 10), 101_000, 105_000, 101_000, 104_000)


class FakeSocket:
    def __init__(self, channels: list[str]) -> None:
        self._first, self.got = json.dumps({"op": "sub", "ch": channels}), []

    async def accept(self) -> None: ...

    async def receive_text(self) -> str:
        if self._first:
            text, self._first = self._first, ""
            return text
        await asyncio.sleep(60)
        return "{}"

    async def send_text(self, text: str) -> None:
        self.got += json.loads(text)


def test_both_bars_reach_the_screen(world):
    """허브는 채널마다 마지막 값만 남긴다. 그래도 끝난 봉과 새 봉이 모두 화면까지 가야 한다."""
    async def play():
        hub, socket = Hub(), FakeSocket([f"candle:{HYNIX}:1m"])
        hub.attach()
        market._hub = market._feed._hub = hub
        watching = asyncio.create_task(hub.serve(socket))
        await until(lambda: hub.wanted("candle:"))
        world.now = at(9, 11, 1)
        await market.start()
        await until(lambda: at(9, 11) in [m["d"]["bar"][0] for m in socket.got])
        await market.stop()
        watching.cancel()
        return [m["d"]["bar"][0] for m in socket.got]

    market = minute_change(world)
    assert asyncio.run(play()) == [at(9, 10), at(9, 11)]


# ---- 상태 --------------------------------------------------------------------


def test_feed_state_follows_the_clock_and_the_arrivals(world):
    last = world.trade(HYNIX, at(10), 101_000)
    world.now = at(10, 0, 1)
    market = world.market()

    def state(now: float) -> str:
        world.tick(market, now)
        return market.status()["feed"]["state"]

    assert state(at(10, 0, 1)) == "live" and market.status()["feed"]["last_recv"] == last.recv
    assert state(at(10, 0, 30)) == "live" and state(at(10, 0, 31)) == "stale"
    world.trade(HYNIX, at(10, 1), 101_000, late=0.5)
    assert state(at(10, 1, 2)) == "live" and market.status()["feed"]["lag_s"] == 2.0  # 10:01:00 체결을 10:01:02 에 읽었다
    assert state(at(15, 25)) == "stale"  # 10시 1분에 끊긴 것이 장이 끝날 무렵이라고 괜찮아지지 않는다
    world.trade(HYNIX, at(15, 19, 59), 101_000, late=0.5)
    assert state(at(15, 34)) == "live" and state(at(15, 36)) == "closed"  # 동시호가부터는 체결이 뜸해도 괜찮다
    world.trade(HYNIX, at(17), 101_000, late=0.5)
    assert state(at(17, 0, 1)) == "live" and state(at(17, 20)) == "closed"
    assert state(at(20, 1)) == "closed"
    tomorrow, saturday = date(2026, 12, 23), date(2026, 12, 26)
    assert state(at(7, day=tomorrow)) == "closed"
    assert state(at(8, 10, 0, tomorrow)) == "live" and state(at(8, 20, 0, tomorrow)) == "closed"
    assert state(at(9, 0, 20, tomorrow)) == "live" and state(at(9, 0, 40, tomorrow)) == "stale"  # 열렸는데 아무것도 오지 않는다
    assert state(at(12, day=saturday)) == "closed"


def test_status_says_what_is_connected(world):
    world.now = at(10)
    got = world.market().status()
    want = {"mode": "collector", "label": "수집 데이터", "now": at(10), "day": "2026-12-21", "phase": "regular",
            "phase_label": "정규장", "symbols": 2, "ai": "rules", "slack": False}
    assert {k: got[k] for k in want} == want
    other = world.market(anthropic_api_key="k", slack_webhook_url="https://x").status()
    assert (other["ai"], other["slack"]) == ("claude", True)


def test_the_loop_survives_a_broken_database(world, monkeypatch, caplog):
    monkeypatch.setattr(live, "WAIT_MAX_S", 0.05)
    monkeypatch.setattr(live, "PERIOD_S", 0.02)
    monkeypatch.setattr("app.market.service.STATUS_PERIOD_S", 0.05)
    world.fill(BEFORE)
    world.trade(HYNIX, at(10), 101_000)
    world.now = at(10, 0, 5)
    market = world.market()
    world.hub.channels = {f"quote:{HYNIX}", "status"}
    broken = []
    for name in ("rows", "array"):
        real = getattr(market._store.db, name)
        monkeypatch.setattr(market._store.db, name, lambda *a, real=real: refuse() if broken else real(*a))

    def refuse():
        raise OperationalError("시험용으로 연결을 끊음")

    def sent(channel):
        return [data for c, data in world.hub.sent if c == channel]

    def last_state():
        return sent("status")[-1]["feed"]["state"] if sent("status") else None

    async def play():
        await market.start()
        await until(lambda: last_state() == "live" and market.volume_ratio(HYNIX) is not None)  # 평소 거래량도 뒤에서 계산된다
        broken.append(True)
        world.trade(HYNIX, at(10, 0, 6), 102_000)
        await until(lambda: last_state() == "stale" and "(3번째)" in caplog.text)
        assert market.quote(HYNIX)["price"] == 101_000
        broken.clear()
        await until(lambda: last_state() == "live" and len(sent(f"quote:{HYNIX}")) == 2)
        await market.stop()

    with caplog.at_level(logging.INFO, logger="stock-studio.market"):
        asyncio.run(play())
    assert [q["price"] for q in sent(f"quote:{HYNIX}")] == [101_000, 102_000]
    assert "시세를 다시 읽기 시작했습니다" in caplog.text and market.pipeline()["poll"]["count"] > 1
    assert "시험용으로 연결을 끊음" in caplog.text and not any(r.exc_info for r in caplog.records)  # 한 번에 한 줄이면 된다
