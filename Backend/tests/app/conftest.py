"""서비스 시험의 준비물.

DB는 stockstudio_app_test만 쓴다. 시험을 나눠 돌리는 프로세스마다 스키마를 따로 써서 서로 섞이지 않는다.
시각은 2026-12-30(거래일) 10:00에 멈춰 두고, 필요한 시험이 옮긴다.
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
import psycopg
import pytest

from app import brokers, db, throttle
from app.assistant import Assistant
from app.backtest.store import ResultStore
from app.brokers.keys import KeyBox
from app.clients.graph import GraphClient
from app.clients.market import MarketClient
from app.mailer import Mail, Mailer
from app.members import Members
from app.server import create_app
from app.services import Services
from market_data import tick_queue
from market_data.config import Config
from shared import clock, settings
from tests.app.exchange import Exchange, RunningTrader
from tests.app.standins import CHIP, SHIP, SHOP, FakeAlchemy, GraphServer, MarketServer, MarketSocket

TRADING_DAY = date(2026, 12, 30)
PASSWORD = "correct horse"
TEST_DATABASE = "stockstudio_app_test"
TEST_REDIS = 2
FAKE_VM = Path(__file__).with_name("fake_vm.py")


@dataclass
class FakeClock:
    t: float

    def __call__(self) -> float:
        return self.t

    def set(self, day: date, hour: int, minute: int = 0, second: int = 0) -> None:
        self.t = float(clock.at(day, hour, minute, second))

    def move(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock(0)
    fake.set(TRADING_DAY, 10)
    monkeypatch.setattr(clock, "now", fake)
    return fake


# --- DB ---


@pytest.fixture(scope="session")
def database_url() -> str:
    parts = urlsplit(settings.required("APP_DATABASE_URL"))
    return urlunsplit(parts._replace(path=f"/{TEST_DATABASE}"))


@pytest.fixture(scope="session")
def schema(database_url: str) -> Iterator[str]:
    name = f"test_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}_{os.getpid()}"
    import asyncio

    asyncio.run(db.apply_sql(database_url, schema=name))
    yield name
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA "{name}" CASCADE')


@pytest.fixture
async def database(database_url: str, schema: str) -> AsyncIterator[db.Database]:
    found = db.Database(database_url, schema=schema, size=4)
    await found.open()
    async with found.begin() as conn:
        await conn.execute("DELETE FROM users")
        await conn.execute("DELETE FROM signups")
        await conn.execute("DELETE FROM attempts")
        await conn.execute("DELETE FROM backtest_workers")
        await conn.execute("DELETE FROM trader_state")
    yield found
    await found.close()


# --- 서비스 ---


class MailBox(Mailer):
    """보낸 메일을 모아 둔다."""

    def __init__(self) -> None:
        super().__init__()
        self.mails: list[Mail] = []

    def deliver(self, mail: Mail) -> None:
        self.mails.append(mail)


@pytest.fixture
def market_server(now: FakeClock) -> MarketServer:
    server = MarketServer(now)
    server.add(CHIP, "미리내반도체", asks=[[70_100, 10], [70_200, 20], [70_300, 30]], bids=[[70_000, 10], [69_900, 20], [69_800, 30]])
    server.add(SHIP, "한바다조선", price=20_000, prev_close=20_000, asks=[[20_050, 500]], bids=[[20_000, 500]])
    server.add(SHOP, "시나브로정밀", price=5_000, prev_close=5_000, market="KOSDAQ", asks=[[5_010, 5_000]], bids=[[5_000, 5_000]])
    return server


@pytest.fixture
def graph_server() -> GraphServer:
    return GraphServer()


@pytest.fixture
async def services(
    database: db.Database, market_server: MarketServer, graph_server: GraphServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Services:
    monkeypatch.setenv("MARKET_SOURCE", "sample")
    market = MarketClient("http://market", transport=market_server.transport())
    graph = GraphClient("http://graph", live_url=graph_server.live_url, transport=graph_server.transport())
    alchemy: Any = FakeAlchemy()
    mailbox = MailBox()
    return Services(
        db=database, market=market, graph=graph, alchemy=alchemy, mailer=mailbox,
        members=Members(database, mailbox, secret="test secret", public_url="http://testserver", scrypt_n=16),
        brokers=brokers.available_brokers(), keys=KeyBox("test key secret"), results=ResultStore(tmp_path / "results"),
        assistant=Assistant(alchemy, market, graph), public_url="http://testserver", writes=throttle.Throttle(30, 60, "너무 많아요."),
        ai_uses=throttle.Throttle(30, 60, "너무 많아요."),
    )


@dataclass
class Person:
    """로그인한 사람의 화면."""

    http: httpx.AsyncClient
    id: int = 0
    email: str = ""

    async def get(self, path: str, expect: int = 200, **params: Any) -> Any:
        return await self._send("GET", path, expect, params=params)

    async def post(self, path: str, body: Any = None, expect: int = 200) -> Any:
        return await self._send("POST", path, expect, json=body if body is not None else {})

    async def put(self, path: str, body: Any, expect: int = 200) -> Any:
        return await self._send("PUT", path, expect, json=body)

    async def delete(self, path: str, expect: int = 200) -> Any:
        return await self._send("DELETE", path, expect)

    async def _send(self, method: str, path: str, expect: int, **options: Any) -> Any:
        answer = await self.http.request(method, path, **options)
        assert answer.status_code == expect, f"{method} {path}: {answer.status_code} {answer.text}"
        return answer.json() if answer.content else None


@dataclass
class Site:
    """켜진 서비스 서버와 그것을 쓰는 사람들."""

    app: Any
    services: Services
    opened: list[httpx.AsyncClient] = field(default_factory=list)

    def visitor(self) -> Person:
        http = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app, raise_app_exceptions=False), base_url="http://testserver",
            headers={"X-Requested-With": "stock-studio"},
        )
        self.opened.append(http)
        return Person(http)

    async def join(self, name: str) -> Person:
        person = self.visitor()
        person.email = f"{name}@example.com"
        person.id = (await self.services.members.create_confirmed(person.email, PASSWORD, name))["id"]
        await person.post("/api/auth/login", {"email": person.email, "password": PASSWORD})
        return person


@pytest.fixture
async def site(services: Services) -> AsyncIterator[Site]:
    async def ready() -> Services:
        return services

    app = create_app(ready)
    async with app.router.lifespan_context(app):
        found = Site(app, services)
        yield found
        for http in found.opened:
            await http.aclose()


@pytest.fixture
async def me(site: Site) -> Person:
    return await site.join("새벽")


@pytest.fixture
async def other(site: Site) -> Person:
    return await site.join("노을")


@pytest.fixture
def mails(services: Services) -> list[Mail]:
    return services.mailer.mails  # type: ignore[attr-defined]



# --- 전략 실행 ---


@pytest.fixture
def vm(tmp_path: Path, services: Services) -> Path:
    """시험의 파이썬으로 VM의 대역을 돌린다."""
    path = tmp_path / "alchemy-vm"
    path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_VM}" "$@"\n')
    path.chmod(0o755)
    services.alchemy.vm = path
    return path


@pytest.fixture
async def exchange(now: FakeClock, market_server: MarketServer) -> AsyncIterator[Exchange]:
    """체결과 봉이 나오는 시험 시장. 10:00:30에서 시작한다."""
    now.move(30)
    url = urlunsplit(urlsplit(settings.required("REDIS_URL"))._replace(path=f"/{TEST_REDIS}"))
    config = Config(redis_url=url, queue_prefix=f"test-app-{os.getpid()}-", focus_seconds=0.3)  # 자주 적어야 시험이 기다리지 않는다
    queue = tick_queue.connect(config)
    await queue.delete(config.trade_stream, config.focus_key)
    async with MarketSocket(market_server) as socket:
        yield Exchange(now, market_server, socket, queue, config)
    await queue.delete(config.trade_stream, config.focus_key)
    await queue.aclose()


@pytest.fixture
async def start_trader(services: Services, vm: Path, exchange: Exchange, tmp_path: Path) -> AsyncIterator[Callable[[], Awaitable[RunningTrader]]]:
    """전략 실행 프로그램을 켠다. 여러 번 부르면 앞의 것을 끄고 다시 켠 것과 같은지 볼 수 있다."""
    started: list[RunningTrader] = []

    async def start() -> RunningTrader:
        started.append(await RunningTrader.start(services, exchange, tmp_path / "work"))
        return started[-1]

    yield start
    for trader in started:
        await trader.stop()
