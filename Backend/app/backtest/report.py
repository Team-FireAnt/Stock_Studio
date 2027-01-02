"""VM의 Report(Alchemy 명세 10.5)로 화면이 받는 결과(Frontend 명세 8.2)를 만든다.

VM의 체결을 다시 계산하지 않는다. 체결을 거래로 묶고, 간격에 맞춰 솎고, 요약을 셈할 뿐이다.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app import shapes
from app.clients.market import Bar
from app.money import Lot, add_buy, percent, take_sell
from app.trades import Trade, exit_kind, performance, slippage

Json = dict[str, Any]


@dataclass(frozen=True)
class Context:
    """VM이 모르는 것."""

    cash: int
    codes: Sequence[str]
    names: dict[str, tuple[str, str | None]]  # 종목 → (이름, 시장)
    leader: str | None
    days: int
    begin: int  # 기간의 첫날 0시. 앞에 넣은 지표용 봉의 평가액은 곡선에 넣지 않는다
    last_close: dict[str, int]
    equity_seconds: int
    indexes: dict[str, list[Bar]]  # 시장 → 지수의 봉. 받지 못했으면 빠져 있다


def convert(report: Json, context: Context) -> Json:
    fills = [_read_order(fill) | {"filled_t": _seconds(fill["bar_close_time"])} for fill in report["fills"]]
    unfilled = [_read_order(order) | _read_reason(order) for order in report["unfilled"]]
    trades = _make_trades(fills, context.last_close)
    points = ((_seconds(point["bar_close_time"]), point["value"]) for point in report["equity"])
    curve = [(t, value) for t, value in points if t > context.begin]
    kospi = context.indexes.get("KOSPI")
    return {
        "interval": report["interval"],
        "leader": context.leader,
        "symbols": [{"code": code, "name": context.names[code][0], "market": context.names[code][1]} for code in context.codes],
        "summary": shapes.summary(_summarize(fills, unfilled, trades, curve, context, report.get("blocked_dropped", 0))),
        "equity": {"columns": ["t", "value"], "rows": _thin(curve, context.equity_seconds)},
        "index": {"columns": ["t", "change_pct"], "rows": _index_rows(kospi)} if kospi else None,
        "trades": [
            shapes.trade(
                number,
                trade,
                _market_change(context, trade.code, trade.buy_t),
                None if trade.sell_t is None else _market_change(context, trade.code, trade.sell_t),
            )
            for number, trade in enumerate(trades, 1)
        ],
        "orders": _order_lines(fills, unfilled),
        "condition_hits": report.get("condition_hits"),
    }


def uses_limit_orders(report: Json) -> bool:
    return any(order.get("order_type") == "limit" for name in ("fills", "unfilled") for order in report[name])


# --- 주문과 거래 ---


def _read_order(item: Json) -> Json:
    return {
        "code": item["code"],
        "side": item["side"],
        "shares": item["shares"],
        "reason": "stop_loss" if item.get("order_reason", item["reason"]) == "stop_loss" else "strategy",
        "order_type": item.get("order_type") or "market",
        "limit_price": item.get("limit_price"),
        "expires_t": _seconds(item.get("expires_t")),
        "ordered_t": _seconds(item["ordered_at"]),
        "signal_price": item.get("signal_price"),
        "filled_t": None,
        "price": item.get("price"),
        "fee": item.get("fee") or 0,
        "tax": item.get("tax") or 0,
        "unfilled": None,
        "trade_no": None,
        "conditions": item.get("conditions") or [],
    }


def _read_reason(item: Json) -> Json:
    """체결되지 않은 까닭. 호가 단위에 맞지 않았으면 가까운 맞는 가격도 알린다(FE-RUN-13)."""
    near = item.get("near_prices")
    return {"unfilled": item["reason"]} | ({"near_prices": near} if near else {})


def _order_lines(fills: Sequence[Json], unfilled: Sequence[Json]) -> list[Json]:
    """판 순서가 거래의 번호다. `_make_trades`가 거래를 같은 순서로 만든다."""
    number = 0
    for fill in fills:
        if fill["side"] == "sell":
            number += 1
            fill["trade_no"] = number
    return sorted([*fills, *unfilled], key=lambda order: order["ordered_t"])


def _make_trades(fills: Sequence[Json], last_close: dict[str, int]) -> list[Trade]:
    """판 것 하나가 거래 하나다. 끝까지 팔지 않은 주식은 마지막 종가로 셈해 뒤에 붙인다."""
    lots: dict[str, Lot] = {}
    trades = []
    for fill in fills:
        code, shares, amount = fill["code"], fill["shares"], fill["shares"] * fill["price"]
        if fill["side"] == "buy":
            lots[code] = add_buy(lots.get(code), shares, amount, fill["fee"], fill["filled_t"])
            continue
        lot = lots.pop(code)
        sale = take_sell(lot, shares, amount, fill["fee"], fill["tax"])
        if sale.left:
            lots[code] = sale.left
        trades.append(
            Trade(
                code=code,
                shares=shares,
                buy_t=int(lot.first_t),
                buy_price=lot.average,
                sell_t=fill["filled_t"],
                sell_price=fill["price"],
                exit=exit_kind(fill["reason"], fill["conditions"]),
                pnl=sale.profit,
                basis=sale.cost + sale.buy_fee,
                cost=sale.buy_fee + fill["fee"] + fill["tax"],
            )
        )
    for code, lot in lots.items():
        basis = lot.cost + lot.buy_fee
        trades.append(
            Trade(
                code=code,
                shares=lot.shares,
                buy_t=int(lot.first_t),
                buy_price=lot.average,
                sell_t=None,
                sell_price=None,
                exit="open",
                pnl=last_close[code] * lot.shares - basis,
                basis=basis,
                cost=lot.buy_fee,
            )
        )
    return trades


# --- 요약과 곡선 ---


def _summarize(fills: Sequence[Json], unfilled: Sequence[Json], trades: Sequence[Trade], curve: Sequence[tuple[int, int]], context: Context, blocked_dropped: int) -> Json:
    pnl = (curve[-1][1] if curve else context.cash) - context.cash
    mdd_pct, mdd_t = _max_drawdown(curve, context.cash)
    return {
        "return_pct": percent(pnl, context.cash),
        "pnl": pnl,
        "trade_count": len(fills),
        **performance(trades),
        "mdd_pct": mdd_pct,
        "mdd_t": mdd_t,
        "fees": sum(fill["fee"] for fill in fills),
        "taxes": sum(fill["tax"] for fill in fills),
        "slippage_pct": slippage((fill["side"], fill["signal_price"], fill["price"], fill["shares"]) for fill in fills),
        "days": context.days,
        "blocked": sum(order["side"] == "buy" and order["unfilled"] == "no_cash" for order in unfilled) + blocked_dropped,
    }


def _max_drawdown(curve: Sequence[tuple[int, int]], cash: int) -> tuple[float, int | None]:
    """가장 많이 떨어진 폭과 그때. 솎기 전의 곡선으로 셈해야 짧은 낙폭을 놓치지 않는다."""
    peak, worst, worst_t = cash, 0.0, None
    for t, value in curve:
        peak = max(peak, value)
        drop = (value - peak) / peak * 100
        if drop < worst:
            worst, worst_t = drop, t
    return worst, worst_t


def _thin(curve: Sequence[tuple[int, int]], seconds: int) -> list[list[int]]:
    """간격마다 마지막 값 하나. 시각은 봉처럼 그 간격이 끝난 때다."""
    rows: list[list[int]] = []
    for t, value in curve:
        end = -(-t // seconds) * seconds
        if rows and rows[-1][0] == end:
            rows[-1][1] = value
        else:
            rows.append([end, value])
    return rows


def _index_rows(bars: Sequence[Bar]) -> list[list[float]]:
    """기간의 첫날 앞 종가에 견준 등락률. 시작 금액도 첫날 장이 열리기 전의 값이다."""
    base = bars[0].prev_close or bars[0].open
    return [[bar.t, round((bar.close / base - 1) * 100, 2)] for bar in bars]


def _market_change(context: Context, code: str, t: int) -> float | None:
    """그때가 든 봉에서 그 종목 시장의 전일 대비 등락률. 지수가 열리기 전이면 모른다."""
    bars = context.indexes.get(context.names[code][1] or "")
    if not bars:
        return None
    place = bisect_left(bars, t, key=lambda bar: bar.t)
    if place == len(bars) or bars[place].t - context.equity_seconds >= t:
        place -= 1  # 장이 끝난 뒤다. 그날의 마지막 값을 쓴다
    if place < 0 or not _is_same_day(bars[place].t, t) or not bars[place].prev_close:
        return None
    return (bars[place].close / bars[place].prev_close - 1) * 100


def _is_same_day(a: int, b: int) -> bool:
    kst = 9 * 3_600
    return (a + kst) // 86_400 == (b + kst) // 86_400


def _seconds(value: str | int | None) -> int | None:
    """VM은 시각을 RFC 3339 글자로 준다."""
    return int(datetime.fromisoformat(value).timestamp()) if isinstance(value, str) else value
