"""선을 PostgreSQL에 저장하는 것까지 돌린다.

TEST_DATABASE_URL이 없으면 건너뛴다. 시험마다 스키마를 새로 만들고 지운다.
"""

import os
import uuid
from datetime import date, datetime

import pytest

from knowledge_graph.co_movement import save as program
from knowledge_graph.co_movement.link_store import read_unknown_shares
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.tests.test_co_movement_main import (  # noqa: F401
    DAYS,
    JANUARY,
    directory,
)
from knowledge_graph.tests.test_parameter_history import create_record

URL = os.environ.get("TEST_DATABASE_URL")
needs_database = pytest.mark.skipif(
    not URL, reason="TEST_DATABASE_URL is not set"
)
START = DAYS[JANUARY]
TABLES = ("co_movement_parameters", "co_movements", "co_movement_scores")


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


@pytest.fixture(autouse=True)
def use_short_window(monkeypatch):
    set_history(monkeypatch, create_old_record(20))


def create_old_record(window):
    return create_record(
        1, date(2024, 1, 1), window=window, decided_on=date(2025, 6, 1)
    )


def set_history(monkeypatch, *records):
    monkeypatch.setattr(program, "PARAMETER_HISTORY", records)


def run(directory):  # noqa: F811
    return program.main([str(directory), "--from", "2025-01-01"])


def add_next_month(directory):  # noqa: F811
    prices = directory / "prices"
    text = (prices / "daily.tsv").read_text(encoding="utf-8")
    lines = []
    for line in text.splitlines():
        lines.append(line)
        code, day, close, *_ = line.split("\t")
        if day == f"{DAYS[-1]:%Y%m%d}":
            lines.append(f"{code}\t20250203\t{close}\t100\t1000")
    (prices / "daily.tsv").write_text("\n".join(lines), encoding="utf-8")
    with (prices / "index_daily.tsv").open("a", encoding="utf-8") as file:
        file.write("KOSPI\t20250203\t100\n")


def read(database, table):
    return database.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()


@needs_database
def test_v60_saves_links_with_scores_and_marks(directory, database, capsys):
    assert run(directory) == 0
    assert "새 달 1개, 선 2줄, 성적 0개" in capsys.readouterr().out
    first, second = read(database, "co_movements")
    known_at = datetime(START.year, 1, START.day, tzinfo=KOREA_TIME)
    assert first[:3] == (START, "005960", "000660")
    assert second[:3] == (START, "042700", "000660")
    # 기준보다 낮은 점수도 그대로 남는다.
    assert first[3] < 0.3 < second[3]
    assert first[8:] == second[8:] == (known_at, True, 1)
    risen = [DAYS[i] for i in range(JANUARY - 20, JANUARY) if i % 2]
    # 005960은 000660과 반대로 움직여서 오른 날이 서로 다르다.
    fallen = [DAYS[i] for i in range(JANUARY - 20, JANUARY) if not i % 2]
    assert first[4:8] == ([], risen, [], fallen)
    assert second[4:8] == (risen, [], risen, [])


@needs_database
def test_v62_running_again_adds_nothing(directory, database, capsys):
    run(directory)
    before = [read(database, table) for table in TABLES]
    assert run(directory) == 0
    assert "새 달 0개, 선 0줄, 성적 0개" in capsys.readouterr().out
    assert [read(database, table) for table in TABLES] == before


@needs_database
def test_v62_finished_month_is_checked_with_saved_links(
    directory, database
):
    run(directory)
    # 저장된 선으로 세는지 보려고 두 선의 점수를 맞바꾼다.
    database.execute("UPDATE co_movements SET score = -score")
    add_next_month(directory)
    assert run(directory) == 0
    ((started_on, *counts),) = read(database, "co_movement_scores")
    risen = sum(i % 2 for i in range(JANUARY, len(DAYS)))
    assert started_on == START
    assert counts == [0, risen, risen, risen, 1, 1, 0]
    months = database.execute(
        "SELECT DISTINCT started_on FROM co_movements ORDER BY 1"
    ).fetchall()
    assert months == [(START,), (date(2025, 2, 3),)]


@needs_database
def test_v61_missing_prices_leave_nothing(directory, database, capsys):
    path = directory / "prices" / "daily.tsv"
    lines = path.read_text(encoding="utf-8").splitlines()
    day = f"{DAYS[JANUARY - 1]:%Y%m%d}"
    path.write_text(
        "\n".join(line for line in lines if day not in line),
        encoding="utf-8",
    )
    assert run(directory) == 1
    assert "without a score" in capsys.readouterr().err
    tables = database.execute(
        "SELECT count(*) FROM pg_tables WHERE schemaname = current_schema()"
    ).fetchone()
    assert tables == (0,)


@needs_database
def test_v61_share_counts_links_without_score(directory, database):
    run(directory)
    assert read_unknown_shares(database) == {START: 0.0}
    database.execute(
        "UPDATE co_movements SET score = NULL WHERE seller = '005960'"
    )
    assert read_unknown_shares(database) == {START: 0.5}


@needs_database
def test_v59_changed_old_value_is_an_error(
    directory, database, monkeypatch, capsys
):
    run(directory)
    set_history(monkeypatch, create_old_record(19))
    assert run(directory) == 1
    assert "expected the saved values" in capsys.readouterr().err


@needs_database
def test_v59_new_value_is_added_and_old_links_stay(
    directory, database, monkeypatch
):
    run(directory)
    old = read(database, "co_movements")
    set_history(
        monkeypatch,
        create_old_record(20),
        create_record(2, date(2025, 7, 1), window=19),
    )
    assert run(directory) == 0
    assert read(database, TABLES[0]) == [
        (1, 20, 0.3, date(2023, 12, 31), date(2024, 1, 1), date(2025, 6, 1)),
        (2, 19, 0.3, date(2025, 6, 30), date(2025, 7, 1), date(2025, 7, 1)),
    ]
    assert read(database, "co_movements") == old


def test_missing_database_setting_is_an_error(
    directory, monkeypatch, capsys
):
    monkeypatch.delenv("GRAPH_DATABASE_URL", raising=False)
    assert run(directory) == 1
    assert "GRAPH_DATABASE_URL" in capsys.readouterr().err
