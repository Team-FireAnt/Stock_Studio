"""지난 봉의 값을 기억하는 계산(v0 명세 7장, 데모 문법 5절).

봉마다 `update(…)` 로 이번 값을 넣으면 `now` 에 결과가 나온다. 이번 봉의 계산이 모두 끝나면 `commit()`, 도중에 실행 오류가 나면
`cancel()` 을 부른다. 기억은 commit 에서만 바뀌므로, 오류가 난 봉은 넣지 않은 것과 같다.
값없음(None)이 들어오면 창을 비우고 처음부터 다시 모은다.
"""
from __future__ import annotations

from collections import deque
from math import isqrt

from ..contracts import MICRO
from .fixed import divided


class Indicator:
    """값 하나를 받는 지표. 아래 클래스는 _compute(이번 값으로 결과 계산)와 _keep(기억하기)만 다르다."""

    now: int | bool | None = None

    def update(self, x: int | None) -> None:
        now = None if x is None else self._compute(x)
        self._was, self._x, self.now = self.now, x, now

    def commit(self) -> None:
        if self._x is None:
            self._forget()
        else:
            self._keep(self._x)

    def cancel(self) -> None:
        self.now = self._was

    def _compute(self, x: int) -> int | bool | None:
        raise NotImplementedError

    def _keep(self, x: int) -> None:
        raise NotImplementedError

    def _forget(self) -> None:
        raise NotImplementedError


class Sma(Indicator):
    """최근 n개의 평균. 이번 값을 뺀 n-1개만 기억한다."""

    def __init__(self, n: int):
        self._n = n
        self._items: deque[int] = deque()
        self._sum = 0

    def _compute(self, x: int) -> int | None:
        return divided(self._sum + x, self._n) if len(self._items) == self._n - 1 else None

    def _keep(self, x: int) -> None:
        self._items.append(x)
        self._sum += x
        if len(self._items) == self._n:
            self._drop(self._items.popleft())

    def _drop(self, x: int) -> None:
        self._sum -= x

    def _forget(self) -> None:
        self._items.clear()
        self._sum = 0


class Stdev(Sma):
    """최근 n개의 모집단 표준편차."""

    def __init__(self, n: int):
        super().__init__(n)
        self._squares = 0

    def _compute(self, x: int) -> int | None:
        if len(self._items) != self._n - 1:
            return None
        n, total, squares = self._n, self._sum + x, self._squares + x * x
        spread = n * squares - total * total  # n² × 분산. 정수라서 오차가 없다
        twice = isqrt(4 * spread // (n * n))  # 표준편차의 두 배를 내림한 값. 홀수면 절반 이상이라 올림을 따져야 한다
        half, odd = divmod(twice, 2)
        exactly_half = twice * twice * n * n == 4 * spread
        return half + 1 if odd and not (exactly_half and half % 2 == 0) else half

    def _keep(self, x: int) -> None:
        self._squares += x * x
        super()._keep(x)

    def _drop(self, x: int) -> None:
        super()._drop(x)
        self._squares -= x * x

    def _forget(self) -> None:
        super()._forget()
        self._squares = 0


class Extreme(Indicator):
    """최근 n개의 최댓값이나 최솟값. 앞으로 답이 될 수 있는 값만 기억해서 창이 길어도 빠르다."""

    def __init__(self, n: int, highest: bool):
        self._n = n
        self._sign = 1 if highest else -1  # 최솟값은 부호를 뒤집어 최댓값으로 구한다
        self._best: deque[tuple[int, int]] = deque()  # (몇 번째 값인지, 값). 값이 큰 순서다
        self._count = 0

    def _compute(self, x: int) -> int | None:
        if self._count < self._n - 1:
            return None
        x *= self._sign
        return self._sign * (max(x, self._best[0][1]) if self._best else x)

    def _keep(self, x: int) -> None:
        x *= self._sign
        while self._best and self._best[-1][1] <= x:
            self._best.pop()
        self._count += 1
        self._best.append((self._count, x))
        if self._best[0][0] <= self._count - (self._n - 1):
            self._best.popleft()

    def _forget(self) -> None:
        self._best.clear()
        self._count = 0


class Ema(Indicator):
    """지수이동평균. 처음 n개의 평균에서 시작한다."""

    def __init__(self, n: int):
        self._n = n
        self._forget()

    def _compute(self, x: int) -> int | None:
        if self._mean is not None:
            return divided(2 * x + (self._n - 1) * self._mean, self._n + 1)
        return divided(self._sum + x, self._n) if self._count == self._n - 1 else None

    def _keep(self, x: int) -> None:
        self._mean = self.now
        self._count += 1
        self._sum += x

    def _forget(self) -> None:
        self._mean: int | None = None
        self._count = self._sum = 0


class Rsi(Indicator):
    """Wilder 방식 RSI. 처음 n개의 변화 평균에서 시작한다. 오른 적도 내린 적도 없으면 50이다."""

    def __init__(self, n: int):
        self._n = n
        self._forget()

    def _compute(self, x: int) -> int | None:
        if self._last is None:
            return None
        change, n = x - self._last, self._n
        up, down = max(change, 0), max(-change, 0)
        if self._count < n:  # 아직 처음 n개를 더하는 중이다
            self._next = (self._up + up, self._down + down)
            if self._count < n - 1:
                return None
            self._next = divided(self._next[0], n), divided(self._next[1], n)
        else:
            self._next = divided(self._up * (n - 1) + up, n), divided(self._down * (n - 1) + down, n)
        up, down = self._next
        return divided(100 * MICRO * up, up + down) if up + down else 50 * MICRO

    def _keep(self, x: int) -> None:
        if self._last is not None:
            self._up, self._down = self._next
            self._count += 1
        self._last = x

    def _forget(self) -> None:
        self._last: int | None = None
        self._up = self._down = self._count = 0


class Lag(Indicator):
    """k번 전에 넣은 값. 값없음도 이력에 남는다."""

    def __init__(self, k: int):
        self._items: deque[int | bool | None] = deque(maxlen=k)

    def update(self, x: int | bool | None) -> None:
        full = len(self._items) == self._items.maxlen
        self._was, self._x, self.now = self.now, x, self._items[0] if full else None

    def commit(self) -> None:
        self._items.append(self._x)


class Cross(Indicator):
    """바로 앞에서는 a 가 b 를 넘지 않았는데 이번에 넘었는지. 새 봉이 없는 시각에는 VM 이 now 를 거짓으로 되돌린다."""

    def __init__(self, above: bool):
        self._above = above
        self._last: tuple[int | None, int | None] = (None, None)

    def update(self, a: int | None, b: int | None) -> None:
        self._was, self._x = self.now, (a, b)
        old_a, old_b = self._last
        if None in (a, b, old_a, old_b):
            self.now = None
        else:
            self.now = old_a <= old_b and a > b if self._above else old_a >= old_b and a < b

    def commit(self) -> None:
        self._last = self._x


class Within:
    """최근 몇 초 안에 조건이 참인 봉이 있었는지. 시간이 지나면 새 봉이 없어도 답이 바뀌므로 물을 때 계산한다."""

    def __init__(self, seconds: int):
        self._seconds = seconds
        self._last: int | None = None  # 마지막으로 조건을 본 시각
        self._missing: int | None = None  # 마지막으로 값없음이었던 시각
        self.true_at: int | None = None  # 마지막으로 참이었던 시각

    def update(self, x: bool | None, t: int) -> None:
        self._was = self._last, self._missing, self.true_at
        self._last = t
        if x is None:
            self._missing = t
        elif x:
            self.true_at = t

    def commit(self) -> None:
        """update 에서 이미 기억했다."""

    def cancel(self) -> None:
        self._last, self._missing, self.true_at = self._was

    def at(self, t: int) -> bool | None:
        since = t - self._seconds  # 이 시각은 창에 들지 않는다
        if self.true_at is not None and self.true_at > since:
            return True
        return None if self._last is None or self._missing is not None and self._missing > since else False


def create(op: str, size: int) -> Indicator | Within:
    """코드 생성기가 적은 이름으로 지표를 만든다."""
    match op:
        case "sma":
            return Sma(size)
        case "highest" | "lowest":
            return Extreme(size, op == "highest")
        case "ema":
            return Ema(size)
        case "rsi":
            return Rsi(size)
        case "stdev":
            return Stdev(size)
        case "lag":
            return Lag(size)
        case "within":
            return Within(size)
    return Cross(op == "crosses_above")
