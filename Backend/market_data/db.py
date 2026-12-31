"""ClickHouse에 붙어 한꺼번에 읽고 쓴다.

줄이 많은 것은 RowBinary로 주고받는다. 칸의 크기가 정해져 있으면 numpy 배열의 메모리 모양과 같아서
값을 하나씩 바꾸지 않아도 된다.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

import clickhouse_connect
import numpy as np
from clickhouse_connect.driver.client import Client

from market_data.config import Config

EPOCH = date(1970, 1, 1)


def connect(config: Config, database: str | None = None, threads: int = 0) -> Client:
    """threads가 0이면 ClickHouse가 알아서 쓴다. 여러 스레드가 연결 하나를 함께 써도 된다."""
    settings: dict[str, Any] = {}
    if threads:
        settings["max_threads"] = threads
    return clickhouse_connect.get_client(
        host=config.clickhouse_host,
        port=config.clickhouse_port,
        username=config.clickhouse_user,
        password=config.clickhouse_password,
        database=config.clickhouse_db if database is None else database,
        autogenerate_session_id=False,
        connect_timeout=5,
        send_receive_timeout=120,
        settings=settings,
    )


def select_rows(client: Client, sql: str, dtype: np.dtype, parameters: dict[str, Any] | None = None) -> np.ndarray:
    """sql의 칸 순서와 형식이 dtype과 똑같아야 한다. 글자는 toFixedString으로 길이를 맞춘다."""
    body = client.raw_query(sql, parameters=parameters, fmt="RowBinary")
    return np.frombuffer(body, dtype=dtype)


def insert_rows(client: Client, table: str, columns: Sequence[str], rows: np.ndarray) -> None:
    """rows의 메모리 모양이 RowBinary와 같아야 한다(빈틈없는 구조체 배열)."""
    if not len(rows):
        return
    names = ", ".join(columns)
    client.command(f"INSERT INTO {table} ({names}) FORMAT RowBinary", data=rows.tobytes())


def insert_select(client: Client, table: str, columns: Sequence[str], select: str, shape: str, rows: np.ndarray) -> None:
    """비어 있을 수 있는 칸처럼 크기가 정해지지 않은 칸이 있으면, 정해진 크기로 보내고 SQL에서 바꾼다."""
    if not len(rows):
        return
    names = ", ".join(columns)
    client.command(f"INSERT INTO {table} ({names}) SELECT {select} FROM input('{shape}') FORMAT RowBinary", data=rows.tobytes())


def day_number(day: date) -> int:
    """ClickHouse Date의 값. 1970-01-01부터 센 날 수."""
    return (day - EPOCH).days


def from_day_number(number: int) -> date:
    return date.fromordinal(EPOCH.toordinal() + int(number))
