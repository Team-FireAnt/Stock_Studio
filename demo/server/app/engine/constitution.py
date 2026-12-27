"""거래 헌법. 사용자가 정한 다섯 한도를 지킨다.

- 주문을 만드는 모든 길(전략, 손으로 낸 주문)이 `check` 하나를 지난다. 이 함수를 지나지 않고 주문을 내는 길은 없다.
- 줄이는 것은 바로, 늘리는 것은 다음 거래일부터 적용한다. 손실을 본 뒤에 급하게 한도를 늘리는 일을 막는다.
- 값을 바꾸는 길은 `Constitution.change`뿐이고 사용자의 요청(PUT /constitution)만 이것을 부른다.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from datetime import date
from typing import Any, Literal

from ..contracts import Guards, Limits, Side
from ..market import rules
from ..saved import Saved


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    label: str
    effect: str
    unit: Literal["원", "%", "분"]
    low: int
    high: int
    strict_when: Literal["small", "large"] = "small"

    def loosens(self, old: float, new: float) -> bool:
        return new > old if self.strict_when == "small" else new < old


RULES = (
    Rule("daily_buy_limit", "하루 최대 거래 금액", "넘으면 그 매수를 막아요. 팔 때는 막지 않아요.", "원", 10_000, 10_000_000_000),
    Rule("daily_loss_limit", "하루 최대 손실", "닿으면 다음 거래일까지 새로 사지 않아요. 켜 둔 전략은 산 종목의 익절·손절을 계속 지켜요.", "원",
         1_000, 10_000_000_000),
    Rule("max_order_amount", "주문 한 건의 최대 금액", "넘으면 그 주문을 거절해요.", "원", 10_000, 10_000_000_000),
    Rule("max_weight_pct", "한 종목의 최대 비중", "넘으면 그 종목을 더 사지 않아요.", "%", 1, 100),
    Rule("repeat_window_min", "같은 주문의 반복", "같은 전략이 같은 종목을 이 시간 안에 다시 사지 않아요.", "분", 1, 390, strict_when="large"),
)

# 주문이 막히는 까닭의 이름. 헌법의 규칙이 아니라 지금은 할 수 없어서 막히는 것도 있다
LABELS = {r.id: r.label for r in RULES} | {
    "cash": "현금 부족", "amount": "한 주 값보다 적은 금액", "time": "거래 시간이 아님", "feed": "시세 끊김", "price": "가격을 모름",
}


@dataclass(frozen=True, slots=True)
class Ask:
    """나가려는 주문과 그 순간 계좌의 사정. 아직 체결되지 않은 매수 주문은 한도 가격에 모두 산 것으로 친다."""

    side: Side
    amount: int = 0  # 한도 가격 × 수량
    fee: int = 0
    cash: int = 0  # 다른 매수 주문이 쓸 돈을 뺀 현금
    equity: int = 0
    halted: bool = False  # 오늘 손실 한도에 닿은 적이 있다
    day_pnl: int = 0
    day_bought: int = 0
    symbol_value: int = 0  # 이 종목을 이미 갖고 있거나 사고 있는 금액
    filled: int = 0  # 정정하는 주문이 이미 산 금액. 다른 값에는 벌써 들어 있어서 한 건의 금액을 셀 때만 더한다
    # 아래는 주문을 낸 전략 하나의 것. 손으로 낸 주문에는 없다
    run_halted: bool = False
    run_day_pnl: int = 0
    run_day_bought: int = 0
    busy: bool = False  # 이미 갖고 있거나 주문이 나가 있다
    minutes_since_buy: float | None = None


@dataclass(frozen=True, slots=True)
class Block:
    """막은 규칙과 사용자에게 보여 줄 까닭."""

    rule: str
    text: str


def check(ask: Ask, limits: Limits, guards: Guards) -> Block | None:
    """이 주문이 나가도 되는지. 막아야 하면 처음 걸린 규칙을 돌려준다. 전략의 guard 는 더 엄격할 때만 뜻이 있다."""
    if ask.side == "sell":  # 파는 주문은 위험을 줄이므로 어떤 한도에도 막히지 않는다
        return None
    if ask.halted or ask.day_pnl <= -limits.daily_loss_limit:
        return Block("daily_loss_limit", _loss("오늘", ask.day_pnl, "한도", limits.daily_loss_limit))
    if guards.daily_loss_limit is not None and (ask.run_halted or ask.run_day_pnl <= -guards.daily_loss_limit):
        return Block("daily_loss_limit", _loss("이 전략의 오늘", ask.run_day_pnl, "전략에 적은 한도", guards.daily_loss_limit))
    if ask.busy:
        return Block("repeat_window_min", "이미 갖고 있거나 주문이 나가 있는 종목이에요.")
    if (passed := ask.minutes_since_buy) is not None and passed < limits.repeat_window_min:
        ago = f"{passed:.0f}분 전" if passed >= 1 else "조금 전"
        return Block("repeat_window_min", f"{ago}에 매수 주문을 낸 종목이에요. "
                                          f"{limits.repeat_window_min}분 안에는 다시 사지 않아요.")

    order_limit, whose = _stricter(limits.max_order_amount, guards.max_order_amount)
    if (whole := ask.filled + ask.amount) > order_limit:
        return Block("max_order_amount", f"주문 금액 {whole:,}원이 {whose} 한 건 한도 {order_limit:,}원을 넘어요.")
    if (day := ask.day_bought + ask.amount) > limits.daily_buy_limit:
        return Block("daily_buy_limit", f"오늘 산 금액이 {day:,}원이 되어 하루 한도 {limits.daily_buy_limit:,}원을 넘어요.")
    if guards.daily_buy_limit is not None and (day := ask.run_day_bought + ask.amount) > guards.daily_buy_limit:
        return Block("daily_buy_limit", f"이 전략이 오늘 산 금액이 {day:,}원이 되어 "
                                        f"전략에 적은 한도 {guards.daily_buy_limit:,}원을 넘어요.")
    if (ask.symbol_value + ask.amount) * 100 > limits.max_weight_pct * ask.equity:
        weight = 100 * (ask.symbol_value + ask.amount) / ask.equity if ask.equity > 0 else 100
        # "60.0%가 되어 한도 60%를 넘어요"처럼 앞뒤가 안 맞는 말이 되지 않게, 넘은 것이 보일 때까지 자릿수를 늘린다
        digits = next((n for n in range(1, 6) if round(weight, n) > limits.max_weight_pct), 6)
        return Block("max_weight_pct", f"이 종목의 비중이 {weight:.{digits}f}%가 되어 한도 {limits.max_weight_pct:g}%를 넘어요.")
    if ask.amount + ask.fee > ask.cash:
        return Block("cash", f"현금이 모자라요. {ask.amount + ask.fee:,}원이 필요한데 {max(ask.cash, 0):,}원 남았어요.")
    return None


def _loss(whose: str, pnl: int, name: str, limit: int) -> str:
    if pnl <= -limit:
        return f"{whose} 손실이 {-pnl:,}원이라 {name} {limit:,}원에 닿아서 새로 사지 않아요."
    now = f"손실 {-pnl:,}원" if pnl < 0 else f"이익 {pnl:,}원"  # 닿은 뒤에 가격이 돌아왔거나 한도를 바꿨다
    return f"{whose} 손실이 한도에 닿은 적이 있어서 다음 거래일까지 새로 사지 않아요. 지금은 {now}이에요."


def _stricter(limit: int, guard: int | None) -> tuple[int, str]:
    return (guard, "전략에 적은") if guard is not None and guard < limit else (limit, "거래 헌법의")


class Constitution:
    """한도를 저장하고, 어느 날에 어떤 값이 적용되는지 알려 준다."""

    KEY = "constitution"

    def __init__(self, saved: Saved):
        self._saved = saved
        # (지금 값, 기다리는 값, 기다리는 값이 적용되는 날). 여러 스레드가 읽으므로 언제나 한꺼번에 바꾼다
        self._state: tuple[Limits, dict[str, float], date | None] = Limits(), {}, None
        if stored := saved.get(self.KEY):
            since = date.fromisoformat(stored["from"]) if stored["from"] else None
            self._state = Limits(**stored["now"]), stored["next"], since

    def limits(self, day: date) -> Limits:
        """그날 적용되는 한도."""
        now, waiting, since = self._state
        return replace(now, **waiting) if since and day >= since else now

    def pending(self, day: date) -> tuple[dict[str, float], date | None]:
        """아직 기다리는 값과 적용되는 날."""
        _, waiting, since = self._state
        return (waiting, since) if since and day < since else ({}, None)

    def apply_waiting(self) -> None:
        """기다리던 값을 바로 적용한다. 시계를 되돌려 켜면 같은 날을 되풀이해서, 기다리는 다음 거래일이 오지 않는다."""
        now, waiting, _ = self._state
        if waiting:
            now = replace(now, **waiting)
            self._saved.put(self.KEY, {"now": asdict(now), "next": {}, "from": None})
            self._state = now, {}, None

    def change(self, values: Mapping[str, Any], today: date) -> None:
        """규칙 여러 개를 고친다. 하나라도 틀리면 아무것도 바꾸지 않는다."""
        known = {r.id: r for r in RULES}
        whole = {f.name for f in fields(Limits) if f.type == "int"}
        now, waiting = asdict(self.limits(today)), dict(self.pending(today)[0])
        for name, value in values.items():
            rule = known.get(name)
            if rule is None:
                raise ValueError(f"거래 헌법에 없는 규칙이에요: {name}")
            if isinstance(value, bool) or not isinstance(value, int | float) or not rule.low <= value <= rule.high:
                raise ValueError(f"{rule.label}에는 {rule.low:,}{rule.unit}에서 {rule.high:,}{rule.unit} 사이의 숫자를 넣어 주세요.")
            if name in whole and value != int(value):
                raise ValueError(f"{rule.label}에는 소수점 없는 숫자를 넣어 주세요.")
            value = int(value) if name in whole else float(value)
            waiting.pop(name, None)
            if rule.loosens(now[name], value):
                waiting[name] = value
            else:
                now[name] = value
        since = rules.next_trading_day(today) if waiting else None
        self._saved.put(self.KEY, {"now": now, "next": waiting, "from": str(since) if since else None})
        self._state = Limits(**now), waiting, since
