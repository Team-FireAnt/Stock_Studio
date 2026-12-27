"""시장 규칙. 기대값은 거래소 규정의 숫자를 손으로 적은 것이다."""
from datetime import date, datetime

import pytest

from app.market import rules


@pytest.mark.parametrize("price, tick", [
    (1_999, 1), (2_000, 5), (4_995, 5), (5_000, 10), (19_990, 10), (20_000, 50), (49_950, 50), (50_000, 100), (199_900, 100),
    (200_000, 500), (499_500, 500), (500_000, 1_000), (1_181_000, 1_000),
])
def test_tick_size(price, tick):
    assert rules.tick_size(price) == tick
    assert rules.is_valid_price(price) and (tick == 1 or not rules.is_valid_price(price + 1))


def test_moving_across_a_price_band_uses_the_right_tick():
    assert rules.next_tick(49_950) == 50_000 and rules.next_tick(50_000) == 50_100
    assert rules.next_tick(50_000, -1) == 49_950 and rules.next_tick(50_000, -2) == 49_900
    assert rules.next_tick(499_500, 2) == 501_000 and rules.next_tick(2_000, -1) == 1_999
    assert (rules.floor_tick(50_149), rules.ceil_tick(50_101), rules.ceil_tick(49_951)) == (50_100, 50_200, 50_000)


@pytest.mark.parametrize("base, low, high", [
    (70_000, 49_000, 91_000), (1_181_000, 827_000, 1_535_000), (9_990, 7_000, 12_980), (4_990, 3_495, 6_480),
])
def test_price_limits(base, low, high):
    assert rules.price_limits(base) == (low, high)


def test_price_limits_on_a_listing_day():
    """신규 상장일에는 기준가의 60% 부터 400% 까지 거래된다."""
    assert rules.price_limits(20_000, listing_day=True) == (12_000, 80_000)
    assert rules.price_limits(12_340, listing_day=True) == (7_410, 49_350)  # 7,404원과 49,360원을 호가 단위에 맞춘 것


@pytest.mark.parametrize("base, low, high, listing, want", [
    (70_000, None, None, False, (49_000, 91_000)), (70_000, 49_000, 91_000, False, (49_000, 91_000)),
    (70_000, 69_000, 91_100, False, None), (70_000, 48_950, 70_000, False, None),  # 체결이 폭을 벗어났으면 폭이 틀린 것이다
    (70_000, 69_000, 91_100, True, (42_000, 280_000)), (None, 1, 2, False, None), (0, None, None, False, None),
])
def test_limits_of_a_day_are_unknown_rather_than_wrong(base, low, high, listing, want):
    assert rules.limits_of_day(base, low, high, listing_day=listing) == want


@pytest.mark.parametrize("clock, phase", [
    ("07:59", "pre"), ("08:00", "nxt_pre"), ("09:00", "regular"), ("15:19", "regular"), ("15:20", "auction"), ("15:30", "break"),
    ("15:39", "break"), ("15:40", "after"), ("19:59", "after"), ("20:00", "closed"),
])
def test_phase_on_a_trading_day(clock, phase):
    assert rules.phase(datetime.fromisoformat(f"2026-12-24T{clock}:00+09:00")) == phase


@pytest.mark.parametrize("clock, label", [("08:49", "장 시작 전 거래"), ("08:50", "시가 동시호가"), ("08:59", "시가 동시호가"), ("09:00", "정규장"),
                                          ("15:20", "종가 동시호가")])
def test_the_name_of_the_phase_does_not_claim_trades_that_cannot_happen(clock, label):
    assert rules.phase_label(datetime.fromisoformat(f"2026-12-24T{clock}:00+09:00")) == label


def test_holidays_are_skipped():
    assert rules.phase(datetime.fromisoformat("2026-12-25T10:00:00+09:00")) == "holiday"
    assert rules.next_trading_day(date(2026, 12, 24)) == date(2026, 12, 28)
    assert rules.prev_trading_day(date(2026, 12, 28)) == date(2026, 12, 24)
    assert rules.phase(datetime.fromisoformat("2026-12-24T00:30:00+00:00")) == "regular"  # 다른 시간대로 적어도 한국 시간으로 본다


@pytest.mark.parametrize("before, after", [
    ("2026-07-16", "2026-07-20"),  # 다시 공휴일이 된 제헌절
    ("2026-12-30", "2027-01-04"), ("2027-02-05", "2027-02-10"), ("2027-04-30", "2027-05-04"), ("2027-07-16", "2027-07-20"),
    ("2027-09-13", "2027-09-17"), ("2027-10-08", "2027-10-12"), ("2027-12-30", "2028-01-03"),
])
def test_long_weekends(before, after):
    assert rules.next_trading_day(date.fromisoformat(before)) == date.fromisoformat(after)
    assert rules.prev_trading_day(date.fromisoformat(after)) == date.fromisoformat(before)


def test_holidays_list_only_weekdays():
    assert [d for d in rules.HOLIDAYS if d.weekday() >= 5] == []


def test_sell_tax_by_year():
    assert [rules.sell_tax_rate(date(y, 6, 1)) for y in (2024, 2025, 2026)] == [0.0018, 0.0015, 0.0020]
