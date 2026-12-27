"""시세를 시간 순서대로 흘려 보내며 전략과 주문을 움직이는 하나의 엔진. 백테스트, 재생, 모의투자가 모두 이것을 쓴다.

셋의 차이는 `advance`를 누가 얼마나 자주 부르는지뿐이다. 언제 무슨 일이 일어나는지는 시세의 도착 시각과 정해진 규칙만으로 정해지고
부른 횟수와는 관계가 없다. 그래서 끝까지 한 번에 가든 조금씩 나누어 가든 사고판 기록이 똑같다.
"""
from __future__ import annotations

import logging
from collections import Counter, deque
from collections.abc import Callable, Collection, Iterator
from dataclasses import replace
from datetime import date
from functools import partial
from itertools import count
from typing import Protocol

from ..alchemy.korean import josa
from ..contracts import MICRO, Guards, IfUnfilled, Intent, Limits, MarketName, PositionView, Program, Side
from ..market import rules
from ..market.matrix import MINUTES
from ..market.universe import Universe
from .account import Account, Holding, Trade
from .broker import DEFAULT_SLIP_MICRO, LATENCY_US, Broker, Event, Order, Origin, Trigger, Turn, slip_limit
from .constitution import Ask, Block, check
from .tape import US, DayTape, LiveTape, Tape
from .trader import ExitLines, Trader

log = logging.getLogger("stock-studio.engine")

STALE_US = 10 * US  # 모의투자에서 조건 판단이 이보다 늦으면 주문을 내지 않는다
FEED_LOST_US = 30 * US  # 모의투자에서 새 시세가 이보다 오래 없으면 끊긴 것으로 본다
# 전부 내놓은 종목이라도 더 급한 규칙에 닿으면, 걸려 있던 매도를 거두고 다시 판다
URGENCY: dict[Origin, int] = {"strategy": 0, "take_profit": 0, "max_hold": 1, "stop_loss": 2}
KEEPS = " 갖고 있는 종목의 익절·손절은 계속 지켜요."


class Notify(Protocol):
    def __call__(self, level: str, title: str, text: str, link: str = "") -> None: ...


def _silent(level: str, title: str, text: str, link: str = "") -> None:
    """백테스트와 재생은 지난 일이라 알림을 보내지 않는다."""


class Session:
    def __init__(self, tape: Tape, account: Account, universe: Universe, limits: Callable[[date], Limits],
                 days: Iterator[date], *, clock: int = 0, order_ids: Iterator[int] | None = None,
                 notify: Notify = _silent):
        self.tape = tape
        self.account = account
        self.clock = clock  # 여기까지의 일은 모두 처리했다(마이크로초)
        self.traders: dict[int, Trader] = {}
        self.broker = Broker(account, self)
        self.touched: dict[int, Order] = {}  # 저장한 뒤 바뀐 주문
        self.trading = False  # 주문이 체결될 수 있는 시간(09:00~15:20)인지
        self.waiting: date | None = None  # 장이 열리기를 기다리는 날. 장이 열려 있으면 None
        self.feed_lost = False
        self.finished = False
        self.broken: list[Trader] = []  # 모의투자에서 코드를 돌리다가 고장 나서 뗀 전략
        self.day = tape.day(next(days))  # 첫날의 장이 열리기 전에도 전일 종가로 계좌를 평가할 수 있다
        self.universe = universe
        self._limits_on = limits
        self._days = days
        self._live = tape if isinstance(tape, LiveTape) else None
        self._target = clock
        self._late: Counter[tuple[int, str]] = Counter()  # (실행, "order"나 "alert") → 늦어서 내지 않은 주문과 알림의 수
        self._told_lost = False  # 시세가 끊겼다고 알렸다
        self._woke = clock  # 시계가 움직이기 시작한 때. 서버가 한동안 멈춰 있었으면 다시 움직인 때다
        self._ids = order_ids or count(1)
        self._notify = notify
        self._coming: date | None = None  # 다음 거래일. 전일 종가를 읽지 못하면 남겨 두고 다시 읽는다
        self._agenda: deque[Event] = deque()  # 하루 일정: 개장, 분마다의 확정, 마감
        self._expect(self.day)

    @property
    def limits(self) -> Limits:
        """지금 적용되는 거래 헌법. 줄이면 그 순간부터 지켜야 하므로 볼 때마다 묻는다."""
        return self._limits_on(self.day.day)

    @property
    def counts_today(self) -> bool:
        """계좌가 센 "오늘"이 시계의 오늘인지. 새 거래일의 장이 열리기 전에는 아직 지난 거래일의 것이다."""
        return self.account.day == rules.day_of(self.clock / US)

    @property
    def over(self) -> bool:
        """모의투자가 따라가던 시세가 다 끝났는지. 끊긴 것이 아니라서 기다려도 오지 않는다."""
        return self._live is not None and self._live.ended

    # ---- 시계 ---------------------------------------------------------------

    def advance(self, until: int) -> None:
        """시계를 until 까지 옮기며 그 사이의 일을 시간 순서대로 처리한다."""
        if self._live:
            self._catch_live(until)
        while event := self._next(until):
            self.clock = max(self.clock, event.t)
            event.run()
            if self._agenda and event is self._agenda[0]:  # 끝까지 마친 일정만 지운다. 도중에 DB 가 끊기면 다음에 다시 한다
                self._agenda.popleft()
        self.clock = max(self.clock, until)
        self._tell_late()

    def _next(self, until: int) -> Event | None:
        """until 까지 일어날 일 가운데 가장 이른 것. 시세가 부르는 일은 이미 정해진 다음 일보다 먼저인 것만 찾으면 된다."""
        planned = self._agenda[0] if self._agenda else None
        first = min([*([planned] if planned else []), *self.broker.scheduled()], key=_key, default=None)
        if first and first.t > until:
            first = None
        if self.trading:
            horizon = first.t if first else until
            for event in [*self.broker.from_market(horizon), *self._exits(horizon), *self._triggers(horizon)]:
                if first is None or event.key < first.key:
                    first = event
        return first

    # ---- 하루 일정 ------------------------------------------------------------

    def _expect(self, tape: DayTape) -> None:
        self.waiting = tape.day
        self._agenda.append(Event(tape.open_s * US, Turn.BELL, 0, 0, partial(self._open_day, tape)))

    def _open_day(self, tape: DayTape) -> None:
        if self._live:  # DB 를 읽다 실패할 수 있는 일을 먼저 한다
            tape.prepare(self.watched(), self._target)
        self.account.start_day(tape.day, tape.prev_close, lambda s: tape.before_open(s) or self._paid(s))
        self.day, self.broker.day, self.waiting = tape, tape, None
        self.trading = self.clock < tape.auction_us
        for trader in self.traders.values():
            trader.start_day(tape.day)
        plan = [Event(tape.decided_at(m), Turn.DECIDE, 0, 0, partial(self._minute, m)) for m in range(1, MINUTES + 1)]
        plan.append(Event(tape.auction_us, Turn.BELL, 0, 0, self._close_market))
        plan.append(Event(tape.decided_at(MINUTES), Turn.BUY, 0, 9, self._end_day))
        # 장중에 켠 모의투자는 이미 지난 일정을 건너뛴다
        self._agenda.extend(e for e in sorted(plan, key=_key) if e.t > self.clock)

    def _minute(self, minutes: int) -> None:
        """한 분이 확정됐다. 손실 한도를 보고, 봉이 닫힌 전략의 조건을 판단한다."""
        self.check_loss()
        for trader in list(self.traders.values()):
            try:
                self._decide(trader, minutes)
            except Exception:
                if not self._live:
                    raise
                # 한 전략의 고장이 다른 전략의 손절까지 멈추면 안 된다
                log.exception("전략 '%s'에서 오류가 나서 뗍니다", trader.name)
                self.detach(trader.run_id)
                self.broken.append(trader)

    def _close_market(self) -> None:
        """종가 동시호가가 시작됐다. 동시호가의 체결은 계산하지 않으므로 남은 주문을 모두 거둔다."""
        self.trading = self.feed_lost = self._told_lost = False
        for o in list(self.broker.open):
            guarded = o.side == "sell" and o.run_id is not None  # 전략이 산 종목은 다음 거래일에 다시 판단한다
            self.broker.cancel(o, "장이 끝날 때까지 팔리지 않아 다음 거래일로 넘겼어요." if guarded else
                               "종가 동시호가가 시작돼 거뒀어요.")
        for o in list(self.broker.armed):
            self.broker.cancel(o, "15:20까지 조건이 맞지 않아 거뒀어요.")

    def _end_day(self) -> None:
        self._coming = self._coming or next(self._days, None)
        if self._coming is None:
            self.finished = True
        else:
            self._expect(self.tape.day(self._coming))
        self.tape.forget(self.day.day)
        self._coming = None

    # ---- 전략 ---------------------------------------------------------------

    def attach(self, trader: Trader) -> None:
        """전략을 붙인다. 지표는 앞선 날의 봉으로, 장중이면 오늘 이미 닫힌 봉으로도 준비한다."""
        trader.warm(self.tape, self.day.day)
        self.join(trader)

    def join(self, trader: Trader, olds: Collection[int] = ()) -> None:
        """앞선 날의 봉까지 넣어 둔 전략을 붙인다. olds 는 산 종목을 곧 넘겨줄 앞의 실행이다."""
        def keeps(symbol: str) -> PositionView | None:
            views = (self._position(old, symbol) for old in olds if has_exit(trader.program, symbol))
            return next(filter(None, views), None)

        trader.start_day(self.day.day)
        trader.catch_up(self.day, self.clock, keeps)
        self.traders[trader.run_id] = trader

    def detach(self, run_id: int) -> None:
        """전략을 뗀다. 나가 있는 주문은 거두고 보유 종목은 계좌에 남긴다."""
        for o in [o for o in self.broker.open if o.run_id == run_id]:
            self.broker.cancel(o, "전략이 꺼져서 거뒀어요.", "info")
        self.traders.pop(run_id, None)  # 코드가 고장 나서 이미 뗀 것일 수 있다

    def protects(self, trader: Trader) -> bool:
        """이 전략이 익절이나 손절을 지키고 있는 종목이 있는지."""
        return any(run == trader.run_id and has_exit(trader.program, symbol) for run, symbol in self.account.holdings)

    def _decide(self, trader: Trader, minutes: int) -> None:
        done = trader.step(self.day, minutes, partial(self._position, trader.run_id))
        if done is None:
            return
        bar_t, result = done
        if result.error:
            trader.skipped += 1
            if trader.skipped == 1:
                trader.error = result.error
                trader.journal.add(self.clock, "alert", f"이 봉은 계산할 수 없어 건너뛰었어요. {result.error}", level="bad")
            return
        trader.met = result.t, tuple(dict.fromkeys(i.symbol for i in result.intents if i.side == "buy"))
        for spec, symbol in trader.show(bar_t, result):
            if spec.kind == "signal":
                trader.journal.add(self.clock, "signal", f"{self.name(symbol)} 신호: {spec.name}", symbol=symbol)
        late_us = self._target - self.clock if self._live else 0
        drawn_on = {d.id: d.symbol for d in result.drawings}
        for plot, text in result.alerts:
            trader.journal.add(self.clock, "alert", text, symbol=drawn_on.get(plot))
            if late_us > STALE_US:
                self._late[trader.run_id, "alert"] += 1
            else:
                name = self.name(symbol) if (symbol := drawn_on.get(plot)) else ""
                self._tell(trader, "info", text if name in text else f"{name}: {text}")
        intents = [i for i in result.intents if i.side == "sell" or trader.buying]  # 일시정지하면 사지 않는다
        if intents and late_us > STALE_US:
            trader.journal.add(self.clock, "alert", f"조건 판단이 {_span(late_us)} 늦어서 주문을 내지 않았어요.", level="warn")
            self._late[trader.run_id, "order"] += 1
            return
        for intent in intents:
            (self._buy if intent.side == "buy" else self._sell)(trader, intent)

    def _position(self, run_id: int, symbol: str) -> PositionView | None:
        pending = self.broker.has_open(run_id, symbol)
        if h := self.account.holdings.get((run_id, symbol)):
            return PositionView(h.quantity, h.avg_micro, h.trade.buy_t // US, pending)
        return PositionView(0, 0, 0, True) if pending else None

    # ---- 주문을 만드는 길 ---------------------------------------------------------

    def _buy(self, trader: Trader, intent: Intent) -> None:
        symbol, name = intent.symbol, self.name(intent.symbol)
        limit = slip_limit("buy", intent.signal_price, intent.max_slip_micro, self.day.price_limits(symbol))
        quantity = intent.quantity if intent.quantity is not None else (intent.amount or 0) // limit
        order = Order(0, trader.run_id, symbol, "buy", "strategy", quantity, limit, intent.signal_price, self.clock,
                      "매수 조건이 모두 맞음", intent.line)
        if block := self._send(order, trader):
            self._refuse(trader, order, block)
            return
        trader.bought(symbol)
        self._announce(trader, order, f"매수 조건이 모두 맞아 {name} {quantity:,}주를 사기로 했어요.")

    def _sell(self, trader: Trader, intent: Intent) -> None:
        holding = self.account.holdings.get((trader.run_id, intent.symbol))
        price = self.day.last_price(intent.symbol, self.clock)
        if holding is None or price is None:
            return
        if intent.fraction_micro is not None:
            wanted = max(holding.quantity * intent.fraction_micro // MICRO, 1)
        else:
            wanted = intent.quantity if intent.quantity is not None else (intent.amount or 0) // price
        self._let_go(trader, holding, wanted, price, intent.max_slip_micro, "strategy", "매도 조건이 맞아",
                     intent.line, intent.if_unfilled)

    def _exits(self, until: int) -> Iterator[Event]:
        """익절·손절·보유 시간. 봉이 아니라 체결마다 본다. 체결이 없고 1분봉만 있으면 봉이 끝날 때마다 본다."""
        for number, h in enumerate(self.account.holdings.values()):
            trader = self.traders.get(h.run_id) if h.run_id is not None else None
            if trader is None:
                continue
            lines, after = trader.exit_lines(h), h.seen
            offered = self.broker.sells(h.run_id, h.symbol)
            if sum(o.remaining for o in offered) >= h.quantity:  # 모두 내놓았는데 팔리지 않고 있다. 더 급한 규칙만 본다
                lines = _more_urgent(lines, max(URGENCY[o.origin] for o in offered))
                after = max(after, *(o.arrives for o in offered))
            if lines.profit or lines.loss or lines.hold:
                if hit := self.day.touch(h.symbol, after, until, lines.above, lines.below, lines.due):
                    yield Event(hit[0], Turn.EXIT, number, 0, partial(self._exit, trader, h, lines, *hit[1:]))

    def _exit(self, trader: Trader, holding: Holding, lines: ExitLines, price: int, now: int) -> None:
        """price 에 닿아서 판다. now 는 지금 가격이다. 체결로 보면 둘이 같고, 봉으로 보면 봉이 끝난 때의 가격이다."""
        rule = lines.hit(price)
        change = 100 * (price * MICRO / holding.avg_micro - 1)
        why = {"take_profit": f"산 가격보다 {change:.1f}% 올라", "stop_loss": f"산 가격보다 {-change:.1f}% 내려",
               "max_hold": f"산 지 {rule.value_micro // MICRO}분이 지나"}[rule.kind]
        for o in self.broker.sells(trader.run_id, holding.symbol):
            if URGENCY[o.origin] < URGENCY[rule.kind]:
                self.broker.cancel(o, f"{why} 지금 가격에 다시 팔려고 거뒀어요.", "info")
        holding.seen = self.clock
        self._let_go(trader, holding, holding.quantity, now, rule.max_slip_micro, rule.kind, why,
                     rule.line, rule.if_unfilled)

    def _let_go(self, trader: Trader, holding: Holding, wanted: int, price: int, slip_micro: int, origin: Origin,
                why: str, line: int, if_unfilled: IfUnfilled) -> None:
        """보유 종목을 판다. 이미 내놓은 수량은 빼고, 아직 사고 있던 주문은 거둔다."""
        symbol, name = holding.symbol, self.name(holding.symbol)
        quantity = min(wanted, holding.quantity - self.broker.selling(trader.run_id, symbol))
        if quantity <= 0:
            return
        limit = slip_limit("sell", price, slip_micro, self.day.price_limits(symbol))
        order = Order(0, trader.run_id, symbol, "sell", origin, quantity, limit, price, self.clock,
                      f"{why} 매도", line, if_unfilled)
        if block := self._send(order, trader):
            self._refuse(trader, order, block)
            return
        for o in [o for o in self.broker.open if o.side == "buy" and (o.run_id, o.symbol) == (trader.run_id, symbol)]:
            self.broker.cancel(o, "팔기로 해서 거뒀어요.")
        self._announce(trader, order, f"{why} {name} {quantity:,}주를 팔기로 했어요.")

    # ---- 손으로 낸 주문 ---------------------------------------------------------

    def manual(self, side: Side, symbol: str, quantity: int, limit_price: int | None,
               trigger: Trigger | None = None, asked: int = 0) -> Order:
        """손으로 낸 주문. 전략의 주문과 같은 문, 같은 체결 규칙을 지난다.

        가격을 정한 주문은 증권사의 지정가처럼 정규장이 끝날 때까지 기다린다. 비우면 지금 가격에서 1% 불리한 데까지다.
        trigger 를 주면 조건이 맞을 때까지 시장에 내지 않는다. asked 는 사용자가 주문한 진짜 시각이다.
        """
        order = Order(0, None, symbol, side, "manual", quantity, 0, 0, self.clock,
                      "조건을 걸어 둔 주문" if trigger else "직접 낸 주문", trigger=trigger)
        order = self._priced(order, limit_price, self.day.last_price(symbol, self.clock) or 0)
        if trigger:
            order = self._watching(order, asked)
        if block := self._send(order, None):
            order.id, order.status, order.note = next(self._ids), "rejected", block.text
        self._touch(order)
        return order

    def take_back(self, order: Order) -> None:
        """막 낸 주문을 없던 일로 한다."""
        self.broker.remove(order)
        del self.touched[order.id]

    def change(self, old: Order, quantity: int, limit_price: int | None, trigger: Trigger | None,
               asked: int = 0) -> Order | Block:
        """손으로 낸 주문을 고친다. trigger 는 조건을 기다리는 주문에만 준다. asked 는 고쳐 달라고 한 진짜 시각이다.

        고친 주문은 새 객체라서 old 는 그대로 남는다. 막히면 까닭을, 달라질 것이 없으면 old 를 돌려준다.
        """
        same_price = limit_price == (old.limit if old.waits else None)
        if same_price and quantity == old.quantity and trigger in (None, old.trigger):
            return old
        if same_price and quantity < old.quantity and not old.armed:
            new = replace(old, quantity=quantity)  # 거래소처럼, 같은 가격에서 수량만 줄이면 줄에 선 자리를 지킨다
        else:
            new = self._priced(replace(old, quantity=quantity, trigger=trigger or old.trigger), limit_price,
                               self.day.last_price(old.symbol, self.clock) or 0)
            if trigger not in (None, old.trigger):  # 조건이 그대로면 지켜보던 데서 이어서 본다
                new = self._watching(new, asked)
        if block := self._gate(new, None):
            return block
        self.broker.swap(old, new)
        self._touch(new)
        return new

    def change_back(self, new: Order, old: Order) -> None:
        """막 고친 주문을 고치기 전으로 되돌린다."""
        self.broker.swap(new, old)
        del self.touched[new.id]

    def _priced(self, order: Order, limit_price: int | None, price: int) -> Order:
        """지금 시장으로 보내는 주문. price 는 지금 가격이다. 조건을 기다리는 주문은 가격만 정한다."""
        base = order.trigger.price if order.armed else price
        limit = limit_price or slip_limit(order.side, base, DEFAULT_SLIP_MICRO, self.day.price_limits(order.symbol))
        return replace(order, limit=limit, waits=limit_price is not None, signal_price=price,
                       arrives=self.clock + LATENCY_US, arrived=False, deadline=None, warned=False)

    def _watching(self, order: Order, asked: int) -> Order:
        """asked 부터 조건을 지켜보는 주문. 세션의 시계가 지금보다 몇 초 늦을 수 있고, 그사이에 지나간 가격은 주문하기 전의 일이다."""
        return replace(order, seen=max(self.clock, asked), maybe_met=True)

    def _triggers(self, until: int) -> Iterator[Event]:
        """조건주문의 조건. 익절·손절과 같은 체결로 본다."""
        for o in self.broker.armed:
            if o.seen <= until and (hit := self._met(o, until)):
                yield Event(hit[0], Turn.TRIGGER, o.id, 0, partial(self._trigger, o, *hit[1:]))

    def _met(self, order: Order, until: int) -> tuple[int, int, int] | None:
        """조건이 맞은 첫 (시각, 닿은 가격, 그때의 지금 가격)."""
        line = order.trigger.price
        if order.maybe_met and (price := self.day.traded_price(order.symbol, order.seen)) and order.trigger.met(price):
            return order.seen, price, price
        above, below = (line, None) if order.trigger.when == "above" else (None, line)
        return self.day.touch(order.symbol, order.seen, until, above, below, None)

    def _trigger(self, order: Order, price: int, now: int) -> None:
        """조건이 맞았다. 같은 번호로 진짜 주문을 낸다. 기다리는 동안 돈이나 주식을 묶지 않았으므로 문을 다시 지난다."""
        sent = self._priced(replace(order, trigger=replace(order.trigger, t=self.clock)),
                            order.limit if order.waits else None, now)
        block = self._gate(sent, None)
        self.broker.remove(order)
        why = f"{price:,}원까지 {'올라서' if order.trigger.when == 'above' else '내려서'}"
        name = josa(self.name(order.symbol), "이/가")
        what = f"{order.quantity:,}주 {'매수' if order.side == 'buy' else '매도'}"
        if block:
            sent.status, sent.note = "rejected", block.text
            self._tell(None, "warn", f"{name} {why} 조건이 맞았지만 {what} 주문을 내지 못했어요. {block.text}")
        else:
            sent.note = f"{why} 낸 주문"
            self.broker.submit(sent)
            self._tell(None, "info", f"{name} {why} {what} 주문을 냈어요.")
        self._touch(sent)

    # ---- 주문이 나가는 문 ---------------------------------------------------------

    def _send(self, order: Order, trader: Trader | None) -> Block | None:
        """모든 주문이 지나는 하나뿐인 문. 막히면 까닭을 돌려주고 아무것도 내지 않는다."""
        if block := self._gate(order, trader):
            return block
        order.id = next(self._ids)
        self.broker.submit(order)
        if order.side == "buy" and order.run_id is not None:
            self.account.last_buys[order.run_id, order.symbol] = self.clock
        return None

    def _gate(self, order: Order, trader: Trader | None) -> Block | None:
        """이 주문이 지금 나가면 안 되는 까닭. 아무것도 바꾸지 않는다. 이미 나가 있는 주문을 고칠 때는 그 주문이 없는 것으로 친다."""
        guards = trader.program.guards if trader else Guards()
        return self._impossible(order) or self._unpriced(order) or check(self._ask(order, trader), self.limits, guards)

    def _impossible(self, order: Order) -> Block | None:
        """한도와 상관없이 지금 체결될 수 없는 주문."""
        if not self.trading:
            return Block("time", "정규장(09:00~15:20)에만 사고팔 수 있어요. 15:20부터는 종가 동시호가예요.")
        if not order.signal_price:
            return Block("price", "아직 가격을 알 수 없는 종목이에요.")
        limits = self.day.price_limits(order.symbol) if order.origin == "manual" else None  # 전략의 한도 가격은 이미 이 안에 있다
        prices = [order.limit, order.trigger.price] if order.armed else [order.limit]
        if limits and not all(limits[0] <= p <= limits[1] for p in prices):
            return Block("price", f"이 종목은 오늘 하한가 {limits[0]:,}원에서 상한가 {limits[1]:,}원 사이에서만 주문할 수 있어요.")
        if order.side == "buy":
            if self.feed_lost:
                return Block("feed", "지금은 새 시세가 들어오지 않아서 새로 사지 않아요.")
            if not order.quantity:
                return Block("amount", f"정한 금액으로는 한 주({order.limit:,}원)도 살 수 없어요.")
            return None
        left = sum(h.quantity for h in self.account.sellable(order.run_id, order.symbol))
        left -= sum(o.remaining for o in self.broker.open if o.id != order.id and o.side == "sell"
                    and o.symbol == order.symbol and order.run_id in (None, o.run_id))
        return Block("quantity", f"지금 팔 수 있는 수량은 {max(left, 0):,}주예요.") if order.remaining > left else None

    def _unpriced(self, order: Order) -> Block | None:
        """지금 얼마에 거래되는지 알아야 하는 직접 주문인데 모르는 것. 첫 1분봉이 끝나기 전이 그렇다.

        조건은 전일 종가와 견주면 방향이 뒤집힌다. 높게 열릴 날에 "내리면 사기"로 건 것이 "오르면 사기"가 되어 바로 나간다.
        가격을 비운 주문을 받아 두면 매수는 30초 뒤에 취소되고, 매도는 다음 봉에서 1% 낮은 한도 가격에 팔린다.
        """
        if order.origin != "manual":
            return None
        if order.armed:
            known = self.day.traded_price(order.symbol, self.clock)
            return None if known else Block("price", "오늘 첫 거래를 아직 받지 못해서 조건을 걸 수 없어요. 잠시 뒤에 다시 걸어 주세요.")
        if order.waits or self.day.can_guess(order.symbol, self.clock):
            return None
        return Block("price", "직전 1분에 거래된 기록이 없어서 지금 가격에 주문할 수 없어요. 1분 뒤에 다시 하거나, 가격을 정해서 주문해 주세요.")

    def _ask(self, order: Order, trader: Trader | None) -> Ask:
        if order.side == "sell":
            return Ask("sell")
        account, run, symbol = self.account, order.run_id, order.symbol
        amount = order.limit * order.remaining
        held = sum(self.price(symbol) * h.quantity for h in account.holdings.values() if h.symbol == symbol)
        last_buy = account.last_buys.get((run, symbol)) if trader else None

        def other(o: Order) -> bool:
            return o.id != order.id

        return Ask(
            "buy", amount, self.broker.fee_left(order), account.cash - self.broker.reserved(other),
            account.equity(self.price), account.halted, account.day_pnl(self.price),
            sum(map(account.bought_today, account.today)) + self.broker.buying(other),
            held + self.broker.buying(lambda o: o.symbol == symbol and other(o)), order.amount,
            run_halted=account.halted_today(run),
            run_day_pnl=account.run_day_pnl(run, self.price),
            run_day_bought=account.bought_today(run) + self.broker.buying(lambda o: o.run_id == run),
            busy=trader is not None and self._position(run, symbol) is not None,
            minutes_since_buy=(self.clock - last_buy) / US / 60 if last_buy is not None else None)

    def _refuse(self, trader: Trader, order: Order, block: Block) -> None:
        if not trader.first_time(order.symbol, block.rule):
            return
        order.status, order.note = "rejected", block.text
        if order.side == "buy":
            trader.blocked[block.rule] += 1
        order.id = next(self._ids)
        trader.orders.append(order)
        self._touch(order)
        what = f"{self.name(order.symbol)} {order.quantity:,}주 {'매수' if order.side == 'buy' else '매도'}"
        text = f"{what} 주문을 막았어요. {block.text}"
        trader.journal.add(self.clock, "reject", text, level="warn", symbol=order.symbol, order=order)
        self._tell(trader, "warn", text)

    def _announce(self, trader: Trader, order: Order, why: str) -> None:
        trader.orders.append(order)
        self._touch(order)
        trader.journal.add(self.clock, "decision", why, symbol=order.symbol)
        how = (f"매수 주문을 냈어요. {order.limit:,}원까지만 사요." if order.side == "buy" else
               f"매도 주문을 냈어요. {order.limit:,}원 아래로는 팔지 않아요.")
        text = f"{self.name(order.symbol)} {order.quantity:,}주 {how}"
        trader.journal.add(self.clock, "order", text, symbol=order.symbol, order=order)

    # ---- 손실 한도 ------------------------------------------------------------

    def check_loss(self) -> None:
        """오늘 손실이 한도에 닿았는지. 분마다, 그리고 체결될 때마다 본다. 한 번 닿으면 다음 거래일까지 사지 않는다."""
        account = self.account
        if not account.today or not self.counts_today:
            return
        limit = self.limits.daily_loss_limit
        if not account.halted and account.day_pnl(self.price) <= -limit:
            account.halted = True
            text = f"오늘 손실이 거래 헌법의 한도 {limit:,}원에 닿아서 다음 거래일까지 새로 사지 않아요."
            kept = any(map(self.protects, self.traders.values()))
            self._stop_buying(list(self.traders.values()), text, lambda _o: True)
            self._notify("bad", "하루 최대 손실에 닿았어요", text + (" 켜 둔 전략은 산 종목의 익절·손절을 계속 지켜요." if kept else ""),
                         "/my/constitution")
        for trader in self.traders.values():
            guard = trader.program.guards.daily_loss_limit
            run = trader.run_id
            if guard is not None and not account.halted_today(run) and account.run_day_pnl(run, self.price) <= -guard:
                account.of(run).halted = True
                text = f"오늘 손실이 전략에 적은 한도 {guard:,}원에 닿아서 오늘은 새로 사지 않아요."
                self._stop_buying([trader], text, lambda o, run=run: o.run_id == run)
                self._tell(trader, "bad", text + (KEEPS if self.protects(trader) else ""))

    def _stop_buying(self, traders: list[Trader], text: str, which: Callable[[Order], bool]) -> None:
        for trader in traders:
            if trader.program.trade_symbols:
                trader.journal.add(self.clock, "halt", text + (KEEPS if self.protects(trader) else ""), level="bad")
        for o in [o for o in self.broker.unfinished if o.side == "buy" and which(o)]:
            self.broker.cancel(o, "손실 한도에 닿아서 거뒀어요.")

    # ---- 모의투자에서만 하는 일 -----------------------------------------------------

    def _catch_live(self, until: int) -> None:
        """새로 온 체결을 한 번에 읽고, 우리가 늦었는지와 시세가 끊겼는지를 본다."""
        self._target = until
        if until - self.clock > STALE_US:  # 서버가 멈춰 있었다. 그동안 지나간 가격에 판 것처럼 꾸미지 않고 지금부터 본다
            self._woke = until
            for h in self.account.holdings.values():
                h.seen = max(h.seen, until)
            for o in self.broker.armed:
                if o.seen < until:
                    o.seen, o.maybe_met = until, False
        watched = self.watched()
        self.day.prepare(watched, until)
        if self.account.day == self.day.day:
            self.account.correct_opening(self.day.prev_close)
        if not self.trading or until >= self.day.auction_us:  # 종가 동시호가에는 원래 체결이 없다
            return
        assert self._live is not None
        lost = self.feed_lost = self._live.quiet_us(self.day.open_s * US) > FEED_LOST_US
        # 지켜보는 것이 없으면 알릴 일도 아니다. 잠들었다 깬 직후에는 수집기도 이제 막 깨서 몇 초 뒤에 이어 줄 때가 많다
        if lost == self._told_lost or lost and (not watched or self.over or until - self._woke < STALE_US):
            return
        self._told_lost = lost
        text = "새 시세가 들어오지 않아 새로 사지 않아요." if lost else "시세가 다시 들어와서 이어서 판단해요."
        for trader in self.traders.values():
            trader.journal.add(self.clock, "data", text, level="warn" if lost else "good")
        self._notify("warn" if lost else "good", "시세가 끊겼어요" if lost else "시세가 돌아왔어요", text)

    def _tell_late(self) -> None:
        """컴퓨터가 잠들었다 깨면 분마다 하나씩 늦은 판단이 생긴다. 기록에는 모두 남기고 알림은 하나만 보낸다."""
        for run_id, trader in self.traders.items():
            orders, alerts = self._late[run_id, "order"], self._late[run_id, "alert"]
            texts = [f"조건이 맞은 때가 {orders}번 있었지만 판단이 늦어서 주문을 내지 않았어요."] if orders else []
            if alerts:
                texts.append(f"코드에 적은 알림이 {alerts}번 늦었어요. 전략의 실행 상황에서 볼 수 있어요.")
            if texts:
                self._tell(trader, "warn", " ".join(texts))
        self._late.clear()

    def watched(self) -> set[str]:
        """체결이 필요한 모든 종목."""
        return {s for t in self.traders.values() for s in t.program.symbols}.union(
            (h.symbol for h in self.account.holdings.values()), (o.symbol for o in self.broker.unfinished))

    def _tell(self, trader: Trader | None, level: str, text: str) -> None:
        if trader:
            self._notify(level, trader.name, text, f"/runs/{trader.run_id}")
        else:
            self._notify(level, "내 주문", text, "/my")

    # ---- 주문에 일어난 일을 받아 적기(broker.Desk) ---------------------------------------

    def name(self, symbol: str) -> str:
        return self.universe.name(symbol)

    def _trader(self, order: Order) -> Trader | None:
        return self.traders.get(order.run_id) if order.run_id is not None else None

    def _touch(self, order: Order) -> None:
        self.touched[order.id] = order
        if trader := self._trader(order):
            trader.touched[order.id] = order

    def log(self, order: Order, kind: str, text: str, level: str) -> None:
        self._touch(order)
        trader = self._trader(order)
        if trader:
            trader.journal.add(self.clock, kind, text, level=level, symbol=order.symbol, order=order)
        if kind != "order":
            self._tell(trader, level, text)

    def open_trade(self, order: Order) -> Trade:
        trader = self._trader(order)
        if trader:
            trader.opened += 1
        return Trade(trader.opened if trader else 0, order.symbol, order.signal_price, self.clock,
                     self.day.prev_close(order.symbol), self.market_change(order.symbol))

    def close_trade(self, order: Order, holding: Holding) -> None:
        trade = holding.trade
        trade.sell_t, trade.market_sell = self.clock, self.market_change(order.symbol)
        trade.exit = order.origin if order.origin in ("take_profit", "stop_loss", "max_hold") else "sell"
        trader = self.traders.get(holding.run_id) if holding.run_id is not None else None
        if trader:
            trader.trades.append(trade)
            if order.run_id is None:
                text = f"{self.name(order.symbol)}: 직접 낸 주문으로 모두 팔았어요."
                trader.journal.add(self.clock, "fill", text, symbol=order.symbol, order=order)

    def filled(self, order: Order) -> None:
        self.check_loss()

    # ---- 지금 값 -------------------------------------------------------------

    def price(self, symbol: str) -> int:
        """갖고 있는 종목을 이 순간에 평가하는 가격. 저장된 체결이 하나도 없는 종목만 산 가격으로 본다."""
        return self.day.last_price(symbol, self.clock) or self.day.before_open(symbol) or self._paid(symbol)

    def _paid(self, symbol: str) -> int:
        return next((h.avg_micro // MICRO for h in self.account.holdings.values() if h.symbol == symbol), 0)

    def market_of(self, symbol: str) -> MarketName:
        stock = self.universe.get(symbol)
        return stock.market if stock else "KOSPI"

    def market_change(self, symbol: str) -> int | None:
        """이 종목이 속한 시장의 등락률(MICRO 배)."""
        return self.day.market_change(self.market_of(symbol), self.clock)


def has_exit(program: Program, symbol: str) -> bool:
    """이 코드에 이 종목의 익절, 손절, 보유 시간 규칙이 있는지."""
    return any(symbol in rule.symbols for rule in program.exits)


def _span(us: int) -> str:
    return f"{us // US}초" if us < 60 * US else f"{us // US // 60}분"


def _more_urgent(lines: ExitLines, than: int) -> ExitLines:
    """than 보다 급한 규칙만 남긴다."""
    if URGENCY["take_profit"] <= than:
        lines = replace(lines, above=None, profit=None)
    if URGENCY["max_hold"] <= than:
        lines = replace(lines, due=None, hold=None)
    if URGENCY["stop_loss"] <= than:
        lines = replace(lines, below=None, loss=None)
    return lines


def _key(event: Event) -> tuple[int, int, int, int]:
    return event.key
