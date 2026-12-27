"""엔진의 값을 화면이 읽는 JSON(web/src/api/types.ts)으로 바꾼다.

엔진 안의 시각은 마이크로초, 비율은 MICRO 배 정수다. 화면에는 초와 퍼센트로 보낸다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import date
from typing import Any

from ..contracts import MICRO, MarketName, Program
from ..market.matrix import MARKETS
from ..market.universe import Universe
from .account import Account, PriceOf, Trade
from .broker import Order
from .session import Session
from .tape import US
from .trader import RunEvent, Trader

NameOf = Callable[[str], str]


def percent(part: float, whole: float) -> float:
    """화면에서 한 번 더 반올림하므로 넉넉한 자리까지 보낸다. 나눌 것이 없으면 0."""
    return round(100 * part / whole, 6) if whole else 0.0


def percent_words(pct: float, digits: int = 2) -> str:
    """말 속에 넣는 등락률. "+1.24%", "−0.05%". 적을 자리에서 0이면 부호가 없다."""
    shown = f"{pct:.{digits}f}"
    return ("+" if float(shown) > 0 else "−" if float(shown) < 0 else "") + shown.lstrip("-") + "%"


def pct_of_micro(micro: int | None) -> float | None:
    return None if micro is None else micro / (MICRO // 100)


def average(amount: int, quantity: int) -> float:
    return round(amount / quantity, 2)


def day_words(day: date) -> str:
    return f"{day.month}월 {day.day}일"


# ---- 전략이 보는 것 -------------------------------------------------------------


def symbols(program: Program, universe: Universe) -> list[dict[str, Any]]:
    """types.ts 의 StrategySymbol. 사고파는 종목을 뒤에 둔다."""
    out = []
    for s in sorted(program.symbols, key=lambda s: s in program.trade_symbols):
        stock = universe.get(s)
        out.append({"symbol": s, "name": universe.name(s), "market": stock.market if stock else "KOSPI",
                    "role": "trade" if s in program.trade_symbols else "watch"})
    return out


def watches(program: Program) -> list[dict[str, Any]]:
    return [asdict(w) for w in program.watches]


def lights(trader: Trader, name_of: NameOf) -> list[dict[str, Any]]:
    """신호등 전부. 아직 한 번도 판단하지 않은 것은 state 가 null 이다."""
    out = []
    for w in trader.program.watches:
        now: Mapping[str, Any] = trader.lights.get(w.id) or {"state": None, "value": "", "members": {}, "since": None}
        members = [{"symbol": s, "name": name_of(s), "state": state, "value": value}
                   for s, (state, value) in now["members"].items()]
        out.append({"id": w.id, **now, "members": members})
    return out


def met(trader: Trader, name_of: NameOf) -> dict[str, Any] | None:
    """마지막으로 판단한 봉에서 사는 조건이 모두 맞은 종목. 사지 않는 전략이면 None.

    신호등은 조건마다 어느 종목에서든 맞으면 켜진다. 그래서 모두 켜져 있어도 한 종목에서 다 맞은 것이 아닐 수 있다.
    """
    if not trader.program.trade_symbols:
        return None
    t, symbols = trader.met or (None, ())  # 시작한 뒤로 아직 판단한 봉이 없으면 t 가 None 이다
    return {"t": t, "names": [name_of(s) for s in symbols]}


def event(e: RunEvent) -> dict[str, Any]:
    return asdict(e) | {"t": e.t // US}


def market_pct(session: Session) -> dict[MarketName, float | None]:
    return {m: pct_of_micro(session.day.market_change(m, session.clock)) for m in MARKETS}


# ---- 주문과 거래 --------------------------------------------------------------


def order(o: Order, name_of: NameOf) -> dict[str, Any]:
    return {
        "id": o.id, "run_id": o.run_id, "t": o.t // US, "symbol": o.symbol, "name": name_of(o.symbol),
        "side": o.side, "origin": o.origin,
        # 직접 낸 시장가 주문의 한도는 사용자가 정한 가격이 아니다. 보내면 정정할 때 지정가로 돌아온다
        "limit_price": None if o.origin == "manual" and not o.waits else o.limit,
        "quantity": o.quantity, "filled": o.filled,
        "avg_price": average(o.amount, o.filled) if o.filled else None,
        "signal_price": None if o.origin == "manual" else o.signal_price,
        "status": o.status, "note": o.note, "line": o.line,
        "fills": [{"t": f.t // US, "price": f.price, "quantity": f.quantity, "basis": f.basis} for f in o.fills],
        "fee": o.fee, "tax": o.tax, "pnl": o.pnl, "pnl_pct": None if o.pnl is None else percent(o.pnl, o.cost),
        "trigger": o.trigger and {"price": o.trigger.price, "when": o.trigger.when,
                                  "t": None if o.trigger.t is None else o.trigger.t // US},
    }


def stored_order(order: dict[str, Any]) -> dict[str, Any]:
    """저장된 주문. 조건주문이 생기기 전에 저장한 것에는 trigger 가 없으므로 없다고 채운다."""
    return order | {"trigger": order.get("trigger")}


def _trade(t: Trade, name_of: NameOf, pnl: int, cost: int) -> dict[str, Any]:
    closed = t.sell_t is not None
    return {
        "no": t.no, "symbol": t.symbol, "name": name_of(t.symbol), "quantity": t.bought, "buy_t": t.buy_t // US,
        "buy_price": average(t.paid, t.bought), "signal_price": t.signal_price,
        "sell_t": t.sell_t // US if closed else None, "sell_price": average(t.received, t.sold) if closed else None,
        "exit": t.exit, "pnl": pnl, "pnl_pct": percent(pnl, t.paid + t.buy_costs), "cost": cost,
        "market_buy_pct": pct_of_micro(t.market_buy), "market_sell_pct": pct_of_micro(t.market_sell),
    }


def closed_trades(found: list[Trade], name_of: NameOf) -> list[dict[str, Any]]:
    return [_trade(t, name_of, t.pnl, t.costs) for t in found]


def all_trades(session: Session, trader: Trader) -> list[dict[str, Any]]:
    """끝난 거래와, 아직 갖고 있어서 지금 가격에 판 것으로 셈한 거래. cost 에는 그때 낼 수수료와 세금도 들어간다."""
    out = closed_trades(trader.trades, session.name)
    for h in session.account.holdings.values():
        amount = session.price(h.symbol) * h.quantity
        costs = session.account.exit_costs(amount)
        out.append(_trade(h.trade, session.name, h.trade.pnl + amount - costs, h.trade.costs + costs))
    return sorted(out, key=lambda t: t["no"])


# ---- 계좌 -------------------------------------------------------------------


def account(a: Account, price_of: PriceOf, name_of: NameOf, run_name_of: Callable[[int | None], str]) -> dict[str, Any]:
    """types.ts 의 Account. value 는 지금 팔면 받을 돈(수수료와 세금을 뺀 값)이라 cash 와 더하면 언제나 equity 다."""
    positions = []
    for h in a.holdings.values():
        price = price_of(h.symbol)
        value = a.value(h, price)
        positions.append({
            "symbol": h.symbol, "name": name_of(h.symbol), "quantity": h.quantity,
            "avg_price": round(h.avg_micro / MICRO, 2), "price": price, "value": value, "pnl": value - h.cost,
            "pnl_pct": percent(value - h.cost, h.cost), "run_id": h.run_id, "run_name": run_name_of(h.run_id),
            "opened_at": h.trade.buy_t // US,
        })
    equity, day_pnl = a.equity(price_of), a.day_pnl(price_of)
    return {
        "initial": a.initial, "cash": a.cash, "value": equity - a.cash, "equity": equity, "pnl": equity - a.initial,
        "pnl_pct": percent(equity - a.initial, a.initial), "day_pnl": day_pnl,
        "day_pnl_pct": percent(day_pnl, equity - day_pnl), "day_buy": sum(map(a.bought_today, a.today)),
        "positions": positions,
    }
