import json
import re
from datetime import date, time
from pathlib import Path

import pytest

from knowledge_graph.supply.disclosure import DisclosureKind
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import (
    TIME_FILE_NAME,
    read_companies,
    read_disclosures,
)
from knowledge_graph.tests.helpers import create_disclosure_row

QUERY_PATH = Path(__file__).parents[1] / "supply" / "disclosures.sql"


def _write(tmp_path, *rows):
    path = tmp_path / "rows.jsonl"
    lines = [
        row if isinstance(row, str) else json.dumps(row, ensure_ascii=False)
        for row in rows
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_v1_reads_a_disclosure_row(tmp_path):
    path = _write(tmp_path, create_disclosure_row())
    (disclosure,) = read_disclosures(path).disclosures
    assert disclosure.disclosure_id == "20260114800028"
    assert disclosure.disclosed_on == date(2026, 1, 14)
    assert disclosure.kind is DisclosureKind.SIGNED
    assert disclosure.contract_end == date(2026, 4, 1)
    assert disclosure.corrected_on is None
    assert disclosure.is_readable


@pytest.mark.parametrize("status, expected", [
    ("ok", True), ("partial", True), ("unreadable", False),
    ("missing", False),
])
def test_v1_status_tells_if_it_is_readable(tmp_path, status, expected):
    path = _write(tmp_path, create_disclosure_row(status=status))
    assert read_disclosures(path).disclosures[0].is_readable is expected


def test_v1_bad_rows_are_reported_and_others_are_kept(tmp_path):
    path = _write(
        tmp_path, "not json", create_disclosure_row(),
        create_disclosure_row(end_dt="2026-13-01"), {"rcept_no": "1"},
    )
    file = read_disclosures(path)
    assert len(file.disclosures) == 1
    assert [text.split(" ")[0] for text in file.failures] == [
        "rows.jsonl:1:", "rows.jsonl:3:", "rows.jsonl:4:"
    ]


def test_v9_reads_every_related_day(tmp_path):
    """프리시젼바이오의 해지 공시(20261228900542)에 적힌 모양이다."""
    related = (
        "2021-02-26 단일판매ㆍ공급계약체결"
        " 2024-12-24 단일판매ㆍ공급계약체결"
    )
    path = _write(tmp_path, create_disclosure_row(related=related),
                  create_disclosure_row(related="-"))
    first, second = read_disclosures(path).disclosures
    assert first.related_on == (date(2021, 2, 26), date(2024, 12, 24))
    assert second.related_on == ()


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(SupplyError, match="not found"):
        read_disclosures(tmp_path / "nothing.jsonl")


def test_bad_company_row_is_an_error(tmp_path):
    with pytest.raises(SupplyError, match="rows.jsonl:1"):
        read_companies(_write(tmp_path, {"corp_code": "1"}))


def test_v8_disclosure_gets_its_own_time(tmp_path):
    path = _write(tmp_path, create_disclosure_row(),
                  create_disclosure_row(rcept_no="20260114800029"))
    times = "20260114800028\t14:33\n20260114800030\t09:00\n"
    (tmp_path / TIME_FILE_NAME).write_text(times, encoding="utf-8")
    first, second = read_disclosures(path).disclosures
    assert first.disclosed_time == time(14, 33)
    assert second.disclosed_time is None


def test_v8_missing_time_file_is_an_error(tmp_path):
    path = _write(tmp_path, create_disclosure_row())
    (tmp_path / TIME_FILE_NAME).unlink()
    with pytest.raises(SupplyError, match=TIME_FILE_NAME):
        read_disclosures(path)


@pytest.mark.parametrize("line", [
    "20260114800028 14:33", "20260114800028\t25:00", "20260114800028\t",
])
def test_v8_bad_time_row_is_an_error(tmp_path, line):
    path = _write(tmp_path, create_disclosure_row())
    (tmp_path / TIME_FILE_NAME).write_text(line, encoding="utf-8")
    with pytest.raises(SupplyError, match=f"{TIME_FILE_NAME}:1"):
        read_disclosures(path)


def test_v8_reads_the_received_moment_in_korean_time(tmp_path):
    path = _write(tmp_path, create_disclosure_row(received_at=1798506040),
                  create_disclosure_row(received_at=None))
    first, second = read_disclosures(path).disclosures
    assert first.received_at.isoformat() == "2026-12-29T10:00:40+09:00"
    assert second.received_at is None


def test_v8_old_export_without_received_at_is_reported(tmp_path):
    """옛 export.sh로 꺼낸 파일이면 말없이 다음 날 0시가 되지 않게 한다."""
    row = create_disclosure_row()
    del row["received_at"]
    file = read_disclosures(_write(tmp_path, row))
    assert file.disclosures == ()
    assert "received_at" in file.failures[0]


def test_v1_export_has_every_column_we_read():
    """꺼내지 않는 칸을 시험용 공시에만 넣어 두면 여기서 걸린다."""
    query = QUERY_PATH.read_text(encoding="utf-8")
    selected = query.split("SELECT", 1)[1].split("FORMAT", 1)[0]
    words = set(re.findall(r"\w+", selected))
    assert set(create_disclosure_row()) <= words
