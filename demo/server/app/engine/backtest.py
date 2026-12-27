"""백테스트: 세션을 끝까지 돌리고 결과를 한데 모은다. 저장하고 순서를 정하는 일은 jobs.py 가 한다."""
from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date
from typing import Any

from ..contracts import MICRO
from ..market import rules
from ..market.store import Has
from . import views
from .broker import Order
from .constitution import LABELS
from .lab import CHUNK_DAYS, Lab, Plan, close_of
from .session import Session
from .summary import describe
from .tape import US
from .trader import Trader

MARK_S = 300  # 화면에 그릴 평가 금액과 코스피를 이 간격으로 적는다
NAMED = 5  # 시세가 없어서 뺀 종목을 이만큼만 적는다. 1분봉 파일에는 몇 종목만 들어 있어서 수십 개가 되기도 한다


class Measured(Session):
    """평가 금액이 가장 높았던 때에서 가장 많이 떨어진 폭과 그때를 재는 세션. 분마다, 그리고 체결될 때마다 본다."""

    def __init__(self, *args: Any, **options: Any):
        super().__init__(*args, **options)
        self._top = self.account.initial
        self._fall = 0.0
        self._fell_at = 0

    def measure(self) -> None:
        equity = self.account.equity(self.price)
        self._top = max(self._top, equity)
        if (fall := equity / self._top - 1) < self._fall:
            self._fall = fall
            # 종가는 장이 끝나고 조금 뒤에 도착한다. 그래도 곡선처럼 장이 끝난 때의 일로 적는다
            self._fell_at = min(self.clock // US, rules.at(self.day.day, rules.REGULAR_CLOSE))

    def filled(self, order: Order) -> None:
        super().filled(order)
        self.measure()

    @property
    def fall_pct(self) -> float:
        """0 이하."""
        return round(100 * self._fall, 6)

    @property
    def fell_at(self) -> int | None:
        """가장 많이 떨어졌던 때(초). 떨어진 적이 없으면 None."""
        return self._fell_at if self.fall_pct else None


class Curve:
    """평가 금액과, 같은 시각까지 코스피가 변한 정도. 지수를 모르는 저장소면 index 는 비어 있다."""

    def __init__(self, session: Session, has_index: bool):
        self.equity: list[tuple[int, int]] = []
        self.index: list[tuple[int, float]] = []
        self._session = session
        self._has_index = has_index
        self._last = 0  # 마지막으로 적은 시각
        self._base = 1.0  # 첫날의 전일 종가를 1로 본, 어제까지의 코스피

    def add(self, t: int, *, always: bool) -> None:
        """갖고 있는 종목이 없고 금액도 그대로면 금액은 적지 않는다. 지수가 있으면 화면이 그 시각마다 앞의 금액으로 잇는다.

        지수가 없으면 이을 시각도 없어서, 빼면 다음에 적은 금액까지 비스듬한 선이 된다. always 면 언제나 적는다.
        """
        s = self._session
        if t == self._last:  # 오늘을 돌리다가 표시할 시각에 딱 끝났다
            return
        self._last = t
        if self._has_index:
            self.index.append((t, round(100 * (self._base * (1 + self._today()) - 1), 6)))
        equity = s.account.equity(s.price)
        if always or not self._has_index or s.account.holdings or equity != self.equity[-1][1]:
            self.equity.append((t, equity))

    def end_day(self) -> None:
        self._base *= 1 + self._today()

    def _today(self) -> float:
        return (self._session.day.market_change("KOSPI", self._session.clock) or 0) / MICRO


def run(lab: Lab, plan: Plan, progress: Callable[[float], None]) -> dict[str, Any]:
    """types.ts 의 BacktestResult. progress 는 0~1 을 받고, 예외를 내면 그 자리에서 멈춘다."""
    began = time.perf_counter()
    session, trader = lab.open(plan, kind=Measured)
    curve, trader.tally = Curve(session, lab.has.index), True
    for n, day in enumerate(plan.days):
        if n % CHUNK_DAYS == 0:
            session.tape.prepare(plan.program.symbols, plan.days[n : n + CHUNK_DAYS])
        _run_day(session, curve, day, plan.until, lambda part: progress((n + part) / len(plan.days)))
    trades = views.all_trades(session, trader)
    line, facts = describe(trader.trades, session.name, session.market_of)
    return {
        "summary": _summary(session, trader, curve, trades, len(plan.days)),
        "line": line or _why_no_trades(trader, trades), "facts": facts + _market_fact(curve),
        "equity": curve.equity, "index": curve.index, "trades": trades,
        "orders": [views.order(o, session.name) for o in trader.orders],
        "symbols": views.symbols(plan.program, lab.universe), "watches": views.watches(plan.program),
        "watch_hits": {"bars": trader.judged, "on": {w.id: trader.hits[w.id] for w in plan.program.watches}},
        "digest": trader.journal.digest, "notes": _notes(session, trader, plan, lab.has),
        "elapsed_ms": round(1000 * (time.perf_counter() - began)),
    }


def _run_day(session: Measured, curve: Curve, day: date, until: int, progress: Callable[[float], None]) -> None:
    opens, closes = rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_CLOSE)
    end = min(close_of(day), until)
    for t in range(opens, closes, 60):
        if t * US >= end:
            break
        session.advance(t * US)
        session.measure()
        if (t - opens) % MARK_S == 0:
            curve.add(t, always=t == opens)
            progress((t - opens) / (closes - opens))
    session.advance(end)
    session.measure()
    curve.add(min(closes, end // US), always=True)
    curve.end_day()


def _summary(session: Measured, trader: Trader, curve: Curve, trades: list[dict[str, Any]],
             days: int) -> dict[str, Any]:
    start, end = session.account.initial, curve.equity[-1][1]
    closed = [t for t in trades if t["exit"] != "open"]
    wins, losses = [t for t in closed if t["pnl"] > 0], [t for t in closed if t["pnl"] < 0]
    bought = [o for o in trader.orders if o.side == "buy" and o.filled]
    signal = sum(o.signal_price * o.filled for o in bought)
    return {
        "return_pct": views.percent(end - start, start), "pnl": end - start, "trades": len(closed), "wins": len(wins),
        "win_rate_pct": views.percent(len(wins), len(closed)) if closed else None,
        "mdd_pct": session.fall_pct, "mdd_t": session.fell_at,
        "avg_win_pct": _mean([t["pnl_pct"] for t in wins]), "avg_loss_pct": _mean([t["pnl_pct"] for t in losses]),
        "profit_factor": round(sum(t["pnl"] for t in wins) / -sum(t["pnl"] for t in losses), 4) if losses else None,
        "fees": sum(o.fee for o in trader.orders), "taxes": sum(o.tax for o in trader.orders),
        "slippage_pct": views.percent(sum(o.amount for o in bought) - signal, signal) if signal else None,
        "days": days, "blocked": trader.blocked.total(),
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def _why_no_trades(trader: Trader, trades: list[dict[str, Any]]) -> str:
    """끝난 거래가 하나도 없을 때의 한 줄."""
    if trades:
        return "산 종목을 아직 팔지 않아서 끝난 거래가 없어요."
    if any(o.side == "buy" and o.status != "rejected" for o in trader.orders):
        return "매수 주문을 냈지만 정한 가격 안에서 체결되지 않아 한 번도 사지 못했어요."
    if trader.blocked:
        return "조건이 맞은 때는 있었지만 주문이 모두 막혀서 한 번도 사지 않았어요."
    return "이 기간에는 매수 조건이 맞은 때가 없어서 한 번도 사지 않았어요."


def _market_fact(curve: Curve) -> list[str]:
    if not curve.index:
        return []
    change = curve.index[-1][1]
    how = "거의 그대로였어요" if abs(change) < 0.05 else f"{abs(change):.1f}% {'올랐어요' if change > 0 else '내렸어요'}"
    return [f"같은 기간 코스피는 {how}. 수집한 종목으로 계산한 값이라 공식 지수와 다를 수 있어요."]


def _notes(session: Session, trader: Trader, plan: Plan, has: Has) -> list[str]:
    """숫자를 읽을 때 알아야 할 것."""
    notes = ["우리 주문이 가격을 움직이는 효과, 동시호가, 거래정지는 계산하지 않았어요."]
    if not has.trades:
        notes.insert(0, "1분봉만으로 셈했어요. 익절과 손절은 1분봉이 끝날 때마다 보고, 닿았으면 그때 가격에 팔아요."
                        " 한 봉에서 둘 다 닿았으면 손절로 봤어요.")
    if plan.program.uses_index and not has.index:
        notes.insert(0, "지금 읽는 파일에는 지수가 없어서, 지수를 보는 조건은 한 번도 맞지 않았어요.")
    if plan.until < close_of(plan.days[-1]):
        notes.append(f"마지막 날은 {rules.kst(plan.until / US):%H:%M}까지의 시세로 돌렸어요.")
    if held := session.account.holdings:
        names = ", ".join(session.name(h.symbol) for h in held.values())
        notes.append(f"마지막까지 팔지 않은 종목({names})은 마지막 가격에 판 것으로 셈했어요.")
    if not has.book:
        notes.append("호가가 없어서, 주문은 마지막 가격보다 한 호가 불리하게 체결된 것으로 봤어요.")
    elif rough := sum(any(f.basis == "trade" for f in o.fills) for o in trader.orders):
        notes.append(f"호가 기록이 없던 주문 {rough}건은 직전 체결가보다 한 호가 불리하게 체결된 것으로 봤어요.")
    if trader.blocked:
        rows = ", ".join(f"{LABELS[rule]} {n}번" for rule, n in trader.blocked.most_common())
        notes.append(f"매수를 막은 까닭: {rows}. 같은 종목이 같은 까닭으로 하루에 여러 번 막힌 것은 한 번으로 셌어요.")
    if plan.left_out:
        named, more = [session.name(s) for s in plan.left_out[:NAMED]], len(plan.left_out) - NAMED
        notes.append(f"시세가 없어서 뺀 종목: {', '.join(named)}{f' 외 {more}개' if more > 0 else ''}")
    if trader.skipped:
        notes.append(f"계산할 수 없어 건너뛴 봉이 {trader.skipped}개 있어요.")
    program = plan.program
    known_later = [s for s in program.trade_symbols if s in program.since and program.since[s] > plan.days[0]]
    if known_later:
        rows = ", ".join(f"{session.name(s)}({program.since[s]})" for s in known_later)
        notes.append(f"관계가 알려진 날부터만 사고판 종목: {rows}")
    return notes
