"""거래(판 것 하나)와 성과 숫자. 백테스트와 켜 둔 매매 전략이 같은 셈을 쓴다(FE-BT-05, FE-MY-06)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from app.money import percent


@dataclass(frozen=True)
class Trade:
    """판 것 하나, 또는 팔지 않고 남은 주식(`sell_t`가 None).

    `pnl`은 수수료와 세금을 뺀 손익이다. 남은 주식이면 마지막으로 아는 가격으로 셈하고, 모르면 None이다.
    """

    code: str
    shares: int
    buy_t: int
    buy_price: float
    sell_t: int | None
    sell_price: float | None
    exit: str
    pnl: int | None
    basis: int  # 산 값과 매수 수수료. 손익률의 분모
    cost: int  # 수수료와 세금

    @property
    def pnl_pct(self) -> float | None:
        return None if self.pnl is None else percent(self.pnl, self.basis)


def exit_kind(reason: str, conditions: Iterable[dict[str, Any]]) -> str:
    """판 까닭. 맞은 조건이 보유 수익률을 0보다 큰 값과 견주면 이익을 보고 판 것이다."""
    if reason == "stop_loss":
        return "stop_loss"
    for condition in conditions:
        text, right = condition.get("text") or "", condition.get("right")
        is_gain = "position.return_pct" in text and ">" in text and right is not None and right > 0
        if condition.get("passed") and is_gain:
            return "take_profit"
    return "sell"


def performance(trades: Sequence[Trade]) -> dict[str, Any]:
    """끝난 거래의 성과 숫자. 셀 거래가 없는 값은 None이다."""
    closed = [trade for trade in trades if trade.sell_t is not None and trade.pnl is not None]
    wins = [trade for trade in closed if trade.pnl > 0]
    losses = [trade for trade in closed if trade.pnl < 0]
    lost = -sum(trade.pnl for trade in losses)
    return {
        "closed": len(closed),
        "wins": len(wins),
        "win_rate_pct": percent(len(wins), len(closed)),
        "avg_win_pct": _mean([trade.pnl_pct for trade in wins]),
        "avg_loss_pct": _mean([trade.pnl_pct for trade in losses]),
        "profit_factor": sum(trade.pnl for trade in wins) / lost if lost else None,
    }


def slippage(pairs: Iterable[tuple[str, float | None, float, int]]) -> float | None:
    """주문을 낸 봉의 종가보다 얼마나 불리하게 체결됐는지(%). (매수/매도, 종가, 체결 가격, 수량)들의 금액 평균이다."""
    worse = expected = 0.0
    for side, signal_price, price, shares in pairs:
        if signal_price is None:
            continue
        worse += (price - signal_price) * shares * (1 if side == "buy" else -1)
        expected += signal_price * shares
    return percent(worse, expected)


def _mean(values: Sequence[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None
