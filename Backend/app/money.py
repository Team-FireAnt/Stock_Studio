"""돈 계산. 모두 원 단위의 정수로 한다. 실수로 더하면 잔고가 1원씩 어긋난다."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal


def cost_of(amount: int, percent: Decimal) -> int:
    """수수료나 세금. 원 미만은 버린다."""
    return int(amount * percent / 100)


@dataclass(frozen=True)
class Lot:
    """갖고 있는 주식. `cost`는 산 값의 합이고 수수료는 `buy_fee`에 따로 둔다."""

    shares: int
    cost: int
    buy_fee: int
    first_t: float

    @property
    def average(self) -> float:
        return self.cost / self.shares


@dataclass(frozen=True)
class Sale:
    """판 것 하나의 손익. `profit`은 수수료와 세금을 모두 뺀 값이다."""

    profit: int
    cost: int  # 판 만큼의 산 값
    buy_fee: int  # 판 만큼의 매수 수수료
    left: Lot | None


def add_buy(lot: Lot | None, shares: int, amount: int, fee: int, t: float) -> Lot:
    if lot is None:
        return Lot(shares, amount, fee, t)
    return replace(lot, shares=lot.shares + shares, cost=lot.cost + amount, buy_fee=lot.buy_fee + fee)


def take_sell(lot: Lot, shares: int, amount: int, fee: int, tax: int) -> Sale:
    """산 값과 매수 수수료를 판 만큼 나눈다. 다 팔 때 나머지를 모두 넣어 1원도 남지 않는다(Alchemy 명세 5.7)."""
    if shares > lot.shares:
        raise ValueError(f"expected to sell at most {lot.shares} shares but got {shares}")
    cost = lot.cost * shares // lot.shares
    buy_fee = lot.buy_fee * shares // lot.shares
    left = None
    if shares < lot.shares:
        left = replace(lot, shares=lot.shares - shares, cost=lot.cost - cost, buy_fee=lot.buy_fee - buy_fee)
    return Sale(profit=amount - fee - tax - cost - buy_fee, cost=cost, buy_fee=buy_fee, left=left)


def drop_shares(lot: Lot, shares: int) -> Lot | None:
    """손익을 만들지 않고 수량만 줄인다. 전략의 몫을 실제 보유에 맞출 때 쓴다."""
    return take_sell(lot, shares, 0, 0, 0).left


def percent(part: float, whole: float) -> float | None:
    return None if not whole else part / whole * 100

