"""백테스트가 읽는 1분봉 파일(docs/interfaces.md 7장)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from market_data import bar_files
from market_data.bar_files import MINUTE_BAR
from market_data.minute_bars import make_bars
from market_data.sample_market import SampleMarket
from tests.market_data.helpers import same

NOVEMBER, DECEMBER, LAST = date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)
CODE = "990030"


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(bar_files, "FOLDER", tmp_path / "bars")
    return tmp_path / "bars"


@pytest.fixture
def bars(market: SampleMarket) -> dict[date, np.ndarray]:
    found = {}
    for day in (NOVEMBER, DECEMBER, LAST):
        ticks = market.ticks(CODE, day)
        found[day] = make_bars(ticks.ts, ticks.price, ticks.volume, ticks.cum_volume, ticks.prev_close)
    return found


def test_reads_back_what_was_written(folder: Path, bars: dict[date, np.ndarray]) -> None:
    for day, rows in bars.items():
        bar_files.write_day(day, {CODE: rows})
    assert same(bar_files.read_minute_bars(CODE, DECEMBER, DECEMBER), bars[DECEMBER])
    assert same(bar_files.read_minute_bars(CODE, NOVEMBER, LAST), np.concatenate(list(bars.values())))
    assert bar_files.read_minute_bars(CODE, NOVEMBER, LAST).dtype == MINUTE_BAR
    assert bar_files.ready_days(NOVEMBER, LAST) == [NOVEMBER, DECEMBER, LAST]
    assert bar_files.ready_days(DECEMBER, DECEMBER) == [DECEMBER]


def test_nothing_is_an_empty_array(folder: Path) -> None:
    assert same(bar_files.read_minute_bars("990999", NOVEMBER, LAST), np.zeros(0, MINUTE_BAR))
    assert same(bar_files.read_bars_before("990999", LAST, 100), np.zeros(0, MINUTE_BAR))
    assert bar_files.ready_days(NOVEMBER, LAST) == []


def test_bars_before_a_day_cross_months(folder: Path, bars: dict[date, np.ndarray]) -> None:
    for day, rows in bars.items():
        bar_files.write_day(day, {CODE: rows})
    before = np.concatenate([bars[NOVEMBER], bars[DECEMBER]])
    count = len(bars[DECEMBER]) + 5
    assert same(bar_files.read_bars_before(CODE, LAST, count), before[-count:])
    assert same(bar_files.read_bars_before(CODE, LAST, 100_000), before)  # 모자라면 있는 만큼
    assert len(bar_files.read_bars_before(CODE, LAST, 0)) == 0


def test_writing_a_day_again_changes_only_that_day(folder: Path, bars: dict[date, np.ndarray]) -> None:
    for day, rows in bars.items():
        bar_files.write_day(day, {CODE: rows})
    fixed = bars[DECEMBER][:10].copy()
    fixed["close"] += 5
    bar_files.write_day(DECEMBER, {CODE: fixed})
    assert same(bar_files.read_minute_bars(CODE, DECEMBER, DECEMBER), fixed)
    assert same(bar_files.read_minute_bars(CODE, LAST, LAST), bars[LAST])
    assert not list(folder.rglob("*.new"))


def test_a_half_written_day_is_not_ready(folder: Path, bars: dict[date, np.ndarray]) -> None:
    bar_files.write_bars({CODE: bars[DECEMBER]}, DECEMBER, DECEMBER)
    assert bar_files.ready_days(NOVEMBER, LAST) == []


def test_forgetting_a_day(folder: Path, bars: dict[date, np.ndarray]) -> None:
    for day in (DECEMBER, LAST):
        bar_files.write_day(day, {CODE: bars[day]})
    bar_files.forget_days([LAST])
    assert bar_files.ready_days(NOVEMBER, LAST) == [DECEMBER]
    assert len(bar_files.read_minute_bars(CODE, LAST, LAST)) == 0
    assert same(bar_files.read_minute_bars(CODE, DECEMBER, DECEMBER), bars[DECEMBER])


def test_the_list_of_share_changes(folder: Path) -> None:
    """목록이 없는 것과, 목록은 있는데 바뀐 종목이 없는 것은 다르다."""
    assert bar_files.share_changes() is None
    bar_files.write_share_changes({})
    assert bar_files.share_changes() == {}
    bar_files.write_share_changes({CODE: [LAST, NOVEMBER]})
    assert bar_files.share_changes() == {CODE: [NOVEMBER, LAST]}
