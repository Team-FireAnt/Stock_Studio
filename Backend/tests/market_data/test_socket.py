"""/ws/market: 0.2초마다 묶어 보내고, 다시 연결하면 snapshot부터 보내고, 몰리거나 느린 화면이 있어도 멈추지 않는다(명세 3번, 9번)."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import socket
import time
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import replace
from datetime import date

import httpx
import numpy as np
import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from market_data import db, load_sample, sample_rows, server, tick_queue
from market_data.config import Config
from market_data.hub import TOO_MANY
from market_data.minute_bars import make_bars
from market_data.sample_market import BOOK, SampleMarket
from market_data.tick import Tick
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.documents import CONTRACT, SCREEN, assert_like, example
from tests.market_data.helpers import Proxy, Screen, screen, send, send_fills, serving, simple_ticks, until

CODES = [f"9900{i}0" for i in range(1, 10)] + ["990100"]
CODE, OTHER = CODES[:2]


@pytest.fixture(autouse=True)
def companies(client: db.Client, market: SampleMarket) -> None:
    load_sample.load_companies(client, market)


@contextlib.asynccontextmanager
async def site(config: Config, send_buffer: int = 0, **changes: object) -> AsyncIterator[tuple[str, server.Service]]:
    app = server.create_app(replace(config, **changes))  # type: ignore[arg-type]
    async with serving(app, send_buffer) as address:
        yield address, app.state.service


class Tape:
    """한 종목의 체결을 지금 시각으로 이어서 만든다."""

    def __init__(self, code: str) -> None:
        self.code = code
        self.cum = 0

    def next(self, count: int, at: float | None = None) -> list[Tick]:
        ticks = simple_ticks(self.code, [at if at is not None else clock.now()] * count, start=self.cum)
        self.cum += sum(tick.volume for tick in ticks)
        return ticks


def cums(ticks: Sequence[Tick]) -> list[int]:
    return [tick.cum_volume for tick in ticks]


async def test_what_a_new_screen_receives(config: Config, client: db.Client, set_clock: Callable[..., None], market: SampleMarket) -> None:
    set_clock(10)
    now = int(clock.now())
    books = np.zeros(1, BOOK)
    books["time"], books["ask_prices"], books["bid_prices"], books["ask_volumes"], books["bid_volumes"] = now, 10_100 + np.arange(10) * 10, 10_090 - np.arange(10) * 10, 5, 7
    db.insert_rows(client, "ticks_orderbook", sample_rows.BOOK_COLUMNS, sample_rows.book_rows(CODE, books))
    times = clock.at(DAY, 9) + np.arange(5) * 60.0
    for name in market.markets:
        db.insert_rows(client, "market_index", sample_rows.INDEX_COLUMNS, sample_rows.index_day_rows(market, name, DAY, times, np.zeros(5, int), np.zeros(5, int)))
    tape = Tape(CODE)
    old = tape.next(150)
    async with site(config) as (address, service):
        await send(config, old)
        await until(lambda: service.market.stocks[CODE].ticks == 150)
        async with screen(address) as view:
            hello = await view.wait("hello")
            assert view.messages[0][1] is hello
            assert_like(hello["state"], example(CONTRACT, "장 상태"))
            await view.watch(ticks=[CODE], quotes=[CODE, OTHER], orderbook=[CODE])
            snapshot = await view.wait("snapshot")
            assert (snapshot["code"], snapshot["cum_volume"], [row[4] for row in snapshot["rows"]]) == (CODE, old[-1].cum_volume, cums(old[-100:]))
            assert_like({name: snapshot[name] for name in ("columns", "rows")}, example(SCREEN, "틱"))
            quotes = await view.wait("quotes")
            assert quotes["columns"] == ["code", "price", "change_pct", "volume", "value", "t"]
            assert [row[0] for row in quotes["rows"]] == [CODE, OTHER] and quotes["rows"][1][1:] == [None, None, 0, 0, None]
            book = await view.wait("orderbook")
            assert book["t"] == now and book["asks"][0] == [10_100, 5]
            assert_like({name: value for name, value in book.items() if name != "type"}, example(SCREEN, "호가"))
            indices = await view.wait("indices")
            assert_like(indices["indices"], [example(SCREEN, "지수")])
            alive = await view.wait("alive", 2)
            assert abs(alive["t"] - clock.now()) < 2


async def test_trades_come_every_fifth_of_a_second(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    tapes = [Tape(CODE), Tape(OTHER)]
    sent: list[Tick] = []
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(ticks=[CODE, OTHER])
        await view.wait("snapshot", 2)
        for _ in range(100):
            ticks = [tick for tape in tapes for tick in tape.next(2)]
            sent += ticks
            await send(config, ticks)
            await asyncio.sleep(0.02)
        await until(lambda: sum(len(message["rows"]) for message in view.of("ticks")) == len(sent), 3, "every trade")
        moments = [moment for moment, message in view.messages if message["type"] == "ticks"]
        assert_like({name: value for name, value in view.of("ticks")[0].items() if name != "type"}, example(SCREEN, "틱"))
    gaps = [b - a for a, b in itertools.pairwise(moments)]
    assert 0.15 < sorted(gaps)[len(gaps) // 2] < 0.25
    for code in (CODE, OTHER):  # 빠진 것도, 두 번 온 것도, 뒤바뀐 것도 없다
        assert [row[4] for message in view.of("ticks") for row in message["rows"] if row[0] == code] == cums([tick for tick in sent if tick.symbol == code])


async def test_only_watched_stocks_are_sent(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    tapes = {code: Tape(code) for code in (CODE, OTHER)}
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(ticks=[CODE])
        await view.wait("snapshot")
        await send(config, tapes[CODE].next(3) + tapes[OTHER].next(3))
        await view.wait("ticks")
        await view.watch(ticks=[OTHER])  # 통째로 바뀐다
        assert (await view.wait("snapshot", 2))["code"] == OTHER
        await send(config, tapes[CODE].next(3) + tapes[OTHER].next(3))
        await view.wait("ticks", 2)
        await asyncio.sleep(0.4)
        assert [{row[0] for row in message["rows"]} for message in view.of("ticks")] == [{CODE}, {OTHER}]


async def test_reconnecting_starts_with_a_snapshot(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    tape = Tape(CODE)
    async with site(config) as (address, _):
        async with screen(address) as view:
            await view.watch(ticks=[CODE])
            await view.wait("snapshot")
            await send(config, tape.next(10))
            await view.wait("ticks")
        missed = tape.next(20)
        await send(config, missed)
        async with screen(address) as view:
            await view.watch(ticks=[CODE])
            await view.wait("snapshot")
            following = tape.next(5)
            await send(config, following)
            await view.wait("ticks")
            await asyncio.sleep(0.3)
            assert [message["type"] for _, message in view.messages if message["type"] in ("snapshot", "ticks", "fill")][0] == "snapshot"
            assert view.cums == list(range(10, tape.cum + 1, 10))  # 끊긴 동안의 것까지 하나씩 이어진다


async def test_joining_in_the_middle_of_a_flow(config: Config, set_clock: Callable[..., None]) -> None:
    """snapshot과 다음 묶음 사이에 체결이 겹치거나 빠지지 않는다."""
    set_clock(10)
    tape = Tape(CODE)
    async with site(config) as (address, _), contextlib.AsyncExitStack() as views:

        async def flow() -> None:
            while True:
                await send(config, tape.next(3))
                await asyncio.sleep(0.005)

        flowing = asyncio.create_task(flow())
        found: list[Screen] = []
        for _ in range(8):
            view = await views.enter_async_context(screen(address))
            await asyncio.sleep(0.07)
            await view.watch(ticks=[CODE])
            found.append(view)
        await asyncio.sleep(0.8)
        flowing.cancel()
        await asyncio.gather(flowing, return_exceptions=True)
        for view in found:
            await until(lambda view=view: view.cums and view.cums[-1] >= tape.cum - 30)
            assert view.cums == list(range(view.cums[0], view.cums[-1] + 1, 10))


async def test_more_than_300_becomes_a_snapshot(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    tape, other = Tape(CODE), Tape(OTHER)
    async with site(config, batch_seconds=0.5) as (address, _), screen(address) as view:
        await view.watch(ticks=[CODE, OTHER])
        await view.wait("snapshot", 2)
        await asyncio.sleep(0.1)
        await send(config, tape.next(301) + other.next(300))
        snapshot = await view.wait("snapshot", 3)
        assert snapshot["code"] == CODE and len(snapshot["rows"]) == 100 and snapshot["cum_volume"] == tape.cum
        ticks = await view.wait("ticks")
        assert {row[0] for row in ticks["rows"]} == {OTHER} and len(ticks["rows"]) == 300  # 300건까지는 그대로 보낸다
        await send(config, tape.next(5))
        await view.wait("ticks", 2)
        assert [row[4] for row in view.of("ticks")[1]["rows"]] == list(range(tape.cum - 40, tape.cum + 1, 10))


async def test_fourteen_thousand_trades_in_a_second(config: Config, set_clock: Callable[..., None]) -> None:
    """실제로 있었던 만큼(한 종목 1초에 14,315건) 몰려도 다른 종목과 alive가 늦지 않는다."""
    set_clock(10)
    tape, other = Tape(CODE), Tape(OTHER)
    loop = asyncio.get_running_loop()
    async with site(config) as (address, service), screen(address) as view, screen(address) as calm, httpx.AsyncClient(base_url=f"http://{address}") as http:
        await view.watch(ticks=[CODE])
        await calm.watch(ticks=[OTHER])
        await view.wait("snapshot")
        await calm.wait("snapshot")
        burst = tape.next(14_315)
        started = loop.time()

        async def flow() -> None:
            for i in range(0, len(burst), 700):
                await send(config, burst[i : i + 700])

        async def steady() -> None:
            for _ in range(40):
                await send(config, other.next(1))
                await asyncio.sleep(0.05)

        await asyncio.gather(flow(), steady())
        await until(lambda: view.cums and view.cums[-1] == tape.cum, 5, "the end of the burst")
        await until(lambda: calm.cums and calm.cums[-1] == other.cum, 2)
        assert loop.time() - started < 6
        beats = [moment for moment, message in calm.messages if message["type"] == "alive"]
        assert max(b - a for a, b in itertools.pairwise(beats)) < 1.6
        assert calm.cums == list(range(10, other.cum + 1, 10))
        assert sum(len(message["rows"]) for message in view.of("ticks", "snapshot")) < 10_000  # 다 보내지 않고 건너뛴다
        [*_, bar] = (await http.get("/api/bars", params={"code": CODE, "interval": "1d"})).json()["rows"]
        assert bar[5] == tape.cum == service.market.stocks[CODE].cum_volume


async def test_a_slow_screen_is_skipped_ahead(config: Config, set_clock: Callable[..., None]) -> None:
    """받지 않는 화면에 1,000건 넘게 밀리면 버리고 snapshot을 보낸다. 다른 화면은 하나도 놓치지 않는다."""
    set_clock(10)
    tapes = [Tape(code) for code in CODES]
    narrow = socket.socket()
    narrow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4_096)
    narrow.setblocking(False)
    async with site(config, send_buffer=8_192) as (address, service), screen(address) as view:
        host, port = address.split(":")
        await asyncio.get_running_loop().sock_connect(narrow, (host, int(port)))
        async with connect(f"ws://{address}/ws/market", sock=narrow, max_queue=1, compression=None, max_size=None, close_timeout=0.2) as slow:
            await slow.send(json.dumps({"type": "watch", "ticks": CODES}))
            await view.watch(ticks=CODES)
            await view.wait("snapshot", len(CODES))
            [client] = [client for client in service.hub.clients if client.socket.client.port == narrow.getsockname()[1]]  # type: ignore[union-attr]
            most = 0
            for _ in range(200):
                await send(config, [tick for tape in tapes for tick in tape.next(25)])
                await asyncio.sleep(0.01)
                most = max(most, client.waiting_ticks)
                if client.dropped > 3_000:
                    break
            assert client.dropped > 1_000
            assert most <= config.slow_max_ticks + 300 * len(CODES)  # 아무리 느려도 메모리에 이보다 더 쌓이지 않는다
            await until(lambda: sum(len(message["rows"]) for message in view.of("ticks")) == sum(tape.cum for tape in tapes) // 10, 5, "every trade")
            assert not any(message["cum_volume"] for message in view.of("snapshot"))  # 제때 받는 화면은 건너뛰지 않았다

            last: dict[str, int] = {}  # 다시 받기 시작하면 snapshot부터 이어진다
            jumped = False
            async with asyncio.timeout(10):
                while last != {tape.code: tape.cum for tape in tapes}:
                    message = json.loads(await slow.recv())
                    if message["type"] == "snapshot":
                        jumped = jumped or message["cum_volume"] > last.get(message["code"], 0) + 1_000
                        last[message["code"]] = message["cum_volume"]
                    elif message["type"] == "ticks":
                        for row in message["rows"]:
                            assert row[4] == last[row[0]] + 10  # snapshot 없이 건너뛰지 않는다
                            last[row[0]] = row[4]
            assert jumped


async def test_a_screen_that_never_reads_is_closed(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)

    class Stuck:
        """보내면 영영 끝나지 않는 연결."""

        def __init__(self) -> None:
            self.closed = asyncio.Event()

        async def accept(self) -> None: ...

        async def send_text(self, _: str) -> None:
            await asyncio.Event().wait()

        async def receive_json(self) -> None:
            await asyncio.Event().wait()

    async with site(config, slow_close_seconds=0.3) as (_, service):
        serving_one = asyncio.create_task(service.hub.serve(Stuck(), "someone", 10))  # type: ignore[arg-type]
        await until(lambda: service.hub.clients)
        await asyncio.wait_for(serving_one, 5)
        assert not service.hub.clients and not service.hub.people


async def test_finished_and_corrected_bars(config: Config, set_clock: Callable[..., None]) -> None:
    """1분이 끝나고 2초 뒤에 봉을 확정해 보낸다. 늦게 채운 체결이 오면 고친 봉을 다시 보낸다."""
    set_clock(9, 30, 58)
    tape = Tape(CODE)
    first = tape.next(5)
    hidden = tape.next(2)
    last = tape.next(3)
    end = clock.at(DAY, 9, 31)
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(ticks=[CODE])
        await view.wait("snapshot")
        await send(config, first + last)
        message = await view.wait("bars", seconds=8)
        assert end + 2 <= clock.now() < end + 3
        assert (message["code"], message["interval"], message["cum_volume"]) == (CODE, "1m", tape.cum)
        shape = {name: value for name, value in example(SCREEN, "봉").items() if name != "more"}
        assert_like({name: value for name, value in message.items() if name not in ("type", "gaps")}, shape, frozenset({"rows"}))
        [bar] = message["rows"]
        assert bar[0] == end and bar[5] == tape.cum
        assert message["gaps"] == [end]
        await send_fills(config, [tick_queue.trade_fill("g", tick, False) for tick in hidden])
        fill = await view.wait("fill")
        assert [row[4] for row in fill["rows"]] == cums(hidden)
        corrected = await view.wait("bars", 2)
        assert corrected["gaps"] == []
        [fixed] = corrected["rows"]
        whole = make_bars(*(np.array([getattr(tick, name) for tick in first + hidden + last]) for name in ("ts", "price", "volume", "cum_volume")), None)[0]
        assert (fixed[0], fixed[1], fixed[2], fixed[3], fixed[4], fixed[5], fixed[6]) == tuple(int(whole[name]) for name in ("bar_close_time", "open", "high", "low", "close", "volume", "traded_value"))
        assert fixed != bar


async def test_a_gap_between_two_minutes_belongs_to_both(config: Config, set_clock: Callable[..., None]) -> None:
    """빠진 체결이 어느 분의 것인지는 채워진 뒤에야 안다. 앞 봉의 값이 그대로여도, 이제 온전하다고 다시 알린다."""
    set_clock(9, 30, 58)
    tape = Tape(CODE)
    end = clock.at(DAY, 9, 31)
    before = tape.next(3)
    hidden = tape.next(2, at=end)
    after = tape.next(2, at=end + 1)
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(ticks=[CODE])
        await view.wait("snapshot")
        await send(config, before)
        await until(lambda: clock.now() > end + 1, 5)
        await send(config, after)
        first = await view.wait("bars", seconds=5)
        assert (first["gaps"], first["cum_volume"]) == ([end], before[-1].cum_volume)
        await send_fills(config, [tick_queue.trade_fill("g", tick, False) for tick in hidden])
        again = await view.wait("bars", 2)
        assert again["gaps"] == [] and again["rows"] == first["rows"]


async def test_a_second_server_shows_the_same(config: Config, set_clock: Callable[..., None]) -> None:
    """장중에 서버를 하나 더 켜도 두 화면에 같은 체결과 봉이 나온다(명세 4번 "미리 시험하기"). 큐를 따로 읽으므로 서로를 모른다."""
    set_clock(9, 30, 55)
    tape = Tape(CODE)
    end = clock.at(DAY, 9, 31)
    async with site(config) as (one, _), screen(one) as first:
        await first.watch(ticks=[CODE])
        await first.wait("snapshot")
        await send(config, tape.next(20))
        await first.wait("ticks")
        async with site(config) as (two, _), screen(two) as second:
            await second.watch(ticks=[CODE])
            await until(lambda: second.cums == first.cums, what="the second server to read the queue")
            await send(config, tape.next(10))
            hidden = tape.next(3)
            await send(config, tape.next(10))
            for view in (first, second):
                assert (await view.wait("bars", seconds=10))["gaps"] == [end]
            await send_fills(config, [tick_queue.trade_fill("g", tick, False) for tick in hidden])
            for view in (first, second):
                assert (await view.wait("bars", 2))["gaps"] == []
            assert first.cums == second.cums and len(first.cums) == 40
            assert first.of("bars") == second.of("bars") and first.of("fill") == second.of("fill")
            async with httpx.AsyncClient() as http:
                answers = [(await http.get(f"http://{address}/api/bars", params={"code": CODE, "interval": "1m"})).json() for address in (one, two)]
            assert answers[0] == answers[1] and answers[0]["cum_volume"] == tape.cum


async def test_quotes_come_every_second_for_changed_stocks(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    tape = Tape(CODE)
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(quotes=[CODE, OTHER])
        await view.wait("quotes")
        started = time.monotonic()
        for _ in range(45):
            await send(config, tape.next(1))
            await asyncio.sleep(0.05)
        await asyncio.sleep(1.1)
        later = view.of("quotes")[1:]
        elapsed = time.monotonic() - started  # 바쁜 컴퓨터에서는 45번 보내는 데 더 걸린다
        assert elapsed - 1.5 <= len(later) <= elapsed + 1
        assert all([row[0] for row in message["rows"]] == [CODE] for message in later)
        assert later[-1]["rows"][0][3] == tape.cum
        assert view.of("ticks", "snapshot") == []  # 틱을 보겠다고 하지 않았다


async def test_orderbooks_come_every_fifth_of_a_second(config: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    set_clock(10)

    def store(price: int) -> None:
        books = np.zeros(1, BOOK)
        books["time"], books["ask_prices"], books["bid_prices"], books["ask_volumes"], books["bid_volumes"] = clock.now(), price, price - 10, 1, 1
        db.insert_rows(client, "ticks_orderbook", sample_rows.BOOK_COLUMNS, sample_rows.book_rows(CODE, books))

    store(10_000)
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(orderbook=[CODE])
        await view.wait("orderbook")
        await asyncio.sleep(1)
        store(20_000)
        await until(lambda: view.of("orderbook")[-1]["asks"][0][0] == 20_000, 1.0, "the new orderbook")
        moments = [moment for moment, message in view.messages if message["type"] == "orderbook"]
        assert len(moments) >= 5 and 0.15 < (moments[-1] - moments[0]) / (len(moments) - 1) < 0.3


async def test_mistakes_do_not_end_the_connection(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    tape = Tape(CODE)
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(ticks=[CODE])
        await view.wait("snapshot")
        wrong = ["{", "[]", '{"type": "buy"}', json.dumps({"type": "watch", "ticks": "990010"}), json.dumps({"type": "watch", "ticks": [f"{i:06d}" for i in range(21)]}),
                 json.dumps({"type": "watch", "quotes": [f"{i:06d}" for i in range(201)]}), json.dumps({"type": "watch", "orderbook": [f"{i:06d}" for i in range(21)]})]  # fmt: skip
        for i, text in enumerate(wrong, start=1):
            await view.socket.send(text)
            assert (await view.wait("error", i))["message"]
        await send(config, tape.next(3))  # 보던 종목은 그대로다
        await view.wait("ticks")


async def test_an_unknown_code_does_not_stop_the_others(config: Config, set_clock: Callable[..., None]) -> None:
    """관심 종목에 상장폐지된 종목이 섞여 있어도 나머지는 움직인다."""
    set_clock(10)
    tape = Tape(CODE)
    async with site(config) as (address, _), screen(address) as view:
        await view.watch(ticks=["000000", CODE], quotes=[CODE, "000000"])
        assert "000000" in (await view.wait("error"))["message"]
        await view.wait("snapshot")
        await send(config, tape.next(3))
        await view.wait("ticks")
        assert [row[0] for message in view.of("quotes") for row in message["rows"]].count("000000") == 0


async def test_a_big_batch_is_not_a_slow_screen(config: Config, set_clock: Callable[..., None]) -> None:
    """여러 종목을 보면 한 묶음이 1,000건을 넘을 수 있다. 제때 받는 화면은 밀린 것이 아니다."""
    set_clock(10)
    tapes = [Tape(code) for code in CODES]
    async with site(config, batch_seconds=0.5) as (address, service), screen(address) as view:
        await view.watch(ticks=CODES)
        await view.wait("snapshot", len(CODES))
        for turn in range(1, 4):
            await send(config, [tick for tape in tapes for tick in tape.next(200)])
            await until(lambda turn=turn: sum(len(message["rows"]) for message in view.of("ticks")) == 2_000 * turn, 3)
        assert len(view.of("snapshot")) == len(CODES)
        assert [client.dropped for client in service.hub.clients] == [0]


async def test_one_person_cannot_take_every_seat(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    me, you = {"Cookie": "ss_session=me"}, {"Cookie": "ss_session=you"}
    async with site(config, max_connections_per_person=2, max_connections=4) as (address, service), contextlib.AsyncExitStack() as views:

        async def enter(headers: dict[str, str]) -> Screen:
            return await views.enter_async_context(screen(address, headers))

        async def is_refused(headers: dict[str, str]) -> bool:
            async with connect(f"ws://{address}/ws/market", additional_headers=headers) as extra:
                message = json.loads(await extra.recv())
                if message["type"] == "hello":
                    return False
                assert message["type"] == "error" and message["message"]
                with pytest.raises(ConnectionClosed):
                    await extra.recv()
                return extra.close_code == TOO_MANY

        first = await enter(me)
        second = await enter(me)
        await second.wait("hello")
        assert await is_refused(me)
        assert not await is_refused(you)
        await until(lambda: len(service.hub.clients) == 2)
        await first.wait("alive", 2)  # 쓰던 연결은 끊지 않는다
        await enter(you)
        await enter({"X-Forwarded-For": "203.0.113.5"})
        await until(lambda: len(service.hub.clients) == 4)
        assert await is_refused({"Cookie": "ss_session=third"})  # 서버 전체의 한도
        await first.socket.close()
        await until(lambda: len(service.hub.clients) == 3)
        assert not await is_refused(me)


async def test_the_session_changes(config: Config, set_clock: Callable[..., None]) -> None:
    set_clock(8, 59, 58.5)
    async with site(config) as (address, _), screen(address) as view:
        assert (await view.wait("hello"))["state"]["session"] == "pre"
        message = await view.wait("market", seconds=5)
        assert message["state"]["session"] == "regular" and clock.at(DAY, 9) <= clock.now() < clock.at(DAY, 9) + 2


async def test_a_new_day_starts_empty(config: Config, set_clock: Callable[..., None]) -> None:
    """누적 거래량이 0부터 다시 시작하므로, 어제 것을 비우지 않으면 새 체결을 모두 지나간 것으로 본다."""
    set_clock(19, 59)
    tape = Tape(CODE)
    monday = date(2027, 1, 4)
    async with site(config) as (address, service), screen(address) as view:
        await view.watch(ticks=[CODE], quotes=[CODE])
        await view.wait("snapshot")
        await send(config, tape.next(50))
        await view.wait("ticks")
        set_clock(7, 59, 58.5, day=monday)
        await asyncio.sleep(0.5)
        assert service.market.day == DAY  # 08:00 전에는 앞 거래일을 보여 준다
        await until(lambda: view.of("market") and view.of("market")[-1]["state"]["day"] == monday.isoformat(), 6)
        assert clock.now() >= clock.at(monday, 8) and view.of("market")[-1]["state"]["session"] == "pre"
        assert (await view.wait("snapshot", 2))["cum_volume"] == 0
        await send(config, Tape(CODE).next(2))
        await until(lambda: view.cums == [10, 20])


async def test_a_new_day_starts_even_if_the_database_is_down(config: Config, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    """08:00에 ClickHouse가 멈춰 있어도 큐로 온 체결은 화면에 나오고, 살아나면 지난 시세도 다시 읽는다."""
    monkeypatch.setattr(server, "REFRESH_SECONDS", 0.1)
    set_clock(19, 59)
    monday = date(2027, 1, 4)
    proxy = Proxy(config.clickhouse_port)
    await proxy.start()
    try:
        async with site(config, clickhouse_port=proxy.port) as (address, service), screen(address) as view:
            await view.watch(ticks=[CODE])
            await view.wait("snapshot")
            await send(config, Tape(CODE).next(30))
            await view.wait("ticks")
            await proxy.stop()
            set_clock(8, 0, 1, day=monday)
            [first, second] = Tape(CODE).next(2)
            await send(config, [first, second])
            await until(lambda: view.cums == [10, 20], 15)
            assert service.market.day == monday and service.market.stocks[CODE].prev_close == first.price - first.change
            await proxy.start()
            await until(lambda: service.history.day == monday, 15)
            async with httpx.AsyncClient(base_url=f"http://{address}") as web:
                assert [row[0] for row in (await web.get("/api/bars", params={"code": CODE, "interval": "1d"})).json()["rows"]] == [clock.at(monday, 20)]
    finally:
        await proxy.stop()


async def test_catching_up_after_falling_behind(config: Config, set_clock: Callable[..., None]) -> None:
    """10초 넘게 밀린 체결은 봉만 계산하고 화면에는 보내지 않는다. 다 따라잡으면 최근 것만 새로 보낸다."""
    set_clock(10)
    tape = Tape(CODE)
    async with site(config) as (address, service), screen(address) as view:
        await view.watch(ticks=[CODE])
        await view.wait("snapshot")
        queue = tick_queue.connect(config)
        begin = int((clock.now() - clock.offset_seconds() - 60) * 1_000)
        async with queue.pipeline(transaction=False) as pipeline:
            for i, tick in enumerate(tape.next(2_500)):
                pipeline.xadd(config.trade_stream, tick_queue.to_fields(tick), id=f"{begin + i}-0")
            await pipeline.execute()
        await queue.aclose()
        await until(lambda: service.market.stocks[CODE].ticks == 2_500)
        await send(config, tape.next(3))
        await until(lambda: view.cums and view.cums[-1] == tape.cum)
        assert sum(len(message["rows"]) for message in view.of("ticks")) <= 3
        assert view.cums[-1] - view.cums[0] < 1_200
        assert service.market.stocks[CODE].bars.volume == tape.cum
