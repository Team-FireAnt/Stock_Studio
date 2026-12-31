"""해지가 어느 계약에 이어지는지, 언제 잇지 않는지 본다."""

from datetime import date

import pytest

from knowledge_graph.supply.contract_comparison import MatchFailure
from knowledge_graph.supply.contract_matching import find_cancelled_contract

DAY = date(2026, 1, 14)
HYNIX = frozenset({"C02"})
SAMSUNG = frozenset({"C01"})


def _cancel(make_disclosure, entries, buyer_key=HYNIX, **changes):
    values = {"related_on": (DAY,)} | changes
    cancellation = make_disclosure("20260610800045", **values)
    return find_cancelled_contract(entries, cancellation, buyer_key)


def test_v9_related_day_picks_one_of_similar_contracts(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"), make_entry("20260302800001")]
    assert _cancel(make_disclosure, entries) == "20260114800001"


def test_v9_days_of_one_contract_are_one_contract(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"),
               make_entry("20260302800001", contract_id="20260114800001")]
    found = _cancel(
        make_disclosure, entries, related_on=(DAY, date(2026, 3, 2))
    )
    assert found == "20260114800001"


def test_v9_days_of_two_contracts_are_not_guessed(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"), make_entry("20260302800001")]
    found = _cancel(
        make_disclosure, entries, related_on=(DAY, date(2026, 3, 2))
    )
    assert found is MatchFailure.MANY_CONTRACTS


@pytest.mark.parametrize("related_on, failure", [
    ((), MatchFailure.NO_RELATED_DAY),
    ((date(2024, 3, 5),), MatchFailure.NO_DISCLOSURE),
])
def test_v9_same_contract_without_related_disclosure_is_not_cancelled(
    make_entry, make_disclosure, related_on, failure
):
    entries = [make_entry("20260114800001")]
    found = _cancel(make_disclosure, entries, related_on=related_on)
    assert found is failure


@pytest.mark.parametrize("written, cancelled", [
    (SAMSUNG, HYNIX), (frozenset(), frozenset()),
])
def test_v9_cancellation_needs_same_known_buyer(
    make_entry, make_disclosure, written, cancelled
):
    entries = [make_entry("20260114800001", written)]
    found = _cancel(make_disclosure, entries, cancelled)
    assert found is MatchFailure.OTHER_BUYER


@pytest.mark.parametrize("changes", [
    {"contract_end": date(2026, 9, 1)}, {"detail": "검사 장비"},
])
def test_v9_same_day_is_told_apart_by_end_or_content(
    make_entry, make_disclosure, changes
):
    entries = [make_entry("20260114800001", **changes),
               make_entry("20260114800002")]
    assert _cancel(make_disclosure, entries) == "20260114800002"


def test_v9_corrected_end_is_compared(make_entry, make_disclosure):
    new_end = date(2026, 9, 1)
    entries = [make_entry("20260114800001"), make_entry("20260114800002"),
               make_entry("20260302800001", contract_id="20260114800001",
                          contract_end=new_end)]
    found = _cancel(make_disclosure, entries, contract_end=new_end)
    assert found == "20260114800001"


def test_v9_end_before_correction_is_not_compared(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"), make_entry("20260114800002"),
               make_entry("20260302800001", contract_id="20260114800001",
                          contract_end=date(2026, 9, 1))]
    assert _cancel(make_disclosure, entries) == "20260114800002"


def test_v9_identical_same_day_contracts_are_not_guessed(
    make_entry, make_disclosure
):
    entries = [make_entry("20260114800001"), make_entry("20260114800002")]
    found = _cancel(make_disclosure, entries)
    assert found is MatchFailure.MANY_CONTRACTS
