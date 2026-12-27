"""세션 안의 전략 하나. 봉을 VM 에 넣고, 그 전략에 일어난 일을 기록한다. 주문을 낼지는 세션이 정한다."""
from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from ..contracts import MICRO, VM, ExitRule, MarketName, PositionView, Program, StepResult
from ..market.matrix import MINUTES
from .account import Holding, Trade
from .broker import Order
from .drawings import DrawingBook
from .tape import US, DayTape, Tape

EventKind = Literal["decision", "order", "fill", "cancel", "reject", "alert", "halt", "data", "signal"]
Level = Literal["info", "good", "warn", "bad"]
PositionOf = Callable[[str], PositionView | None]


@dataclass(frozen=True, slots=True)
class RunEvent:
    seq: int
    t: int  # 마이크로초
    kind: EventKind
    symbol: str | None
    text: str
    level: Level
    order_id: int | None


class Journal:
    """일어난 일을 순서대로 적고, 적을 때마다 해시를 이어 간다. 같은 입력이면 해시가 언제나 같다."""

    def __init__(self) -> None:
        self.events: list[RunEvent] = []
        self._hash = hashlib.blake2b(digest_size=8)

    def add(self, t: int, kind: EventKind, text: str, *, level: Level = "info", symbol: str | None = None,
            order: Order | None = None) -> None:
        self.events.append(RunEvent(len(self.events) + 1, t, kind, symbol, text, level, order.id if order else None))
        facts: tuple[Any, ...] = ()
        if order:  # 주문 번호는 실행마다 달라서 넣지 않는다
            facts = (order.side, order.limit, order.quantity, order.filled, order.amount, order.fee, order.tax)
        self._hash.update(repr((t, kind, symbol, text, level, facts)).encode())

    @property
    def digest(self) -> str:
        return self._hash.hexdigest()


class Moment:
    """VM 이 봉 말고 물어볼 수 있는 값. 봉이 닫힌 그 순간에 알 수 있던 것만 답한다."""

    __slots__ = ("_day", "_minute", "position")

    def __init__(self, day: DayTape, minute: int, position: PositionOf):
        self._day = day
        self._minute = minute
        self.position = position

    def prev_close(self, symbol: str) -> int | None:
        return self._day.prev_close(symbol)

    def reference_price(self, symbol: str) -> int | None:
        """전일 종가로 등락률을 재는 가격이 곧 거래소의 기준가다."""
        return self._day.prev_close(symbol)

    def price_limits(self, symbol: str) -> tuple[int, int] | None:
        return self._day.price_limits(symbol)

    def index_change_micro(self, market: MarketName) -> int | None:
        return self._day.index_change(market, self._minute)


@dataclass(frozen=True, slots=True)
class ExitLines:
    """보유 종목 하나를 언제 팔지. 없는 규칙은 None."""

    above: int | None  # 이 가격 이상이면 익절
    below: int | None  # 이 가격 이하면 손절
    due: int | None  # 이 시각부터는 다음 체결에 판다
    profit: ExitRule | None
    loss: ExitRule | None
    hold: ExitRule | None

    def hit(self, price: int) -> ExitRule:
        """이 가격에서 걸린 규칙."""
        if self.below is not None and price <= self.below:
            return self.loss  # type: ignore[return-value]
        if self.above is not None and price >= self.above:
            return self.profit  # type: ignore[return-value]
        return self.hold  # type: ignore[return-value]


class Trader:
    def __init__(self, program: Program, vm: VM, run_id: int = 1, *, name: str = "", trace: bool = False):
        self.program = program
        self.run_id = run_id
        self.name = name or program.name or "이름 없는 전략"
        self.trace = trace  # 켜면 봉마다 신호등의 값도 받는다
        self.buying = True  # 일시정지한 동안은 새로 사지 않는다
        self.active: frozenset[str] = frozenset()  # 오늘 쓸 수 있는 종목. 아직 알려지지 않은 관계는 빠진다
        self.closed_at = 0  # 마지막으로 평가한 봉이 닫힌 시각(초)
        self.orders: list[Order] = []
        self.touched: dict[int, Order] = {}  # 화면에 보낸 뒤 바뀐 주문
        self.trades: list[Trade] = []  # 모두 팔아서 끝난 것
        self.opened = 0  # 지금까지 산 횟수. 다음 거래의 번호를 정한다
        self.blocked: Counter[str] = Counter()  # 규칙마다 막은 매수의 수. 같은 종목은 하루에 한 번만 센다
        self.skipped = 0  # 계산할 수 없어 건너뛴 봉의 수
        self.error = ""  # 처음 건너뛴 까닭
        self.journal = Journal()
        self.drawings = DrawingBook(program.plots, program.interval)
        self.lights: dict[str, dict[str, Any]] = {}
        self.met: tuple[int, tuple[str, ...]] | None = None  # 마지막으로 판단한 봉이 닫힌 시각(초)과, 사는 조건이 모두 맞은 종목
        self.tally = False  # 켜면 아래 두 값을 센다. 백테스트만 쓴다
        self.judged = 0  # 조건을 판단한 봉의 수
        self.hits: Counter[str] = Counter()  # 신호등마다 켜져 있던 봉의 수
        self._vm = vm
        self._told: set[tuple[str, str]] = set()

    # ---- 봉 ---------------------------------------------------------------

    def start_day(self, day: date) -> None:
        since = self.program.since
        self.active = frozenset(s for s in self.program.trade_symbols if since.get(s, day) <= day)
        self._told.clear()

    def bucket(self, minutes: int) -> tuple[int, int] | None:
        """앞에서 minutes 개의 분이 확정됐을 때 닫히는 봉의 [시작, 끝) 분. 닫히는 봉이 없으면 None.

        봉은 09:00 부터 나누고, 마지막 봉은 덜 찼더라도 15:30 에 닫는다. 종가 단일가는 언제나 따로 한 봉이다.
        """
        if minutes == MINUTES:
            return minutes - 1, minutes
        if minutes % self.program.interval and minutes != MINUTES - 1:
            return None
        return (minutes - 1) // self.program.interval * self.program.interval, minutes

    def step(self, day: DayTape, minutes: int, position: PositionOf) -> tuple[int, StepResult] | None:
        """이번 분에 닫힌 봉을 VM 에 넣는다. (봉이 시작한 시각, 결과). 닫힌 봉이나 체결이 없으면 None."""
        bucket = self.bucket(minutes)
        bars = day.bars(self.program.symbols, *bucket) if bucket else None
        if not bucket or not bars:
            return None
        closes = day.open_s + bucket[1] * 60
        result = self._vm.step(closes, bars, Moment(day, minutes - 1, position), self.active, self.trace)
        self.closed_at = closes
        return day.open_s + bucket[0] * 60, result

    def warm(self, tape: Tape, day: date) -> None:
        """day 앞의 봉을 넣어 지표를 준비한다. 여기서 나온 신호는 지난 일이라 버린다."""
        for d in tape.before(day, self.program.warmup_bars, self.program.interval):
            self.start_day(d)
            for minutes in range(1, MINUTES + 1):
                self.step(tape.day(d), minutes, _nothing)
            tape.forget(d)

    def catch_up(self, day: DayTape, until: int, position: PositionOf) -> None:
        """장중에 시작한 전략에 오늘 이미 닫힌 봉을 넣는다. 그림과 신호등은 남기고 주문은 내지 않는다.

        지금 가진 것(position)은 마지막 봉에만 알려 준다. 신호등은 지금의 것이고, 앞선 봉의 그림은 사기 전의 일이다.
        """
        passed = sum(day.decided_at(minutes) <= until for minutes in range(1, MINUTES + 1))
        for minutes in range(1, passed + 1):
            last = minutes > passed - self.program.interval
            if done := self.step(day, minutes, position if last else _nothing):
                self.show(*done)

    def show(self, bar_t: int, result: StepResult) -> list[tuple[Any, str]]:
        """그림과 신호등을 고친다. 이번 봉에서 새로 켜진 (그림, 종목)을 돌려준다."""
        if result.error:
            return []
        if self.tally:
            self.judged += 1
            self.hits.update(watch for watch, state in self._vm.states().items() if state)
        for w in result.watches:
            before = self.lights.get(w.id)
            changed = before is not None and before["state"] != w.state
            self.lights[w.id] = {"state": w.state, "value": w.value, "members": w.members,
                                 "since": result.t if changed else before and before["since"]}
        return self.drawings.add(bar_t, result.drawings)

    # ---- 매수와 매도 ---------------------------------------------------------

    def first_time(self, symbol: str, rule: str) -> bool:
        """같은 까닭으로 막힌 주문은 하루에 한 번만 알린다. 조건이 켜진 채로 있으면 봉마다 막히기 때문이다."""
        if (symbol, rule) in self._told:
            return False
        self._told.add((symbol, rule))
        return True

    def bought(self, symbol: str) -> None:
        """매수 주문이 나갔다. 그 뒤에 다시 막히면 새로운 일이므로 알린다."""
        self._told = {(s, rule) for s, rule in self._told if s != symbol}

    def exit_lines(self, holding: Holding) -> ExitLines:
        """평균 매입가와 산 시각으로 정한 매도 기준. 같은 규칙이 둘이면 먼저 걸리는 것을 쓴다."""
        rules = [r for r in self.program.exits if holding.symbol in r.symbols]
        profit = min((r for r in rules if r.kind == "take_profit"), key=lambda r: r.value_micro, default=None)
        loss = min((r for r in rules if r.kind == "stop_loss"), key=lambda r: r.value_micro, default=None)
        hold = min((r for r in rules if r.kind == "max_hold"), key=lambda r: r.value_micro, default=None)
        avg = holding.avg_micro
        return ExitLines(
            above=-(-avg * (MICRO + profit.value_micro) // MICRO**2) if profit else None,
            below=avg * (MICRO - loss.value_micro) // MICRO**2 if loss else None,
            due=holding.trade.buy_t + hold.value_micro * 60 * US // MICRO if hold else None,
            profit=profit, loss=loss, hold=hold)


def _nothing(_symbol: str) -> PositionView | None:
    return None
