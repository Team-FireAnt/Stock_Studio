"""가격으로 하는 작은 셈."""

from __future__ import annotations

from shared.tick_size import tick_size


def change_pct(price: float | None, prev_close: float | None) -> float | None:
    """전일 종가에서 몇 % 움직였는지. 어느 하나를 모르면 모른다."""
    if price is None or not prev_close:
        return None
    return round((price / prev_close - 1) * 100, 2)


def price_limits(prev_close: int) -> tuple[int, int]:
    """(상한가, 하한가). 기준 가격의 30%를 호가 단위 아래로 버린 폭을 더하고 뺀 뒤, 상한가는 그 가격대의 호가 단위로 다시 버린다.

    주식배당 같은 권리락이 있는 날은 기준 가격이 전일 종가와 달라 맞지 않는다(확인 필요).
    """
    width = prev_close * 3 // 10
    width -= width % tick_size(prev_close)
    upper = prev_close + width
    return upper - upper % tick_size(upper), prev_close - width
