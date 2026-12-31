"""모의 체결의 규칙(FE-ACCT-07, 08). 직접 낸 주문과 매매 전략의 주문에 똑같이 쓴다."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

BOOK_LEVELS = 10


@dataclass(frozen=True)
class Level:
    price: int
    shares: int


@dataclass(frozen=True)
class Orderbook:
    """호가. 1호가부터 순서대로다. 받은 적이 없으면 이 객체를 만들지 않는다."""

    code: str
    t: int
    asks: tuple[Level, ...]
    bids: tuple[Level, ...]


@dataclass(frozen=True)
class MarketTrade:
    """시장에서 난 체결 하나. `cum_volume`이 그날 그 종목의 순서다."""

    code: str
    price: int
    volume: int
    cum_volume: int
    t: int  # 거래소의 체결 시각. 초까지만 있다
    received: float


@dataclass(frozen=True)
class Match:
    price: int
    shares: int


def walk_book(book: Orderbook, side: str, shares: int, limit_price: int | None) -> list[Match]:
    """1호가의 잔량부터 채우고 모자라면 다음 호가로 간다. 10단까지만 본다.

    지정가면 그 가격까지만 간다. 채우지 못한 나머지는 부르는 쪽이 정한다(시장가는 취소, 지정가는 기다림).
    """
    levels: Sequence[Level] = book.asks if side == "buy" else book.bids
    matches = []
    for level in levels[:BOOK_LEVELS]:
        if shares == 0 or (limit_price is not None and _is_worse(side, level.price, limit_price)):
            break
        taken = min(shares, level.shares)
        if taken > 0:
            matches.append(Match(level.price, taken))
            shares -= taken
    return matches


def match_trade(side: str, limit_price: int, shares: int, price: int, volume: int) -> int:
    """기다리던 지정가 주문이 이 시장 체결로 몇 주 체결되는지.

    같은 가격이면 그 체결의 수량까지만 채운다. 더 좋은 가격에 거래됐다면 내 가격의 줄이 이미 다 빠진 것이라
    남은 것을 모두 채운다. 체결 가격은 어느 쪽이든 내가 낸 지정가다.
    """
    if price == limit_price:
        return min(shares, volume)
    return 0 if _is_worse(side, price, limit_price) else shares


def is_reached(trigger_when: str, trigger_price: int, price: int) -> bool:
    return price >= trigger_price if trigger_when == "above" else price <= trigger_price


def _is_worse(side: str, price: int, limit_price: int) -> bool:
    """내 지정가보다 나쁜 가격인지. 살 때는 비싼 것, 팔 때는 싼 것이 나쁘다."""
    return price > limit_price if side == "buy" else price < limit_price
