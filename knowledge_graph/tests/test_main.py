"""파일을 넣고 PostgreSQL에 저장될 때까지 전체를 돌린다.

TEST_DATABASE_URL이 없으면 건너뛴다. 시험마다 스키마를 새로 만들고 지워서
그 데이터베이스의 다른 표는 건드리지 않는다.
"""

import json
import os
import uuid
from dataclasses import asdict

import pytest

from knowledge_graph.supply import __main__ as program
from knowledge_graph.tests.helpers import create_disclosure_row

URL = os.environ.get("TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(
    not URL, reason="TEST_DATABASE_URL is not set"
)


@pytest.fixture
def input_files(tmp_path, companies):
    company_path = tmp_path / "companies.jsonl"
    company_path.write_text("\n".join(
        json.dumps({
            "corp_eng_name": row.pop("english_name"), **row
        }, ensure_ascii=False)
        for row in map(asdict, companies)
    ), encoding="utf-8")

    def _write(*rows):
        path = tmp_path / "disclosures.jsonl"
        path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        return [str(path), str(company_path)]

    return _write


@pytest.fixture
def database(monkeypatch):
    import psycopg

    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(URL, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
        connection.execute(f"SET search_path TO {schema}")
        monkeypatch.setenv(
            "GRAPH_DATABASE_URL",
            f"{URL}?options=-csearch_path%3D{schema}",
        )
        yield connection
        connection.execute(f"DROP SCHEMA {schema} CASCADE")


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
