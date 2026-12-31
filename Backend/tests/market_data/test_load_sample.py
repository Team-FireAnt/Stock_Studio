"""시험 자료 넣기. 두 번 돌려도 같고, 시험 날만 다시 시작할 수 있고, 시험용이 아닌 곳은 건드리지 않는다."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import pytest
import redis

from market_data import bar_files, db, load_sample, sample_rows, schema
from market_data.config import Config
from market_data.sample_market import SampleMarket
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import made_ticks, send

SMALL = ["--days", "2", "--tick-days", "1", "--book-days", "1", "--workers", "1"]
BEFORE = date(2026, 12, 29)


@pytest.fixture
def here(config: Config, monkeypatch: pytest.MonkeyPatch) -> Config:
    """프로그램이 환경 변수로 이 시험의 자리를 찾게 한다."""
    for name, value in {"MARKET_SOURCE": "sample", "CLICKHOUSE_DB": config.clickhouse_db, "REDIS_URL": config.redis_url, "MARKET_QUEUE_PREFIX": config.queue_prefix}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(load_sample.configuration, "load", lambda load=load_sample.configuration.load: load(var=config.var))
    return config


def contents(client: db.Client, until: date | None = None) -> dict[str, tuple[int, int]]:
    """표마다 줄 수와 내용의 합. until을 주면 그날 앞의 것만."""
    found = {}
    for table in load_sample.HISTORY_TABLES:
        names = [row[0] for row in client.query(f"SELECT name FROM system.columns WHERE database = currentDatabase() AND table = '{table}'").result_rows]
        kept = ", ".join(name for name in names if name not in ("recv_ts", "saved", "updated"))
        column = next((name for name in ("ts", "time", "day") if name in names), None)
        where = f"WHERE {column} < '{until}'" if until and column else ""
        found[table] = client.query(f"SELECT count(), sum(cityHash64({kept})) FROM {table} FINAL {where}" if "Replacing" in _engine(client, table) else f"SELECT count(), sum(cityHash64({kept})) FROM {table} {where}").result_rows[0]
    return found


def _engine(client: db.Client, table: str) -> str:
    return client.query(f"SELECT engine FROM system.tables WHERE database = currentDatabase() AND name = '{table}'").result_rows[0][0]


def test_loading_twice_is_harmless(here: Config, client: db.Client, capsys: pytest.CaptureFixture[str]) -> None:
    load_sample.main(SMALL)
    first = contents(client)
    assert first["candles_minute_days"][0] == 2 and first["candles_day"][0] > 40 * 900 and all(first[table][0] for table in ("ticks_trade", "ticks_orderbook", "market_index", "news_articles", "dart_disclosures", "stock_info"))
    assert bar_files.ready_days(date(2026, 1, 1), DAY, here.bars) == [date(2026, 12, 28), BEFORE]
    capsys.readouterr()
    load_sample.main(SMALL)
    assert "already loaded" in capsys.readouterr().out and contents(client) == first
    load_sample.main([*SMALL, "--force"])
    assert contents(client) == first


def test_the_day_starts_again_from_half_past_nine(here: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """시험 날을 한참 돌린 뒤 다시 시작하면 처음과 똑같다. 지난 기록은 그대로다."""
    load_sample.main(SMALL)
    past = contents(client, until=DAY)
    set_clock(3, day=date(2026, 12, 31))  # 시험 날이 아닌 때에 켜면 09:30까지 넣는다
    load_sample.main(["--today"])
    start = contents(client)
    [(last, count)] = client.query("SELECT max(ts), count() FROM ticks_trade WHERE ts >= '2026-12-30 00:00:00'").result_rows
    assert clock.at(DAY, 9, 29, 50) < last.timestamp() <= clock.at(DAY, 9, 30) and count > 10_000

    # 그날을 20:00까지 돌리고 저녁 일까지 마쳤다
    ticks = market.ticks("990010", DAY)
    db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(ticks)[-5_000:])
    client.insert("tick_gaps", [["g", "990010", DAY, "open"]], column_names=["gap_id", "symbol", "day", "state"])
    client.insert("candles_minute_days", [[DAY, 1]], column_names=["day", "bars"])
    client.insert("market_state", [[f"evening_fill:{DAY}", "{}"]], column_names=["name", "value"])
    client.command("INSERT INTO candles_day SELECT * REPLACE (toDate('2026-12-30') AS day) FROM candles_day WHERE day = '2026-12-29'")
    client.command("INSERT INTO candles_minute SELECT * REPLACE (time + 86400 AS time) FROM candles_minute WHERE time >= '2026-12-29 00:00:00' AND time < '2026-12-30 00:00:00'")
    bar_files.mark_days([DAY], here.bars, 0)
    here.spool.mkdir(parents=True)
    (here.spool / "trades.tsv").write_text("left over", encoding="utf-8")
    with redis.Redis.from_url(here.redis_url) as queue:
        queue.xadd(here.trade_stream, {"a": "1"})
        queue.xadd(here.fill_stream, {"a": "1"})
        assert contents(client) != start

        load_sample.main(["--today"])
        assert contents(client) == start and contents(client, until=DAY) == past
        assert not queue.exists(here.trade_stream, here.fill_stream)
    assert bar_files.ready_days(date(2026, 1, 1), DAY, here.bars) == [date(2026, 12, 28), BEFORE] and not here.spool.exists()


def test_the_day_can_start_at_another_time(here: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    """시계가 이미 시험 날의 장중이면 지금까지 넣는다. 프로그램만 껐다 켤 때 빈 시간이 생기지 않는다."""
    set_clock(10, 15)
    load_sample.main(["--today"])
    last = client.query("SELECT max(ts) FROM ticks_trade").result_rows[0][0].timestamp()
    assert clock.at(DAY, 10, 14, 50) < last <= clock.now()


@pytest.mark.parametrize("arguments", [[], ["--today"], ["--force"]])
@pytest.mark.parametrize(("name", "value"), [("MARKET_SOURCE", "live"), ("CLICKHOUSE_HOST", "db.example.com"), ("REDIS_URL", "redis://queue.example.com:6379/0")])
def test_it_only_runs_on_this_computer(here: Config, monkeypatch: pytest.MonkeyPatch, arguments: list[str], name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match="refused"):
        load_sample.main(arguments)


@pytest.mark.parametrize("arguments", [[], ["--today"], ["--force"]])
def test_rows_it_did_not_make_are_left_alone(here: Config, client: db.Client, market: SampleMarket, arguments: list[str]) -> None:
    db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(market.ticks("990010", DAY))[:10])
    with pytest.raises(SystemExit, match="refused"):
        load_sample.main(arguments)
    assert client.query("SELECT count() FROM ticks_trade").result_rows == [(10,)]
    schema.mark(client, here.clickhouse_db)


async def test_another_queue_is_not_touched(here: Config, market: SampleMarket) -> None:
    """앞 글자가 다른 큐는 다른 사람의 것이다."""
    name = f"{here.trade_stream}:other"
    ticks = made_ticks(market.ticks("990010", DAY), 0, 3)
    await send(here, ticks)
    with redis.Redis.from_url(here.redis_url) as queue:
        queue.xadd(name, {"a": "1"})
        load_sample.main(["--today"])
        assert queue.xlen(name) == 1 and not queue.exists(here.trade_stream)
