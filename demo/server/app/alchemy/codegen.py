"""검사를 마친 계획(Plan)을 VM 의 명령으로 바꾼다.

- 지표(sma, crosses_above, within …)는 앞부분에서 봉마다 한 번 갱신하고, 문장은 그 결과만 읽는다.
- 이름을 붙여 여러 번 쓰는 값은 한 봉에 한 번만 계산해 칸(slot)에 담아 둔다. and 의 오른쪽처럼 건너뛸 수 있는 자리에서 처음
  계산한 값은 다른 자리에서 아직 없을 수 있다. 그런 값은 NEED 로 칸을 확인하고, 비어 있을 때만 계산한다.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date

from ..contracts import MarketName
from .bytecode import Instruction, Light, Memory, OrderSpec, Program
from .charts import plot_spec
from .fixed import OPERATIONS
from .report import TooLarge
from .values import (
    CROSSES, STATEFUL, Bind, Branch, Draw, Exit, Order, Plan, Step, Value, base_list, every_step, possible_symbols,
    values_of,
)
from .watch import Watch

MAX_CODE = 100_000
_EPOCH = date(1970, 1, 1)
# 앞의 값을 이어받는 지표에는 처음 값의 흔적이 남는다. 봉 수의 이만큼이 지나면 e^-12 (0.0006%)만 남아 무시할 수 있다
_FADES = {"ema": 6, "rsi": 12}
# 읽기만 하면 되는 값. 다시 읽어도 되고 실행 오류가 나지 않는다
_READS = STATEFUL | {"const", "field", "text", "index", "market", "position", "holding", "between_time", "stock",
                     "stocks"}


def generate(plan: Plan, watches: Sequence[Watch], source: str, markets: dict[str, MarketName]) -> Program:
    """실행할 프로그램. 신호등은 문장을 모두 계산한 뒤에 따로 실행하는 코드로 붙인다."""
    steps = list(every_step(plan.steps))
    gen = _Codegen(plan, plan.traded)
    body = gen.run()
    end = len(gen.code)
    lights = tuple(gen.light(w) for w in watches)
    return Program(
        name=plan.name, source=source, interval=plan.interval, symbols=plan.symbols, trade_symbols=plan.traded,
        since=plan.since, uses_index=plan.uses_index,
        warmup_bars=_settled([v for step in steps for v in values_of(step)]),
        exits=tuple(step.rule for step in steps if isinstance(step, Exit)), guards=plan.guards,
        watches=tuple(w.spec for w in watches), plots=tuple(plot_spec(draw, plan.symbols[0]) for draw in gen.draws),
        code=tuple(gen.code), body=body, end=end, slots=len(gen.slots), memories=tuple(gen.memories),
        orders=tuple(gen.orders), lights=lights, fields=gen.fields, markets=markets,
    )


def _settled(values: list[Value]) -> int:
    """이 값들이 언제부터 봉을 넣었는지와 상관없어지기까지 필요한 봉 수."""
    known: dict[Value, int] = {}

    def bars(value: Value) -> int:
        if value not in known:
            own = value.warmup - max((a.warmup for a in value.args), default=0)
            if value.op in _FADES:
                own = _FADES[value.op] * value.data
            known[value] = max(map(bars, value.args), default=0) + own
        return known[value]

    return max(map(bars, values), default=0)


@dataclass(slots=True, eq=False)
class _Each:
    """묶음의 종목마다 따로 갱신할 지표들."""

    stocks: Value
    values: list[Value] = field(default_factory=list)


class _Codegen:
    def __init__(self, plan: Plan, traded: tuple[str, ...]):
        self.code: list[Instruction] = []
        self.memories: list[Memory] = []
        self.orders: list[OrderSpec] = []
        self.fields: dict[str, dict[str, int]] = {s: {} for s in plan.symbols}
        self.draws = [s for s in every_step(plan.steps) if isinstance(s, Draw)]
        self.slots: dict[Value, int] = {}  # 여러 번 쓰는 값 → 칸
        self._place = {draw: i for i, draw in enumerate(self.draws)}  # 그림 → Program.plots 의 번호
        self._plan = plan
        self._traded = frozenset(traded)
        self._memory: dict[Value, int] = {}  # 지표 → 기억의 번호
        self._visited: set[Value] = set()
        self._ready: list[set[Value]] = [set()]  # 지금 자리에서 이미 칸에 들어 있는 값. 건너뛸 수 있는 자리마다 하나씩 쌓는다
        self._stored: set[Value] = set()  # 어디에선가 한 번이라도 칸에 담은 값
        self._groups: list[Value] = []  # where 와 by 안이면 살펴보는 묶음
        self._own: list[set[int]] = []  # 그 안에서만 쓰는 칸. 종목이 바뀔 때마다 비운다
        self._line = 0

    def run(self) -> int:
        """모든 명령을 만들고, 문장을 계산하는 부분이 시작하는 자리를 돌려준다."""
        order = self._collect()
        needed = _needed(order)
        always = set(self._plan.steps)  # if 안의 문장은 조건이 거짓이면 계산하지 않는다
        for item in order:
            if isinstance(item, _Each):
                self._update_each(item)
            elif isinstance(item, Value):
                self._update(item, item.symbols)
            elif item in always and item.value in needed and item.value in self.slots:  # 지표의 입력으로 쓰는 이름
                self._line = item.node.span.line
                self._store(item.value)
        body = len(self.code)
        for step in self._plan.steps:
            self._statement(step)
        return body

    # ---- 지표 모으기 -----------------------------------------------------------

    def _collect(self) -> list[Value | _Each | Bind]:
        """지표를 갱신할 순서. 어떤 지표의 안에 든 지표가 먼저 온다."""
        order: list[Value | _Each | Bind] = []
        for step in every_step(self._plan.steps):
            for value in values_of(step):
                self._visit(value, order, None)
            if isinstance(step, Bind):
                order.append(step)
        return order

    def _visit(self, value: Value, order: list[Value | _Each | Bind], each: _Each | None) -> None:
        """식에 든 지표를 찾고, 두 번 이상 나오는 값에 칸을 준다. each 는 지금 살펴보는 묶음이다."""
        if value in self._visited:
            if value.const is None and value.op not in _READS:
                self.slots.setdefault(value, len(self.slots))
            return
        self._visited.add(value)
        if value.op in ("where", "top"):
            self._visit(value.args[0], order, each)
            inner = _Each(value)
            self._visit(value.args[1], order, inner)
            if inner.values:
                order.append(inner)
            return
        for arg in value.args:
            self._visit(arg, order, each)
        if value.op in STATEFUL:
            self._memory[value] = len(self.memories)
            self.memories.append(Memory(value.op, value.data or 0,
                                        possible_symbols(each.stocks) if value.member else ()))
            (each.values if value.member else order).append(value)

    # ---- 지표 갱신 -------------------------------------------------------------

    def _update_each(self, each: _Each) -> None:
        """새 봉이 생긴 종목마다 갱신한다. 다른 종목도 읽는 지표가 있으면 그 종목(others)에만 새 봉이 있어도 모두 살펴본다."""
        self._line = each.stocks.span.line
        members = tuple(self._member(*m) for m in base_list(each.stocks).members)
        others = tuple(dict.fromkeys(s for v in each.values if v.op not in CROSSES for s in v.symbols))
        with self._block("EACH", each.stocks, (members, others)):
            for value in each.values:
                self._update(value, (None, *value.symbols) if others or value.symbols else ())

    def _update(self, value: Value, reads: tuple[str | None, ...]) -> None:
        """reads 에 새 봉이 생긴 시각에만 이번 값을 넣는다. 교차는 견주는 종목 모두에 새 봉이 있어야 본다."""
        self._line = value.span.line
        guard = self._add("IF_NEW") if reads else None
        with self._region():
            for arg in value.args:
                self._push(arg)
            self._add(value.op.upper(), (self._memory[value], value.member))
        if guard is not None:
            self._land(guard, reads, value.op in CROSSES)

    # ---- 문장 ----------------------------------------------------------------

    def _statement(self, step: Step) -> None:
        self._line = step.node.span.line
        match step:
            case Bind(value=value):
                if value in self.slots:
                    self._store(value)
                elif value.const is None and value.op not in _READS:  # 아무도 읽지 않는 이름도 계산은 한다. 0 으로 나누면 오류다
                    self._push(value)
                    self._add("POP")
            case Draw(kind="hline") | Exit():
                pass  # 가로선은 변하지 않고, 청산은 엔진이 체결마다 본다
            case Draw():
                self._push(step.value)
                self._add(step.kind.upper(), (self._place[step], step.value.symbols))
            case Order():
                self._push(step.target)
                self._add(step.side.upper(), len(self.orders))
                self.orders.append(OrderSpec(step.id, step.side, step.node.span.line, step.max_slip_micro,
                                             step.if_unfilled, step.quantity, step.amount, step.fraction_micro))
            case Branch():
                self._branch(step)

    def _branch(self, step: Branch) -> None:
        self._push(step.condition)
        jump = self._add("SKIP_UNLESS_TRUE")
        with self._region():
            for inner in step.body:
                self._statement(inner)
        skipped = [(d.kind, self._place[d]) for d in every_step(step.body) if isinstance(d, Draw)]
        self._land(jump, tuple(i for kind, i in skipped if kind == "plot"),
                   tuple(i for kind, i in skipped if kind == "alert"))

    # ---- 신호등 ---------------------------------------------------------------

    def light(self, watch: Watch) -> Light:
        """상태를 쌓는 명령과, 글에 쓸 값들을 쌓는 명령."""
        group = None
        if watch.group:
            begin = len(self.code)
            self._push(watch.group)
            group = begin, len(self.code)
        self._groups.append(watch.group)
        self._own.append(set())
        start = len(self.code)
        value = watch.value
        with self._region():
            self._push(value)
            reads = len(self.code)
            for read in watch.reads:
                self._push(read)
        self._groups.pop()
        return Light(
            spec=watch.spec, form=watch.form, label=watch.label, missing=watch.missing,
            types=tuple(v.type for v in watch.reads), symbols=value.symbols, warmup=value.warmup,
            start=start, reads=reads, end=len(self.code), own=tuple(sorted(self._own.pop())), group=group,
            memory=self._memory[watch.timer] if watch.timer else 0,
        )

    # ---- 값 -----------------------------------------------------------------

    def _push(self, value: Value) -> None:
        """값을 계산해 스택에 쌓는 명령."""
        if value in self.slots:
            self._store(value)
            self._add("LOAD", self.slots[value])
        else:
            self._compute(value)

    def _compute(self, value: Value) -> None:
        outer = self._line
        if value.op not in ("stock", "stocks"):  # 이름을 붙인 식은 이름을 읽은 줄이 아니라 식이 적힌 줄로 본다
            self._line = value.span.line
        self._instructions(value)
        self._line = outer

    def _instructions(self, value: Value) -> None:
        if value.const is not None:
            self._add("CONST", value.const)
        elif value.op in STATEFUL:
            self._add("AGO" if value.op == "within" else "STATE", (self._memory[value], value.member))
        elif value.op in ("and", "or"):
            self._logic(value)
        elif value.op in OPERATIONS:
            for arg in value.args:
                self._push(arg)
            self._add(value.op.upper())
        else:
            self._read(value)

    def _store(self, value: Value) -> None:
        """값이 칸에 들어 있게 한다. 이미 들어 있는 자리면 아무 명령도 만들지 않는다."""
        if any(value in ready for ready in self._ready):
            return
        slot = self.slots[value]
        check = self._add("NEED") if value in self._stored else None
        self._compute(value)
        self._add("STORE", slot)
        if check is not None:
            self._land(check, slot)
        if value.member:
            self._own[-1].add(slot)
        self._ready[-1].add(value)
        self._stored.add(value)

    def _logic(self, value: Value) -> None:
        """왼쪽만 보고 답이 정해지면 오른쪽은 계산하지 않는다."""
        first, *rest = value.args
        self._push(first)
        jumps = []
        with self._region():
            for arg in rest:
                jumps.append(self._add("JUMP_IF_FALSE" if value.op == "and" else "JUMP_IF_TRUE"))
                self._push(arg)
                self._add(value.op.upper())
        for jump in jumps:
            self._land(jump)

    def _read(self, value: Value) -> None:
        match value.op:
            case "field":
                self._need_field(*value.data)
                self._add("FIELD", value.data)
            case "position":
                symbol, name = value.data
                if name == "return_pct":
                    self._need_field(symbol, "close", 0)
                self._add("POSITION", value.data)
            case "text" | "index" | "holding" | "between_time" | "stock":
                self._add(value.op.upper(), value.data)
            case "stocks":
                self._add("STOCKS", tuple(self._member(*m) for m in value.data.members))
            case "count":
                self._push(value.args[0])
                self._add("COUNT")
            case "where" | "top":
                self._push(value.args[0])
                with self._block(value.op.upper(), value, value.data):
                    self._push(value.args[1])

    def _member(self, symbol: str, since: date | None) -> tuple[str, int, bool]:
        """(종목, 관계가 알려진 날, 살 수 있는 종목인지). 엔진이 active 로 이미 거르는 날짜는 다시 보지 않는다."""
        traded = symbol in self._traded
        if since is None or traded and since == self._plan.since.get(symbol):
            return symbol, 0, traded
        return symbol, (since - _EPOCH).days, traded

    def _need_field(self, symbol: str | None, name: str, lag: int) -> None:
        for s in possible_symbols(self._groups[-1]) if symbol is None else (symbol,):
            self.fields[s][name] = max(lag, self.fields[s].get(name, 0))

    # ---- 명령 ----------------------------------------------------------------

    def _add(self, op: str, arg: object = None) -> int:
        if len(self.code) >= MAX_CODE:
            raise TooLarge("계산할 것이 너무 많아요.")
        self.code.append(Instruction(op, arg, self._line))
        return len(self.code) - 1

    def _land(self, jump: int, *rest: object) -> None:
        """jump 의 명령이 지금 자리로 뛰게 한다."""
        old = self.code[jump]
        self.code[jump] = Instruction(old.op, (len(self.code), *rest) if rest else len(self.code), old.line)

    @contextmanager
    def _region(self) -> Iterator[None]:
        """건너뛸 수 있는 자리. 여기서 칸에 담은 값은 밖에서는 없을 수도 있다."""
        self._ready.append(set())
        yield
        self._ready.pop()

    @contextmanager
    def _block(self, op: str, stocks: Value, data: object) -> Iterator[None]:
        """묶음의 종목마다 되풀이하는 자리. arg 는 (끝, 시작, 종목마다 비울 칸, data)."""
        jump = self._add(op)
        self._groups.append(stocks)
        self._own.append(set())
        with self._region():
            yield
        self._groups.pop()
        self._land(jump, jump + 1, tuple(sorted(self._own.pop())), data)


def _needed(order: list[Value | _Each | Bind]) -> set[Value]:
    """지표에 넣을 값을 만드는 데 드는 모든 값. 이름이 겹겹이 이어질 수 있어서 되부르지 않고 센다."""
    stateful = [v for item in order if not isinstance(item, Bind)
                for v in (item.values if isinstance(item, _Each) else [item])]
    waiting = [arg for v in stateful for arg in v.args]
    needed: set[Value] = set()
    while waiting:
        value = waiting.pop()
        if value not in needed:
            needed.add(value)
            if value.op not in STATEFUL:  # 다른 지표는 이미 갱신한 결과만 읽는다
                waiting.extend(value.args)
    return needed
