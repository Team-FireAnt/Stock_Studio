import asyncio
import threading
from datetime import datetime, timedelta

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from live import QUICK_READ_DELAY, READ_DELAY, SEOUL, Live, next_read_time
from replay import create_app


class Market:
    """시계를 손으로 돌리는 가짜 서버. 끝난 봉만 준다."""

    def __init__(self):
        self.time = datetime(2026, 12, 28, 9, 0, 5, 500000, SEOUL)
        self.volumes = {"000660": {}, "042700": {}}  # 종목 -> 봉이 시작한 시각 -> 거래량
        self.reads = []
        self.finished_reads = []
        self.forming_reads = []
        self.quotes = []  # (저장된 시각, 종목, 매도 1호가 잔량)
        self.is_broken = False

    def now(self):
        return self.time

    def trade(self, minute, volume, code="000660"):
        self.volumes[code][datetime.fromisoformat(f"{self.time.date()}T{minute}:00+09:00")] = volume

    def load(self, day, codes):
        self.reads.append(codes)
        if self.is_broken:
            raise RuntimeError("ClickHouse 조회 실패")
        return [{"code": code, "time": opened.isoformat(), "volume": volume, "prev_close": 100}
                for code in codes for opened, volume in sorted(self.volumes[code].items())
                if opened.date() == day and opened + timedelta(minutes=1, seconds=5) <= self.time]

    def load_finished(self, opened, codes):
        self.finished_reads.append((opened.strftime("%H:%M"), codes))
        return [{"code": code, "time": opened.isoformat(), "volume": self.volumes[code][opened]}
                for code in codes if opened in self.volumes[code]]

    def load_forming(self, since, codes):
        self.forming_reads.append((since.strftime("%H:%M"), codes))
        return [{"code": code, "time": opened.isoformat(), "volume": volume}
                for code in codes for opened, volume in sorted(self.volumes[code].items()) if opened >= since]

    def quote(self, volume, code="000660"):
        self.quotes.append((self.time, code, volume))

    def load_orderbooks(self, since, codes):
        latest = {code: {"code": code, "time": at.isoformat(timespec="seconds"), "asks": [[100, volume]]}
                  for at, code, volume in self.quotes if at >= since and code in codes}
        return list(latest.values())


def take_all(mailbox):
    """(말의 종류, [(시각, 거래량), ...])"""
    received = []
    while not mailbox.empty():
        message = mailbox.get_nowait()
        candles = message.get("candles") or ([message["candle"]] if "candle" in message else [])
        received.append((message["type"], [(candle["time"][11:16], candle["volume"]) for candle in candles]))
    return received


@pytest.fixture
def market():
    return Market()


@pytest.fixture
def live(market):
    return Live(market.load, market.load_finished, market.load_forming, market.load_orderbooks, market.now)


@pytest.mark.parametrize("now, delay, expected", [
    ("09:00:00.0", READ_DELAY, "09:00:05.5"), ("09:00:05.5", READ_DELAY, "09:01:05.5"),
    ("09:00:59.9", READ_DELAY, "09:01:05.5"), ("23:59:30.0", READ_DELAY, "00:00:05.5"),
    ("09:00:01.9", QUICK_READ_DELAY, "09:00:02.0"), ("09:00:02.0", QUICK_READ_DELAY, "09:01:02.0")])
def test_reads_once_a_minute_after_late_trades_arrive(now, delay, expected):
    moment = datetime.fromisoformat(f"2026-12-28T{now}+09:00")
    assert next_read_time(moment, delay).strftime("%H:%M:%S.%f")[:10] == expected


def test_earlier_candles_first_then_each_new_one(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:59", 10)
        market.trade("09:00", 20)
        await live.watch(mailbox, {"000660"})
        assert take_all(mailbox) == [("history", [("08:59", 10)])]
        market.time += timedelta(minutes=1)
        await live.update()
        assert take_all(mailbox) == [("candle", [("09:00", 20)])]
        market.time += timedelta(minutes=1)  # 거래가 없던 1분은 아무것도 오지 않는다
        await live.update()
        assert take_all(mailbox) == []
    asyncio.run(scenario())


def test_late_trade_sends_only_the_corrected_candle(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:58", 10)
        market.trade("08:59", 20)
        await live.watch(mailbox, {"000660"})
        take_all(mailbox)
        market.trade("08:58", 15)
        await live.update()
        assert take_all(mailbox) == [("candle", [("08:58", 15)])]
    asyncio.run(scenario())


def test_just_finished_candle_comes_first_and_is_corrected_later(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:59", 10)
        await live.watch(mailbox, {"000660", "042700"})
        take_all(mailbox)
        market.trade("09:00", 20)
        market.trade("09:00", 1, "042700")
        market.time = datetime(2026, 12, 28, 9, 1, 2, tzinfo=SEOUL)
        market.trade("09:01", 3)
        await live.update_just_finished()
        assert market.finished_reads == [("09:00", ["000660"])]
        message = mailbox.get_nowait()
        assert (message["type"], message["candle"]["volume"], message["candle"]["prev_close"]) == ("candle", 20, 100)
        assert take_all(mailbox) == []
        market.time += timedelta(seconds=3.5)
        await live.update()  # 값이 같으면 다시 보내지 않는다. 전날 종가를 모르던 042700은 이때 처음 나간다
        assert take_all(mailbox) == [("candle", [("09:00", 1)])]
        market.trade("09:00", 25)
        await live.update()
        assert take_all(mailbox) == [("candle", [("09:00", 25)])]
        live.leave(mailbox)
        await live.update_just_finished()
        assert len(market.finished_reads) == 1
    asyncio.run(scenario())


def test_slow_quick_read_does_not_undo_the_full_read(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:59", 10)
        await live.watch(mailbox, {"000660"})
        take_all(mailbox)
        market.trade("09:00", 1)
        started, may_finish = asyncio.Event(), threading.Event()
        loop, load_finished = asyncio.get_running_loop(), market.load_finished

        def load_slowly(opened, codes):
            candles = load_finished(opened, codes)
            loop.call_soon_threadsafe(started.set)
            may_finish.wait(5)
            return candles

        live.load_finished = load_slowly
        market.time = datetime(2026, 12, 28, 9, 1, 2, tzinfo=SEOUL)
        reading = asyncio.create_task(live.update_just_finished())
        await started.wait()
        market.trade("09:00", 2)
        market.time += timedelta(seconds=3.5)
        await live.update()
        may_finish.set()
        await reading
        assert take_all(mailbox) == [("candle", [("09:00", 2)])]
    asyncio.run(scenario())


def test_many_viewers_share_one_read_and_get_only_their_stocks(market, live):
    async def scenario():
        first, second, third = asyncio.Queue(), asyncio.Queue(), asyncio.Queue()
        await live.watch(first, {"000660"})
        await live.watch(second, {"000660", "042700"})
        await live.watch(third, {"000660"})
        assert market.reads == [["000660"], ["042700"]]
        for mailbox in (first, second, third):
            take_all(mailbox)
        market.reads.clear()
        market.trade("09:00", 1)
        market.trade("09:00", 2, "042700")
        market.time += timedelta(minutes=1)
        await live.update()
        assert market.reads == [["000660", "042700"]]
        assert take_all(first) == take_all(third) == [("candle", [("09:00", 1)])]
        assert take_all(second) == [("candle", [("09:00", 1)]), ("candle", [("09:00", 2)])]
    asyncio.run(scenario())


def test_coming_back_gives_everything_missed(market, live):
    async def scenario():
        await live.watch(before := asyncio.Queue(), {"000660"})
        live.leave(before)
        market.trade("09:00", 1)
        market.trade("09:01", 2)
        market.time += timedelta(minutes=2)
        await live.watch(after := asyncio.Queue(), {"000660"})
        assert take_all(after) == [("history", [("09:00", 1), ("09:01", 2)])]
    asyncio.run(scenario())


def test_unwatched_stocks_are_not_read(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        await live.watch(mailbox, {"000660"})
        await live.watch(mailbox, {"042700"})
        market.reads.clear()
        await live.update()
        live.leave(mailbox)
        await live.update()
        assert market.reads == [["042700"]]
    asyncio.run(scenario())


def test_new_day_starts_an_empty_chart(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:59", 10)
        await live.watch(mailbox, {"000660"})
        take_all(mailbox)
        market.time += timedelta(days=1)
        await live.update()
        assert take_all(mailbox) == [("history", [])]
        market.trade("08:59", 30)
        await live.update()
        assert take_all(mailbox) == [("candle", [("08:59", 30)])]
    asyncio.run(scenario())


def test_forming_candle_moves_until_the_finished_one_comes(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:59", 10)
        await live.watch(mailbox, {"000660"})
        take_all(mailbox)
        market.trade("09:00", 1)
        await live.update_forming()
        assert mailbox.get_nowait()["candle"]["prev_close"] == 100
        assert mailbox.empty()
        market.time += timedelta(seconds=57)  # 09:01:02. 늦게 온 체결까지 움직이는 봉에 들어간다
        market.trade("09:00", 5)
        market.trade("09:01", 7)
        await live.update_forming()
        assert take_all(mailbox) == [("forming", [("09:00", 5)]), ("forming", [("09:01", 7)])]
        market.time += timedelta(seconds=4)
        await live.update()
        await live.update_forming()
        assert take_all(mailbox) == [("candle", [("09:00", 5)]), ("forming", [("09:01", 7)])]
    asyncio.run(scenario())


def test_finished_candle_is_not_undone_by_a_slow_forming_read(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        await live.watch(mailbox, {"000660"})
        market.trade("09:00", 1)
        started, may_finish = asyncio.Event(), threading.Event()
        loop, load_forming = asyncio.get_running_loop(), market.load_forming

        def load_slowly(since, codes):
            candles = load_forming(since, codes)
            loop.call_soon_threadsafe(started.set)
            may_finish.wait(5)
            return candles

        live.load_forming = load_slowly
        market.time += timedelta(seconds=59)
        reading = asyncio.create_task(live.update_forming())
        await started.wait()
        market.trade("09:00", 2)
        market.time += timedelta(seconds=1)
        await live.update()
        may_finish.set()
        await reading
        assert take_all(mailbox) == [("history", []), ("candle", [("09:00", 2)]), ("forming", [("09:00", 2)])]
    asyncio.run(scenario())


def test_newcomer_gets_the_forming_candle_too(market, live):
    async def scenario():
        market.trade("09:00", 1)
        await live.watch(first := asyncio.Queue(), {"000660"})
        await live.update_forming()
        await live.watch(second := asyncio.Queue(), {"000660"})
        await live.update_forming()
        assert take_all(first)[-1] == ("forming", [("09:00", 1)])
        assert take_all(second) == [("history", []), ("forming", [("09:00", 1)])]
        live.leave(first)
        live.leave(second)
        market.forming_reads.clear()
        await live.update_forming()
        assert market.forming_reads == []
    asyncio.run(scenario())


def test_failed_read_is_made_up_next_minute(market, live, monkeypatch):
    async def scenario():
        mailbox = asyncio.Queue()
        await live.watch(mailbox, {"000660"})
        take_all(mailbox)
        market.trade("09:00", 1)

        async def pass_a_minute(_):
            await real_sleep(0)
            market.time += timedelta(minutes=1)
            market.is_broken = market.time.minute == 1

        real_sleep = asyncio.sleep
        monkeypatch.setattr("live.asyncio.sleep", pass_a_minute)
        reading = asyncio.create_task(live._run_finished())
        assert (await mailbox.get())["type"] == "error"
        assert (await mailbox.get())["candle"]["volume"] == 1
        reading.cancel()
    asyncio.run(scenario())


def test_socket(market, live):
    market.trade("08:59", 10)
    with TestClient(create_app(market.load, live)) as client, client.websocket_connect("/live") as socket:
        for wrong in ({"type": "watch", "codes": []}, {"type": "watch", "codes": ["660"]}, {"type": "start"}):
            socket.send_json(wrong)
            assert socket.receive_json()["type"] == "error"
        market.is_broken = True
        socket.send_json({"type": "watch", "codes": ["000660"]})
        assert socket.receive_json()["type"] == "error"
        market.is_broken = False
        socket.send_json({"type": "watch", "codes": ["000660"]})
        assert [candle["volume"] for candle in socket.receive_json()["candles"]] == [10]


def test_samples_have_no_live_candles(market):
    with TestClient(create_app(market.load)).websocket_connect("/live") as socket:
        assert socket.receive_json()["type"] == "error"


@pytest.mark.parametrize("path", ["/live", "/replay"])
def test_only_the_right_key_gets_in(market, live, path):
    client = TestClient(create_app(market.load, live, key="right"))
    for wrong in ("", "?key=", "?key=wrong", "?key=틀림"):
        with client.websocket_connect(path + wrong) as socket:
            assert socket.receive_json()["type"] == "error"
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()
    with client.websocket_connect(path + "?key=right") as socket:
        socket.send_json({"type": "no such command"})
        assert "열쇠" not in socket.receive_json()["message"]


def take_books(mailbox):
    """[(봉의 시각, 봉의 거래량, 매도 1호가 잔량), ...]"""
    received = []
    while not mailbox.empty():
        if (message := mailbox.get_nowait())["type"] == "forming":
            candle, book = message["candle"], message["book"]
            received.append((candle["time"][11:16], candle["volume"], book and book["asks"][0][1]))
    return received


def test_candle_and_book_come_every_second_even_without_changes(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("09:00", 1)
        await live.watch(mailbox, {"000660"})
        await live.update_forming()
        market.quote(10)
        await live.update_forming()
        await live.update_forming()
        market.trade("09:00", 2)
        market.quote(11)
        await live.update_forming()
        assert take_books(mailbox) == [("09:00", 1, None), ("09:00", 1, 10), ("09:00", 1, 10), ("09:00", 2, 11)]
    asyncio.run(scenario())


def test_last_candle_repeats_until_the_next_trade(market, live):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("08:59", 9)
        market.trade("09:00", 1)
        await live.watch(mailbox, {"000660"})
        await live.update_forming()
        take_books(mailbox)
        market.time += timedelta(minutes=1)  # 09:01:05.5. 09:01에는 아직 체결이 없고, 끝난 봉은 아직 읽지 않았다
        market.quote(20)
        await live.update_forming()
        assert take_books(mailbox) == [("09:00", 1, 20)]
        market.trade("09:00", 3)
        market.trade("08:58", 5)  # 앞 봉이 나중에 채워져도 가장 최근 봉은 그대로다
        await live.update()
        await live.update_forming()
        assert take_books(mailbox) == [("09:00", 3, 20)]  # 끝난 봉의 정확한 값을 쓴다
        market.trade("09:01", 4)
        await live.update_forming()
        assert take_books(mailbox) == [("09:01", 4, 20)]
    asyncio.run(scenario())


def test_newcomer_gets_the_last_book_of_the_day(market, live):
    async def scenario():
        market.trade("08:59", 9)
        market.quote(10)
        market.quote(7, "042700")
        market.time += timedelta(hours=1)
        for _ in range(2):
            await live.watch(mailbox := asyncio.Queue(), {"000660", "042700"})
            await live.update_forming()
            assert take_books(mailbox) == [("08:59", 9, 10)]  # 042700은 오늘 체결이 없어 보낼 봉이 없다
        market.time += timedelta(days=1)
        await live.update()
        await live.update_forming()
        assert take_books(mailbox) == []
        market.trade("08:00", 1)
        await live.update_forming()
        assert take_books(mailbox) == []  # 이번 1분보다 앞선 체결은 끝난 봉으로 온다
        await live.update()
        await live.update_forming()
        assert take_books(mailbox) == [("08:00", 1, None)]  # 어제 호가는 남지 않는다
    asyncio.run(scenario())


def test_candles_go_on_while_books_cannot_be_read(market, live, monkeypatch):
    async def scenario():
        mailbox = asyncio.Queue()
        market.trade("09:00", 1)
        await live.watch(mailbox, {"000660"})
        await live.update_forming()
        market.quote(5)

        def fail(since, codes):
            raise RuntimeError("ClickHouse 조회 실패")

        with monkeypatch.context() as patch:
            patch.setattr(live.orderbooks, "load", fail)
            for volume in range(2, 32):
                market.time += timedelta(seconds=1)
                market.trade("09:00", volume)
                await live.update_forming()
        assert take_books(mailbox)[-1] == ("09:00", 31, None)
        await live.update_forming()  # 못 읽는 동안 온 호가도 빠지지 않는다
        assert take_books(mailbox) == [("09:00", 31, 5)]
    asyncio.run(scenario())
