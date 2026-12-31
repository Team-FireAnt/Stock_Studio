"""호가 단위. Alchemy 명세 7.4의 일반 주권 표다. ETF 같은 다른 상품과 옛 날짜에는 맞지 않을 수 있다."""

from __future__ import annotations

_STEPS = ((2_000, 1), (5_000, 5), (20_000, 10), (50_000, 50), (200_000, 100), (500_000, 500))


def tick_size(price: int) -> int:
    for limit, step in _STEPS:
        if price < limit:
            return step
    return 1_000


def is_valid_price(price: int) -> bool:
    return price > 0 and price % tick_size(price) == 0


def near_prices(price: int) -> tuple[int, int]:
    """price를 사이에 둔 가까운 유효 가격 둘. 유효한 가격이면 둘 다 price다."""
    if is_valid_price(price):
        return price, price
    below = price - price % tick_size(price)
    return below, below + tick_size(below)
