import json
from dataclasses import asdict

from knowledge_graph.supply import check_failures
from knowledge_graph.tests.helpers import create_disclosure_row


def _run(tmp_path, companies, capsys, *rows):
    disclosure_path = tmp_path / "disclosures.jsonl"
    disclosure_path.write_text(
        "\n".join(map(json.dumps, rows)), encoding="utf-8"
    )
    company_path = tmp_path / "companies.jsonl"
    company_path.write_text("\n".join(
        json.dumps({"corp_eng_name": row.pop("english_name"), **row})
        for row in map(asdict, companies)
    ), encoding="utf-8")
    check_failures.main([str(disclosure_path), str(company_path)])
    return capsys.readouterr().out


def _create_cancellation(**changes):
    return create_disclosure_row(**{
        "rcept_no": "20260301800001", "rcept_dt": "2026-03-01",
        "kind": "cancelled", "signed_dt": None, **changes,
    })


def test_cancellation_with_same_end_is_counted(tmp_path, companies, capsys):
    output = _run(
        tmp_path, companies, capsys,
        create_disclosure_row(), _create_cancellation(),
    )
    assert "해지 1건 (지금 규칙으로 이은 것 0건" in output
    assert "1  상장사: 종료일까지 같은 계약 하나" in output


def test_two_contracts_with_same_end_are_counted(
    tmp_path, companies, capsys
):
    output = _run(
        tmp_path, companies, capsys, create_disclosure_row(),
        create_disclosure_row(rcept_no="20260114800029"),
        _create_cancellation(),
    )
    assert "1  상장사: 종료일까지 같은 계약 둘 이상" in output


def test_lost_correction_tells_if_original_exists(
    tmp_path, companies, capsys
):
    output = _run(
        tmp_path, companies, capsys, create_disclosure_row(),
        create_disclosure_row(
            rcept_no="20260302800011", rcept_dt="2026-03-02",
            report_nm="[기재정정]단일판매ㆍ공급계약체결",
            origin_dt="2026-01-16",
        ),
    )
    assert "계약을 못 찾은 정정 1건" in output
    assert "1  그날 공시가 없음, 3일 안에는 있음" in output
