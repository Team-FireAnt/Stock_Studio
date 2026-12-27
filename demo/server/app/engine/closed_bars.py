"""체결 없이 1분봉만 있는 종목의 하루. 체결이 있을 때 쓰는 tape.Ticks 와 같은 물음에 답한다.

봉은 끝나야 도착한다. 그래서 봉 안에서 지나간 가격은 모두 봉이 끝난 때에 안 것으로 치고, 지금 가격은 마지막으로 끝난 봉의 종가다.
익절과 손절도 봉이 끝난 때의 가격으로 판다. 봉 안에서 닿은 바로 그 가격에 판 것으로 하면, 실시간에서는 할 수 없는 거래가 된다.

한 봉에서 고가와 저가 가운데 어느 쪽이 먼저였는지는 알 수 없다. 저가가 먼저였다고 보므로, 익절과 손절에 모두 닿은 봉은 손절이다.
"""
from __future__ import annotations

import numpy as np

from ..contracts import Side
from ..market.store import MIN_BAR

US = 1_000_000
BAR_S = 60
JUST_US = 3 * US  # 봉이 시작하고 이만큼 안에 낸 주문은 그 봉의 가격을 모두 겪은 것으로 본다. 전략은 봉이 바뀌고 2.3초 뒤에 산다


class ClosedBars:
    def __init__(self, until: int):
        self.until = until  # 여기까지 끝난 봉은 모두 들어 있다
        self.rows = np.zeros(0, MIN_BAR)
        self.recv = np.zeros(0, "i8")  # 봉이 끝난 시각(마이크로초)

    def __len__(self) -> int:
        return len(self.rows)

    def add(self, rows: np.ndarray, until: int) -> None:
        self.until = until
        self.rows = np.concatenate([self.rows, rows])
        self.recv = np.concatenate([self.recv, (rows["t"].astype("i8") + BAR_S) * US])

    def last(self, at: int) -> int | None:
        """at 의 가격. 아직 끝난 봉이 없으면 None."""
        n = int(np.searchsorted(self.recv, at, side="right"))
        return int(self.rows["close"][n - 1]) if n else None

    def _passed(self, after: int, until: int) -> tuple[slice, np.ndarray]:
        """after 뒤부터 until 까지 끝난 봉의 자리와, 봉마다 after 뒤에 지나간 가격(시가, 저가, 고가, 종가).

        after 보다 한참 앞에서 시작한 봉은 고가와 저가가 after 앞의 일일 수 있어서 끝난 때의 가격만 본다.
        """
        a, b = (int(n) for n in np.searchsorted(self.recv, (after, until), side="right"))
        rows = self.rows[a:b]
        prices = np.stack([rows[name].astype("i8") for name in ("open", "low", "high", "close")], axis=1)
        began = self.recv[a:b] - BAR_S * US
        prices[began < after - JUST_US] = prices[began < after - JUST_US][:, 3:]
        return slice(a, b), prices

    def touch(self, after: int, until: int, above: int | None, below: int | None,
              due: int | None) -> tuple[int, int, int] | None:
        """위아래 선에 닿은 첫 봉의 (끝난 시각, 닿은 가격, 그때의 지금 가격). 기한(due)이 먼저면 그때의 지금 가격이다."""
        part, prices = self._passed(after, until)
        recv = self.recv[part]
        hit = np.zeros(prices.shape, bool)
        if above is not None:
            hit |= prices >= above
        if below is not None:
            hit |= prices <= below
        if due is not None:
            now = self.last(due)
            if after < due <= until and now and not hit[recv <= due].any():
                return due, now, now
            hit[:, 3] |= recv >= due  # 기한이 이미 지났거나 그때는 가격을 몰랐다. 다음 봉이 끝나면 판다
        if not hit.any():
            return None
        i = int(hit.any(axis=1).argmax())
        return int(recv[i]), int(prices[i, hit[i].argmax()]), int(prices[i, 3])

    def passing(self, after: int, until: int, side: Side, limit: int) -> tuple[int, int] | None:
        """걸어 둔 주문보다 불리한 가격까지 간 첫 봉의 (끝난 시각, 거래량). 그 가격에 거래된 수량은 봉으로는 알 수 없다."""
        part, prices = self._passed(after, until)
        through = (prices < limit if side == "buy" else prices > limit).any(axis=1)
        if not through.any():
            return None
        i = int(through.argmax())
        return int(self.recv[part][i]), int(self.rows["volume"][part][i])

    def volume(self, after: int, until: int) -> int:
        """after 뒤부터 until 까지 끝난 봉의 거래량."""
        a, b = np.searchsorted(self.recv, (after, until), side="right")
        return int(self.rows["volume"][a:b].sum())

    def candles(self, start: int, until: int) -> list[tuple]:
        """start(초)부터 until 까지 끝난 1분봉. types.ts 의 BarTuple 목록."""
        rows = self.rows[: np.searchsorted(self.recv, until, side="right")]
        return rows[rows["t"] >= start][["t", "open", "high", "low", "close", "volume", "value"]].tolist()
