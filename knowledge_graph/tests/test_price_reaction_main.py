"""파일을 넣고 결과가 나올 때까지 전체를 돌린다."""

import json
from dataclasses import asdict
from datetime import date

import pytest

from knowledge_graph.price_reaction.__main__ import main
from knowledge_graph.tests.helpers import create_disclosure_row
from knowledge_graph.tests.price_helpers import create_days

DAYS = create_days(10, date(2026, 1, 12))


@pytest.fixture
def directory(tmp_path, companies):
    """한미반도체가 1월 14일에 공시하고 다음 날 3% 오른다."""
    rows = [
        {"corp_eng_name": row.pop("english_name"), **row}
        for row in map(asdict, companies)
    ]
    _write_json(tmp_path / "companies.jsonl", rows)
    _write_json(tmp_path / "disclosures.jsonl", [create_disclosure_row()])
    prices = tmp_path / "prices"
    prices.mkdir()
    closes = [1000 if day <= date(2026, 1, 14) else 1030 for day in DAYS]
    bars = [
        (code, f"{day:%Y%m%d}", close)
        for code in ("000660", "042700") for day, close in zip(DAYS, closes)
    ]
    _write_rows(prices / "daily.tsv", [(*bar, 5, 50) for bar in bars])
    _write_rows(prices / "krx_daily.tsv", [(*bar, 5) for bar in bars])
    _write_rows(prices / "minute_close.tsv", [])
    _write_rows(prices / "markets.tsv", [
        ("000660", "KOSPI"), ("042700", "KOSDAQ"),
    ])
    _write_rows(prices / "contracts.tsv", [
        ("20260114800028", "12.5", "2026-01-14", "2026-04-01"),
    ])
    _write_rows(prices / "disclosure_times.tsv", [
        ("20260114800028", "16:00"),
    ])
    _write_rows(prices / "index_daily.tsv", [
        (market, f"{day:%Y%m%d}", 100) for market in ("KOSPI", "KOSDAQ")
        for day in DAYS
    ])
    return tmp_path


def _write_json(path, rows):
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")


def _write_rows(path, rows):
    lines = ["\t".join(map(str, row)) + "\n" for row in rows]
    path.write_text("".join(lines), encoding="utf-8")


def test_v22_counts_and_saves_one_line_for_each_role(directory, capsys):
    saved = directory / "events.tsv"
    assert main([str(directory), "--save", str(saved)]) == 0
    text = capsys.readouterr().out
    assert text.count("공급계약 공시 1번 중 1번") == 2
    lines = saved.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert all("20260114800028" in line for line in lines[1:])


def test_v22_can_show_one_stock(directory, capsys):
    assert main([str(directory), "--stock", "042700"]) == 0
    text = capsys.readouterr().out
    assert "== 042700 ==" in text
    assert "코스닥보다 더 올랐어요" in text


def test_v20_without_index_there_are_no_numbers(directory, capsys):
    (directory / "prices" / "index_daily.tsv").unlink()
    assert main([str(directory)]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "index_daily.tsv" in output.err


def test_v20_stock_without_price_is_counted_as_missing(directory, capsys):
    _write_rows(directory / "prices" / "markets.tsv", [("000660", "KOSPI")])
    assert main([str(directory)]) == 0
    assert "빠진 종목: 1개" in capsys.readouterr().out


def test_v14_intraday_disclosure_uses_its_own_day(directory, capsys):
    """장중에 나왔으면 1월 13일 종가에서 14일 종가까지라 그대로다."""
    _write_rows(directory / "prices" / "disclosure_times.tsv", [
        ("20260114800028", "14:33"),
    ])
    saved = directory / "events.tsv"
    assert main([str(directory), "--save", str(saved)]) == 0
    assert capsys.readouterr().out.count("공급계약 공시 1번 중 0번") == 2
    line = saved.read_text(encoding="utf-8").splitlines()[1]
    assert "2026-01-13\t2026-01-14" in line


def test_v25_conditions_never_read_later_disclosures(directory, capsys):
    assert main([str(directory), "--conditions"]) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "2021-12-31" in output.err
