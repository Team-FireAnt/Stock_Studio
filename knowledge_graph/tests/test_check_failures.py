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


def test_cancellation_is_listed_with_its_contract(
    tmp_path, companies, capsys
):
    output = _run(
        tmp_path, companies, capsys, create_disclosure_row(),
        _create_cancellation(related="2026-01-14 단일판매ㆍ공급계약체결"),
    )
    assert "1  상장사: 이음" in output
    assert "20260301800001 한미반도체 -> SK하이닉스" in output
    assert ": 20260114800028" in output


def test_lost_cancellation_is_listed_with_its_reason(
    tmp_path, companies, capsys
):
    output = _run(
        tmp_path, companies, capsys,
        create_disclosure_row(), _create_cancellation(),
    )
    assert "1  상장사: 관련공시의 날짜가 없음" in output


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


def test_lost_correction_without_corrected_day_is_listed(
    tmp_path, companies, capsys
):
    output = _run(
        tmp_path, companies, capsys, create_disclosure_row(),
        create_disclosure_row(
            rcept_no="20260302800011", rcept_dt="2026-03-02",
            report_nm="[기재정정]단일판매ㆍ공급계약체결",
            related="2026-01-14 단일판매ㆍ공급계약체결",
            signed_dt="2026-01-13", detail="검사 장비",
        ),
    )
    assert "그날 공시가 있음" in output
    assert "20260302800011 한미반도체 -> 2026-01-14" in output
