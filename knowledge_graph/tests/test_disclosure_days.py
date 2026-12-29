from datetime import date, time

from knowledge_graph.price_reaction.disclosure_days import (
    Role,
    group_disclosures,
)
from knowledge_graph.supply.disclosure import DisclosureKind
from knowledge_graph.tests.price_helpers import (
    create_days,
    create_stock_disclosures,
)

# 1월 12일(월)부터. 1월 16일은 금요일이고 네 번째 자리다.
DAYS = create_days(10, date(2026, 1, 12))
SELLER, BUYER = "042700", "000660"


def _group(disclosures, index, known=None):
    """시각을 따로 주지 않으면 장이 끝난 뒤 나온 공시로 본다."""
    times = {item.disclosure_id: time(16, 0) for item in disclosures}
    return group_disclosures(
        disclosures, index, DAYS, times if known is None else known
    )


def test_v17_counts_seller_and_buyer_apart(index, make_disclosure):
    stocks = _group([make_disclosure("20260114000001")], index)
    assert stocks[SELLER].new_contracts == {
        Role.SUPPLIER: {2: ["20260114000001"]}, Role.CUSTOMER: {},
    }
    assert stocks[BUYER].new_contracts == {
        Role.SUPPLIER: {}, Role.CUSTOMER: {2: ["20260114000001"]},
    }


def test_v17_unknown_buyer_is_left_out(index, make_disclosure):
    disclosure = make_disclosure("20260114000001", counterparty="비공개")
    assert _group([disclosure], index).keys() == {SELLER}


def test_v17_same_day_and_weekend_become_one(index, make_disclosure):
    stocks = _group([
        make_disclosure("20260116000001"), make_disclosure("20260116000002"),
        make_disclosure("20260117000003"),
    ], index)
    assert stocks[SELLER].new_contracts[Role.SUPPLIER] == {
        4: ["20260116000001", "20260116000002", "20260117000003"]
    }


def test_v17_correction_and_cancellation_are_other_days(
    index, make_disclosure
):
    stocks = _group([
        make_disclosure(
            "20260113000001", report_name="[기재정정]단일판매ㆍ공급계약체결"
        ),
        make_disclosure("20260114000001", kind=DisclosureKind.CANCELLED),
        make_disclosure("20260115000001", is_readable=False),
    ], index)
    for stock_code in (SELLER, BUYER):
        assert stocks[stock_code].other_positions == {1, 2, 3}
        assert not any(stocks[stock_code].new_contracts.values())


def test_v17_only_days_with_a_disclosure_are_not_quiet():
    stock = create_stock_disclosures(supplier=[3], customer=[7], other=[5])
    assert stock.blocked_positions == {3, 5, 7}


def test_v17_same_day_before_and_after_close_are_two(
    index, make_disclosure
):
    morning, evening = "20260114000001", "20260114000002"
    stocks = _group(
        [make_disclosure(morning), make_disclosure(evening)], index,
        {morning: time(10, 0), evening: time(17, 0)},
    )
    assert stocks[SELLER].new_contracts[Role.SUPPLIER] == {
        1: [morning], 2: [evening]
    }


def test_v20_disclosure_without_time_is_neither_counted_nor_quiet(
    index, make_disclosure
):
    stocks = _group([make_disclosure("20260114000001")], index, {})
    stock = stocks[SELLER]
    assert not any(stock.new_contracts.values())
    assert stock.blocked_positions == {1, 2}
    assert stock.untimed == {Role.SUPPLIER: 1}


def test_v17_disclosure_before_price_data_is_left_out(
    index, make_disclosure
):
    disclosure = make_disclosure("20260109000001")
    assert _group([disclosure], index) == {}
