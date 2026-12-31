"""PostgreSQL 연결과 SQL 파일 적용."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb, set_json_dumps
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from shared import settings

SQL_FOLDER = settings.ROOT / "DB" / "postgres" / "app"
_APPLY_LOCK = 7_310_001  # 프로그램 여럿이 함께 켜져도 표는 하나씩 만든다
TRADER_LOCK = 731  # 전략을 돌리는 프로그램이 일하는 동안 쥔다. 둘이 함께 주문하지 않게 한다

UNAVAILABLE = (psycopg.OperationalError, PoolTimeout)
"""데이터베이스가 지금 답하지 못한다. 잠시 뒤 다시 하면 된다."""

Row = dict[str, Any]
Connection = psycopg.AsyncConnection[Row]


def _dump_json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


set_json_dumps(_dump_json)


class Database:
    """연결 묶음. `begin()` 하나가 트랜잭션 하나다. 안에서 예외가 나면 되돌린다."""

    def __init__(self, url: str, *, schema: str = "public", size: int = 10) -> None:
        self.url = url
        self.schema = schema
        self._pool: AsyncConnectionPool[Connection] = AsyncConnectionPool(
            url,
            min_size=1,
            max_size=size,
            open=False,
            timeout=10,
            kwargs={"row_factory": dict_row, "options": f"-c search_path={schema}", "application_name": "stockstudio-app"},
        )

    async def open(self) -> None:
        await self._pool.open(wait=True, timeout=10)

    async def close(self) -> None:
        await self._pool.close()

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[Connection]:
        async with self._pool.connection() as conn:
            yield conn

    async def listen_connection(self) -> Connection:
        """LISTEN만 하는 연결. 묶음에서 빌리면 그 자리가 계속 비므로 따로 연다."""
        return await psycopg.AsyncConnection.connect(
            self.url,
            autocommit=True,
            row_factory=dict_row,
            options=f"-c search_path={self.schema}",
            application_name="stockstudio-app-listen",
        )


async def one(conn: Connection, query: str, params: Sequence[Any] | dict[str, Any] = ()) -> Row | None:
    return await (await conn.execute(query, params)).fetchone()


async def many(conn: Connection, query: str, params: Sequence[Any] | dict[str, Any] = ()) -> list[Row]:
    return await (await conn.execute(query, params)).fetchall()


async def value(conn: Connection, query: str, params: Sequence[Any] | dict[str, Any] = ()) -> Any:
    row = await one(conn, query, params)
    return None if row is None else next(iter(row.values()))


def json_value(data: Any) -> Jsonb:
    return Jsonb(data)


async def apply_sql(url: str, *, schema: str = "public", folder: Path = SQL_FOLDER) -> list[str]:
    """SQL 파일을 이름 순서대로 적용하고, 적용한 파일의 이름을 돌려준다. 두 번 해도 바뀌는 것이 없게 쓰여 있다.

    이미 적용한 파일은 다시 돌리지 않는다. `IF NOT EXISTS`도 표를 잠근다. 다른 프로그램이 일하는 중에 하나를 더 켜면
    서로를 기다리다 한쪽이 꺼진다.
    """
    applied = []
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        await conn.execute("SELECT pg_advisory_lock(%s)", (_APPLY_LOCK,))
        await conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
        await conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        await conn.execute("CREATE TABLE IF NOT EXISTS applied_files (name text PRIMARY KEY, digest text NOT NULL)")
        digests = dict(await (await conn.execute("SELECT name, digest FROM applied_files")).fetchall())
        for file in sorted(folder.glob("*.sql")):
            text = file.read_text(encoding="utf-8")
            digest = hashlib.sha256(text.encode()).hexdigest()
            if digests.get(file.name) == digest:
                continue
            await conn.execute(text)
            await conn.execute(
                "INSERT INTO applied_files (name, digest) VALUES (%s, %s) ON CONFLICT (name) DO UPDATE SET digest = EXCLUDED.digest",
                (file.name, digest),
            )
            applied.append(file.name)
    return applied
