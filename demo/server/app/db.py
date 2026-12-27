"""ClickHouse 읽기 전용 접속.

- 값은 모두 매개변수로 넘긴다. SQL 문자열에 사용자 입력을 끼워 넣지 않는다.
- 큰 결과는 RowBinary 로 받아 numpy 배열로 바로 읽는다. 40만 행을 파이썬 객체로 만들면 1초가 넘게 걸린다.
- clickhouse-connect 는 동기 라이브러리라서 이벤트 루프를 막지 않도록 스레드에서 부른다.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from functools import partial
from typing import Any, Callable, TypeVar

import clickhouse_connect
import numpy as np
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import ClickHouseError

from .config import Settings

T, X = TypeVar("T"), TypeVar("X")
TABLES = {"ticks_trade", "ticks_orderbook", "news_articles", "news_mentions", "dart_disclosures", "dart_corps", "dart_details"}
_patient: ContextVar[bool] = ContextVar("patient", default=False)
for library in ("clickhouse_connect", "urllib3"):  # 연결이 안 될 때마다 영어로 한 줄씩 적는다. 까닭은 읽으려던 쪽이 적는다
    logging.getLogger(library).setLevel(logging.ERROR)


@contextmanager
def patient() -> Iterator[None]:
    """이 안에서 하는 조회는 대답을 60초까지 기다린다. 백테스트처럼 여러 날을 훑거나 전 종목의 하루를 읽는 일에만 쓴다.

    그 밖의 조회는 8초 안에 답이 없으면 오류를 낸다. DB 가 대답하지 않을 때 화면과 모의투자의 시계가 1분씩 멈추지 않게 한다.
    """
    before = _patient.set(True)
    try:
        yield
    finally:
        _patient.reset(before)


def side_by_side(fn: Callable[[X], T], items: Iterable[X], workers: int) -> list[T]:
    """items 마다 fn 을 여러 스레드에서 나란히 부른다. 오래 기다리기로 한 것(patient)은 그 스레드들에도 이어진다."""
    each = [(copy_context(), item) for item in items]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda one: one[0].run(fn, one[1]), each))


def _connect(settings: Settings, *, seconds: int, wait: int) -> Client:
    """seconds 는 DB 가 조회 하나에 쓰는 시간, wait 는 대답을 기다리는 시간의 한도다."""
    client = clickhouse_connect.get_client(
        host=settings.ch_host, port=settings.ch_port, username=settings.ch_user, password=settings.ch_password,
        database=settings.ch_database, secure=settings.ch_secure, autogenerate_session_id=False,
        connect_timeout=5, send_receive_timeout=wait,
    )
    # 계정이 이미 읽기 전용이면 설정을 바꿀 수 없으므로 그대로 쓴다.
    if str(client.command("SELECT value FROM system.settings WHERE name = 'readonly'")) == "0":
        for key, value in {"readonly": "2", "max_execution_time": str(seconds), "max_threads": "4"}.items():
            client.set_client_setting(key, value)
    return client


class Database:
    def __init__(self, settings: Settings):
        self.name = settings.ch_database
        self.client = _connect(settings, seconds=7, wait=8)  # DB 가 먼저 그만둬야 "오래 걸린다"와 "대답이 없다"를 가려 말할 수 있다
        self._slow = _connect(settings, seconds=30, wait=60)
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="clickhouse")

    def _asking(self) -> Client:
        return self._slow if _patient.get() else self.client

    # ---- 읽기 ----

    def rows(self, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """행마다 dict. 수천 행까지."""
        r = self._asking().query(sql, parameters=params or {})
        return [dict(zip(r.column_names, row)) for row in r.result_rows]

    def array(self, sql: str, dtype: np.dtype, params: dict[str, Any] | None = None) -> np.ndarray:
        """고정 길이 열만 있는 큰 결과. SELECT 의 타입과 순서가 dtype 과 정확히 같아야 한다."""
        blob = self._asking().raw_query(sql, parameters=params or {}, fmt="RowBinary")
        return np.frombuffer(blob, dtype=dtype)

    # ---- 이벤트 루프에서 되풀이하는 일이 쓴다 ----

    async def run(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """동기 함수를 ClickHouse 전용 스레드에서 돌린다. 화면의 요청은 쓰지 않는다. 새 시세를 읽는 일이 그 뒤에 줄을 서게 된다."""
        return await asyncio.get_running_loop().run_in_executor(self._pool, partial(fn, *args, **kwargs))

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.client.close()
        self._slow.close()


def connection_problem(settings: Settings) -> str | None:
    """서버를 켜기 전에 한 번 붙어 본다. 문제가 있으면 무엇을 고쳐야 하는지 알려 준다."""
    fix = "demo/.env 의 CLICKHOUSE_ 값과, 수집기가 테이블을 만들었는지 확인해 주세요."
    try:
        db = Database(settings)
        there = {r["name"] for r in db.rows("SHOW TABLES")}
        db.close()
    except ClickHouseError as e:
        return f"시세 DB 를 열지 못했습니다(ClickHouse {settings.ch_host}:{settings.ch_port}, {settings.ch_database}). {fix}\n{e}"
    if missing := sorted(TABLES - there):
        return f"시세 DB({settings.ch_database})에 없는 테이블이 있습니다: {', '.join(missing)}. {fix}"
    return None
