"""시세 시험의 준비물.

ClickHouse는 market_test로 시작하는 데이터베이스만, Redis는 1번만 쓴다. 시험을 나눠 돌리는 프로세스마다 따로 쓴다.
LS증권 자리에는 늘 우리가 만든 흉내(market_data.fake_ls)를 세운다. 진짜 LS에는 붙지 않는다.
"""

from __future__ import annotations

import fcntl
import os
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from urllib.parse import urlsplit

import pytest
import redis
from clickhouse_connect.driver.client import Client

from market_data import config as configuration
from market_data import db, load_sample, schema
from market_data.config import Config
from market_data.sample_market import SampleMarket
from shared import clock

WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
DAY = date(2026, 12, 30)
SAMPLE_DAYS = 6  # 함께 읽는 시험 자료의 1분봉 날 수


def _test_config(database: str, **changes: object) -> Config:
    """.env의 자리에 붙되, 데이터베이스는 시험의 것만 쓴다."""
    config = configuration.load(source="sample", clickhouse_db=database, graph_server_url="", ls_rest_url="", ls_ws_url="", ls_keys="test_A,test_B")
    config = replace(config, redis_url=urlsplit(config.redis_url)._replace(path="/1").geturl(), **changes)  # type: ignore[arg-type]
    assert config.is_local, "tests only run against ClickHouse and Redis on this computer"
    return config


@pytest.fixture(scope="session")
def market() -> SampleMarket:
    return SampleMarket()


@pytest.fixture(scope="session")
def _database() -> Config:
    """늘 비어 있는 데이터베이스에서 시작한다. 이름은 market_test_로 시작하는 시험의 것뿐이다."""
    config = _test_config(f"market_test_{WORKER}")
    db.connect(config, database="default").command(f"DROP DATABASE IF EXISTS {config.clickhouse_db} SYNC")
    schema.apply(config)
    return config


@pytest.fixture
def config(_database: Config, tmp_path) -> Iterator[Config]:
    """비어 있는 표와 큐. 시험마다 새것이다."""
    client = db.connect(_database)
    for table in load_sample.HISTORY_TABLES:
        client.command(f"TRUNCATE TABLE {table}")
    client.close()
    prefix = f"test:{WORKER}:{uuid.uuid4().hex[:8]}:"
    yield replace(_database, var=tmp_path / "var", queue_prefix=prefix)
    with redis.Redis.from_url(_database.redis_url) as queue:
        for key in queue.scan_iter(f"{prefix}*"):
            queue.delete(key)


@pytest.fixture
def client(config: Config) -> Iterator[Client]:
    found = db.connect(config)
    yield found
    found.close()


@pytest.fixture
def set_clock(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """시계를 그때로 옮긴다. 멈추지는 않는다. 따로 켠 프로그램에도 같은 시각이 간다."""

    def move(hour: int, minute: int = 0, second: float = 0, day: date = DAY) -> None:
        monkeypatch.setenv("CLOCK_OFFSET_SECONDS", str(clock.at(day, hour, minute) + second - time.time()))

    return move


@pytest.fixture(scope="session")
def _sample(tmp_path_factory: pytest.TempPathFactory, market: SampleMarket) -> Config:
    """시험 자료 며칠치와 09:30까지의 시험 날. 읽기만 하는 시험이 함께 쓴다. 먼저 온 프로세스가 한 번만 넣는다."""
    shared = tmp_path_factory.getbasetemp()
    if WORKER != "main":
        shared = shared.parent
    config = _test_config("market_test_sample", var=shared / "sample", queue_prefix="test:sample:")
    with (shared / "sample.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = shared / "sample.done"
        if not done.exists():
            schema.apply(config)
            load_sample.load_history(config, market, load_sample.make_plan(market, SAMPLE_DAYS, tick_days=1, book_days=2, workers=1))
            load_sample.load_today(config, market, until=clock.at(DAY, 9, 30))
            done.touch()
    return config


@pytest.fixture
def sample(_sample: Config, set_clock: Callable[..., None]) -> Config:
    """시험 날 09:30의 시험 자료. 고치지 않는다."""
    set_clock(9, 30)
    return _sample
