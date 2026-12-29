from datetime import date, datetime, time, timedelta, timezone

import pytest

from knowledge_graph.supply.contract_period import (
    KOREA_TIME,
    ContractPeriod,
    calculate_hidden_at,
    calculate_known_at,
    create_contract_period,
    is_visible,
)

ONE_SECOND = timedelta(seconds=1)


@pytest.fixture
def hynix_period() -> ContractPeriod:
    """한미반도체 → SK하이닉스, 공시 20260114800028."""
    known_at = calculate_known_at(date(2026, 1, 14))
    return create_contract_period(known_at, date(2026, 4, 1))


def test_v8_known_at_is_next_midnight_in_korea():
    known_at = calculate_known_at(date(2026, 1, 14))
    assert known_at.isoformat() == "2026-01-15T00:00:00+09:00"
    assert known_at.timestamp() == 1768402800


@pytest.mark.parametrize("disclosed_on, expected", [
    (date(2026, 12, 31), "2027-01-01"),
    (date(2028, 2, 28), "2028-02-29"),
    (date(2026, 2, 28), "2026-03-01"),
])
def test_v8_known_at_crosses_month_and_year(disclosed_on, expected):
    assert calculate_known_at(disclosed_on).date().isoformat() == expected


@pytest.mark.parametrize("disclosed_time, expected", [
    (time(14, 33), "2025-07-17T14:34:00+09:00"),
    (time(23, 59), "2025-07-18T00:00:00+09:00"),
    (time(0, 0), "2025-07-17T00:01:00+09:00"),
])
def test_v8_known_time_is_used_a_minute_later(disclosed_time, expected):
    """로지시스 공시 20250717900243은 14:33에 나왔다."""
    known_at = calculate_known_at(date(2025, 7, 17), disclosed_time)
    assert known_at.isoformat() == expected


def test_v8_received_moment_is_used_when_the_time_is_unknown():
    received_at = datetime(2026, 12, 29, 10, 0, 40, tzinfo=KOREA_TIME)
    known_at = calculate_known_at(date(2026, 12, 29), None, received_at)
    assert known_at.isoformat() == "2026-12-29T10:01:40+09:00"


def test_v8_received_moment_comes_before_the_disclosed_time():
    """둘 다 알면 우리가 실제로 받은 시각을 쓴다."""
    received_at = datetime(2026, 12, 29, 10, 0, 40, tzinfo=KOREA_TIME)
    known_at = calculate_known_at(
        date(2026, 12, 29), time(10, 0), received_at
    )
    assert known_at.isoformat() == "2026-12-29T10:01:40+09:00"


def test_v8_hides_relation_on_disclosure_day(hynix_period):
    disclosure_day = datetime(2026, 1, 14, 15, 30, tzinfo=KOREA_TIME)
    assert not is_visible(hynix_period, disclosure_day)
    assert not is_visible(hynix_period, hynix_period.known_at - ONE_SECOND)
    assert is_visible(hynix_period, hynix_period.known_at)


def test_v9_shows_relation_through_the_contract_end_day(hynix_period):
    hidden_at = calculate_hidden_at(hynix_period)
    assert hidden_at.isoformat() == "2026-04-02T00:00:00+09:00"
    assert is_visible(hynix_period, hidden_at - ONE_SECOND)
    assert not is_visible(hynix_period, hidden_at)


def test_v9_long_contract_ends_on_its_own_end_date():
    """한미반도체 → 삼성전기, 공시 20261006800023."""
    known_at = calculate_known_at(date(2026, 10, 6))
    period = create_contract_period(known_at, date(2027, 12, 17))
    assert period.valid_until == date(2027, 12, 17)


def test_v4_missing_end_date_has_no_period():
    known_at = calculate_known_at(date(2026, 1, 14))
    assert create_contract_period(known_at, None) is None


def test_v9_contract_ended_before_disclosure_is_never_visible():
    known_at = calculate_known_at(date(2026, 1, 14))
    period = create_contract_period(known_at, date(2026, 1, 10))
    assert not is_visible(period, known_at)
    assert calculate_hidden_at(period) < known_at


def test_v8_same_moment_in_other_time_zone_gives_same_answer(hynix_period):
    in_utc = hynix_period.known_at.astimezone(timezone.utc)
    assert is_visible(hynix_period, in_utc)
    assert not is_visible(hynix_period, in_utc - ONE_SECOND)


def test_time_without_time_zone_is_an_error(hynix_period):
    with pytest.raises(TypeError):
        is_visible(hynix_period, datetime(2026, 1, 15))
