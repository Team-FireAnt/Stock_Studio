from datetime import date

import pytest

from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.price_reaction.price_files import (
    DailyBar,
    MinuteClose,
    read_indices,
    read_markets,
    read_prices,
)


def _write(directory, **files):
    for name, text in files.items():
        (directory / f"{name}.tsv").write_text(text, encoding="utf-8")


def test_v15_keeps_prices_of_each_stock_apart(tmp_path):
    _write(
        tmp_path,
        daily="A\t20260102\t10\t5\t50\nB\t20260102\t20\t6\t60\n"
              "D\t20260102\t40\t8\t80\n",
        krx_daily="B\t20260102\t19\t6\nC\t20260102\t1\t1\n"
                  "D\t20260102\t39\t0\n",
        minute_close="A\t20260102\t9\t10\nD\t20260102\t38\t40\n",
    )
    first, second, last = read_prices(tmp_path, {"A", "B", "D"})
    day = date(2026, 1, 2)
    assert first.daily_bars == {day: DailyBar(10, 5, 50)}
    assert first.krx_closes == {}
    assert first.minute_closes == {day: MinuteClose(9, 10)}
    assert (second.stock_code, second.krx_closes) == ("B", {day: 19})
    # 거래량이 0이면 그날 KRX에서 거래된 가격이 아니다.
    assert last.krx_closes == {}


def test_v15_reads_only_wanted_stocks(tmp_path):
    _write(
        tmp_path,
        daily="A\t20260102\t10\t5\t50\nB\t20260102\t20\t6\t60\n",
        krx_daily="A\t20260102\t1\t1\nB\t20260102\t2\t1\n", minute_close="",
    )
    (prices,) = read_prices(tmp_path, {"B"})
    assert prices.krx_closes == {date(2026, 1, 2): 2}


def test_v13_reads_index_of_each_market(tmp_path):
    _write(tmp_path, index="KOSPI\t20260102\t10.5\nKOSDAQ\t20260102\t7\n")
    assert read_indices(tmp_path / "index.tsv") == {
        "KOSPI": {date(2026, 1, 2): 10.5}, "KOSDAQ": {date(2026, 1, 2): 7.0},
    }


def test_v20_missing_file_is_an_error(tmp_path):
    with pytest.raises(PriceError, match="index_daily.tsv"):
        read_indices(tmp_path / "index_daily.tsv")


def test_v20_broken_line_tells_where_it_is(tmp_path):
    _write(tmp_path, markets="A\tKOSPI\nB\n")
    with pytest.raises(PriceError, match="markets.tsv:2"):
        read_markets(tmp_path / "markets.tsv")
