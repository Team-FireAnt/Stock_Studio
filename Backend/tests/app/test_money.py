"""돈 계산과 체결 규칙. DB 없이 셈만 본다."""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from app.matching import Level, Match, Orderbook, is_reached, match_trade, walk_book
from app.money import add_buy, cost_of, drop_shares, take_sell

BOOK = Orderbook(
    "990010", 0,
    asks=tuple(Level(70_100 + 100 * step, 10) for step in range(12)),
    bids=tuple(Level(70_000 - 100 * step, 10) for step in range(12)),
)


@pytest.mark.parametrize(("amount", "percent", "expected"), [
    (1_324_000, "0.015", 198),  # 198.6
    (1_245_000, "0.2", 2_490),
    (999, "0.015", 0),
    (10_000_000, "0", 0),
])
def test_costs_drop_the_part_below_one_won(amount: int, percent: str, expected: int) -> None:
    assert cost_of(amount, Decimal(percent)) == expected


def test_walk_starts_at_the_best_price_and_stops_at_ten_levels() -> None:
    assert walk_book(BOOK, "buy", 25, None) == [Match(70_100, 10), Match(70_200, 10), Match(70_300, 5)]
    assert walk_book(BOOK, "sell", 15, None) == [Match(70_000, 10), Match(69_900, 5)]
    assert sum(match.shares for match in walk_book(BOOK, "buy", 1_000, None)) == 100


def test_limit_order_takes_only_prices_it_allows() -> None:
    assert walk_book(BOOK, "buy", 100, 70_200) == [Match(70_100, 10), Match(70_200, 10)]
    assert walk_book(BOOK, "buy", 100, 70_000) == []
    assert walk_book(BOOK, "sell", 100, 69_900) == [Match(70_000, 10), Match(69_900, 10)]


@pytest.mark.parametrize(("side", "price", "expected"), [
    ("buy", 70_000, 3),    # 같은 가격이면 그 체결의 수량까지만
    ("buy", 69_900, 10),   # 더 싸게 거래됐으면 내 가격의 줄은 다 빠졌다
    ("buy", 70_100, 0),
    ("sell", 70_000, 3),
    ("sell", 70_100, 10),
    ("sell", 69_900, 0),
])
def test_waiting_order_fills_when_the_market_trades_at_its_price(side: str, price: int, expected: int) -> None:
    assert match_trade(side, 70_000, 10, price, 3) == expected


def test_trigger_direction() -> None:
    assert is_reached("above", 71_000, 71_000) and not is_reached("above", 71_000, 70_900)
    assert is_reached("below", 69_000, 68_900) and not is_reached("below", 69_000, 69_100)


def test_average_price_and_partial_sales() -> None:
    lot = add_buy(add_buy(None, 10, 1_000_000, 150, 1.0), 5, 530_000, 79, 2.0)
    assert (lot.shares, lot.average, lot.first_t) == (15, 102_000.0, 1.0)
    first = take_sell(lot, 4, 440_000, 66, 880)
    # 산 값 1,530,000 × 4/15 = 408,000, 매수 수수료 229 × 4/15 = 61
    assert (first.cost, first.buy_fee, first.profit) == (408_000, 61, 440_000 - 66 - 880 - 408_000 - 61)
    assert first.left is not None
    last = take_sell(first.left, 11, 1_100_000, 165, 2_200)
    assert last.left is None
    # 다 팔면 산 값과 수수료가 1원도 남거나 모자라지 않는다.
    assert first.cost + last.cost == 1_530_000 and first.buy_fee + last.buy_fee == 229


def test_dropping_shares_makes_no_profit() -> None:
    lot = add_buy(None, 10, 1_000_000, 150, 1.0)
    left = drop_shares(lot, 4)
    assert left is not None and (left.shares, left.cost, left.buy_fee) == (6, 600_000, 90)
    assert drop_shares(lot, 10) is None


def test_selling_more_than_held_is_an_error() -> None:
    with pytest.raises(ValueError, match="at most 10 shares"):
        take_sell(add_buy(None, 10, 1_000, 0, 1.0), 11, 0, 0, 0)


def test_profit_always_equals_the_cash_that_moved() -> None:
    """마구 사고팔아 모두 정리하면, 확정 손익의 합이 드나든 현금의 합과 1원까지 같다."""
    dice = random.Random(7)
    for _ in range(200):
        cash = profit = 0
        lot = None
        for turn in range(dice.randrange(1, 40)):
            price, shares = dice.randrange(1, 300_000), dice.randrange(1, 90)
            if lot is None or dice.random() < 0.5:
                fee = cost_of(price * shares, Decimal("0.015"))
                lot = add_buy(lot, shares, price * shares, fee, float(turn))
                cash -= price * shares + fee
            else:
                shares = min(shares, lot.shares)
                fee, tax = cost_of(price * shares, Decimal("0.015")), cost_of(price * shares, Decimal("0.2"))
                sale = take_sell(lot, shares, price * shares, fee, tax)
                cash += price * shares - fee - tax
                profit, lot = profit + sale.profit, sale.left
        assert cash + (lot.cost + lot.buy_fee if lot else 0) == profit
