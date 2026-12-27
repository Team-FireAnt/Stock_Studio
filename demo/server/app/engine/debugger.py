"""전략 디버거. 백테스트의 거래 하나가 있었던 날을, 신호등을 켜고 처음부터 그대로 다시 돌린다.

그날 앞의 날들도 함께 돌려서 보유 종목과 지표를 그때와 똑같이 만든다. 같은 시세와 같은 코드면 결과도 언제나 같으므로,
저장해 둔 거래와 다르면 그 뒤에 시세나 관계 표가 바뀐 것이다. 그때는 틀린 화면을 보여 주지 않고 알린다.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from typing import Any

from ..contracts import MICRO
from ..graph.relations import RelationBook
from ..market import rules
from ..market.matrix import MINUTES
from ..market.quotes import MARKET_NAMES
from ..market.store import GRACE_S
from . import views
from .account import Trade
from .lab import CHUNK_DAYS, Lab, Plan, close_of
from .session import Session
from .tape import US
from .trader import Trader

Json = dict[str, Any]

FAR_UP_PCT = 5  # 전날보다 이만큼 넘게 오른 값에 샀으면 알려 준다
DEAR_PCT = 0.2  # 신호 가격보다 이만큼 넘게 비싸게 샀으면 알려 준다
STILL_PCT = 0.1  # 시장이 이보다 적게 움직였으면 그대로였다고 본다
FEW = 3  # 값을 아는 종목이 이보다 적은 테마는 말하지 않는다


class Changed(Exception):
    """그때의 코드를 지금 다시 돌리면 저장된 거래와 다르게 나온다."""

    def __str__(self) -> str:
        return "백테스트를 돌린 뒤에 시세나 관계 표가 바뀌어서 그때를 똑같이 다시 만들 수 없어요. 백테스트를 다시 돌려 주세요."


def debug(lab: Lab, plan: Plan, stored: Json, book: RelationBook) -> Json:
    """types.ts 의 DebugSession 에서 backtest_id 와 source 를 뺀 것. stored 는 저장된 거래(types.ts 의 Trade)다."""
    day, symbol = rules.day_of(stored["buy_t"]), stored["symbol"]
    session, trader = lab.open(replace(plan, days=tuple(d for d in plan.days if d <= day)))
    _run_before(session, plan, day)
    trader.trace = True
    frames = list(_film(session, trader, day, plan.until, symbol))
    trade = _same_trade(session, trader, stored)
    orders = [o for o in trader.orders if o.symbol == symbol]
    bought = next(o for o in reversed(orders) if o.side == "buy" and o.filled and o.t <= trade.buy_t)
    start = next(i for i, f in enumerate(frames) if f["t"] == bought.t // US - GRACE_S)
    last = stored["sell_t"] or frames[-1]["t"]
    return {
        "day": day.isoformat(), "interval": plan.program.interval, "trade": stored,
        "orders": [views.order(o, session.name) for o in orders if bought.t <= o.t and o.t // US <= last],
        "watches": views.watches(plan.program), "symbols": views.symbols(plan.program, lab.universe),
        "frames": frames, "start": start, "moments": _moments(session, trade, stored, frames, start),
        "findings": _findings(session, plan, trade, stored, book),
    }


# ---- 다시 돌리기 --------------------------------------------------------------


def _run_before(session: Session, plan: Plan, day: date) -> None:
    before = [d for d in plan.days if d < day]
    for n in range(0, len(before), CHUNK_DAYS):
        chunk = before[n : n + CHUNK_DAYS]
        session.tape.prepare(plan.program.symbols, chunk)
        session.advance(close_of(chunk[-1]))


def _film(session: Session, trader: Trader, day: date, until: int, symbol: str) -> Iterator[Json]:
    """봉이 닫힐 때마다 한 장. 한 장에는 앞 장 뒤에 일어난 일부터 이번 판단까지 담긴다."""
    tape, end = session.tape.day(day), min(close_of(day), until)
    seen = len(trader.journal.events)
    waiting = None  # 마지막 장에는 그 뒤에 일어난 일도 붙이므로, 다음 장이 생길 때까지 내보내지 않는다
    for minutes in range(1, MINUTES + 1):
        if tape.decided_at(minutes) > end:
            break
        session.advance(tape.decided_at(minutes))
        closes = tape.open_s + minutes * 60
        if trader.closed_at != closes:
            continue
        if waiting:
            yield waiting
        events, seen = trader.journal.events[seen:], len(trader.journal.events)
        lights = [{k: v for k, v in light.items() if k != "since"} for light in views.lights(trader, session.name)]
        waiting = {"t": closes, "at": tape.decided_at(minutes) // US, "lights": lights,
                   "position": _position(session, trader, symbol), "market_pct": views.market_pct(session),
                   "events": [views.event(e) for e in events]}
    session.advance(end)
    if waiting:
        waiting["events"] += [views.event(e) for e in trader.journal.events[seen:]]
        yield waiting


def _position(session: Session, trader: Trader, symbol: str) -> Json | None:
    """return_pct 는 산 가격과 지금 가격만 견준 값이다. 익절·손절도 이 값으로 판단한다."""
    h = session.account.holdings.get((trader.run_id, symbol))
    if h is None:
        return None
    paid = h.avg_micro / MICRO
    return {"quantity": h.quantity, "avg_price": round(paid, 2), "return_pct": _change(session.price(symbol), paid)}


def _same_trade(session: Session, trader: Trader, stored: Json) -> Trade:
    now = next((t for t in views.all_trades(session, trader) if t["no"] == stored["no"]), None)
    same = ["symbol", "quantity", "buy_t", "buy_price"]
    if now and now["sell_t"]:
        same += ["sell_t", "sell_price", "exit", "pnl"]
    if now is None or any(now[k] != stored[k] for k in same):
        raise Changed
    held = [h.trade for h in session.account.holdings.values()]
    return next(t for t in [*trader.trades, *held] if t.no == stored["no"])


# ---- 단계 -------------------------------------------------------------------


def _moments(session: Session, trade: Trade, stored: Json, frames: list[Json], start: int) -> list[Json]:
    """화면 위쪽의 단계: 매수 직전 → 매수 → 그동안의 시장 → 매도. trade 는 이날까지, stored 는 끝까지의 기록이다."""
    bought = _frame_with(frames, trade.buy_t)
    sold = _frame_with(frames, trade.sell_t) if trade.sell_t else len(frames) - 1
    out = [
        _moment(start, frames[start]["t"], "매수 직전", "살 조건이 맞은 순간이에요.", "before"),
        _moment(bought, stored["buy_t"], f"매수 {stored['quantity']:,}주",
                f"신호가 난 가격은 {stored['signal_price']:,}원, 산 가격은 {_won(stored['buy_price'])}이에요.", "buy"),
        *_market_moment(session, stored, frames, range(bought, sold + 1)),
    ]
    if trade.sell_t:
        title = "이익 보고 매도" if stored["pnl"] > 0 else "손해 보고 매도" if stored["pnl"] < 0 else "본전에 매도"
        why = {"max_hold": "정한 보유 시간이 지나", "sell": "매도 조건이 맞아"}.get(stored["exit"]) or _against_buy(stored)
        out.append(_moment(sold, stored["sell_t"], title, f"{why} {_won(stored['sell_price'])}에 팔았어요.", "sell"))
    else:
        when = rules.kst(stored["sell_t"]) if stored["sell_t"] else None
        later = f"{views.day_words(when)} {when:%H:%M}에 팔았어요." if when else "백테스트가 끝날 때까지 갖고 있었어요."
        out.append(_moment(sold, frames[sold]["t"], "이날은 팔지 않음", later, "sell"))
    return out


def _against_buy(stored: Json) -> str:
    """나누어 팔면 평균 가격은 마지막에 걸린 규칙과 반대쪽일 수 있다. 그래서 규칙이 아니라 가격을 보고 말한다."""
    change = _change(stored["sell_price"], stored["buy_price"])
    if abs(change) < 0.05:
        return "산 가격과 거의 같은"
    return f"산 가격보다 {abs(change):.1f}% {'올라' if change > 0 else '내려'}"


def _market_moment(session: Session, stored: Json, frames: list[Json], held: range) -> Iterator[Json]:
    """갖고 있는 동안 시장이 살 때와 가장 달라졌던 순간. 시장이나 보유 상태를 아는 장이 없으면 내지 않는다."""
    market, at_buy = session.market_of(stored["symbol"]), stored["market_buy_pct"]
    known = [n for n in held if frames[n]["position"] and frames[n]["market_pct"][market] is not None]
    if at_buy is None or not known:
        return
    n = max(known, key=lambda n: abs(frames[n]["market_pct"][market] - at_buy))
    now = frames[n]["market_pct"][market]
    title = "시장은 거의 그대로" if abs(now - at_buy) < STILL_PCT else "시장이 더 내림" if now < at_buy else "시장이 더 오름"
    detail = (f"{MARKET_NAMES[market]} {views.percent_words(now, 1)}(살 때 {views.percent_words(at_buy, 1)}), "
              f"{stored['name']} 산 가격보다 {views.percent_words(frames[n]['position']['return_pct'], 1)}")
    yield _moment(n, frames[n]["t"], title, detail, "market")


def _frame_with(frames: list[Json], t: int) -> int:
    """t(마이크로초)에 일어난 일이 담긴 장."""
    return next((n for n, f in enumerate(frames) if (f["t"] + GRACE_S) * US >= t), len(frames) - 1)


def _moment(frame: int, t: int, title: str, detail: str, kind: str) -> Json:
    return {"frame": frame, "t": t, "title": f"{rules.kst(t):%H:%M} {title}", "detail": detail, "kind": kind}


# ---- 함께 있었던 사실 -----------------------------------------------------------


def _findings(session: Session, plan: Plan, trade: Trade, stored: Json, book: RelationBook) -> list[Json]:
    """전략 조건에는 없지만 살 때 함께 있었던 사실. 그것 때문에 벌거나 잃었다고 말하지 않는다."""
    out = []
    market = stored["market_buy_pct"]
    if market is not None and not plan.program.uses_index:
        name = {"KOSPI": "코스피는", "KOSDAQ": "코스닥은"}[session.market_of(trade.symbol)]
        how = f"보다 {abs(market):.1f}% {'내려' if market < 0 else '올라'} 있었어요" if abs(market) >= STILL_PCT else "과 거의 같았어요"
        out.append(_finding(f"살 때 {name} 전날{how}. 이 전략의 조건에는 시장 등락률이 없어요.", market <= -STILL_PCT))
    if theme := _theme_finding(session, plan, trade, book):
        out.append(theme)
    if trade.prev_close and (up := _change(stored["buy_price"], trade.prev_close)) >= FAR_UP_PCT:
        out.append(_finding(f"살 때 {stored['name']} 가격은 이미 전날보다 {up:.1f}% 올라 있었어요.", True))
    if (dear := _change(stored["buy_price"], trade.signal_price)) >= DEAR_PCT:
        out.append(_finding(f"신호가 난 가격보다 {dear:.1f}% 비싸게 샀어요.", False))
    return out


def _theme_finding(session: Session, plan: Plan, trade: Trade, book: RelationBook) -> Json | None:
    """같은 테마의 다른 종목들이 살 때 올라 있었는지 내려 있었는지. 종목이 가장 많은 테마 하나만 말한다."""
    tape, best = session.day, None
    known = (trade.buy_t // US - GRACE_S - tape.open_s) // 60  # 살 때 이미 확정된 분의 수
    for theme in book.themes_of(trade.symbol):
        known_members = {m.symbol for m in theme.members if m.since <= tape.day}
        if trade.symbol not in known_members:  # 이 종목이 테마에 든다는 것은 나중에 알려졌다
            continue
        members = sorted(known_members - {trade.symbol})
        if set(members) <= set(plan.program.symbols):  # 전략이 이미 모두 보고 있는 종목들이다
            continue
        bars = tape.bars(members, 0, known)
        moves = [bar.close - prev for s, bar in bars.items() if (prev := tape.prev_close(s))]
        if len(moves) >= FEW and (best is None or len(moves) > len(best[1])):
            best = theme.name, moves
    if best is None:
        return None
    name, moves = best
    down, up = sum(m < 0 for m in moves), sum(m > 0 for m in moves)
    how = f"{down}개가 전날보다 내려" if down > up else f"{up}개가 전날보다 올라"
    return _finding(f"살 때 '{name}' 테마의 다른 종목 {len(moves)}개 가운데 {how} 있었어요.", down > up)


def _finding(text: str, is_warning: bool) -> Json:
    return {"text": text, "tone": "warn" if is_warning else "info"}


def _change(now: float, before: float) -> float:
    return round(100 * (now / before - 1), 6)



def _won(price: float) -> str:
    return f"{price:,.0f}원" if price == int(price) else f"평균 {price:,.1f}원"
