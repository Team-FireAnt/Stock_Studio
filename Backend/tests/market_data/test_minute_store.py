"""저녁에 그날의 1분봉과 일봉을 저장하고 백테스트가 읽을 파일로 복사하기(명세 2번)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from market_data import bar_files, bar_tables, db, minute_store, sample_rows, share_changes
from market_data.collector import EVENING_DONE
from market_data.config import Config
from market_data.minute_bars import make_bars
from market_data.minute_store import MinuteStore, WrongVolume
from market_data.sample_market import SampleMarket
from tests.market_data.conftest import DAY
from tests.market_data.helpers import same, start_program, until

CODES = ("990010", "990030", "990400")
BEFORE = date(2026, 12, 29)


@pytest.fixture
def stored(config: Config, client: db.Client, market: SampleMarket, monkeypatch: pytest.MonkeyPatch) -> Config:
    """이틀치 체결이 들어 있는 DB."""
    monkeypatch.setattr(bar_files, "FOLDER", config.bars)
    for day in (BEFORE, DAY):
        for code in CODES:
            db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(market.ticks(code, day)))
    return config


def truth(market: SampleMarket, code: str, day: date = DAY) -> np.ndarray:
    ticks = market.ticks(code, day)
    return make_bars(ticks.ts, ticks.price, ticks.volume, ticks.cum_volume, ticks.prev_close)


def ready(client: db.Client) -> list[date]:
    return [row[0] for row in client.query("SELECT day FROM candles_minute_days FINAL ORDER BY day").result_rows]


def settle(client: db.Client, day: date) -> None:
    client.insert("market_state", [(f"{EVENING_DONE}:{day}", "{}")], column_names=["name", "value"])


def test_bars_are_stored_and_copied(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(20, 40)
    store = MinuteStore(stored)
    count = store.store(DAY)
    assert ready(client) == [DAY]
    assert count == sum(len(truth(market, code)) for code in CODES)
    totals = dict(client.query("SELECT code, sum(volume) FROM candles_minute FINAL GROUP BY code").result_rows)
    assert totals == {code: int(market.ticks(code, DAY).cum_volume[-1]) for code in CODES}  # 봉의 거래량을 더하면 마지막 누적 거래량이다

    assert store.copy() == [DAY]
    for code in CODES:
        assert same(bar_files.read_minute_bars(code, DAY, DAY), truth(market, code))
    assert bar_files.ready_days(BEFORE, DAY) == [DAY]
    assert store.copy() == []  # 바뀐 것이 없으면 다시 쓰지 않는다


def test_the_daily_bar_ends_with_the_last_trade(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(20, 40)
    store = MinuteStore(stored)
    store.store(BEFORE)
    store.store(DAY)
    rows = client.query("SELECT code, open, high, low, close, volume, traded_value, prev_close FROM candles_day FINAL WHERE day = {day:Date} ORDER BY code", parameters={"day": DAY}).result_rows
    for code, row in zip(CODES, rows, strict=True):
        bars = truth(market, code)
        assert row == (code, bars["open"][0], bars["high"].max(), bars["low"].min(), bars["close"][-1], bars["volume"].sum(), bars["traded_value"].sum(), truth(market, code, BEFORE)["close"][-1])


def test_a_day_that_does_not_add_up_is_not_finished(stored: Config, client: db.Client, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    set_clock(20, 40)
    insert = bar_tables.insert_minutes
    monkeypatch.setattr(bar_tables, "insert_minutes", lambda client, bars: insert(client, {code: [rows[0][:-1]] for code, rows in bars.items()}))
    with pytest.raises(WrongVolume, match="3 stocks"):
        MinuteStore(stored).store(DAY)
    assert ready(client) == []
    assert client.query("SELECT count() FROM candles_day").result_rows == [(0,)]


def test_storing_again_replaces_the_bars(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """빠진 체결을 나중에 채웠으면 그날을 다시 돌린다. 봉은 새 값으로 바뀌고 파일도 따라 바뀐다."""
    set_clock(20, 40)
    hidden = "symbol = '990010' AND ts >= '2026-12-30 10:00:00' AND ts < '2026-12-30 10:05:00'"
    rows = client.query(f"SELECT * FROM ticks_trade WHERE {hidden}")
    client.command(f"DELETE FROM ticks_trade WHERE {hidden} SETTINGS lightweight_deletes_sync = 2")
    store = MinuteStore(stored)
    store.store(DAY)
    store.copy_day(DAY)
    assert not same(bar_files.read_minute_bars("990010", DAY, DAY), truth(market, "990010"))
    client.insert("ticks_trade", rows.result_rows, column_names=rows.column_names)
    store.store(DAY)
    store.copy_day(DAY)
    assert same(bar_files.read_minute_bars("990010", DAY, DAY), truth(market, "990010"))
    assert client.query("SELECT count() - uniqExact(code, time) FROM candles_minute FINAL").result_rows == [(0,)]


def test_a_stock_without_yesterday_uses_the_change(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """어제 체결이 저장되지 않은 종목의 전날 종가는 오늘 체결의 가격 - 전일 대비로 안다."""
    set_clock(20, 40)
    client.command("DELETE FROM ticks_trade WHERE symbol = '990030' AND ts < '2026-12-30 00:00:00' SETTINGS lightweight_deletes_sync = 2")
    MinuteStore(stored).store(DAY)
    assert client.query("SELECT DISTINCT prev_close FROM candles_minute FINAL WHERE code = '990030'").result_rows == [(market.prev_close("990030", DAY),)]


@pytest.mark.parametrize(("hour", "minute"), [(8, 0), (13, 0), (19, 59)])
def test_it_never_runs_while_the_market_is_open(stored: Config, set_clock: Callable[..., None], hour: int, minute: int) -> None:
    set_clock(hour, minute)
    store = MinuteStore(stored)
    assert store.due_days() == []
    with pytest.raises(minute_store.MarketOpen, match="refused"):
        store.store(BEFORE)


def test_today_waits_for_the_evening_fill(stored: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    set_clock(20, 6)
    store = MinuteStore(stored)
    assert store.due_days() == [BEFORE]  # 놓친 날은 바로 한다
    settle(client, DAY)
    assert store.due_days() == [BEFORE, DAY]


def test_it_does_not_wait_forever(stored: Config, set_clock: Callable[..., None]) -> None:
    set_clock(23, 31)
    assert MinuteStore(stored).due_days() == [BEFORE, DAY]


async def test_it_works_by_itself_every_evening(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    set_clock(20, 6)
    monkeypatch.setattr(minute_store, "WAIT_SECONDS", 0.05)
    stop = threading.Event()
    program = threading.Thread(target=minute_store.run, args=(stored, stop))
    program.start()
    try:
        await until(lambda: ready(client) == [BEFORE])
        settle(client, DAY)
        await until(lambda: bar_files.ready_days(BEFORE, DAY) == [BEFORE, DAY])
    finally:
        stop.set()
        program.join(10)
    assert same(bar_files.read_minute_bars("990400", BEFORE, DAY), np.concatenate([truth(market, "990400", BEFORE), truth(market, "990400")]))


def test_the_command_refuses_while_the_market_is_open(stored: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    set_clock(13)
    program = start_program("market_data.minute_store", stored, "--day", str(BEFORE))
    output, _ = program.communicate(timeout=30)
    assert program.returncode == 1 and "refused" in output and "Traceback" not in output
    assert ready(client) == []


def test_the_command_for_one_day(stored: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    set_clock(20, 40)
    program = start_program("market_data.minute_store", stored, "--day", str(DAY))
    output, _ = program.communicate(timeout=30)
    assert program.returncode == 0, output
    assert ready(client) == [DAY] and bar_files.ready_days(BEFORE, DAY) == [DAY]


# --- 주식 수가 바뀐 날 ---


def listed(client: db.Client) -> list[tuple]:
    return client.query("SELECT code, day, round(ratio, 3), source FROM share_changes FINAL ORDER BY code, day").result_rows


def raise_yesterday(client: db.Client, code: str, times: int, day: date = BEFORE) -> None:
    """그날의 가격을 몇 배로 바꾼다. 다음 날 아침에 주식을 그만큼 나눈 것과 같다."""
    client.command(f"ALTER TABLE ticks_trade UPDATE price = price * {times}, change = change * {times} WHERE symbol = '{code}' AND toDate(ts) = '{day}' SETTINGS mutations_sync = 1")


def daily(client: db.Client, code: str, day: date) -> tuple:
    return client.query(f"SELECT open, high, low, close, volume, traded_value FROM candles_day FINAL WHERE code = '{code}' AND day = '{day}'").result_rows[0]


def test_a_split_is_listed_and_older_daily_bars_follow(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """기준 가격이 앞날 종가의 5분의 1이면 1주가 5주가 된 것이다. 일봉은 지금 주식 수에 맞추고, 1분봉은 그때 가격으로 둔다."""
    set_clock(20, 40)
    raise_yesterday(client, "990010", 5)
    store = MinuteStore(stored)
    store.store(BEFORE)
    before = daily(client, "990010", BEFORE)
    assert listed(client) == []
    for _ in range(2):  # 다시 돌려도 두 번 나누지 않는다
        store.store(DAY)
        assert listed(client) == [("990010", DAY, 5.0, "ticks")]
        assert daily(client, "990010", BEFORE) == (*(price / 5 for price in before[:4]), before[4] * 5, before[5])
    assert client.query(f"SELECT prev_close FROM candles_day FINAL WHERE code = '990010' AND day = '{DAY}'").result_rows == [(before[3] / 5,)]
    store.copy()
    assert bar_files.share_changes() == {"990010": [DAY]}
    assert bar_files.read_minute_bars("990010", BEFORE, BEFORE)["close"][-1] == before[3]


def test_a_split_found_by_mistake_is_taken_back(stored: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    """앞날의 기록을 고치고 다시 돌리면 목록에서 빠지고 일봉도 돌아온다."""
    set_clock(20, 40)
    store = MinuteStore(stored)
    store.store(BEFORE)
    before = daily(client, "990010", BEFORE)
    client.command(f"INSERT INTO share_changes (code, day, ratio, source) VALUES ('990010', '{DAY}', 4, 'ticks')")
    client.command(f"INSERT INTO candles_day (code, day, open, high, low, close, volume, traded_value) VALUES ('990010', '{BEFORE}', {before[0] // 4}, {before[1] // 4}, {before[2] // 4}, {before[3] // 4}, {before[4] * 4}, {before[5]})")
    store.store(DAY)
    assert listed(client) == [("990010", DAY, 1.0, "ticks")]
    assert daily(client, "990010", BEFORE) == before
    assert share_changes.read(client) == {}


def test_a_stock_that_did_not_trade_yesterday(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """주식을 나누는 동안 거래가 멈춘다. 멈추기 전의 종가와 견주되, 그사이에 저장이 빠진 날이 있으면 오르내린 것일 수 있어 판단하지 않는다."""
    set_clock(20, 40)
    halted = date(2026, 12, 28)
    for code in CODES:
        db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(market.ticks(code, halted)))
    raise_yesterday(client, "990030", 10, halted)
    client.command(f"DELETE FROM ticks_trade WHERE symbol = '990030' AND toDate(ts) = '{BEFORE}' SETTINGS lightweight_deletes_sync = 2")
    store = MinuteStore(stored)
    store.store(halted)
    store.store(DAY)
    assert listed(client) == []  # 29일이 아직 저장되지 않았다
    store.store(BEFORE)
    store.store(DAY)
    [(code, day, ratio, _)] = listed(client)
    assert (code, day) == ("990030", DAY) and 9 < ratio < 11


def test_an_unfinished_yesterday_proves_nothing(stored: Config, client: db.Client, set_clock: Callable[..., None], caplog: pytest.LogCaptureFixture) -> None:
    """수집기가 앞날 낮에 멈췄으면 남아 있는 마지막 가격은 종가가 아니다. 그때는 많은 종목이 어긋난다."""
    set_clock(20, 40)
    client.command(f"DELETE FROM ticks_trade WHERE ts >= '{BEFORE} 09:10:00' AND ts < '{DAY} 00:00:00' SETTINGS lightweight_deletes_sync = 2")
    raise_yesterday(client, "990010", 2)
    store = MinuteStore(stored)
    store.store(BEFORE)
    store.store(DAY)
    assert listed(client) == [] and "base prices do not match the closes of 2026-12-29" in caplog.text
    assert ready(client) == [BEFORE, DAY]


def test_old_trades_keep_the_change_in_the_original(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """지금 수집기가 넣은 체결은 change가 비어 있고 LS가 보낸 원본만 있다(명세 2번)."""
    set_clock(20, 40)
    for code, number in (("990010", "%s"), ("990030", '"%s"'), ("990400", '"%s"')):
        base = market.prev_close(code, DAY)
        raw = '{"header": {"tr_cd": "US3"}, "body": {"price": "0", "change": ' + number % "' || toString(abs(toInt64(price) - %d)) || '" % base + ', "sign": "'
        client.command(f"ALTER TABLE ticks_trade UPDATE change = NULL, raw = '{raw}' || multiIf(price > {base}, '2', price < {base}, '5', '3') || '\"}}}}' WHERE symbol = '{code}' AND toDate(ts) = '{DAY}' SETTINGS mutations_sync = 1")
    history = MinuteStore(stored).history
    assert history.base_prices(DAY) == {code: market.prev_close(code, DAY) for code in CODES}
    client.command(f"ALTER TABLE ticks_trade UPDATE raw = '' WHERE symbol = '990400' SETTINGS mutations_sync = 1")
    assert MinuteStore(stored).history.base_prices(DAY, ["990400", "990030"]) == {"990400": None, "990030": market.prev_close("990030", DAY)}


# --- 옛 봉이 있는 동안 ---


def test_days_before_the_first_tick_day_are_left_to_the_old_bars(stored: Config, set_clock: Callable[..., None]) -> None:
    """수집을 시작한 날은 체결이 덜 있다. 그날까지는 LS가 준 봉을 옮긴다."""
    set_clock(23, 31)
    assert MinuteStore(replace(stored, first_tick_day=str(DAY))).due_days() == [DAY]


def test_many_days_are_copied_together(stored: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """달이 다르거나 사이에 끝나지 않은 날이 있으면 나눠 쓴다. 그날의 봉은 그대로 둔다."""
    set_clock(20, 40)
    days = [date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 3)]
    assert list(minute_store._group_days(days)) == [days[:2], days[2:3], days[3:]]
    assert list(minute_store._group_days([])) == []
    between = date(2026, 12, 2)
    for day in (*days, between):
        for code in CODES:
            db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(market.ticks(code, day)))
    store = MinuteStore(replace(stored, minute_chunk=2))
    for day in days:
        store.store(day)
    bar_files.write_bars({"990010": truth(market, "990010", between)}, between, between, stored.bars)
    assert store.copy() == days and store.copy() == []
    for code in CODES:
        wanted = [truth(market, code, day) for day in sorted((*days, between)) if day != between or code == "990010"]
        assert same(bar_files.read_minute_bars(code, days[0], days[-1]), np.concatenate(wanted))
    assert bar_files.ready_days(days[0], days[-1]) == days
