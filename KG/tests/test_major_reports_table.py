"""수집기가 주요사항보고서를 넣는 표. 종류마다 칸이 달라도 그대로 들어간다."""

from typing import Any

import pytest
from kit import BuildKit
from psycopg.errors import CheckViolation
from psycopg.types.json import Jsonb

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 지어낸 금액이다. 칸의 이름만 DART 개발가이드와 같다.
SHARE_ISSUE = {"nstk_ostk_cnt": "1,160,000", "fdpp_op": "2,900,000,000"}
MERGER = {"mg_rt": "1 : 0.5", "mg_mth": "-"}


def test_each_kind_keeps_its_own_items(kit: BuildKit) -> None:
    _save_report(kit)
    _save_report(kit, "20260602990001", "cmpMgDecsn", MERGER)
    found = kit.fetch_rows(
        "SELECT api, answer ->> 'fdpp_op', answer ->> 'mg_rt' "
        "FROM 원본.major_reports ORDER BY receipt_no"
    )
    assert found == [
        ("piicDecsn", "2,900,000,000", None),
        ("cmpMgDecsn", None, "1 : 0.5"),
    ]


def test_same_report_is_saved_once(kit: BuildKit) -> None:
    """다시 받아도 줄이 늘지 않는다. 정정 보고서는 따로다."""
    for _ in range(2):
        _save_report(kit)
        _save_report(kit, "20260605990001")
    assert kit.fetch_value("SELECT count(*) FROM 원본.major_reports") == 2


def test_answer_must_be_one_report(kit: BuildKit) -> None:
    """답의 목록을 통째로 넣으면 거절한다."""
    with pytest.raises(CheckViolation):
        _save_report(kit, answer=[SHARE_ISSUE])


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _save_report(
    kit: BuildKit,
    receipt_no: str = "20260601990001",
    api: str = "piicDecsn",
    answer: Any = SHARE_ISSUE,
) -> None:
    """수집기에 알려 준 것과 같은 방법으로 넣는다."""
    kit.connection.execute(
        "INSERT INTO 원본.major_reports (receipt_no, api, source, "
        "company_code, answer, received_at) "
        "VALUES (%s, %s, 'sample', '990001', %s, now()) "
        "ON CONFLICT (receipt_no, api) DO NOTHING",
        [receipt_no, api, Jsonb(answer)],
    )
