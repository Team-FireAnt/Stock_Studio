"""수집기가 실적을 넣는 표. DART가 준 모양 그대로 들어가고 다시 꺼낼 수 있다."""

from typing import Any

import pytest
from kit import BuildKit
from psycopg.errors import CheckViolation
from psycopg.types.json import Jsonb

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 지어낸 회사와 금액이다. 칸의 이름만 DART 개발가이드와 같다.
ACCOUNTS = [
    {
        "account_nm": "영업이익",
        "sj_div": "IS",
        "thstrm_amount": "12,500,000,000",
        "frmtrm_amount": "10,000,000,000",
    },
    {
        "account_nm": "당기순이익",
        "sj_div": "IS",
        "thstrm_amount": "-",
        "frmtrm_amount": "-300,000,000",
    },
]


def test_amounts_come_back_as_dart_gave_them(kit: BuildKit) -> None:
    _save_earnings(kit)
    found = kit.fetch_rows(
        "SELECT company_code, year, report, line ->> 'thstrm_amount', "
        "line ->> 'frmtrm_amount' FROM 원본.earnings, "
        "jsonb_array_elements(accounts) AS line "
        "WHERE line ->> 'account_nm' = '영업이익'"
    )
    amounts = ("12,500,000,000", "10,000,000,000")
    assert found == [("990001", 2026, "11013", *amounts)]


def test_same_report_is_saved_once(kit: BuildKit) -> None:
    """다시 받아도 줄이 늘지 않는다. 연결과 개별, 정정 보고서는 따로다."""
    for _ in range(2):
        _save_earnings(kit)
        _save_earnings(kit, statement="OFS")
        _save_earnings(kit, receipt_no="20260601990002")
    assert kit.fetch_value("SELECT count(*) FROM 원본.earnings") == 3


@pytest.mark.parametrize(
    "wrong",
    [{"statement": "연결"}, {"report": "1분기"}, {"accounts": {}}],
    ids=["statement", "report", "accounts"],
)
def test_unknown_shapes_are_refused(
    kit: BuildKit, wrong: dict[str, Any]
) -> None:
    with pytest.raises(CheckViolation):
        _save_earnings(kit, **wrong)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _save_earnings(
    kit: BuildKit,
    receipt_no: str = "20260515990001",
    statement: str = "CFS",
    report: str = "11013",
    accounts: Any = ACCOUNTS,
) -> None:
    """수집기에 알려 준 것과 같은 방법으로 넣는다."""
    kit.connection.execute(
        "INSERT INTO 원본.earnings (receipt_no, statement, source, "
        "company_code, year, report, accounts, received_at) "
        "VALUES (%s, %s, 'sample', '990001', 2026, %s, %s, now()) "
        "ON CONFLICT (receipt_no, statement) DO NOTHING",
        [receipt_no, statement, report, Jsonb(accounts)],
    )
