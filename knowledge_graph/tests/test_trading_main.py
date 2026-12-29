"""파일을 넣고 PostgreSQL에 저장될 때까지 돌린다. (검증 23, 24, 25)

데이터베이스 시험은 TEST_DATABASE_URL이 없으면 건너뛴다.
"""

import json
import os

import pytest

from knowledge_graph.supply import __main__ as supply_program
from knowledge_graph.tests.helpers import create_disclosure_row
from knowledge_graph.trading import __main__ as program
from knowledge_graph.trading.input_files import (
    CLOSED_COMPANY_PATH,
    read_closed_companies,
)

needs_database = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL is not set",
)
HALT = {"symbol": "001570", "state": "on", "noticed_on": "2026-12-26",
        "halted_on": "2025-03-24"}
TICK = {"symbol": "001570", "day": "2026-12-28"}
QUERY = (
    "SELECT stock_code, closed_on::text, reopened_on::text, reason"
    " FROM trading_gaps ORDER BY stock_code"
)
SAVED = [
    ("001570", "2025-03-24", "2026-12-28", "거래정지"),
    ("005280", "2011-03-30", None, "상장폐지"),
]


@pytest.fixture
def write_files(tmp_path, monkeypatch):
    closed_path = tmp_path / "closed.tsv"
    closed_path.write_text(
        "# 근거\n\n005280\t2011-03-30\t상장폐지\n", encoding="utf-8"
    )
    monkeypatch.setattr(program, "CLOSED_COMPANY_PATH", closed_path)

    def _write(halts, ticks):
        paths = [tmp_path / "halts.jsonl", tmp_path / "ticks.jsonl"]
        for path, rows in zip(paths, [halts, ticks]):
            text = "\n".join(map(json.dumps, rows))
            path.write_text(text, encoding="utf-8")
        return [str(path) for path in paths]

    return _write


def test_summary_is_shown_without_saving(write_files, capsys):
    assert program.main([*write_files([HALT], [TICK]), "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "지금 끊긴 회사: 상장폐지 1곳 / 다시 열린 기록: 1건" in output


@pytest.mark.parametrize(("halts", "ticks", "message"), [
    ([], [TICK], "expected halted stocks"),
    ([HALT | {"state": "off"}], [TICK], "expected halted stocks"),
    ([HALT], [], "expected tick days"),
    ([HALT | {"state": "?"}], [TICK], "halts.jsonl:1"),
])
def test_v24_wrong_input_is_an_error(
    write_files, capsys, halts, ticks, message
):
    assert program.main([*write_files(halts, ticks), "--dry-run"]) == 1
    assert message in capsys.readouterr().err


def test_closed_company_file_is_readable():
    companies = read_closed_companies(CLOSED_COMPANY_PATH)
    codes = [company.stock_code for company in companies]
    assert len(codes) == len(set(codes))
    assert {company.reason for company in companies} == {"상장폐지", "코넥스"}


@needs_database
def test_v23_running_twice_saves_the_same(write_files, database):
    files = write_files([HALT], [TICK])
    for _ in range(2):
        assert program.main(files) == 0
        assert database.execute(QUERY).fetchall() == SAVED


@needs_database
def test_v24_wrong_input_keeps_the_old_gaps(write_files, database):
    program.main(write_files([HALT], [TICK]))
    database.execute("LISTEN graph_changed")
    assert program.main(write_files([], [TICK])) == 1
    assert database.execute(QUERY).fetchall() == SAVED
    assert list(database.notifies(timeout=0.3)) == []


@needs_database
def test_v25_saving_relations_keeps_the_gaps(
    write_files, input_files, database
):
    program.main(write_files([HALT], [TICK]))
    assert supply_program.main(input_files(create_disclosure_row())) == 0
    assert database.execute(QUERY).fetchall() == SAVED


@needs_database
def test_v28_saving_sends_one_signal(write_files, database):
    program.main(write_files([HALT], [TICK]))
    database.execute("LISTEN graph_changed")
    program.main(write_files([HALT], [TICK]))
    signals = [signal.channel for signal in database.notifies(timeout=0.3)]
    assert signals == ["graph_changed"]
