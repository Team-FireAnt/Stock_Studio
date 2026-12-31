"""표를 만드는 SQL 파일을 적용하는 일(app/db.py)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app import db


async def test_a_program_starts_while_others_are_writing(database_url: str, schema: str, database: db.Database) -> None:
    """이미 만든 표를 다시 잠그지 않는다. 잠그면 쓰는 중인 프로그램과 서로를 기다린다."""
    async with database.begin() as conn:
        await conn.execute("LOCK TABLE users, orders, backtests, live_runs IN ROW EXCLUSIVE MODE")
        assert await asyncio.wait_for(db.apply_sql(database_url, schema=schema), 5) == []


async def test_only_changed_files_are_applied(database_url: str, schema: str, database: db.Database, tmp_path: Path) -> None:
    first, second = tmp_path / "901_a.sql", tmp_path / "902_b.sql"
    first.write_text("CREATE TABLE IF NOT EXISTS made_up (a integer);")
    second.write_text("ALTER TABLE made_up ADD COLUMN IF NOT EXISTS b integer;")

    async def apply() -> list[str]:
        return await db.apply_sql(database_url, schema=schema, folder=tmp_path)

    assert await apply() == ["901_a.sql", "902_b.sql"]
    assert await apply() == []
    second.write_text(second.read_text() + "\nALTER TABLE made_up ADD COLUMN IF NOT EXISTS c integer;")
    assert await apply() == ["902_b.sql"]
    async with database.begin() as conn:
        assert list(await db.one(conn, "INSERT INTO made_up VALUES (1, 2, 3) RETURNING *") or {}) == ["a", "b", "c"]
        await conn.execute("DROP TABLE made_up")
