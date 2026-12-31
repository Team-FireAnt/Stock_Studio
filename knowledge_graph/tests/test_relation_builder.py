"""새 계약과 해지를 넣었을 때 시각마다 보이는 공급사."""

from datetime import date, datetime

import pytest

from knowledge_graph.supply.build_result import IssueReason
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.disclosure import DisclosureKind
from knowledge_graph.supply.disclosure_batch import process_disclosures
from knowledge_graph.tests.helpers import (
    HYNIX,
    find_pairs,
    get_lines,
    get_reasons,
)

FIRST = "20260114800028"
CORRECTION = "20260302800011"
CANCELLATION = "20260310800045"
FIRST_DAY = date(2026, 1, 14)


def test_v3_hanmi_supplies_hynix_and_not_the_reverse(builder, make_disclosure):
    results = [builder.process_disclosure(make_disclosure(FIRST))]
    (line,) = get_lines(results)
    assert (line.from_id, line.to_id) == ("042700", "000660")
    assert line.contract_id == FIRST
    assert "SK하이닉스(SK Hynix Inc.)" in line.evidence
    assert line.source_url.endswith(FIRST)
    assert find_pairs(results, 2026, 1, 14, 23, 59) == []
    assert find_pairs(results, 2026, 1, 15) == HYNIX
    assert find_pairs(results, 2026, 4, 2) == []


def test_v9_cancellation_hides_from_next_midnight(builder, make_disclosure):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CANCELLATION, kind=DisclosureKind.CANCELLED,
                        contract_end=None, related_on=(FIRST_DAY,)),
    ])
    assert find_pairs(results, 2026, 3, 10, 12) == HYNIX
    assert find_pairs(results, 2026, 3, 11) == []


def test_v9_other_contract_keeps_supplier_visible(builder, make_disclosure):
    other = make_disclosure("20260120800001", signed_on=date(2026, 1, 20))
    results = process_disclosures(builder, [
        make_disclosure(FIRST), other,
        make_disclosure(CANCELLATION, kind=DisclosureKind.CANCELLED,
                        related_on=(FIRST_DAY,)),
    ])
    lines = get_lines(results)
    assert lines[-1].contract_id == FIRST
    assert find_pairs(results, 2026, 3, 11) == HYNIX


def test_v9_new_disclosure_shows_expired_supplier_again(
    builder, make_disclosure
):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure("20260901800001", contract_end=date(2026, 12, 1)),
    ])
    assert find_pairs(results, 2026, 7, 1) == []
    assert find_pairs(results, 2026, 9, 2) == HYNIX


def test_correction_after_cancellation_does_not_revive(
    builder, make_disclosure
):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CANCELLATION, kind=DisclosureKind.CANCELLED,
                        related_on=(FIRST_DAY,)),
        make_disclosure("20260315800001", corrected_on=date(2026, 1, 14)),
    ])
    assert get_reasons(results) == [IssueReason.CORRECTION_AFTER_CANCEL]
    assert find_pairs(results, 2026, 3, 20) == []


def test_corrected_cancellation_is_always_listed(builder, make_disclosure):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CANCELLATION, kind=DisclosureKind.CANCELLED,
                        related_on=(FIRST_DAY,)),
        make_disclosure("20260315800001", kind=DisclosureKind.CANCELLED,
                        corrected_on=date(2026, 3, 10)),
    ])
    assert get_reasons(results) == [IssueReason.CORRECTED_CANCELLATION]
    assert len(get_lines(results)) == 2
    assert find_pairs(results, 2026, 3, 20) == []


@pytest.mark.parametrize("related_on", [(), (date(2026, 1, 13),)])
def test_v9_same_contract_values_alone_do_not_cancel(
    builder, make_disclosure, related_on
):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CANCELLATION, kind=DisclosureKind.CANCELLED,
                        related_on=related_on),
    ])
    assert get_reasons(results) == [IssueReason.UNKNOWN_CANCELLATION]
    assert find_pairs(results, 2026, 3, 20) == HYNIX


def test_same_disclosure_twice_adds_nothing(builder, make_disclosure):
    disclosures = [
        make_disclosure(FIRST),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14)),
    ]
    first = get_lines(process_disclosures(builder, disclosures))
    second = get_lines(process_disclosures(builder, disclosures))
    assert len(first) == 2
    assert second == []
    assert len({line.relation_id for line in first}) == 2


def test_live_disclosure_uses_given_time(builder, make_disclosure):
    saved_at = datetime(2026, 1, 14, 10, 30, tzinfo=KOREA_TIME)
    results = [builder.process_disclosure(make_disclosure(FIRST), saved_at)]
    assert find_pairs(results, 2026, 1, 14, 10, 29) == []
    assert find_pairs(results, 2026, 1, 14, 10, 30) == HYNIX


def test_two_buyers_make_two_lines(builder, make_disclosure):
    disclosure = make_disclosure(FIRST, counterparty="삼성전자, SK하이닉스")
    results = [builder.process_disclosure(disclosure)]
    assert find_pairs(results, 2026, 1, 15) == [
        ("042700", "000660"), ("042700", "005930")
    ]


def test_subsidiary_contract_is_written_in_evidence(builder, make_disclosure):
    disclosure = make_disclosure(FIRST, subsidiary="한미자회사")
    (line,) = builder.process_disclosure(disclosure).relations
    assert "자회사 한미자회사의 계약" in line.evidence


@pytest.mark.parametrize("changes, reason", [
    ({"is_readable": False}, IssueReason.UNREADABLE),
    ({"seller_stock_code": ""}, IssueReason.NO_SELLER_CODE),
    ({"contract_end": None}, IssueReason.NO_END_DATE),
    ({"counterparty": "한미반도체"}, IssueReason.SAME_COMPANY),
    ({"report_name": "[기재정정]단일판매ㆍ공급계약체결"},
     IssueReason.UNKNOWN_CORRECTION),
    ({"kind": DisclosureKind.CANCELLED}, IssueReason.UNKNOWN_CANCELLATION),
])
def test_problem_is_listed_and_makes_no_line(
    builder, make_disclosure, changes, reason
):
    result = builder.process_disclosure(make_disclosure(FIRST, **changes))
    assert result.relations == ()
    assert [issue.reason for issue in result.issues] == [reason]
