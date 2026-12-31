"""표를 만드는 SQL. 지금 돌고 있는 표를 바꾸지 않고, 두 번 돌려도 같다."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from market_data import db, schema
from market_data.config import Config
from shared import settings


def _columns(client: db.Client) -> dict[tuple[str, str], str]:
    rows = client.query("SELECT table, name, type FROM system.columns WHERE database = currentDatabase()").result_rows
    return {(table, name): kind for table, name, kind in rows}


def test_applying_twice_changes_nothing(config: Config, client: db.Client) -> None:
    before = _columns(client)
    schema.apply(config)
    assert _columns(client) == before


def test_existing_columns_are_kept(client: db.Client, config: Config) -> None:
    """운영에 있는 표(인프라 명세/schema.sql)의 칸은 이름과 형식이 그대로다."""
    path = next(path for path in settings.ROOT.iterdir() if (path / "schema.sql").exists()) / "schema.sql"
    old = f"{config.clickhouse_db}_old"
    text = re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8")).replace("{db}", old)
    client.command(f"DROP DATABASE IF EXISTS {old}")
    client.command(f"CREATE DATABASE {old}")
    try:
        here = db.connect(config, database=old)
        for statement in filter(str.strip, text.split(";")):
            here.command(statement)
        known = _columns(here)
        here.close()
        assert len({table for table, _ in known}) >= 5
        now = _columns(client)
        assert {key: now.get(key) for key in known} == known
    finally:
        client.command(f"DROP DATABASE {old}")


def test_new_columns_can_be_empty(client: db.Client) -> None:
    """옛 수집기가 넣는 줄에는 새 칸이 없다. 없으면 0이 아니라 모름이어야 한다."""
    columns = _columns(client)
    for name in ("sell_n", "buy_n", "sell_vol", "buy_vol", "value", "change"):
        assert columns["ticks_trade", name].startswith("Nullable(")
    assert columns["ticks_trade", "order_estimated"] == "Bool"
    client.command("INSERT INTO ticks_trade (symbol, ts, recv_ts, source, key_id, venue, price, volume, side, raw) VALUES ('990010', '2026-12-30 09:00:00', '2026-12-30 09:00:00', 'LS', 'a', 'KRX', 100, 1, 'buy', '')")
    assert client.query("SELECT sell_n, value, change, order_estimated FROM ticks_trade").result_rows == [(None, None, None, False)]


def test_refuses_a_database_with_rows_it_did_not_make(config: Config, client: db.Client) -> None:
    """터널을 열어 두면 운영 DB도 127.0.0.1로 보인다. 우리가 넣었다는 표시가 없는 줄이 있으면 표도 줄도 건드리지 않는다."""
    client.command("INSERT INTO ticks_trade (symbol, ts, recv_ts, source, key_id, venue, price, volume, side, raw) VALUES ('990010', '2026-12-30 09:00:00', '2026-12-30 09:00:00', 'LS', 'a', 'KRX', 100, 1, 'buy', '')")
    for run in (schema.apply, schema.refuse_unless_test):
        with pytest.raises(SystemExit, match="real data"):
            run(config)
    schema.mark(client, config.clickhouse_db)
    schema.refuse_unless_test(config)
    assert client.query("SELECT count() FROM ticks_trade").result_rows == [(1,)]


@pytest.mark.parametrize("changes", [{"source": "live"}, {"clickhouse_host": "db.example.com"}, {"redis_url": "redis://queue.example.com:6379/0"}])
def test_refuses_anything_but_the_test_database(config: Config, changes: dict[str, str]) -> None:
    with pytest.raises(SystemExit, match="refused"):
        schema.apply(replace(config, **changes))
