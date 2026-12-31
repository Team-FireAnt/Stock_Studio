"""시험이 함께 쓰는 준비. DB는 시험용 `stockstudio_kg_test`만 쓴다."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from urllib.parse import urlsplit, urlunsplit

import pytest
from fastapi.testclient import TestClient
from kit import BuildKit, MovableClock
from made_prices import create_days, create_random_rows
from psycopg import Connection

from knowledge_graph.api.http_app import create_app
from knowledge_graph.api.service import GraphService
from knowledge_graph.load_sample import load_sample
from knowledge_graph.moments import parse_moment
from knowledge_graph.prices.daily_prices import FixedPrices, PriceSource
from knowledge_graph.settings import load_environment, read_database_url
from knowledge_graph.sources.sample_source import read_sample
from knowledge_graph.storage.database import connect_database, create_tables

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 두 사람이 한 컴퓨터에서 함께 돌릴 때만 환경 변수로 이름을 바꾼다.
TEST_DATABASE = os.environ.get("KG_TEST_DATABASE", "stockstudio_kg_test")
# 시험 자료의 "지금". docs/interfaces.md 2장의 날짜다.
SAMPLE_NOW = parse_moment("2026-12-30T09:30:00+09:00")


class HiddenUrl(str):
    """시험이 실패해도 비밀번호가 화면에 찍히지 않는다."""

    def __repr__(self) -> str:
        return f"<{TEST_DATABASE}의 주소>"


class SharedDatabase:
    """하나뿐인 시험용 DB. 무엇을 넣어 두었는지 기억한다."""

    def __init__(self, url: str) -> None:
        self.url = url
        self._has_tables = False
        self._has_sample = False

    def prepare_empty(self) -> None:
        """표는 한 번만 만들고 그 뒤로는 비우기만 한다. 그쪽이 빠르다."""
        with connect_database(self.url) as connection:
            _check_test_database(connection)
            if self._has_tables:
                _empty_tables(connection)
            else:
                _recreate_tables(connection)
        self._has_tables = True
        self._has_sample = False

    def prepare_sample(self) -> None:
        """이미 들어 있으면 다시 넣지 않는다. 쓰는 시험은 고치지 않는다."""
        if self._has_sample:
            return
        self.prepare_empty()
        with connect_database(self.url) as connection:
            load_sample(connection, read_sample(), create_sample_prices())
        self._has_sample = True


@pytest.fixture(scope="session")
def database() -> SharedDatabase:
    """개발용 DB의 주소에서 이름만 시험용으로 바꾼다."""
    load_environment()
    parts = urlsplit(read_database_url())
    url = urlunsplit(parts._replace(path=f"/{TEST_DATABASE}"))
    return SharedDatabase(HiddenUrl(url))


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> MovableClock:
    return MovableClock(monkeypatch)


@pytest.fixture
def empty_url(database: SharedDatabase) -> str:
    """표만 있고 아무것도 들어 있지 않은 시험용 DB의 주소."""
    database.prepare_empty()
    return database.url


@pytest.fixture
def sample_url(database: SharedDatabase, clock: MovableClock) -> str:
    """시험 자료로 지은 그래프가 든 DB의 주소. 읽기만 한다."""
    clock.set(SAMPLE_NOW)
    database.prepare_sample()
    return database.url


@pytest.fixture
def kit(empty_url: str, clock: MovableClock) -> Iterator[BuildKit]:
    made = BuildKit(empty_url, clock)
    yield made
    made.close()


@pytest.fixture
def sample_client(sample_url: str) -> Iterator[TestClient]:
    """시험 자료를 올린 서버에 묻는다. 진짜 포트는 열지 않는다."""
    with open_client(sample_url, create_sample_prices()) as client:
        yield client


@contextmanager
def open_client(url: str, prices: PriceSource) -> Iterator[TestClient]:
    service = GraphService(url, prices)
    with TestClient(create_app(service)) as client:
        client.portal.call(service.open)
        yield client
        client.portal.call(service.close)


def create_sample_prices() -> FixedPrices:
    codes = [company.code for company in read_sample().companies]
    days = create_days(date(2025, 6, 2), date(2026, 12, 30))
    return FixedPrices(create_random_rows(codes, days))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """DB를 쓰는 시험은 한 묶음으로 차례로 돌린다. DB가 하나뿐이다.

    시험 자료를 읽기만 하는 것을 앞에 모아 한 번만 넣는다.
    """
    items.sort(key=lambda item: "sample_url" not in _find_fixtures(item))
    for item in items:
        if "database" in _find_fixtures(item):
            item.add_marker(pytest.mark.xdist_group("database"))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_RESTART_NUMBERS = """
SELECT setval(format('%I.%I', schemaname, sequencename)::regclass, 1, false)
FROM pg_sequences WHERE schemaname IN ('지식', '원본')
"""


def _check_test_database(connection: Connection) -> None:
    """다른 DB를 비우지 않는다."""
    name = connection.execute("SELECT current_database()").fetchone()
    assert name == (TEST_DATABASE,) and TEST_DATABASE.endswith("_test")


def _recreate_tables(connection: Connection) -> None:
    """앞의 시험이 옛 모양으로 만들어 둔 표를 쓰지 않는다."""
    for schema in ("지식", "원본"):
        connection.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    create_tables(connection)


def _empty_tables(connection: Connection) -> None:
    """작은 표는 TRUNCATE보다 DELETE가 훨씬 빠르다. 시험마다 부른다."""
    rows = connection.execute(
        "SELECT format('DELETE FROM %I.%I', schemaname, tablename) "
        "FROM pg_tables WHERE schemaname IN ('지식', '원본')"
    ).fetchall()
    with connection.transaction():
        # 지우지 못하게 막아 둔 것과, 서로 가리키는 순서를 따지지 않는다
        connection.execute("SET LOCAL session_replication_role = replica")
        connection.execute("; ".join(query for (query,) in rows))
        connection.execute(_RESTART_NUMBERS)


def _find_fixtures(item: pytest.Item) -> tuple[str, ...]:
    return tuple(getattr(item, "fixturenames", ()))
