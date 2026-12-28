"""정정과 해지가 어느 계약에 이어지는지, 언제 잇지 않는지 본다."""

from datetime import date

import pytest

from knowledge_graph.supply.contract_history import ContractEntry
from knowledge_graph.supply.contract_matching import (
    MatchFailure,
    find_cancelled_contract,
    find_corrected_contract,
)

DATA_START = date(2025, 1, 1)
DAY = date(2026, 1, 14)
HYNIX = frozenset({"C02"})
SAMSUNG = frozenset({"C01"})


@pytest.fixture
def make_entry(make_disclosure):
    def _make(disclosure_id, buyer_key=HYNIX, contract_id=None, **changes):
        disclosure = make_disclosure(disclosure_id, **changes)
        return ContractEntry(
            contract_id or disclosure_id, disclosure, buyer_key
        )
    return _make


@pytest.fixture
def make_correction(make_disclosure):
    def _make(corrected_on=DAY, **changes):
        return make_disclosure(
            "20260302800011", corrected_on=corrected_on, **changes
        )
    return _make


def _find(entries, correction, buyer_key=HYNIX):
    return find_corrected_contract(
        entries, correction, buyer_key, DATA_START
    )


def test_v7_same_day_contracts_are_told_apart_by_buyer(
    make_entry, make_correction
):
    entries = [make_entry("20260114800001", SAMSUNG),
               make_entry("20260114800002", HYNIX)]
    assert _find(entries, make_correction()) == "20260114800002"


def test_v7_same_buyer_is_told_apart_by_signed_day(
    make_entry, make_correction
):
    entries = [make_entry("20260114800001", signed_on=date(2026, 1, 13)),
               make_entry("20260114800002")]
    assert _find(entries, make_correction()) == "20260114800002"


def test_v7_same_signed_day_is_told_apart_by_content(
    make_entry, make_correction
):
    entries = [make_entry("20260114800001", detail="검사 장비"),
               make_entry("20260114800002")]
    assert _find(entries, make_correction()) == "20260114800002"


def test_v7_identical_contracts_are_not_guessed(make_entry, make_correction):
    entries = [make_entry("20260114800001"), make_entry("20260114800002")]
    assert _find(entries, make_correction()) is MatchFailure.MANY_CONTRACTS


def test_v7_missing_disclosure_inside_our_data_is_a_failure(make_correction):
    correction = make_correction(date(2026, 1, 20))
    assert _find([], correction) is MatchFailure.NO_CONTRACT
    on_first_day = make_correction(DATA_START)
    assert _find([], on_first_day) is MatchFailure.NO_CONTRACT


def test_v7_disclosure_before_our_data_starts_a_contract(make_correction):
    correction = make_correction(date(2024, 12, 31))
    assert _find([], correction) == correction.disclosure_id


def test_v7_second_correction_of_old_disclosure_joins_the_first(
    make_entry, make_correction
):
    old_day = date(2023, 7, 3)
    entries = [make_entry("20260201800001", corrected_on=old_day)]
    assert _find(entries, make_correction(old_day)) == "20260201800001"


def test_v7_other_contract_of_same_old_day_stays_separate(
    make_entry, make_correction
):
    old_day = date(2023, 7, 3)
    entries = [make_entry("20260201800001", SAMSUNG, corrected_on=old_day)]
    correction = make_correction(old_day)
    assert _find(entries, correction) == correction.disclosure_id


def test_v9_cancellation_needs_same_buyer(make_entry, make_disclosure):
    entries = [make_entry("20260114800001", SAMSUNG)]
    found = find_cancelled_contract(
        entries, make_disclosure("20260310800045"), HYNIX
    )
    assert found is MatchFailure.NO_CONTRACT


def test_v9_undisclosed_buyers_are_not_the_same(make_entry, make_disclosure):
    entries = [make_entry("20260114800001", frozenset())]
    found = find_cancelled_contract(
        entries, make_disclosure("20260310800045"), frozenset()
    )
    assert found is MatchFailure.NO_CONTRACT


def test_v9_same_content_is_told_apart_by_signed_day(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"),
               make_entry("20260302800001", signed_on=date(2026, 3, 2))]
    cancellation = make_disclosure(
        "20260610800045", signed_on=date(2026, 3, 2)
    )
    found = find_cancelled_contract(entries, cancellation, HYNIX)
    assert found == "20260302800001"


def test_v9_contract_without_signed_day_is_not_cancelled(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001", signed_on=None)]
    found = find_cancelled_contract(
        entries, make_disclosure("20260310800045"), HYNIX
    )
    assert found is MatchFailure.NO_SIGNED_DAY


def test_v9_same_signed_day_is_told_apart_by_content(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001", detail="검사 장비"),
               make_entry("20260114800002")]
    found = find_cancelled_contract(
        entries, make_disclosure("20260310800045"), HYNIX
    )
    assert found == "20260114800002"


def test_v9_cancellation_matching_two_contracts_is_not_guessed(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"), make_entry("20260114800002")]
    found = find_cancelled_contract(
        entries, make_disclosure("20260310800045"), HYNIX
    )
    assert found is MatchFailure.MANY_CONTRACTS
