"""거래가 끊긴 날과 다시 열린 날을 맞게 찾는지 본다. (검증 21, 22, 23)"""

from datetime import date

from knowledge_graph.trading.trading_gap import (
    ClosedCompany,
    HaltEvent,
    find_gaps,
)

STOCK = "001570"


def day(number, month=12):
    return date(2026, month, number)


def start(noticed_on, halted_on=None):
    return HaltEvent(STOCK, True, noticed_on, halted_on)


def end(noticed_on):
    return HaltEvent(STOCK, False, noticed_on, None)


def find_days(halts, ticks=(), closed=()):
    gaps = find_gaps(halts, closed, {STOCK: list(ticks)})
    return [(gap.closed_on, gap.reopened_on) for gap in gaps]


def test_v21_halt_date_is_the_closed_day():
    assert find_days([start(day(26), day(24, 3))]) == [(day(24, 3), None)]


def test_v21_wrong_halt_date_is_replaced_by_the_noticed_day():
    # 4월에 멈췄다고 적혀 있지만 12월 24일에도 거래됐다.
    halts = [start(day(28), day(3, 4))]
    assert find_days(halts, [day(24)]) == [(day(28), None)]


def test_v21_missing_halt_date_uses_the_noticed_day():
    assert find_days([start(day(26))]) == [(day(26), None)]


def test_v21_short_halt_within_a_day_is_ignored():
    # 오늘이엔엠은 12월 28일에 30분만 멈췄다.
    assert find_days([start(day(28)), end(day(28))], [day(29)]) == []


def test_v21_second_halt_on_the_same_day_is_kept():
    halts = [start(day(28)), end(day(28)), start(day(28))]
    assert find_days(halts) == [(day(28), None)]


def test_v22_first_tick_after_closing_reopens():
    # 멈춘 날의 틱은 멈추기 전의 것일 수 있다.
    halts = [start(day(22), day(22)), end(day(28))]
    ticks = [day(21), day(22), day(28), day(29)]
    assert find_days(halts, ticks) == [(day(22), day(28))]


def test_v22_leaving_the_list_without_ticks_stays_closed():
    # 모다이노칩은 상장폐지되어 목록에서 빠졌다.
    halts = [start(day(26), day(27, 11)), end(day(28))]
    assert find_days(halts, [day(20, 11)]) == [(day(27, 11), None)]


def test_v23_closing_again_makes_a_new_gap():
    halts = [start(day(10)), end(day(15)), start(day(22))]
    ticks = [day(15), day(16), day(21)]
    assert find_days(halts, ticks) == [
        (day(10), day(15)), (day(22), None),
    ]


def test_v23_reopening_and_closing_on_one_day_makes_two_gaps():
    halts = [start(day(10)), end(day(15)), start(day(15))]
    assert find_days(halts, [day(15)]) == [
        (day(10), day(15)), (day(15), None),
    ]


def test_v23_closing_while_closed_adds_nothing():
    # 멈춘 채로 상장폐지되면 멈춘 날부터 하나의 기간이다.
    halts = [start(day(26), day(27, 11))]
    closed = [ClosedCompany(STOCK, day(21), "상장폐지")]
    assert find_days(halts, closed=closed) == [(day(27, 11), None)]


def test_companies_do_not_mix():
    other = HaltEvent("000300", True, day(26), day(1))
    gaps = find_gaps([start(day(26), day(2)), other], [], {STOCK: [day(28)]})
    assert [(gap.stock_code, gap.reopened_on) for gap in gaps] == [
        ("000300", None), (STOCK, day(28)),
    ]
