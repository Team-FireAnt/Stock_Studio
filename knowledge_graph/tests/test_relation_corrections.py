"""정정 공시를 넣었을 때 시각마다 보이는 공급사."""

from datetime import date

import pytest

from knowledge_graph.supply.build_result import IssueReason
from knowledge_graph.supply.disclosure_batch import process_disclosures
from knowledge_graph.supply.relation import RelationStatus
from knowledge_graph.tests.helpers import (
    HYNIX,
    find_pairs,
    get_lines,
    get_reasons,
)

FIRST = "20260114800028"
CORRECTION = "20260302800011"


def test_v7_old_content_before_correction_and_new_after(
    builder, make_disclosure
):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14),
                        contract_end=date(2026, 6, 30)),
    ])
    old, new = get_lines(results)
    assert old.valid_until == date(2026, 4, 1)
    assert new.valid_until == date(2026, 6, 30)
    assert new.contract_id == old.contract_id == FIRST
    assert find_pairs(results, 2026, 5, 1) == HYNIX


def test_v7_shortened_contract_hides_earlier(builder, make_disclosure):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14),
                        contract_end=date(2026, 3, 5)),
    ])
    assert find_pairs(results, 2026, 3, 5, 12) == HYNIX
    assert find_pairs(results, 2026, 3, 6) == []


def test_v7_correction_of_a_correction_keeps_contract_id(
    builder, make_disclosure
):
    """비아트론(20261218900387)처럼 바로 앞 정정의 날짜를 가리킨다."""
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14)),
        make_disclosure("20260320800001", corrected_on=date(2026, 3, 2)),
    ])
    assert {line.contract_id for line in get_lines(results)} == {FIRST}


def test_v7_changed_buyer_replaces_old_buyer(builder, make_disclosure):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14),
                        counterparty="삼성전기"),
    ])
    assert find_pairs(results, 2026, 3, 2, 12) == HYNIX
    assert find_pairs(results, 2026, 3, 3) == [("042700", "009150")]


@pytest.mark.parametrize("changes", [
    {"counterparty": ""}, {"contract_end": None},
])
def test_v7_correction_that_removes_a_value_hides_relation(
    builder, make_disclosure, changes
):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14),
                        **changes),
    ])
    assert get_lines(results)[-1].status is RelationStatus.CANCELLED
    assert find_pairs(results, 2026, 3, 2, 12) == HYNIX
    assert find_pairs(results, 2026, 3, 3) == []


def test_v7_correction_can_add_a_missing_end_date(builder, make_disclosure):
    results = process_disclosures(builder, [
        make_disclosure(FIRST, contract_end=None),
        make_disclosure(CORRECTION, corrected_on=date(2026, 1, 14)),
    ])
    assert get_reasons(results) == [IssueReason.NO_END_DATE]
    assert get_lines(results)[0].contract_id == FIRST


def test_same_day_correction_wins_whatever_the_number(
    builder, make_disclosure
):
    results = process_disclosures(builder, [
        make_disclosure("20260114100000", corrected_on=date(2026, 1, 14),
                        counterparty="삼성전기"),
        make_disclosure(FIRST),
    ])
    assert find_pairs(results, 2026, 1, 15) == [("042700", "009150")]
