"""새 공시를 한 건씩 저장한 결과를 한꺼번에 처리한 결과와 견준다.

TEST_DATABASE_URL이 없으면 건너뛴다.
"""

import json
import os
from datetime import datetime, timedelta

import pytest

from knowledge_graph.supply import __main__ as program
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import parse_disclosures
from knowledge_graph.tests.helpers import create_disclosure_row

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL is not set",
)

FIRST = create_disclosure_row()
CORRECTION = create_disclosure_row(
    rcept_no="20260302800011", rcept_dt="2026-03-02",
    report_nm="[기재정정]단일판매ㆍ공급계약체결", origin_dt="2026-01-14",
    end_dt="2026-06-30",
)
UNKNOWN = create_disclosure_row(
    rcept_no="20260303800001", rcept_dt="2026-03-03",
    counterparty="ABC Trading", end_dt=None,
)
CANCELLATION = create_disclosure_row(
    rcept_no="20260401800009", rcept_dt="2026-04-01", kind="cancelled",
    report_nm="단일판매ㆍ공급계약해지", end_dt="2026-06-30",
    related="2026-01-14 단일판매ㆍ공급계약체결",
)
ROWS = [FIRST, CORRECTION, UNKNOWN, CANCELLATION]

TABLES = {
    "relations": "relation_id, from_id, to_id, contract_id, status,"
                 " valid_until, evidence, source_url",
    "processed_disclosures": "disclosure_id, disclosed_on, contract_id",
    "disclosure_issues": "disclosure_id, reason, detail",
    "unmatched_names": "disclosure_id, written_name, reason",
}


class FakeSource:
    """ClickHouse 대신 쓴다. rows에 더하면 새 공시가 들어온 것이다."""

    def __init__(self, companies, rows):
        self.companies = companies
        self.rows = list(rows)

    def read_companies(self):
        return self.companies

    def read_disclosures(self, since):
        lines = [
            (f"row:{number}", json.dumps(row))
            for number, row in enumerate(self.rows, start=1)
            if row["rcept_dt"] >= since.isoformat()
        ]
        return parse_disclosures(lines, {})


@pytest.fixture
def start(database, companies, monkeypatch):
    from knowledge_graph.supply import live_updater

    # 시험용 공시가 늘 최근 공시로 보이게 한다.
    monkeypatch.setattr(
        live_updater, "_RECENT_DAYS", timedelta(days=36500)
    )

    def _start(*rows):
        source = FakeSource(companies, rows)
        return source, live_updater.LiveUpdater(database, source, {})

    return _start


def _read(database, table):
    return sorted(database.execute(
        f"SELECT {TABLES[table]} FROM {table}"
    ).fetchall())


def _read_times(database):
    return dict(database.execute(
        "SELECT relation_id, known_at FROM relations"
    ).fetchall())


def _find_signals(database):
    return [item.channel for item in database.notifies(timeout=0.3)]


def test_v31_one_by_one_equals_all_at_once(input_files, database, start):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    for row in ROWS[1:]:
        source.rows.append(row)
        assert updater.poll()
    one_by_one = {table: _read(database, table) for table in TABLES}
    assert len(one_by_one["relations"]) == 3
    database.execute("UPDATE processed_disclosures SET saved_at = NULL")
    program.main(input_files(*ROWS))
    assert {table: _read(database, table) for table in TABLES} == one_by_one


def test_v32_new_disclosure_is_known_when_it_is_saved(
    input_files, database, start
):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    before = datetime.now(KOREA_TIME)
    source.rows.append(CORRECTION)
    updater.poll()
    known_at = _read_times(database)["20260302800011:supply:042700:000660"]
    assert before <= known_at <= datetime.now(KOREA_TIME)


def test_v32_signal_is_sent_only_when_relations_change(
    input_files, database, start
):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    database.execute("LISTEN graph_changed")
    updater.poll()
    source.rows.append(UNKNOWN)
    updater.poll()
    assert _find_signals(database) == []
    source.rows.append(CORRECTION)
    updater.poll()
    assert _find_signals(database) == ["graph_changed"]


def test_v33_same_disclosure_is_saved_once(input_files, database, start):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    source.rows += [CORRECTION, CORRECTION]
    updater.poll()
    updater.poll()
    assert len(_read(database, "relations")) == 2


def test_v34_restart_saves_what_was_missed(input_files, database, start):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    source.rows.append(CORRECTION)
    updater.poll()
    old = _read_times(database)
    _, restarted = start(FIRST, CORRECTION, CANCELLATION)
    assert len(_read(database, "relations")) == 2
    restarted.poll()
    new = _read_times(database)
    assert len(new) == 3
    assert old.items() <= new.items()


def test_v34_full_extract_keeps_the_saved_time(input_files, database, start):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    source.rows.append(CORRECTION)
    updater.poll()
    old = _read_times(database)
    assert program.main(input_files(FIRST, CORRECTION)) == 0
    assert _read_times(database) == old
    assert program.main(input_files(FIRST, CORRECTION)) == 0
    assert _read_times(database) == old


def test_v34_old_export_does_not_erase_a_new_disclosure(
    input_files, database, start, capsys
):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    source.rows.append(CORRECTION)
    updater.poll()
    assert program.main(input_files(FIRST)) == 1
    assert "export.sh" in capsys.readouterr().err
    assert len(_read(database, "relations")) == 2


def test_v34_starts_over_after_a_full_extract(input_files, database, start):
    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    program.main(input_files(FIRST))
    source.rows.append(CORRECTION)
    assert not updater.poll()
    assert len(_read(database, "relations")) == 1


def test_v34_starts_over_on_a_new_day(input_files, start, monkeypatch):
    from knowledge_graph.supply import live_updater

    program.main(input_files(FIRST))
    _, updater = start(FIRST)
    tomorrow = datetime.now(KOREA_TIME) + timedelta(days=1)
    monkeypatch.setattr(live_updater, "_get_now", lambda: tomorrow)
    assert not updater.poll()


def test_v35_empty_database_is_an_error(start):
    with pytest.raises(SupplyError, match="extract"):
        start(FIRST)


def test_v35_failed_save_leaves_nothing(
    input_files, database, start, monkeypatch
):
    import psycopg

    from knowledge_graph.supply import postgres_store

    program.main(input_files(FIRST))
    source, updater = start(FIRST)
    row = postgres_store._create_relation_row
    monkeypatch.setattr(
        postgres_store, "_create_relation_row",
        lambda relation: (*row(relation)[:5], "wrong", *row(relation)[6:]),
    )
    source.rows.append(CORRECTION)
    with pytest.raises(psycopg.Error):
        updater.poll()
    monkeypatch.undo()
    assert len(_read(database, "processed_disclosures")) == 1
