"""수집기를 가짜 LS에 붙여 처음부터 끝까지 돌린다. 빠뜨리고, 늦추고, 끊어도 DB에는 지어낸 하루가 그대로 한 번씩만 남아야 한다."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import Counter
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

import pytest

from market_data import db, fake_ls, gaps, ls, tables, tick_queue
from market_data.collector import EVENING_DONE, Collector
from market_data.config import Config
from market_data.db_writer import DbWriter
from market_data.sample_market import SampleMarket
from market_data.trade_store import TradeStore
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import Proxy, made_ticks, running, serving, until

CODES = ("990010", "990240", "990030")


@dataclass
class Rig:
    config: Config
    fake: fake_ls.FakeLS
    collector: Collector
    registered: list[tuple[str, str]]


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """기다리는 시간만 줄인다. 하는 일은 그대로다."""
    monkeypatch.setattr(ls, "RETRY_SECONDS", 0.2)
    monkeypatch.setattr(ls, "TOKEN_SPARE_SECONDS", 0.1)
    monkeypatch.setattr(gaps, "RETRY_SECONDS", 0.2)
    monkeypatch.setattr(tables, "MAX_WAIT_SECONDS", 0.2)


@contextlib.asynccontextmanager
async def faking(market: SampleMarket, **settings: float) -> AsyncIterator[tuple[fake_ls.FakeLS, str]]:
    fake = fake_ls.FakeLS(market, fake_ls.Settings(queries_per_second=1e9, delay_seconds=0.1, **settings))  # type: ignore[arg-type]
    async with serving(fake_ls.create_app(fake)) as address:
        yield fake, address


@contextlib.asynccontextmanager
async def collecting(config: Config, fake: fake_ls.FakeLS, address: str, **changes: object) -> AsyncIterator[Rig]:
    """종목 셋만 맡은 수집기를 켠다. 나갈 때 남은 것을 모두 보내고 끈다."""
    allocation = config.var / "allocation.json"
    allocation.parent.mkdir(parents=True, exist_ok=True)
    allocation.write_text(json.dumps({"test_A": CODES[:2], "test_B": CODES[2:]}))
    values = {"ls_rest_url": f"http://{address}", "ls_ws_url": f"ws://{address}/websocket", "allocation_file": str(allocation), "query_seconds": 0.0, "gap_wait_seconds": 0.5, "reconnect_max_seconds": 0.1, "table_seconds": 0.2}
    config = replace(config, **{**values, **changes})  # type: ignore[arg-type]
    registered: list[tuple[str, str]] = []
    register = fake._register

    def note(session: fake_ls.Session, header: dict[str, str], body: dict[str, str]) -> None:
        registered.append((body["tr_cd"], body["tr_key"].strip()))
        register(session, header, body)

    fake._register = note  # type: ignore[method-assign]
    collector, stop = Collector(config), asyncio.Event()
    task = asyncio.create_task(collector.run(stop))
    try:
        yield Rig(config, fake, collector, registered)
        assert not task.done(), task.exception()
    finally:
        fake._register = register  # type: ignore[method-assign]
        stop.set()
        await task


@contextlib.asynccontextmanager
async def writing(config: Config) -> AsyncIterator[DbWriter]:
    writer = DbWriter(replace(config, store_seconds=0.1))
    task = asyncio.create_task(writer.run())
    try:
        yield writer
    finally:
        writer.stop.set()
        await task


async def is_filled(rig: Rig) -> bool:
    """종목마다 받은 것이 있고, 의심하거나 채우는 구멍이 남지 않았다. 한 종목만 보면 다른 연결이 아직 붙지 않았을 수 있다."""
    return rig.collector.finder.last.keys() >= set(CODES) and not rig.collector.finder.suspects and not rig.collector.filler.gaps


async def settle(rig: Rig, seconds: float = 20) -> None:
    await until(lambda: is_filled(rig), seconds, "every gap to be closed")


async def drained(config: Config) -> None:
    queue = tick_queue.connect(config)
    try:
        await until(lambda: tick_queue.is_all_read(queue, (config.trade_stream, config.fill_stream), "db-writer"), 10, "the writer")
    finally:
        await queue.aclose()


def assert_stored(client: db.Client, market: SampleMarket, least: int = 50) -> Counter[str]:
    """저장된 것이 지어낸 하루의 앞부분과 같다: 빠진 것도 두 번 들어간 것도 없다. 출처마다 몇 건인지 돌려준다."""
    sources: Counter[str] = Counter()
    columns = "toUInt32(ts), toString(venue), price, volume, toString(side), cum_volume, sell_n, buy_n, sell_vol, buy_vol, change, order_estimated, toString(source)"
    for code in CODES:
        rows = client.query(f"SELECT {columns} FROM ticks_trade WHERE symbol = {{code:String}} ORDER BY cum_volume, recv_ts", parameters={"code": code}).result_rows
        truth = made_ticks(market.ticks(code, DAY), 0, len(rows))
        assert len(rows) >= least, code
        assert [row[5] for row in rows[-1:]] == [truth[-1].cum_volume], f"{code}: lost or stored twice"
        assert Counter(row[:4] for row in rows) == Counter((tick.ts, tick.venue, tick.price, tick.volume) for tick in truth), code
        for row, tick in zip(rows, truth, strict=True):
            if not row[11]:  # 순서를 추정한 것 말고는 칸마다 똑같다
                assert row[:11] == (tick.ts, tick.venue, tick.price, tick.volume, tick.side, tick.cum_volume, tick.sell_n, tick.buy_n, tick.sell_vol, tick.buy_vol, tick.change), code
        sources.update(row[12] for row in rows)
    return sources


async def test_every_trade_is_stored_once(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """09:00 직후에 켠다. 장 전의 체결과 일부러 빠뜨린 10%가 모두 채워진다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        fake.control.drop_rate = 0.1
        async with collecting(config, fake, address) as rig:
            await until(lambda: fake.stats["dropped"] >= 30, 20, "dropped trades")
            fake.control.drop_rate = 0.0
            await asyncio.sleep(0.5)
            await settle(rig)
            assert fake.stats["rejected"] == 0
        await drained(config)
    sources = assert_stored(client, market)
    assert sources["LS_BACKFILL"] >= 30 and sources["LS"] > 100
    states = dict(client.query("SELECT state, count() FROM tick_gaps FINAL GROUP BY state").result_rows)
    assert states.keys() == {"filled"} and states["filled"] > len(CODES)
    books = client.query("SELECT count(), min(length(ask_prices)), uniqExact(symbol) FROM ticks_orderbook").result_rows[0]
    assert books[0] > 10 and books[1:] == (10, len(CODES))
    assert client.query("SELECT uniqExact(name) FROM market_index").result_rows == [(2,)]


async def test_news_titles_are_stored(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 0, 8)
    outbox = config.var / "graph-outbox"
    outbox.mkdir(parents=True)
    async with faking(market) as (fake, address), collecting(config, fake, address) as rig:
        await until(lambda: ("NWS", "NWS001") in rig.registered)
        fake._deliver("NWS", "NWS001", {"date": f"{DAY:%Y%m%d}", "time": "090008", "id": "17", "realkey": "k1", "title": "지어낸 기사", "code": "000000990010"})
        await until(lambda: rig.collector.tables["ls_news"].stored == 1, 10, "the news")
    assert client.query("SELECT realkey, toUnixTimestamp(ts), title, codes, category_id FROM ls_news").result_rows == [("k1", clock.at(DAY, 9, 0, 8), "지어낸 기사", "000000990010", "")]
    handed = [json.loads(line) for path in outbox.glob("*-ls_news.jsonl") for line in path.read_text(encoding="utf-8").splitlines()]
    assert [(row["realkey"], row["ts"], row["title"], row["codes"]) for row in handed] == [("k1", clock.at(DAY, 9, 0, 8), "지어낸 기사", "000000990010")]
    assert clock.at(DAY, 9, 0, 8) <= handed[0]["recv_ts"] < clock.at(DAY, 9, 5)


async def test_trades_are_registered_first_and_slowly(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), collecting(config, fake, address, registrations_per_second=20.0) as rig:
        await until(lambda: len(rig.registered) == 11)
        times = list(fake.registered_at)
    per_code = [kind for kind, _ in rig.registered]
    for code in CODES:
        assert rig.registered.index(("US3", f"U{code}")) < rig.registered.index(("UH1", f"U{code}"))
    assert per_code.count("US3") == per_code.count("UH1") == 3
    assert [kind for kind, _ in rig.registered if kind == "IJ_"] == ["IJ_", "IJ_"] and ("UVI", "0000000000") in rig.registered
    assert times[-1] - times[0] >= 9 / 20 * 0.95  # 모든 키를 합쳐 1초에 20건


async def test_a_late_trade_is_not_a_gap(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """1초 안에 늦게 온 것은 묻지 않는다. 묻고 나서 늦게 와도 두 번 넣지 않는다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address, gap_wait_seconds=1.0) as rig:
            await settle(rig)
            await asyncio.sleep(0.3)  # 구멍이 닫히기 전에 다른 키가 미리 물은 쪽이 마저 간다
            queries, filled = fake.stats["queries"], rig.collector.filler.results["filled"]
            fake.control.delay_next["990010"] = (5, 0.4)
            await until(lambda: fake.stats["delayed"] == 5)
            await asyncio.sleep(1.2)
            await settle(rig)
            assert (fake.stats["queries"], rig.collector.filler.results["filled"]) == (queries, filled)

            fake.control.query_seconds = 3.0  # 답이 오기 전에 늦은 체결이 먼저 오게 한다
            fake.control.delay_next["990010"] = (5, 1.6)
            await until(lambda: rig.collector.filler.gaps, 5, "a gap")
            await until(lambda: not rig.collector.filler.gaps, 2, "the late trades")
            assert rig.collector.filler.results["filled"] > filled
        await drained(config)
    assert_stored(client, market)


async def test_a_refused_registration_is_tried_again(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        fake.control.reject["U990010   "] = 2
        async with collecting(config, fake, address) as rig:
            await until(lambda: any("990010" in session.trades for session in fake.sessions), 5, "the registration")
            assert fake.stats["rejected"] == 2 and fake.stats["connections"] == 2  # 나머지 종목 때문에 끊지 않는다
            await asyncio.sleep(1)
            await settle(rig)
        await drained(config)
    assert_stored(client, market)


async def test_a_registration_that_is_always_refused(config: Config, market: SampleMarket, set_clock: Callable[..., None], caplog: pytest.LogCaptureFixture) -> None:
    """한 종목이 끝내 안 받아져도 나머지는 받는다. 조용히 넘어가지 않고 알린다. 다시 붙으면 처음부터 다시 해 본다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        fake.control.reject["U990010   "] = 1_000
        async with collecting(config, fake, address) as rig:
            await until(lambda: all(f"{kind} U990010 is not received" in caplog.text for kind in ("US3", "UH1")), 10, "the alerts")
            assert all(session.connected for session in rig.collector.sessions) and rig.collector.received > 0
            await asyncio.sleep(1)
            assert fake.stats["rejected"] == 2 * (1 + ls.RETRY_LIMIT)  # 더 조르지 않는다
            fake.control.reject["U990010   "] = 2
            fake._cut(0)
            await until(lambda: any("990010" in session.trades for session in fake.sessions), 5, "the registration after connecting again")


async def test_no_room_for_a_connection(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """[10011]을 받은 연결을 붙들고 있으면 시세가 오지 않는다. 끊고 다시 붙는다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        fake.control.max_sessions = 0
        async with collecting(config, fake, address) as rig:
            await until(lambda: fake.stats["connections"] >= 4, 10, "new connections")
            assert rig.collector.received == 0
            fake.control.max_sessions = None
            await until(lambda: rig.collector.received > 50)
            await settle(rig)
        await drained(config)
    assert_stored(client, market)


async def test_connections_are_cut(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """끊긴 동안의 체결은 다시 붙은 뒤에 채운다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address) as rig:
            await settle(rig)
            before = rig.collector.filler.results["filled"]
            fake.control.refuse_until = clock.now() + 1.0
            fake._cut(0)
            await until(lambda: fake.stats["connections"] >= 4, 10, "new connections")
            await until(lambda: rig.collector.filler.results["filled"] > before, 10, "the hole to be filled")
            await settle(rig)
        await drained(config)
    assert_stored(client, market)


async def test_an_expired_token_is_replaced(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    """날마다 07:00에 토큰이 끝난다. 끝나면 새 토큰으로 바로 다시 붙고, 그사이의 체결을 채운다."""
    set_clock(9, 0, 8)
    waits: list[float] = []
    monkeypatch.setattr(ls.random, "random", lambda: waits.append(1.0) or 0.0)  # 끊겨서 기다릴 때만 불린다
    async with faking(market, token_seconds=2.0) as (fake, address), writing(config):
        async with collecting(config, fake, address) as rig:
            await until(lambda: fake.stats["connections"] >= 6, 10, "new connections")
            await settle(rig)
        await drained(config)
    assert waits == []
    assert fake.stats["tokens"] >= 4
    assert_stored(client, market)


async def test_a_token_that_stops_working_early_is_replaced(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """같은 키로 다른 프로그램이 토큰을 받으면 쓰던 것이 만료 전에 막힐 수 있다. 07:00까지 기다리지 않고 새로 받는다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address) as rig:
            await settle(rig)
            assert fake.stats["tokens"] == 2  # 키마다 하나
            fake.tokens.clear()
            fake._cut(0)
            received = rig.collector.received
            await until(lambda: rig.collector.received > received + 50, 15, "trades with a new token")
            await settle(rig)
            assert fake.stats["tokens"] == 4
        await drained(config)
    assert_stored(client, market)


async def test_queries_with_a_token_that_stopped_working(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """실시간 연결은 그대로인데 조회만 막힐 때다. 그대로 두면 빠진 체결을 그날 안에 채우지 못한다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address, fill_reject_rest_seconds=0.05) as rig:
            await settle(rig)
            filled, connections = rig.collector.filler.results["filled"], fake.stats["connections"]
            fake.tokens.clear()
            fake.control.drop_next["990010"] = 3
            await until(lambda: rig.collector.filler.results["filled"] > filled, 15, "the hole to be filled")
            await settle(rig)
            assert fake.stats["tokens"] in (3, 4)  # 물어본 키만 바꾼다
            assert fake.stats["connections"] == connections
        await drained(config)
    assert_stored(client, market)


async def test_new_tokens_are_not_asked_for_again_and_again(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """새 토큰도 거절당하면 한동안은 그대로 다시 붙어 보기만 한다. 두 프로그램이 서로의 토큰을 끝없이 끊으면 둘 다 못 받는다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address) as rig:
            await settle(rig)
            fake._registration_problem = lambda *_: ("10001", "모두 거절")  # type: ignore[method-assign]
            fake._cut(0)
            connections = fake.stats["connections"]
            await until(lambda: fake.stats["connections"] >= connections + 8, 20, "new connections")
            assert fake.stats["tokens"] == 4


async def test_queries_are_refused(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """조회를 거절하면 쉬고, 계속 거절하면 저녁으로 미룬다. 받는 일은 이어진다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        fake.control.reject_queries = 1_000
        async with collecting(config, fake, address, fill_reject_rest_seconds=0.05, fill_reject_limit=2) as rig:
            await until(lambda: rig.collector.filler.results["later"] >= len(CODES), 10, "gaps left for later")
            assert fake.stats["rejected_queries"] <= 5
            received = rig.collector.received
            await until(lambda: rig.collector.received > received + 20)
        await drained(config)
    states = dict(client.query("SELECT state, count() FROM tick_gaps FINAL GROUP BY state").result_rows)
    assert states.keys() == {"later"}
    assert client.query("SELECT count() - uniqExact(symbol, cum_volume), countIf(source != 'LS') FROM ticks_trade").result_rows == [(0, 0)]


async def test_the_evening_fills_what_is_left(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """20:05에 그날 저장된 체결에서 구멍을 모두 찾아 채우고, 1분봉을 저장해도 된다고 적는다."""
    set_clock(20, 5, 0)
    store = TradeStore(config, client)
    for code in CODES:
        ticks = made_ticks(market.ticks(code, DAY))
        store.store([tick for i, tick in enumerate(ticks) if i % 1_000 not in range(5, 9) and not 300 <= i < 420], [])
    async with faking(market) as (fake, address), writing(config), collecting(config, fake, address) as rig:
        await until(lambda: client.query("SELECT value FROM market_state FINAL WHERE name = {name:String}", parameters={"name": f"{EVENING_DONE}:{DAY}"}).result_rows, 30, "the evening pass")
        assert rig.collector.filler.results["later"] == 0
    for code in CODES:
        assert client.query("SELECT count() FROM ticks_trade WHERE symbol = {code:String}", parameters={"code": code}).result_rows == [(len(market.ticks(code, DAY)),)]
    assert_stored(client, market)
    assert json.loads(client.query("SELECT value FROM market_state FINAL").result_rows[0][0])["later"] == 0
    [(state, count)] = client.query("SELECT state, count() FROM tick_gaps FINAL GROUP BY state").result_rows
    assert state == "filled" and count > 20


async def test_redis_is_down(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """큐가 멈추면 메모리에, 넘치면 파일에 두었다가 순서대로 보낸다."""
    set_clock(9, 0, 8)
    proxy = Proxy(urlsplit(config.redis_url).port or 6379)
    await proxy.start()
    through = urlsplit(config.redis_url)
    away = through._replace(netloc=through.netloc.rsplit(":", 1)[0] + f":{proxy.port}").geturl()
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address, redis_url=away, memory_ticks=60) as rig:
            await settle(rig)
            await proxy.stop()
            received = rig.collector.received
            await until(lambda: rig.collector.sender.file.exists(), 15, "the file")
            await until(lambda: rig.collector.received > received + 200, 15, "more trades")
            await proxy.start()
            await until(lambda: not rig.collector.sender.is_down and not rig.collector.sender.waiting, 10, "the queue")
            assert not rig.collector.sender.file.exists()
            await settle(rig)
        await drained(config)
    await proxy.stop()
    sources = assert_stored(client, market)
    assert sources["LS"] > 200
    lines = client.query("SELECT symbol, groupArray(cum_volume) FROM (SELECT symbol, cum_volume FROM ticks_trade WHERE source = 'LS' ORDER BY recv_ts, cum_volume) GROUP BY symbol").result_rows
    assert all(list(cums) == sorted(cums) for _, cums in lines)


async def test_clickhouse_is_down(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """호가를 넣을 곳이 멈추면 파일에 적었다가, 살아나면 한 번씩만 넣는다. 체결은 기다리지 않는다."""
    set_clock(9, 0, 8)
    proxy = Proxy(config.clickhouse_port)
    await proxy.start()
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address, clickhouse_port=proxy.port) as rig:
            books = rig.collector.tables["ticks_orderbook"]
            await until(lambda: books.stored > 10)
            await proxy.stop()
            received = rig.collector.received
            await until(lambda: books.file.exists(), 15, "the file")
            assert rig.collector.received > received and not rig.collector.sender.is_down
            await proxy.start()
            await until(lambda: not books.file.exists(), 15, "the file to be stored")
            await settle(rig)
        await drained(config)
    await proxy.stop()
    stored, distinct = client.query("SELECT count(), uniqExact(symbol, ts, recv_ts) FROM ticks_orderbook").result_rows[0]
    assert stored == distinct == fake.stats["books"]
    assert_stored(client, market)


async def test_starting_again_fills_the_time_it_was_off(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address) as rig:
            await settle(rig)
        await asyncio.sleep(1.5)
        async with collecting(config, fake, address) as rig:
            assert await until(lambda: rig.collector.finder.last, 5)
            await until(lambda: rig.collector.received > 50)
            await settle(rig)
            assert rig.collector.filler.results["filled"] >= 1
        await drained(config)
    assert_stored(client, market)


async def test_the_collector_can_store_by_itself(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """옮기는 동안에는 지금처럼 수집기가 바로 저장한다(MARKET_TRADE_STORE=collector). 채운 체결도 그대로 들어간다."""
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), collecting(config, fake, address, trade_store="collector", store_seconds=0.1) as rig:
        fake.control.drop_next["990010"] = 5
        await until(lambda: fake.stats["dropped"] == 5)
        await asyncio.sleep(1)
        await settle(rig)
    assert assert_stored(client, market)["LS_BACKFILL"] >= 5


async def test_filling_can_be_turned_off(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 0, 8)
    async with faking(market) as (fake, address), writing(config):
        async with collecting(config, fake, address, fill="off") as rig:
            await until(lambda: rig.collector.received > 50)
            await asyncio.sleep(0.8)
        await drained(config)
    assert fake.stats["queries"] == 0
    assert dict(client.query("SELECT state, count() FROM tick_gaps FINAL GROUP BY state").result_rows) == {"later": len(CODES)}


async def test_the_stock_list_is_used_without_an_allocation(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """배정 파일이 없으면 전 종목을 나눠 맡고, 다음에도 똑같이 나누도록 적어 둔다."""
    set_clock(9, 0, 8)
    path = config.var / "made.json"
    async with faking(market) as (fake, address), collecting(config, fake, address, allocation_file=str(path)):
        await until(path.exists)
        await until(lambda: sum(len(session.trades) for session in fake.sessions) == len(market.codes), 10)
        assert fake.stats["registered"] >= len(market.codes)
        _, busiest = fake.stats["registered"], json.loads((await fake.read_control(None)).body)["registrations_in_a_second"]  # type: ignore[arg-type]
        assert busiest <= 41
    written = json.loads(path.read_text())
    assert sorted(code for codes in written.values() for code in codes) == sorted(market.codes)
    assert {len(codes) for codes in written.values()} == {20}


def test_running_a_background_task_that_stops_is_an_error() -> None:
    """`running`이 숨은 실패를 놓치지 않는지."""

    async def broken() -> None:
        raise ValueError("stopped")

    async def main() -> None:
        async with running(broken()):
            await asyncio.sleep(0)
            await asyncio.sleep(0)

    with pytest.raises(ValueError, match="stopped"):
        asyncio.run(main())
