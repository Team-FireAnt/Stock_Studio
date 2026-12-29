"""파일을 넣고 PostgreSQL에 저장될 때까지 전체를 돌린다.

TEST_DATABASE_URL이 없으면 건너뛴다.
"""

import os
from pathlib import Path

import pytest

from knowledge_graph.supply import __main__ as program
from knowledge_graph.supply.input_files import (
    TIME_FILE_NAME,
    read_disclosures,
)
from knowledge_graph.supply.supply_graph import create_supply_graph
from knowledge_graph.tests.helpers import create_disclosure_row

needs_database = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL is not set",
)

CORRECTION = create_disclosure_row(
    rcept_no="20260302800011", rcept_dt="2026-03-02",
    report_nm="[기재정정]단일판매ㆍ공급계약체결", origin_dt="2026-01-14",
    end_dt="2026-06-30",
)
UNKNOWN = create_disclosure_row(
    rcept_no="20260303800001", rcept_dt="2026-03-03",
    counterparty="ABC Trading", end_dt=None,
)


def test_summary_shows_counts_without_saving(input_files, capsys):
    files = input_files(create_disclosure_row(), CORRECTION, UNKNOWN)
    assert program.main([*files, "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "공시: 3건 (2026-01-14 ~ 2026-03-03)" in output
    assert "관계 줄: 2줄, 회사 짝: 1쌍" in output
    assert "종료일이 빈 공시: 1건" in output
    assert "1  ABC Trading (목록에 없음)" in output


def test_v8_new_disclosure_is_known_from_the_received_moment(
    input_files, companies
):
    """파일을 읽어 관계를 만들 때까지 받은 시각이 이어지는지 본다."""
    row = create_disclosure_row(
        rcept_no="20261229800001", rcept_dt="2026-12-29",
        end_dt="2027-12-31", received_at=1798506040,
    )
    path, _ = input_files(row)
    graph = create_supply_graph(
        read_disclosures(Path(path)).disclosures, companies, {}
    )
    (line,) = graph.relations
    assert line.known_at.isoformat() == "2026-12-29T10:01:40+09:00"


def test_v8_summary_counts_where_the_time_came_from(input_files, capsys):
    received = create_disclosure_row(
        rcept_no="20261229800001", rcept_dt="2026-12-29",
        received_at=1798506040,
    )
    timed = create_disclosure_row(rcept_no="20260114800029")
    files = input_files(create_disclosure_row(), timed, received)
    times = "20260114800029\t14:33\n20261229800001\t10:00\n"
    Path(files[0]).with_name(TIME_FILE_NAME).write_text(
        times, encoding="utf-8"
    )
    assert program.main([*files, "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "받은 시각을 쓴 공시: 1건" in output
    assert "나온 시각을 쓴 공시: 1건" in output
    assert "시각을 몰라 다음 날 0시로 둔 공시: 1건" in output


def test_v6_missed_name_of_checked_stock_is_shown(input_files, capsys):
    row = create_disclosure_row(counterparty="SK하이닉스 이천 구매")
    assert program.main([*input_files(row), "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "못 이은 것 1건" in output


def test_missing_database_setting_is_an_error(
    input_files, capsys, monkeypatch
):
    monkeypatch.delenv("GRAPH_DATABASE_URL", raising=False)
    assert program.main(input_files(create_disclosure_row())) == 1
    assert "GRAPH_DATABASE_URL" in capsys.readouterr().err


@needs_database
def test_v7_saved_lines_keep_order_and_time(input_files, database):
    files = input_files(CORRECTION, create_disclosure_row(), UNKNOWN)
    assert program.main(files) == 0
    rows = database.execute(
        "SELECT from_id, to_id, contract_id, status, valid_until::text,"
        " extract(epoch FROM known_at)::bigint FROM relations"
        " ORDER BY line_no"
    ).fetchall()
    assert rows == [
        ("042700", "000660", "20260114800028", "active", "2026-04-01",
         1768402800),
        ("042700", "000660", "20260114800028", "active", "2026-06-30",
         1772463600),
    ]


@needs_database
def test_v8_saved_line_uses_the_disclosed_time(
    input_files, database, tmp_path
):
    files = input_files(create_disclosure_row())
    times = "20260114800028\t14:33\n"
    (tmp_path / "disclosure_times.tsv").write_text(times, encoding="utf-8")
    assert program.main(files) == 0
    known_at = database.execute(
        "SELECT to_char(known_at AT TIME ZONE 'Asia/Seoul',"
        " 'YYYY-MM-DD HH24:MI:SS') FROM relations"
    ).fetchall()
    assert known_at == [("2026-01-14 14:34:00",)]


@needs_database
def test_every_table_is_filled(input_files, database):
    program.main(input_files(create_disclosure_row(), UNKNOWN))
    contracts = database.execute(
        "SELECT disclosure_id, contract_id FROM processed_disclosures"
        " ORDER BY disclosure_id"
    ).fetchall()
    assert contracts == [("20260114800028", "20260114800028"),
                         ("20260303800001", "20260303800001")]
    issue = database.execute("SELECT reason FROM disclosure_issues").fetchall()
    assert issue == [("종료일 모름",)]
    name = database.execute("SELECT written_name FROM unmatched_names")
    assert name.fetchall() == [("ABC Trading",)]
    start = database.execute("SELECT data_start::text FROM graph_info")
    assert start.fetchall() == [("2026-01-14",)]
    stocks = database.execute("SELECT count(*) FROM stocks").fetchone()
    assert stocks == (13,)


@needs_database
def test_running_twice_does_not_add_lines(input_files, database):
    files = input_files(create_disclosure_row(), CORRECTION)
    program.main(files)
    program.main(files)
    count = database.execute("SELECT count(*) FROM relations").fetchone()
    assert count == (2,)


def _find_signals(database):
    return [
        signal.channel for signal in database.notifies(timeout=0.3)
    ]


@needs_database
def test_v66_saves_keywords_in_list_order(input_files, database):
    row = create_disclosure_row(detail="HBM 제조용 'TC BONDER' 장비 수주")
    for _ in range(2):
        program.main(input_files(row, UNKNOWN))
        keywords = database.execute(
            "SELECT position, keyword FROM relation_keywords ORDER BY 1"
        ).fetchall()
        assert keywords == [(0, "반도체 제조장비"), (1, "HBM")]


@needs_database
def test_saving_sends_one_signal(input_files, database):
    database.execute("LISTEN graph_changed")
    program.main(input_files(create_disclosure_row()))
    assert _find_signals(database) == ["graph_changed"]


@needs_database
def test_failed_save_keeps_the_old_graph(
    input_files, database, monkeypatch, capsys
):
    from knowledge_graph.supply import postgres_store

    files = input_files(create_disclosure_row())
    program.main(files)
    row = postgres_store._create_relation_row
    monkeypatch.setattr(
        postgres_store, "_create_relation_row",
        lambda relation: (*row(relation)[:5], "wrong", *row(relation)[6:]),
    )
    database.execute("LISTEN graph_changed")
    assert program.main(files) == 1
    assert _find_signals(database) == []
    assert "postgres" in capsys.readouterr().err
    status = database.execute("SELECT status FROM relations").fetchall()
    assert status == [("active",)]
