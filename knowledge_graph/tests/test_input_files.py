import json
from datetime import date

import pytest

from knowledge_graph.supply.disclosure import DisclosureKind
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import (
    read_companies,
    read_disclosures,
)
from knowledge_graph.tests.helpers import create_disclosure_row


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
