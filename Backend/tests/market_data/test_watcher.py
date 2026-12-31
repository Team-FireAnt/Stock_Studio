"""멈춘 것을 찾아 운영하는 사람에게 알리기(명세 6번)."""

from __future__ import annotations

import asyncio
import json
import signal
import sys
import types
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI, HTTPException

from market_data import db, operator_mail, sample_rows, tick_queue
from market_data.config import Config
from market_data.db_writer import CONSUMER, GROUP
from market_data.minute_store import MinuteStore
from market_data.sample_market import SampleMarket
from market_data.tick import to_fields
from market_data.watcher import Checks, Result, Watch, busy_since, write_mail
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import Proxy, serving, simple_ticks, start_program, until

WELL, BAD, UNKNOWN = Result(True), Result(False, "멈춰 있다."), Result(None)
HOLIDAY = date(2026, 12, 31)


class Mails:
    """보낸 것을 모은다. broken이면 보내지 못한다."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.broken = False

    def __call__(self, subject: str, body: str) -> None:
        if self.broken:
            raise RuntimeError("no internet")
        self.sent.append((subject, body))

    @property
    def subjects(self) -> list[str]:
        return [subject.removeprefix("[Stock Studio] ") for subject, _ in self.sent]


@pytest.fixture
def mails() -> Mails:
    return Mails()


@pytest.fixture
def watch(tmp_path: Path, mails: Mails) -> Watch:
    return Watch(tmp_path / "watch.json", mails)


# --- 언제 알리나 ---


def test_the_third_miss_tells_once_and_coming_back_tells_once(watch: Watch, mails: Mails) -> None:
    told = []
    for result in (WELL, BAD, BAD, BAD, BAD, BAD, WELL, WELL):
        watch.judge({"market_server": result})
        told.append(len(mails.sent))
    assert told == [0, 0, 0, 1, 1, 1, 2, 2]
    assert mails.subjects == ["멈춤: 시세 서버", "돌아옴: 시세 서버"]


def test_misses_must_come_in_a_row(watch: Watch, mails: Mails) -> None:
    for result in (BAD, BAD, WELL, BAD, BAD, UNKNOWN, BAD, BAD):
        watch.judge({"trades": result})
    assert mails.sent == []


def test_not_knowing_is_not_coming_back(watch: Watch, mails: Mails) -> None:
    """장이 끝나 시세를 볼 수 없게 된 것을 시세가 돌아왔다고 알리지 않는다."""
    for result in (BAD, BAD, BAD, UNKNOWN, UNKNOWN):
        watch.judge({"trades": result})
    assert mails.subjects == ["멈춤: 새 체결"]
    watch.judge({"trades": BAD})  # 다음 날에도 그대로면 또 알리지 않는다
    watch.judge({"trades": WELL})
    assert mails.subjects == ["멈춤: 새 체결", "돌아옴: 새 체결"]


def test_things_that_stop_together_go_in_one_mail(watch: Watch, mails: Mails) -> None:
    for _ in range(3):
        watch.judge({"queue": BAD, "storage": BAD, "app_server": WELL})
    watch.judge({"queue": WELL, "storage": BAD, "app_server": WELL})
    assert mails.subjects == ["멈춤: 시세 큐(Redis), 시세 저장소(ClickHouse)", "돌아옴: 시세 큐(Redis)"]


def test_a_mail_that_was_not_sent_goes_next_time(watch: Watch, mails: Mails) -> None:
    mails.broken = True
    for _ in range(4):
        watch.judge({"queue": BAD})
    mails.broken = False
    watch.judge({"queue": BAD})
    mails.broken = True
    watch.judge({"queue": WELL})
    mails.broken = False
    watch.judge({"queue": WELL})
    assert mails.subjects == ["멈춤: 시세 큐(Redis)", "돌아옴: 시세 큐(Redis)"]


def test_starting_again_does_not_tell_twice(tmp_path: Path, watch: Watch, mails: Mails) -> None:
    for _ in range(3):
        watch.judge({"queue": BAD})
    again = Watch(tmp_path / "watch.json", mails)
    for result in (BAD, BAD, BAD, WELL):
        again.judge({"queue": result})
    assert mails.subjects == ["멈춤: 시세 큐(Redis)", "돌아옴: 시세 큐(Redis)"]
    assert json.loads((tmp_path / "watch.json").read_text()) == {}


def test_the_mail_says_since_when_and_what_happens(set_clock: Callable[..., None]) -> None:
    set_clock(10, 34)
    subject, body = write_mail(clock.now(), {"storing": (clock.at(DAY, 10, 32), "7분 밀렸다.")}, {"queue": clock.at(DAY, 9, 5)})
    assert subject == "[Stock Studio] 멈춤: 체결 저장 / 돌아옴: 시세 큐(Redis)"
    assert "12월 30일 10:34에 확인했다." in body
    assert "- 12월 30일 10:32부터 체결 저장: 7분 밀렸다." in body
    assert "- 시세 큐(Redis): 12월 30일 09:05부터 멈춰 있었다." in body


# --- 무엇을 보나 ---


@pytest.mark.parametrize(
    ("day", "hour", "minute", "since"),
    [
        (DAY, 7, 59, None), (DAY, 8, 0, (8, 0)), (DAY, 8, 49, (8, 0)), (DAY, 8, 50, None), (DAY, 9, 0, (9, 0)), (DAY, 15, 19, (9, 0)), (DAY, 15, 25, None),
        (DAY, 15, 40, (15, 40)), (DAY, 19, 59, (15, 40)), (DAY, 20, 0, None), (HOLIDAY, 10, 0, None), (date(2026, 12, 26), 10, 0, None),
    ],
)  # fmt: skip
def test_trades_are_expected_only_while_they_keep_coming(day: date, hour: int, minute: int, since: tuple[int, int] | None) -> None:
    assert busy_since(clock.at(day, hour, minute)) == (clock.at(day, *since) if since else None)


@pytest.fixture
async def ask(config: Config) -> AsyncIterator[Callable[..., Any]]:
    """그것만 한 번 물어본다."""
    opened: list[Checks] = []

    async def once(name: str, **changes: Any) -> dict[str, Result]:
        opened.append(Checks(replace(config, watch=name, **changes)))
        return await opened[-1].run()

    yield once
    for checks in opened:
        await checks.close()


async def put_trades(config: Config, *ages: float) -> list[str]:
    """그만큼 앞서 큐에 들어온 체결."""
    client = tick_queue.connect(config)
    ids = [await client.xadd(config.trade_stream, to_fields(tick), id=tick_queue.id_at(clock.now() - age)) for age, tick in zip(ages, simple_ticks("990010", ages), strict=True)]  # type: ignore[arg-type]
    await client.aclose()
    return [each.decode() for each in ids]


async def test_a_minute_without_trades_is_silence(config: Config, ask: Callable[..., Any], set_clock: Callable[..., None]) -> None:
    set_clock(9, 0, 30)
    assert (await ask("trades"))["trades"].is_well is True  # 장이 막 열렸다. 어제부터 센 것이 아니다
    set_clock(9, 2)
    assert (await ask("trades"))["trades"].is_well is False
    await put_trades(config, 90)
    found = (await ask("trades"))["trades"]
    assert found.is_well is False and "마지막 체결은 12월 30일 09:00:3" in found.detail
    await put_trades(config, 30)
    assert (await ask("trades"))["trades"].is_well is True
    set_clock(8, 55)
    assert (await ask("trades"))["trades"].is_well is None


async def test_storing_is_behind_until_everything_is_acknowledged(config: Config, ask: Callable[..., Any], set_clock: Callable[..., None]) -> None:
    set_clock(10, 0)

    async def is_well() -> bool | None:
        return (await ask("storing"))["storing"].is_well

    assert await is_well() is True  # 큐가 아직 없다
    ids = await put_trades(config, 400, 20)
    assert await is_well() is False  # 저장 프로그램을 한 번도 켜지 않았다
    client = tick_queue.connect(config)
    await tick_queue.ensure_group(client, config.trade_stream, GROUP)
    assert await is_well() is False
    await client.xreadgroup(GROUP, CONSUMER, {config.trade_stream: ">"}, count=1)
    found = (await ask("storing"))["storing"]
    assert found.is_well is False and "7분 밀렸다" in found.detail  # 받기만 하고 저장하지 않았다
    await client.xack(config.trade_stream, GROUP, ids[0])
    assert await is_well() is True  # 20초 된 것만 남았다
    assert (await ask("storing", store_alert_seconds=10))["storing"].is_well is False
    await client.xreadgroup(GROUP, CONSUMER, {config.trade_stream: ">"})
    await client.xack(config.trade_stream, GROUP, ids[1])
    assert await tick_queue.oldest_unread(client, config.trade_stream, GROUP) is None
    await client.aclose()
    assert (await ask("storing", trade_store="collector"))["storing"].is_well is None  # 수집기가 바로 저장할 때는 큐를 보지 않는다


async def test_a_day_without_minute_bars_is_told_after_the_evening(config: Config, client: db.Client, market: SampleMarket, ask: Callable[..., Any], set_clock: Callable[..., None]) -> None:
    db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(market.ticks("990400", DAY)))

    async def look() -> Result:
        return (await ask("minute_bars"))["minute_bars"]

    set_clock(19, 0)
    assert (await look()).is_well is None  # 장중에는 저장하지 않는다
    set_clock(23, 45)
    assert (await look()).is_well is True  # 아직 저장하고 있을 수 있다
    set_clock(0, 5, day=HOLIDAY)
    found = await look()
    assert found.is_well is False and "2026-12-30" in found.detail
    MinuteStore(config).store(DAY)
    assert (await look()).is_well is True


async def test_a_dead_queue_is_told_once_not_three_times(config: Config, ask: Callable[..., Any], set_clock: Callable[..., None]) -> None:
    """큐가 멈추면 체결도 저장도 볼 수 없다. 큐만 멈췄다고 한다."""
    set_clock(10, 0)
    url = urlsplit(config.redis_url)
    proxy = Proxy(url.port or 6379)
    await proxy.start()
    changes = {"redis_url": url._replace(netloc=f"127.0.0.1:{proxy.port}").geturl()}
    assert (await ask("queue,trades,storing", **changes))["queue"].is_well is True
    await proxy.stop()
    found = await ask("queue,trades,storing", **changes)
    assert [found[name].is_well for name in ("queue", "trades", "storing")] == [False, None, None]


async def test_a_dead_storage_is_told(config: Config, ask: Callable[..., Any], set_clock: Callable[..., None]) -> None:
    set_clock(21, 0)
    assert (await ask("storage"))["storage"].is_well is True
    found = await ask("storage,minute_bars", clickhouse_port=9)
    assert (found["storage"].is_well, found["minute_bars"].is_well) == (False, None)


async def test_programs_without_an_address_are_asked_through_the_app_server(ask: Callable[..., Any], monkeypatch: pytest.MonkeyPatch) -> None:
    app, says = FastAPI(), {"trader": True, "backtest_worker": False}

    @app.get("/api/health")
    async def health() -> dict[str, bool]:
        if not says:
            raise HTTPException(503)
        return says

    async with serving(app) as address:
        monkeypatch.setenv("APP_SERVER_URL", f"http://{address}")
        found = await ask("app_server")
        assert {name: result.is_well for name, result in found.items()} == {"app_server": True, "trader": True, "backtest_worker": False}
        says.clear()  # DB에 붙지 못한다
        found = await ask("app_server")
        assert {name: result.is_well for name, result in found.items()} == {"app_server": False}
    found = await ask("app_server")
    assert found["app_server"].is_well is False


async def test_a_graph_server_that_lost_its_database_is_told(ask: Callable[..., Any], monkeypatch: pytest.MonkeyPatch) -> None:
    app, says = FastAPI(), {"ok": True, "last_change": 3}
    app.get("/health")(lambda: says)
    async with serving(app) as address:
        monkeypatch.setenv("GRAPH_SERVER_URL", f"http://{address}")
        assert (await ask("graph_server"))["graph_server"].is_well is True
        says["ok"] = False
        found = (await ask("graph_server"))["graph_server"]
        assert found.is_well is False and "끊겼다" in found.detail


def test_a_wrong_name_is_refused(config: Config) -> None:
    with pytest.raises(SystemExit, match="collecter"):
        Checks(replace(config, watch="queue,collecter"))


# --- 보내기 ---


def test_the_topic_gets_a_short_subject_on_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    asked: list[tuple[str, str]] = []

    def connect(service: str, region_name: str) -> Any:
        asked.append((service, region_name))
        return types.SimpleNamespace(publish=lambda **values: calls.append(values))

    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=connect))
    topic = "arn:aws:sns:ap-northeast-2:000000000000:made-up"
    monkeypatch.setenv("ALERT_MODE", "sns")
    monkeypatch.setenv("ALERT_TOPIC_ARN", topic)
    operator_mail.from_settings()("멈춤:\n" + "시세 큐, " * 40, "본문\n둘째 줄")
    assert asked == [("sns", "ap-northeast-2")]
    assert calls[0]["TopicArn"] == topic and calls[0]["Message"] == "본문\n둘째 줄"
    assert "\n" not in calls[0]["Subject"] and len(calls[0]["Subject"]) < 100


async def test_the_program_tells_when_a_server_stops_and_comes_back(config: Config) -> None:
    """켜 둔 프로그램이 서버가 꺼진 것과 다시 켜진 것을 한 번씩 알린다. 메일에 서버 주소는 없다."""
    app = FastAPI()
    app.get("/api/market/state")(lambda: {"session": "regular"})
    folder = config.var / "alerts"

    def told() -> str:
        return "".join(path.read_text(encoding="utf-8") for path in sorted(folder.glob("*.txt")))

    async with serving(app) as address:
        host, _, port = address.partition(":")
        program = start_program("market_data.watcher", config, MARKET_WATCH="market_server", MARKET_WATCH_SECONDS="0.1", MARKET_SERVER_URL=f"http://{address}", ALERT_MODE="outbox")
        try:
            await asyncio.sleep(1.5)
            assert program.poll() is None and not folder.exists()
        except BaseException:
            program.kill()
            raise
    try:
        await until(lambda: "멈춤: 시세 서버" in told(), what="the first mail")
        listening = asyncio.start_server(_answer_state, host, int(port))
        async with await listening:
            await until(lambda: "돌아옴: 시세 서버" in told(), what="the second mail")
        program.send_signal(signal.SIGTERM)
        assert program.wait(10) == 0
    finally:
        program.kill()
    assert told().count("제목:") == 2
    assert port not in told() and host not in told()


async def _answer_state(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    await reader.readuntil(b"\r\n\r\n")
    writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\ncontent-length: 2\r\nconnection: close\r\n\r\n{}")
    await writer.drain()
    writer.close()
