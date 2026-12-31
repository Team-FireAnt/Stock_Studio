"""큐의 체결을 DB에 넣기(명세 2번). 언제 죽어도 잃지 않고, 두 번 넣지 않는다."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import date

import pytest

from market_data import db, db_writer, tick_queue
from market_data.config import Config
from market_data.db_writer import GROUP, DbWriter
from market_data.sample_market import SampleMarket
from market_data.tick import Tick
from market_data.trade_store import TradeStore, last_ticks, read_coverage, read_holes
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import Proxy, made_ticks, send, send_fills, simple_ticks, start_program, until

COUNT = 10_000


@contextlib.asynccontextmanager
async def writing(config: Config, **changes: object) -> AsyncIterator[DbWriter]:
    writer = DbWriter(replace(config, **{"store_seconds": 0.05, **changes}))  # type: ignore[arg-type]
    task = asyncio.create_task(writer.run())
    try:
        yield writer
    finally:
        writer.stop.set()
        await task


def stored(client: db.Client) -> tuple[int, int, int]:
    """(줄 수, 서로 다른 체결 수, 거래량의 합)."""
    return tuple(client.query("SELECT count(), uniqExact(symbol, ts, cum_volume), sum(volume) FROM ticks_trade").result_rows[0])  # type: ignore[return-value]


async def is_acknowledged(config: Config) -> bool:
    queue = tick_queue.connect(config)
    try:
        return await tick_queue.is_all_read(queue, (config.trade_stream, config.fill_stream), GROUP)
    finally:
        await queue.aclose()


async def test_ten_thousand_trades_survive_two_kills(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """1만 건을 흘리는 도중에 저장 프로그램을 두 번 갑자기 죽였다 켜도 건수와 거래량 합이 같다."""
    set_clock(9, 10)
    ticks = [tick for code in ("990010", "990020") for tick in made_ticks(market.ticks(code, DAY), 0, COUNT // 2)]
    ticks.sort(key=lambda tick: tick.recv_ts)

    async def flow() -> None:
        for i in range(0, COUNT, 100):
            await send(config, ticks[i : i + 100])
            await asyncio.sleep(0.03)

    program = start_program("market_data.db_writer", config, MARKET_STORE_SECONDS="0.05")
    flowing = asyncio.create_task(flow())
    try:
        for enough in (1_000, 6_000):
            await until(lambda enough=enough: stored(client)[0] >= enough, 20, f"{enough} stored trades")
            program.kill()
            assert program.wait() == -signal.SIGKILL
            assert stored(client)[0] < COUNT
            program = start_program("market_data.db_writer", config, MARKET_STORE_SECONDS="0.05")
        await flowing
        await until(lambda: stored(client)[0] >= COUNT, 20, "the rest")
        await until(lambda: is_acknowledged(config))
        program.send_signal(signal.SIGTERM)
        assert program.wait(10) == 0
    finally:
        flowing.cancel()
        program.kill()
    assert stored(client) == (COUNT, COUNT, sum(tick.volume for tick in ticks))


async def test_stored_but_not_acknowledged(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    """저장은 됐는데 표시하기 전에 죽었다. 같은 것이 다시 오지만 한 번만 남는다."""
    set_clock(9, 10)
    ticks = made_ticks(market.ticks("990010", DAY), 0, 1_500)
    await send(config, ticks)
    with monkeypatch.context() as patch:

        async def die(self: DbWriter) -> None:
            self._waiting = {stream: [] for stream in self._waiting}

        patch.setattr(DbWriter, "_acknowledge", die)
        async with writing(config):
            await until(lambda: stored(client)[0] == len(ticks))
    assert not await is_acknowledged(config)
    async with writing(config):
        await until(lambda: is_acknowledged(config))
    assert stored(client) == (len(ticks), len(ticks), sum(tick.volume for tick in ticks))


async def test_an_insert_that_failed_after_storing(config: Config, client: db.Client, market: SampleMarket) -> None:
    """DB에는 들어갔는데 답을 못 받으면 실패로 보인다. 다시 넣을 때 DB에 있는 것을 거른다."""

    class Unlucky:
        def __init__(self) -> None:
            self.failures = 1

        def __getattr__(self, name: str) -> object:
            return getattr(client, name)

        def insert(self, *arguments: object, **options: object) -> None:
            client.insert(*arguments, **options)  # type: ignore[arg-type]
            if self.failures:
                self.failures -= 1
                raise ConnectionResetError

    ticks = made_ticks(market.ticks("990010", DAY), 0, 500)
    store = TradeStore(config, Unlucky())  # type: ignore[arg-type]
    with pytest.raises(ConnectionResetError):
        store.store(ticks[:300], [])
    store.store(ticks, [])
    assert stored(client) == (500, 500, sum(tick.volume for tick in ticks))


async def test_the_database_is_down(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], caplog: pytest.LogCaptureFixture) -> None:
    """그동안은 큐가 기다려 준다. 너무 밀리면 알린다."""
    set_clock(9, 10)
    proxy = Proxy(config.clickhouse_port)
    await proxy.start()
    ticks = made_ticks(market.ticks("990010", DAY), 0, 2_000)
    async with writing(config, clickhouse_port=proxy.port, store_alert_seconds=0.5):
        await send(config, ticks[:500])
        await until(lambda: stored(client)[0] == 500)
        await proxy.stop()
        with caplog.at_level(logging.ERROR):
            await send(config, ticks[500:])
            await until(lambda: "ALERT" in caplog.text, 10, "the alert")
        assert stored(client)[0] == 500
        await proxy.start()
        await until(lambda: stored(client)[0] == 2_000, 15)
        await until(lambda: is_acknowledged(config))
    await proxy.stop()
    assert stored(client) == (2_000, 2_000, sum(tick.volume for tick in ticks))


async def test_the_queue_was_emptied(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """시험 날을 다시 시작하면 큐가 통째로 지워진다. 꺼지지 않고 새것을 이어 읽는다."""
    set_clock(9, 10)
    ticks = made_ticks(market.ticks("990010", DAY), 0, 200)
    async with writing(config):
        await send(config, ticks[:100])
        await until(lambda: stored(client)[0] == 100)
        queue = tick_queue.connect(config)
        await queue.delete(config.trade_stream, config.fill_stream)
        await queue.aclose()
        await send(config, ticks[100:])
        await until(lambda: stored(client)[0] == 200)


async def test_the_day_was_started_again(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """저장 프로그램을 켜 둔 채 시험 날을 다시 시작해도, 앞에서 저장했던 체결을 이미 있는 것으로 보지 않는다."""
    set_clock(9, 10)
    ticks = made_ticks(market.ticks("990010", DAY), 0, 100)
    async with writing(config):
        await send(config, ticks)
        await until(lambda: stored(client)[0] == 100)
        await until(lambda: is_acknowledged(config))
        client.command("TRUNCATE TABLE ticks_trade")
        queue = tick_queue.connect(config)
        await queue.delete(config.trade_stream, config.fill_stream)
        await until(lambda: queue.exists(config.trade_stream))  # 저장 프로그램이 비워진 것을 알아챘다
        await queue.aclose()
        await send(config, ticks)
        await until(lambda: stored(client)[0] == 100)


async def test_a_broken_message_does_not_stop_the_rest(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], caplog: pytest.LogCaptureFixture) -> None:
    set_clock(9, 10)
    ticks = made_ticks(market.ticks("990010", DAY), 0, 20)
    queue = tick_queue.connect(config)
    await send(config, ticks[:10])
    await queue.xadd(config.trade_stream, {"v": "9", "symbol": "990010"})
    await queue.xadd(config.fill_stream, {"kind": "trade", "gap_id": "x"})
    await queue.aclose()
    await send(config, ticks[10:])
    async with writing(config):
        await until(lambda: stored(client)[0] == 20)
        await until(lambda: is_acknowledged(config))
    assert "cannot read" in caplog.text


async def test_filled_trades_and_gaps_are_recorded(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 10)
    ticks = made_ticks(market.ticks("990010", DAY), 0, 30)
    gap = {"kind": "gap", "gap_id": "g1", "symbol": "990010", "from_cum": ticks[9].cum_volume, "to_cum": ticks[12].cum_volume, "from_ts": ticks[9].ts, "to_ts": ticks[12].ts, "missing_volume": ticks[10].volume + ticks[11].volume}
    await send(config, ticks[:10] + ticks[12:])
    await send_fills(config, [gap])
    async with writing(config):
        await until(lambda: client.query("SELECT state FROM tick_gaps FINAL").result_rows == [("open",)])
    # 저장 프로그램을 껐다 켠 뒤에 다 채워졌다
    filled = [tick._replace(value=None) for tick in ticks[10:12]]
    await send_fills(config, [tick_queue.trade_fill("g1", filled[0], False), tick_queue.trade_fill("g1", filled[1], True), {"kind": "done", "gap_id": "g1", "state": "filled"}])
    async with writing(config):
        await until(lambda: client.query("SELECT state FROM tick_gaps FINAL").result_rows == [("filled",)])
    rows = client.query("SELECT toString(source), order_estimated, value, raw FROM ticks_trade ORDER BY cum_volume").result_rows
    assert rows[10:12] == [("LS_BACKFILL", False, None, ""), ("LS_BACKFILL", True, None, "")]
    assert {row[0] for row in rows[:10] + rows[12:]} == {"LS"} and len(rows) == 30
    assert client.query("SELECT symbol, missing_volume FROM tick_gaps FINAL").result_rows == [("990010", gap["missing_volume"])]


def test_unknown_is_not_zero(config: Config, client: db.Client) -> None:
    tick = simple_ticks("990010", [clock.at(DAY, 10)])[0]._replace(value=None, change=None)
    TradeStore(config, client).store([tick], [])
    assert client.query("SELECT value, change FROM ticks_trade").result_rows == [(None, None)]


def test_each_day_is_counted_separately(config: Config, client: db.Client) -> None:
    """누적 거래량은 날마다 0부터라, 어제의 것과 같은 번호여도 새 체결이다."""
    store = TradeStore(config, client)
    for day in (date(2026, 12, 28), date(2026, 12, 29), DAY):
        store.store(simple_ticks("990010", [clock.at(day, 10) + i for i in range(5)]), [])
    store.store(simple_ticks("990010", [clock.at(DAY, 10) + i for i in range(5)]), [])
    assert stored(client)[:2] == (15, 15)


def test_what_is_stored_can_be_read_back(config: Config, client: db.Client, market: SampleMarket) -> None:
    """다시 켤 때 마지막 체결과 빠진 곳을 DB에서 되살린다."""
    ticks: list[Tick] = made_ticks(market.ticks("990030", DAY), 0, 400)
    kept = [tick for i, tick in enumerate(ticks) if i >= 3 and not 50 <= i < 60 and i != 200]
    TradeStore(config, client).store(kept, [])
    assert last_ticks(client, DAY) == {"990030": ticks[-1]}
    assert read_holes(client, DAY, ["990030"]) == [(None, ticks[3]), (ticks[49], ticks[60]), (ticks[199], ticks[201])]
    covered = read_coverage(client, DAY)["990030"]
    assert covered.holes() == [(0, ticks[3].before), (ticks[49].cum_volume, ticks[60].before), (ticks[199].cum_volume, ticks[201].before)]
    assert covered.last == ticks[-1].cum_volume


def test_only_one_writer_runs(config: Config) -> None:
    held = db_writer.lock(config)
    second = start_program("market_data.db_writer", config)
    output, _ = second.communicate(timeout=20)
    held.close()
    assert second.returncode == 1 and "refused" in output


def test_refuses_when_the_collector_stores(config: Config) -> None:
    with pytest.raises(SystemExit, match="refused"):
        DbWriter(replace(config, trade_store="collector"))
