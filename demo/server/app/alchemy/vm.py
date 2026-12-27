"""바이트코드를 봉마다 한 번씩 실행한다(데모 문법 9절).

`step` 하나가 봉 하나다. 봉을 이력에 넣고, 지표를 갱신하고, 문장을 차례로 계산해 주문 의도와 그림을 모은다. 도중에 실행 오류가
나면 그 봉의 결과와 지표의 변화를 모두 버리고, 다음 봉부터 이어서 계산한다.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Any

from ..contracts import MICRO, Bar, Drawing, Intent, StepContext, StepResult, WatchValue
from . import watch
from .bytecode import Light, Program
from .fixed import HIGH, OPERATIONS, RunError, divided
from .indicators import Cross, create
from .tape import Basis, Tape
from .values import CROSSES, WINDOWS

_KST = 9 * 3600
_EMPTY = object()  # 이번 봉에서 아직 계산하지 않은 칸


class VM:
    def __init__(self, program: Program):
        self.program = program
        self._tapes = {s: Tape(fields) for s, fields in program.fields.items()}
        self._memories = [{s: create(m.op, m.size) for s in m.each} if m.each else create(m.op, m.size)
                          for m in program.memories]
        self._crosses = [c for m in self._memories for c in (m.values() if isinstance(m, dict) else (m,))
                         if isinstance(c, Cross)]
        self._was_true: dict[int, bool] = {}  # 알림의 번호 → 마지막으로 알았던 상태
        self._time = self._day = 0
        self._member = ""  # where 나 by 안에서 지금 살펴보는 종목
        self._locals: list = []
        self._stack: list = []
        operations = self._operations()
        self._code = [(operations[i.op], i.arg) for i in program.code]

    def step(self, close_t: int, bars: Mapping[str, Bar], ctx: StepContext, active: frozenset[str],
             trace: bool = False) -> StepResult:
        """close_t 에 닫힌 봉들을 넣는다. bars 에는 그 시각에 새 봉이 생긴 종목만 들어 있다.

        active 는 그날 쓸 수 있는 trade_symbols 다. 여기 없는 종목은 묶음에서 빠진다. trace 를 켜면 신호등의 상태도 계산하는데,
        켜든 끄든 나머지 결과는 같다.
        """
        if close_t <= self._time:
            raise ValueError("봉은 시간 순서대로 한 번씩만 넣을 수 있습니다.")
        self._bars = {s: bar for s, bar in bars.items() if s in self._tapes}
        self._ctx, self._active = ctx, active
        self._load(close_t)
        self._out = out = StepResult(close_t)
        self._locals = [_EMPTY] * self.program.slots
        self._touched: list = []
        self._alerts: dict[int, bool] = {}
        for cross in self._crosses:
            cross.now = False
        try:
            self._run(0, self.program.end)
        except RunError as e:
            for memory in self._touched:
                memory.cancel()
            for symbol in self._bars:
                self._tapes[symbol].undo()
            self._stack.clear()
            return StepResult(close_t, error=f"{self.program.code[e.at].line}행: {e}")
        for memory in self._touched:
            memory.commit()
        self._was_true |= self._alerts
        if trace:
            out.watches = [self._light(light) for light in self.program.lights]
        return out

    def _load(self, close_t: int) -> None:
        """새 봉을 이력에 넣는다."""
        self._time = close_t
        day = (close_t + _KST) // 86_400
        if day != self._day:
            self._day = day
            for symbol, tape in self._tapes.items():
                tape.new_day(self._basis(symbol))
        for symbol, bar in self._bars.items():
            self._tapes[symbol].push(bar, close_t, self._basis(symbol))

    def _basis(self, symbol: str) -> Basis:
        ctx, reads_limits = self._ctx, self._tapes[symbol].reads_limits
        return Basis(ctx.prev_close(symbol), ctx.reference_price(symbol),
                     ctx.price_limits(symbol) if reads_limits else None)

    def _run(self, at: int, end: int) -> None:
        code = self._code
        try:
            while at < end:
                do, arg = code[at]
                at = do(arg) or at + 1
        except RunError as e:
            if e.at < 0:  # 종목마다 되풀이하는 명령의 안쪽에서 이미 적었으면 그 자리가 더 정확하다
                e.at = at
            raise

    # ---- 명령 ----------------------------------------------------------------
    # 다음에 실행할 자리를 돌려준다. None 이면 바로 다음 명령이다.

    def _operations(self) -> dict[str, Callable]:
        table = {op.upper(): self._binary(f) for op, f in OPERATIONS.items()}
        table |= {op.upper(): self._unary(OPERATIONS[op]) for op in ("neg", "abs", "tick_size", "not")}
        table |= {op.upper(): self._update for op in (*WINDOWS, "lag")}
        table |= {op.upper(): self._update_cross for op in CROSSES}
        return table | {
            "CONST": self._push, "LOAD": self._load_slot, "STORE": self._store, "NEED": self._need, "POP": self._pop,
            "FIELD": self._field, "TEXT": self._text, "INDEX": self._index, "BETWEEN_TIME": self._between_time,
            "HOLDING": self._holding, "POSITION": self._position,
            "AND": self._and, "OR": self._or, "JUMP_IF_FALSE": self._jump_if_false, "JUMP_IF_TRUE": self._jump_if_true,
            "IF_NEW": self._if_new, "WITHIN": self._update_within, "STATE": self._state, "AGO": self._ago,
            "STOCK": self._stock, "STOCKS": self._stocks, "EACH": self._each, "WHERE": self._where, "TOP": self._top,
            "COUNT": self._count,
            "SKIP_UNLESS_TRUE": self._skip_unless_true, "BUY": self._order, "SELL": self._order,
            "SIGNAL": self._signal, "ALERT": self._alert, "PLOT": self._plot, "HIGHLIGHT": self._paint,
            "MARK": self._paint,
        }

    def _push(self, value) -> None:
        self._stack.append(value)

    def _pop(self, _) -> None:
        self._stack.pop()

    def _unary(self, f: Callable) -> Callable:
        stack = self._stack

        def run(_) -> None:
            if stack[-1] is not None:
                stack[-1] = f(stack[-1])
        return run

    def _binary(self, f: Callable) -> Callable:
        stack = self._stack

        def run(_) -> None:
            b, a = stack.pop(), stack[-1]
            stack[-1] = None if a is None or b is None else f(a, b)
        return run

    def _and(self, _) -> None:
        b, a = self._stack.pop(), self._stack[-1]  # a 가 거짓이면 여기까지 오지 않는다
        self._stack[-1] = False if b is False else None if a is None else b

    def _or(self, _) -> None:
        b, a = self._stack.pop(), self._stack[-1]
        self._stack[-1] = True if b is True else None if a is None else b

    def _jump_if_false(self, end: int) -> int | None:
        return end if self._stack[-1] is False else None

    def _jump_if_true(self, end: int) -> int | None:
        return end if self._stack[-1] is True else None

    # ---- 칸 -----------------------------------------------------------------

    def _load_slot(self, slot: int) -> None:
        self._stack.append(self._locals[slot])

    def _store(self, slot: int) -> None:
        self._locals[slot] = self._stack.pop()

    def _need(self, arg) -> int | None:
        end, slot = arg
        return None if self._locals[slot] is _EMPTY else end

    # ---- 값 읽기 --------------------------------------------------------------

    def _field(self, arg) -> None:
        symbol, name, lag = arg
        value = self._tapes[symbol or self._member].read(name, lag)
        if value is not None and value > HIGH:
            raise RunError("값이 너무 커서 계산할 수 없어요.")
        self._stack.append(value)

    def _text(self, arg) -> None:
        symbol, name = arg
        symbol = symbol or self._member
        self._stack.append(symbol if name == "ticker" else "KRX" if name == "exchange"
                           else self.program.markets.get(symbol))

    def _index(self, market) -> None:
        self._stack.append(self._ctx.index_change_micro(market))

    def _holding(self, symbol) -> None:
        position = self._ctx.position(symbol or self._member)
        self._stack.append(position is not None and (position.quantity > 0 or position.pending))

    def _position(self, arg) -> None:
        symbol, name = arg
        symbol = symbol or self._member
        position = self._ctx.position(symbol)
        quantity = position.quantity if position else 0
        if name == "quantity":
            value = quantity * MICRO
        elif not quantity:
            value = None
        elif name == "avg_price":
            value = position.avg_price_micro
        elif name == "held":
            value = divided(max(self._time - position.opened_at, 0) * MICRO, 60)
        else:
            close, average = self._tapes[symbol].now["close"], position.avg_price_micro
            value = divided((close - average) * MICRO, average) if close is not None and average > 0 else None
        self._stack.append(value)

    def _between_time(self, arg) -> None:
        minute = (self._time + _KST) % 86_400 / 60
        self._stack.append(arg[0] <= minute <= arg[1])

    # ---- 지표 ----------------------------------------------------------------

    def _memory(self, arg):
        at, each = arg
        return self._memories[at][self._member] if each else self._memories[at]

    def _update(self, arg) -> None:
        memory = self._memory(arg)
        memory.update(self._stack.pop())
        self._touched.append(memory)

    def _update_cross(self, arg) -> None:
        memory = self._memory(arg)
        b, a = self._stack.pop(), self._stack.pop()
        memory.update(a, b)
        self._touched.append(memory)

    def _update_within(self, arg) -> None:
        memory = self._memory(arg)
        memory.update(self._stack.pop(), self._time)
        self._touched.append(memory)

    def _state(self, arg) -> None:
        self._stack.append(self._memory(arg).now)

    def _ago(self, arg) -> None:
        self._stack.append(self._memory(arg).at(self._time))

    def _if_new(self, arg) -> int | None:
        """새 봉이 있을 때만 이어 간다. every 면 모든 종목에 있어야 한다."""
        end, symbols, every = arg
        bars, member = self._bars, self._member
        return None if (all if every else any)((s or member) in bars for s in symbols) else end

    # ---- 종목 묶음 -------------------------------------------------------------

    def _usable(self, symbol: str, since: int, traded: bool) -> bool:
        """오늘 묶음에 드는 종목인지. since 는 관계가 알려진 날이다."""
        return since <= self._day and (not traded or symbol in self._active)

    def _stock(self, symbol: str) -> None:
        self._stack.append((symbol,))

    def _stocks(self, members) -> None:
        self._stack.append([m[0] for m in members if self._usable(*m)])

    def _for_member(self, symbol: str, start: int, end: int, own: tuple[int, ...]) -> None:
        """종목 하나를 놓고 start 부터 end 까지 실행한다."""
        outer, self._member = self._member, symbol
        for slot in own:
            self._locals[slot] = _EMPTY
        try:
            self._run(start, end)
        finally:
            self._member = outer

    def _each(self, arg) -> int:
        """묶음의 종목마다 지표를 갱신한다. 아직 묶음에 들지 않는 종목도 갱신해 두어야 드는 날 바로 쓸 수 있다."""
        end, start, own, (members, others) = arg
        everyone = any(s in self._bars for s in others)
        for member in members:
            if everyone or member[0] in self._bars:
                touched, depth = len(self._touched), len(self._stack)
                try:
                    self._for_member(member[0], start, end, own)
                except RunError:
                    if self._usable(*member):
                        raise
                    for memory in self._touched[touched:]:  # 묶음에 없는 종목 때문에 이 봉을 버리지는 않는다
                        memory.cancel()
                    del self._touched[touched:], self._stack[depth:]
        return end

    def _fresh(self, start: int, end: int, own: tuple[int, ...]) -> Iterator[tuple[str, Any]]:
        """묶음의 종목마다 (종목, 계산한 값). 이번에 새 봉이 없는 종목은 살 수 없으므로 고르지 않는다."""
        for symbol in self._stack.pop():
            if symbol in self._bars:
                self._for_member(symbol, start, end, own)
                yield symbol, self._stack.pop()

    def _where(self, arg) -> int:
        """조건이 참인 종목만 남긴다."""
        end, start, own, _ = arg
        self._stack.append([symbol for symbol, value in self._fresh(start, end, own) if value is True])
        return end

    def _top(self, arg) -> int:
        """값이 큰 순서로 count 종목. 같으면 종목코드 순서이고, 값없음인 종목은 순서를 매길 수 없어 뺀다."""
        end, start, own, count = arg
        ranked = sorted((-value, symbol) for symbol, value in self._fresh(start, end, own) if value is not None)
        self._stack.append([symbol for _, symbol in ranked[:count]])
        return end

    def _count(self, _) -> None:
        self._stack[-1] = len(self._stack[-1]) * MICRO

    # ---- 문장 ----------------------------------------------------------------

    def _skip_unless_true(self, arg) -> int | None:
        """if. 건너뛴 블록의 선은 끊고, 알림은 조건이 거짓이 된 것으로 본다."""
        end, plots, alerts = arg
        value = self._stack.pop()
        if value is True:
            return None
        for at in plots:
            self._draw(at, None)
        if value is False:
            self._alerts |= dict.fromkeys(alerts, False)
        return end

    def _draw(self, at: int, value: float | bool | None) -> None:
        """그림은 그 종목에 새 봉이 있을 때만 그린다."""
        plot = self.program.plots[at]
        if plot.symbols[0] in self._bars:
            self._out.drawings.append(Drawing(plot.id, plot.symbols[0], value))

    def _plot(self, arg) -> None:
        value = self._stack.pop()
        self._draw(arg[0], None if value is None else value / MICRO)

    def _paint(self, arg) -> None:
        if self._stack.pop() is True:
            self._draw(arg[0], True)

    def _is_new(self, symbols: tuple[str, ...]) -> bool:
        """식이 읽는 종목 가운데 새 봉이 생긴 것이 있는지. 종목을 읽지 않는 식은 언제나 새로 본다."""
        return not symbols or any(s in self._bars for s in symbols)

    def _signal(self, arg) -> None:
        at, symbols = arg
        if self._stack.pop() is True and self._is_new(symbols):
            plot = self.program.plots[at]
            self._out.drawings.append(Drawing(plot.id, plot.symbols[0], True))

    def _alert(self, arg) -> None:
        """거짓이던 조건이 참이 될 때만 알린다. 값없음은 상태를 바꾸지 않는다."""
        at, symbols = arg
        value = self._stack.pop()
        if value is None or not self._is_new(symbols):
            return
        if value and self._was_true.get(at) is False:
            plot = self.program.plots[at]
            self._out.drawings.append(Drawing(plot.id, plot.symbols[0], True))
            self._out.alerts.append((plot.id, plot.name))
        self._alerts[at] = value

    def _order(self, at: int) -> None:
        """이번에 새 봉이 생긴 종목에만 주문을 낸다."""
        order = self.program.orders[at]
        for symbol in self._stack.pop():
            if bar := self._bars.get(symbol):
                self._out.intents.append(Intent(
                    order.side, symbol, bar.close, order.max_slip_micro, order.id, order.line,
                    order.quantity, order.amount, order.fraction_micro, order.if_unfilled))

    # ---- 신호등 ---------------------------------------------------------------

    def states(self) -> dict[str, bool | None]:
        """마지막에 넣은 봉에서 신호등마다 켜졌는지. 글을 만들지 않으므로, 켜진 횟수만 셀 때는 trace 보다 이것이 훨씬 빠르다."""
        return {light.spec.id: self._light(light, words=False).state for light in self.program.lights}

    def _light(self, light: Light, words: bool = True) -> WatchValue:
        id_ = light.spec.id
        if light.group is None:
            return WatchValue(id_, *self._judge(light, light.symbols, words=words))
        try:
            self._run(*light.group)
        except RunError:  # 건너뛴 if 안의 묶음은 문장에서 계산한 적이 없어서, 여기에서 처음 틀릴 수 있다
            self._stack.clear()
            return WatchValue(id_, None, watch.NO_ANSWER)
        symbols = self._stack.pop()
        members = {s: self._judge(light, (s,), s, words) if s in self._bars else (False, watch.NO_BAR) for s in symbols}
        states = [state for state, _ in members.values()]
        state = True in states or (None if states and all(s is None for s in states) else False)
        return WatchValue(id_, state, f"{len(symbols)}종목 중 {states.count(True)}종목", members)

    def _judge(self, light: Light, symbols: tuple[str, ...], member: str = "",
               words: bool = True) -> tuple[bool | None, str]:
        """(지금 상태, 까닭을 보여 주는 짧은 글). words 를 끄면 글을 비워 둔다."""
        stack = self._stack
        try:
            self._for_member(member, light.start, light.end if words else light.reads, light.own)
        except RunError as e:  # 맨 아래에 쌓은 상태까지는 계산했고, 글에 쓸 값만 계산하지 못했을 때가 있다
            state = stack[0] if e.at >= light.reads else None
            stack.clear()
            return state, watch.NO_ANSWER
        state, *values = stack
        stack.clear()
        if not words:
            return state, ""
        since = None
        if light.form == "within":
            memory = self._memories[light.memory]
            since = (memory[member] if member and isinstance(memory, dict) else memory).true_at
        seen = min((self._tapes[s].count for s in symbols), default=light.warmup)
        return state, watch.text(light, state, values, seen, self._time, since)
