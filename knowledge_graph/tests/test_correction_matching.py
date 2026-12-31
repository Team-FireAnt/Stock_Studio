"""정정이 어느 계약에 이어지는지, 언제 잇지 않는지 본다."""

from datetime import date

import pytest

from knowledge_graph.supply.contract_comparison import MatchFailure
from knowledge_graph.supply.contract_matching import find_corrected_contract

DATA_START = date(2025, 1, 1)
DAY = date(2026, 1, 14)
CORRECTION_DAY = date(2026, 3, 2)
OTHER_DAY = date(2026, 1, 13)
HYNIX = frozenset({"C02"})
SAMSUNG = frozenset({"C01"})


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


def test_v7_wrong_day_is_not_trusted_when_nothing_matches(
    make_entry, make_correction
):
    """제이티(20160801900351): Micron 정정이 하이닉스 계약에 붙었다."""
    entries = [
        make_entry("20260114800001", SAMSUNG),
        make_entry("20260302800001", HYNIX, detail="물류 장비",
                   signed_on=OTHER_DAY),
    ]
    alone = make_correction(CORRECTION_DAY)
    assert _find(entries, alone, SAMSUNG) is MatchFailure.NO_CONTRACT
    with_related = make_correction(CORRECTION_DAY, related_on=(DAY,))
    assert _find(entries, with_related, SAMSUNG) == "20260114800001"


def test_v7_related_day_is_used_when_corrected_day_is_empty(
    make_entry, make_correction
):
    entries = [make_entry("20260114800001")]
    assert _find(entries, make_correction(None)) is MatchFailure.NO_DATE
    correction = make_correction(None, related_on=(DAY,))
    assert _find(entries, correction) == "20260114800001"


@pytest.mark.parametrize("buyer_key, changes, is_joined", [
    # 동부건설(20260824800683): 사는 회사와 내용이 바뀌고 계약한 날만 같다.
    (SAMSUNG, {"detail": "검사 장비"}, True),
    (HYNIX, {"signed_on": OTHER_DAY}, True),
    # 페니트리움바이오(20261218900280): 흔한 내용만 같다.
    (SAMSUNG, {"signed_on": OTHER_DAY}, False),
    # 동부건설(20240112800507): 사는 회사만 같은 다른 공사다.
    (HYNIX, {"signed_on": OTHER_DAY, "detail": "검사 장비"}, False),
    (HYNIX, {"signed_on": None, "detail": "검사 장비"}, False),
])
def test_v7_needs_same_signed_day_or_same_buyer_and_content(
    make_entry, make_correction, buyer_key, changes, is_joined
):
    entries = [make_entry("20260114800001")]
    found = _find(entries, make_correction(**changes), buyer_key)
    expected = "20260114800001" if is_joined else MatchFailure.NO_CONTRACT
    assert found == expected


def test_v7_same_signed_day_wins_over_same_buyer_and_content(
    make_entry, make_correction
):
    """동성화인텍(20230626900235): 두 계약이 두 가지씩 같았다."""
    entries = [make_entry("20260114800001", detail="검사 장비"),
               make_entry("20260114800002", signed_on=OTHER_DAY)]
    assert _find(entries, make_correction()) == "20260114800001"


def test_v7_value_before_an_earlier_correction_is_compared(
    make_entry, make_correction
):
    entries = [make_entry("20260114800001"),
               make_entry("20260201800001", SAMSUNG, "20260114800001",
                          signed_on=OTHER_DAY, detail="검사 장비")]
    correction = make_correction(date(2026, 2, 1))
    assert _find(entries, correction) == "20260114800001"


def test_v7_later_correction_of_old_contract_is_checked_too(
    make_entry, make_correction
):
    """고치는 공시가 우리 데이터보다 앞이어도 관련공시로 먼저 찾는다."""
    entries = [make_entry("20260114800001")]
    old_day = date(2023, 7, 3)
    correction = make_correction(old_day, related_on=(DAY,))
    assert _find(entries, correction) == "20260114800001"
    other = make_correction(
        old_day, related_on=(DAY,), signed_on=OTHER_DAY, detail="검사 장비"
    )
    assert _find(entries, other) == other.disclosure_id
