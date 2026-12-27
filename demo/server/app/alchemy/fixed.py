"""소수 6자리 고정소수점. 모든 수는 1,000,000 을 곱한 정수로 다룬다(v0 명세 3장).

컴파일러가 상수를 미리 계산할 때와 VM 이 봉마다 계산할 때 같은 함수를 쓴다. 그래야 상수로 접든 말든 결과가 같다.
"""
from __future__ import annotations

import operator
from collections.abc import Callable

from ..contracts import MICRO
from ..market import rules

LOW, HIGH = -(2**63), 2**63 - 1


class RunError(Exception):
    """이 봉을 계산할 수 없다. 메시지는 사용자에게 그대로 보인다."""

    at = -1  # 계산하던 명령의 자리. VM 이 채운다


def checked(value: int) -> int:
    """64비트 정수에 들어가는지 확인한다."""
    if LOW <= value <= HIGH:
        return value
    raise RunError("숫자가 너무 커서 계산할 수 없어요.")


def divided(n: int, d: int) -> int:
    """n / d 를 가장 가까운 정수로. 정확히 절반이면 짝수 쪽으로 간다. d 는 0 이 아니다."""
    if d < 0:
        n, d = -n, -d
    q, r = divmod(n, d)
    return q + (2 * r > d or 2 * r == d and q & 1)


def multiply(a: int, b: int) -> int:
    return checked(divided(a * b, MICRO))


def divide(a: int, b: int) -> int:
    if b == 0:
        raise RunError("0으로 나눌 수 없어요.")
    return checked(divided(a * MICRO, b))


def tick_size(price: int) -> int | None:
    """그 가격의 호가 단위. 0 이하인 가격은 없으므로 값없음."""
    return rules.tick_size(price / MICRO) * MICRO if price > 0 else None


# 연산 이름 → 계산. 피연산자에 값없음이 있으면 부르지 않는다
OPERATIONS: dict[str, Callable[..., int | bool | None]] = {
    "add": lambda a, b: checked(a + b), "sub": lambda a, b: checked(a - b), "mul": multiply, "div": divide,
    "neg": lambda a: checked(-a), "abs": lambda a: checked(abs(a)), "min": min, "max": max, "tick_size": tick_size,
    "eq": operator.eq, "ne": operator.ne, "lt": operator.lt, "le": operator.le, "gt": operator.gt, "ge": operator.ge,
    "not": operator.not_,
}
