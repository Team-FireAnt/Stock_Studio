"""LS가 준 옛 봉을 우리 표로 옮기기(명세 2번 "처음 한 번 채울 것", 지금-규칙 3번). 표와 값은 모두 지어낸 것이다."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

import pytest

from market_data import bar_files, db, old_bars, sample_rows, share_changes
from market_data.config import Config
from market_data.minute_store import MarketOpen, MinuteStore
from market_data.old_bars import OldBars, WrongCount
from market_data.sample_market import SampleMarket
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import start_program

CODE, OTHER = "990010", "990030"
FIRST, SECOND, THIRD, FOURTH = date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)  # 금, 월, 화, 수
MINUTE_COLUMNS = ["symbol", "ts", "open", "high", "low", "close", "volume", "value"]
DAY_COLUMNS = ["symbol", "day", *MINUTE_COLUMNS[2:]]


@pytest.fixture
def ls(config: Config, client: db.Client, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> Iterator[Config]:
    """비어 있는 LS 봉 표 두 개와 장이 끝난 저녁."""
    monkeypatch.setattr(bar_files, "FOLDER", config.bars)
    set_clock(20, 40)
    prices = "open UInt32, high UInt32, low UInt32, close UInt32, volume UInt64, value UInt64"
    client.command(f"CREATE TABLE ls_candles_minute (symbol LowCardinality(String), ts DateTime('Asia/Seoul'), {prices}) ENGINE = ReplacingMergeTree ORDER BY (symbol, ts)")
    client.command(f"CREATE TABLE ls_candles_daily (symbol LowCardinality(String), day Date, {prices}) ENGINE = ReplacingMergeTree ORDER BY (symbol, day)")
    yield config
    client.command("DROP TABLE ls_candles_minute SYNC")
    client.command("DROP TABLE ls_candles_daily SYNC")


def add_minutes(client: db.Client, code: str, day: date, *bars: tuple[str, int, int]) -> None:
    """(끝난 시각, 종가, 거래량). 시가, 고가, 저가는 종가에서 10원 안이다."""
    rows = []
    for ended, close, volume in bars:
        hour, minute = map(int, ended.split(":"))
        rows.append((code, clock.at(day, hour, minute), close - 5, close + 10, close - 10, close, volume, close * volume))
    client.insert("ls_candles_minute", rows, column_names=MINUTE_COLUMNS, column_type_names=["LowCardinality(String)", "DateTime('Asia/Seoul')", *["UInt32"] * 4, *["UInt64"] * 2])


def add_day(client: db.Client, code: str, day: date, close: int, volume: int = 1_000) -> None:
    client.insert("ls_candles_daily", [(code, day, close - 5, close + 10, close - 10, close, volume, close * volume)], column_names=DAY_COLUMNS, column_type_names=["LowCardinality(String)", "Date", *["UInt32"] * 4, *["UInt64"] * 2])


def add_both(client: db.Client, code: str, day: date, close: int, ratio: int = 1) -> None:
    """하루에 봉 두 개. ratio는 1분봉 가격이 일봉 가격의 몇 배인지다."""
    add_minutes(client, code, day, ("09:01", close * ratio - 20, 10), ("15:30", close * ratio, 30))
    add_day(client, code, day, close)


def stored(client: db.Client, code: str = CODE) -> list[tuple[Any, ...]]:
    sql = "SELECT formatDateTime(time, '%m-%d %H:%i'), formatDateTime(bar_close_time, '%H:%i'), session, open, high, low, close, volume, traded_value, prev_close FROM candles_minute FINAL WHERE code = {code:String} ORDER BY time"
    return client.query(sql, parameters={"code": code}).result_rows


def changes(client: db.Client) -> list[tuple[Any, ...]]:
    return client.query("SELECT code, day, round(ratio, 3), source FROM share_changes FINAL ORDER BY code, day").result_rows


def move(config: Config, first: date = FIRST, last: date = FOURTH, again: bool = False) -> None:
    OldBars(config, first, last).run(again)


def test_bars_start_a_minute_before_they_end(ls: Config, client: db.Client) -> None:
    """15:30으로 적힌 봉만 그대로 15:30에 둔다. 거래가 없던 분은 뺀다."""
    add_minutes(client, CODE, FIRST, ("08:01", 1_000, 5), ("09:00", 1_010, 5), ("09:01", 1_020, 5), ("09:02", 1_020, 0), ("15:20", 1_030, 5), ("15:30", 1_040, 50), ("15:41", 1_050, 5), ("20:00", 1_060, 5))
    move(ls)
    assert [row[:3] for row in stored(client)] == [
        ("11-27 08:00", "08:01", "pre"), ("11-27 08:59", "09:00", "pre"), ("11-27 09:00", "09:01", "regular"), ("11-27 15:19", "15:20", "regular"),
        ("11-27 15:30", "15:31", "regular"), ("11-27 15:40", "15:41", "after"), ("11-27 19:59", "20:00", "after"),
    ]  # fmt: skip
    assert stored(client)[0][3:] == (995, 1_010, 990, 1_000, 5, 5_000, None)  # 앞날의 봉이 없으면 전날 종가를 모른다


def test_a_late_closing_trade_joins_the_closing_bar(ls: Config, client: db.Client) -> None:
    add_minutes(client, CODE, FIRST, ("15:30", 1_000, 50), ("15:31", 1_030, 7))
    move(ls)
    [bar] = stored(client)
    assert bar == ("11-27 15:30", "15:31", "regular", 995, 1_040, 990, 1_030, 57, 57_210, None)


def test_values_in_millions_become_won(ls: Config, client: db.Client) -> None:
    add_minutes(client, CODE, FIRST, ("09:01", 70_000, 100))
    client.insert("ls_candles_minute", [(CODE, clock.at(FIRST, 9, 2), 70_000, 70_000, 70_000, 70_000, 1_000, 70)], column_names=MINUTE_COLUMNS, column_type_names=["LowCardinality(String)", "DateTime('Asia/Seoul')", *["UInt32"] * 4, *["UInt64"] * 2])
    client.insert("ls_candles_daily", [(CODE, FIRST, 70_000, 70_000, 70_000, 70_000, 1_100, 77)], column_names=DAY_COLUMNS, column_type_names=["LowCardinality(String)", "Date", *["UInt32"] * 4, *["UInt64"] * 2])
    move(ls)
    assert [row[8] for row in stored(client)] == [7_000_000, 70_000_000]
    assert client.query("SELECT traded_value FROM candles_day FINAL").result_rows == [(77_000_000,)]


def test_the_close_of_the_day_before_is_the_last_regular_bar(ls: Config, client: db.Client) -> None:
    """09:00~15:30에 시작한 마지막 봉이다. 거래가 멈췄던 종목은 마지막으로 거래된 날의 것이고, 20일이 넘으면 모른다."""
    old = date(2026, 11, 9)
    add_minutes(client, OTHER, old, ("15:30", 500, 5))
    add_minutes(client, OTHER, SECOND, ("09:01", 510, 5))  # 21일 뒤
    add_minutes(client, OTHER, FOURTH, ("09:01", 520, 5))  # 이틀 뒤. 하루는 거래가 없었다
    add_minutes(client, CODE, FIRST, ("08:01", 990, 5), ("15:30", 1_000, 5), ("15:50", 1_100, 5))
    add_minutes(client, CODE, SECOND, ("09:01", 1_020, 5), ("09:02", 1_030, 5))
    move(ls, first=old)
    assert [(row[0][:5], row[9]) for row in stored(client)] == [("11-27", None)] * 3 + [("11-30", 1_000)] * 2
    assert [(row[0][:5], row[9]) for row in stored(client, OTHER)] == [("11-09", None), ("11-30", None), ("12-02", 510)]


def test_finished_days_are_marked_and_copied(ls: Config, client: db.Client) -> None:
    for day in (FIRST, SECOND, THIRD, FOURTH):
        add_both(client, CODE, day, 1_000)
        add_both(client, OTHER, day, 500)
    move(ls)
    assert client.query("SELECT day, bars FROM candles_minute_days FINAL ORDER BY day").result_rows == [(day, 4) for day in (FIRST, SECOND, THIRD, FOURTH)]
    assert bar_files.ready_days(FIRST, FOURTH) == [FIRST, SECOND, THIRD, FOURTH]
    assert bar_files.share_changes() == {}
    bars = bar_files.read_minute_bars(CODE, FIRST, FOURTH)
    assert bars["close"].tolist() == [980, 1_000] * 4 and bars["prev_close"].tolist() == [-1, -1] + [1_000] * 6 and bars["session"].tolist() == [1] * 8


def test_it_goes_on_where_it_stopped(ls: Config, client: db.Client) -> None:
    for day in (FIRST, SECOND, THIRD):
        add_both(client, CODE, day, 1_000)
    move(ls, last=SECOND)
    add_minutes(client, CODE, FIRST, ("10:00", 1_000, 5))  # 끝난 날은 다시 읽지 않는다
    move(ls)
    assert [row[0][:5] for row in stored(client)] == ["11-27", "11-27", "11-30", "11-30", "12-01", "12-01"]
    move(ls, again=True)
    assert [row[0][:5] for row in stored(client)] == ["11-27", "11-27", "11-27", "11-30", "11-30", "12-01", "12-01"]
    assert client.query("SELECT day FROM candles_minute_days FINAL ORDER BY day").result_rows == [(FIRST,), (SECOND,), (THIRD,)]  # 봉이 없는 날은 끝난 날이 아니다


def test_a_day_with_a_different_count_is_not_finished(ls: Config, client: db.Client) -> None:
    """체결로 만들다 만 봉이 남아 있으면 LS의 봉보다 많다."""
    for day in (FIRST, SECOND):
        add_both(client, CODE, day, 1_000)
    client.command(f"INSERT INTO candles_minute (code, time, bar_close_time, session, open, high, low, close, volume, traded_value) VALUES ('{CODE}', toDateTime({clock.at(SECOND, 11)}), toDateTime({clock.at(SECOND, 11, 1)}), 'regular', 1, 1, 1, 1, 1, 1)")
    with pytest.raises(WrongCount, match="2026-11-30"):
        move(ls)
    assert client.query("SELECT day FROM candles_minute_days FINAL").result_rows == [(FIRST,)]


def test_daily_bars_go_back_to_the_beginning(ls: Config, client: db.Client) -> None:
    """1분봉이 시작하기 전의 일봉도 옮긴다. 가격이 0인 줄은 뺀다."""
    for day, close in ((date(1995, 5, 2), 300), (date(1995, 5, 3), 310), (FIRST, 1_000), (DAY, 9_000)):
        add_day(client, CODE, day, close)
    client.insert("ls_candles_daily", [(CODE, date(1995, 5, 4), 0, 0, 0, 310, 0, 0)], column_names=DAY_COLUMNS, column_type_names=["LowCardinality(String)", "Date", *["UInt32"] * 4, *["UInt64"] * 2])
    move(ls)
    rows = client.query("SELECT day, open, high, low, close, volume, traded_value, prev_close FROM candles_day FINAL ORDER BY day").result_rows
    assert rows == [
        (date(1995, 5, 2), 295, 310, 290, 300, 1_000, 300_000, None),
        (date(1995, 5, 3), 305, 320, 300, 310, 1_000, 310_000, 300),
        (FIRST, 995, 1_010, 990, 1_000, 1_000, 1_000_000, 310),
    ]


# --- 주식 수가 바뀐 날 ---


def test_a_split_is_the_day_the_ratio_changes(ls: Config, client: db.Client) -> None:
    """11월 30일까지 1주이던 것이 12월 1일에 5주가 됐다. 일봉은 지금 주식 수로 고쳐져 있고 1분봉은 그때 가격이다."""
    for day, ratio in ((FIRST, 5), (SECOND, 5), (THIRD, 1), (FOURTH, 1)):
        add_both(client, CODE, day, 1_000, ratio)
        add_both(client, OTHER, day, 500)
    move(ls)
    assert changes(client) == [(CODE, THIRD, 5.0, "daily")]
    assert bar_files.share_changes() == {CODE: [THIRD]}
    assert [row[6] for row in stored(client)] == [4_980, 5_000] * 2 + [980, 1_000] * 2  # 1분봉은 고치지 않는다


def test_a_day_that_only_jumps_is_not_a_split() -> None:
    days = [date(2026, 3, day) for day in range(2, 12)]
    assert share_changes.find_in_ratios(CODE, days, [1, 1, 1.09, 1, 1, 1.04, 0.96, 1, 1, 1]) == []
    [found] = share_changes.find_in_ratios(CODE, days, [2, 2.02, 2, 2.2, 2, 1, 1, 1.01, 1, 1])
    assert (found.day, found.ratio) == (days[5], 2)
    [found] = share_changes.find_in_ratios(CODE, days, [0.1] * 9 + [1])  # 마지막 날에 열 주가 한 주가 됐다
    assert (found.day, round(found.ratio, 3)) == (days[9], 0.1)
    assert share_changes.find_in_ratios(CODE, [], []) == []


def test_a_person_has_the_last_word(ls: Config, client: db.Client) -> None:
    """사람이 아니라고 적은 날은 다시 돌려도 되살아나지 않는다."""
    for day, ratio in ((FIRST, 5), (SECOND, 1), (THIRD, 1), (FOURTH, 1)):
        add_both(client, CODE, day, 1_000, ratio)
    move(ls)
    client.command(f"INSERT INTO share_changes (code, day, ratio, source) VALUES ('{CODE}', '{SECOND}', 1, 'hand'), ('{OTHER}', '{THIRD}', 2, 'hand')")
    move(ls, again=True)
    assert changes(client) == [(CODE, SECOND, 1.0, "hand"), (OTHER, THIRD, 2.0, "hand")]
    assert bar_files.share_changes() == {OTHER: [THIRD]}


def test_a_split_on_the_first_day_made_from_trades(ls: Config, client: db.Client, market: SampleMarket) -> None:
    """체결로 만든 날을 먼저 저장했어도, 옛 봉을 옮긴 뒤에 다시 보고 찾는다. 옛 일봉까지 새 주식 수에 맞춘다."""
    before = date(2026, 12, 29)
    for code, ratio in ((CODE, 2), (OTHER, 1), ("990400", 1)):
        db.insert_rows(client, "ticks_trade", sample_rows.TICK_COLUMNS, sample_rows.tick_rows(market.ticks(code, DAY)))
        add_minutes(client, code, before, ("15:30", market.prev_close(code, DAY) * ratio, 30))
        add_day(client, code, before, market.prev_close(code, DAY) * ratio)
    MinuteStore(ls).store(DAY)
    assert changes(client) == []
    base = market.prev_close(CODE, DAY)
    for _ in range(2):  # 두 번 돌려도 일봉을 두 번 나누지 않는다
        move(ls, first=before, last=before, again=True)
        assert changes(client) == [(CODE, DAY, 2.0, "ticks")]
        assert client.query(f"SELECT close, volume, traded_value FROM candles_day FINAL WHERE code = '{CODE}' AND day = '{before}'").result_rows == [(base, 2_000, base * 2 * 1_000)]
    assert client.query(f"SELECT close FROM candles_minute FINAL WHERE code = '{CODE}' AND toDate(time) = '{before}'").result_rows == [(base * 2,)]
    assert bar_files.share_changes() == {CODE: [DAY]}


# --- 명령 ---


def test_it_stops_when_the_market_opens(ls: Config, client: db.Client, set_clock: Callable[..., None]) -> None:
    add_both(client, CODE, FIRST, 1_000)
    set_clock(8)
    with pytest.raises(MarketOpen):
        move(ls)
    assert stored(client) == []


def test_wrong_guesses_stop_before_anything_moves(ls: Config, client: db.Client) -> None:
    add_both(client, CODE, FIRST, 1_000)
    client.command("ALTER TABLE ls_candles_daily RENAME COLUMN value TO amount SETTINGS mutations_sync = 1")
    with pytest.raises(SystemExit, match=r"ls_candles_daily has no column value \(found: symbol, day, open, high, low, close, volume, amount\)"):
        move(ls)
    assert stored(client) == [] and changes(client) == []


def test_the_command(ls: Config, client: db.Client) -> None:
    add_both(client, CODE, FIRST, 1_000)
    program = start_program("market_data.old_bars", ls, "--from", str(FIRST), "--to", str(FOURTH))
    output, _ = program.communicate(timeout=30)
    assert program.returncode == 0, output
    assert "no bars for these trading days: 2026-11-30\n" in output and "no bars for these trading days: 2026-12-01, 2026-12-02\n" in output
    assert bar_files.ready_days(FIRST, FOURTH) == [FIRST]
    assert old_bars.FIRST_DAY == date(2026, 1, 2)
