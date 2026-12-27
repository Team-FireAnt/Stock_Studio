"""소스 하나를 검사해 실행 계획(Plan)을 만든다. 식은 expressions, 주문은 orders, 차트는 charts 가 본다.

문장은 적힌 순서대로 읽는다. 틀린 문장이 있어도 멈추지 않고 뒤의 문장까지 보아서, 오류를 한 번에 알려 준다.
"""
from __future__ import annotations

from ..contracts import MICRO, CompileEnv, Span
from . import stocks
from .charts import Charts
from .expressions import Expressions
from .guesses import closest, unknown_function
from .korean import josa, listed, money, named
from .nodes import (
    Action, Assign, BrokenStatement, Call, Expr, Function, Guard, Handler, If, Literal, Module, Signal, Statement, walk,
)
from .orders import Orders
from .phrases import Phrases
from .report import Reporter, change, replace
from .units import KRW, MARKET, STOCK, STOCKS, THEME, UNKNOWN, mismatch
from .values import Bind, Branch, Declared, Limit, Plan, Step, Value
from .words import ACTIONS, CHARTS, EXITS, FUNCTIONS, GUARDS, ORDERS

MAX_INTERVAL = 390  # 정규장은 390분이다


class Checker:
    def __init__(self, module: Module, env: CompileEnv, report: Reporter):
        self._module = module
        self._env = env
        self._report = report
        declares_stock = any(isinstance(n, Call) and n.function in ("stock", "theme") for n in walk(module))
        self._x = Expressions(env, report, declares_stock)
        self.phrases = Phrases(report.source, env.universe, None if declares_stock else env.symbol)
        self._plan = Plan(name=module.strategy.name.value if module.strategy else "")

    def run(self) -> Plan:
        plan, handler = self._plan, self._module.handler
        self._x.later = [_names(self._module.top)]
        for node in self._module.top:
            self._top(node)
        if handler:
            self._charts, self._orders = Charts(self._x, self.phrases), Orders(self._x, self._env.limits, plan.guards)
            plan.on = handler.interval.span
            plan.interval = self._interval(handler.interval)
            plan.steps = self._block(handler.body, inside=False)
            self._orders.finish(handler)
        plan.uses_index = self._x.uses_index
        plan.symbols = self._symbols(handler)
        plan.since = {s: d for s, d in self._x.since.items() if s not in self._x.declared}
        self._facts()
        return plan

    # ---- on 블록 밖 -------------------------------------------------------------

    def _top(self, node: Assign | Guard | Function | BrokenStatement) -> None:
        match node:
            case Assign():
                self._declare(node)
            case Guard():
                self._guard(node)
            case Function():
                self._x.define_function(node)
            case BrokenStatement():
                if node.defines:
                    self._x.broken_functions.add(node.defines)
                if node.calls == "guard":
                    self._report.cannot_judge("constitution")
                self._define_unknown(node)

    def _declare(self, node: Assign) -> None:
        x, value = self._x, self._x.check(node.value)
        if not (value.op in ("stock", "stocks") or value.type in (THEME, MARKET, UNKNOWN) or value.const is not None):
            what = "봉마다 달라지는 묶음은" if value.type == STOCKS else "봉마다 달라지는 값은"
            value = x.error("E_SYNTAX", node, f"{what} on 블록 안에서 정해야 해요.",
                            "이 줄을 on 블록 안으로 옮기세요. 밖에는 종목과 변하지 않는 값만 쓸 수 있어요.")
        binding = self._define(node, value)
        if binding and binding.type in (STOCK, STOCKS):
            self._plan.declared.append(Declared(node.name, binding, node))

    def _guard(self, node: Guard) -> None:
        x, name, value = self._x, node.name, self._x.check(node.value)
        limits = self._plan.limits
        if name not in GUARDS:
            meant = closest(x, name, GUARDS)
            x.error("E_NAME", node.name_span, f"{named(name, '이라는/라는')} 한도는 없어요.", f"쓸 수 있는 한도: {', '.join(GUARDS)}",
                    fixes=[change(node.name_span, meant)] if meant else [])
            self._report.cannot_judge("constitution")
        elif before := next((g for g in limits if g.name == name), None):
            x.error("E_NAME", node.name_span, f"{josa(name, '을/를')} 두 번 정했어요.", "하나를 지우세요.",
                    related=(("먼저 정한 자리", before.node.span),))
        elif value.type == UNKNOWN:
            self._report.cannot_judge("constitution")
        elif value.type != KRW:
            x.error(mismatch(value.type), node.value, f"{name}에는 금액이 와야 해요. {x.what(value, node.value)}",
                    "30000KRW처럼 쓰세요.")
            self._report.cannot_judge("constitution")
        elif not isinstance(node.value, Literal):
            x.error("E_SYNTAX", node.value, "한도는 계산식이 아니라 금액으로 바로 써야 해요.", "30000KRW처럼 쓰세요.")
        elif value.const < MICRO:
            x.error("E_ARGUMENT", node.value, "한도는 0보다 커야 해요.", "30000KRW처럼 쓰세요.")
        else:
            limits.append(Limit(name, value, node))
            most = getattr(self._env.limits, name)
            if value.const > most * MICRO:
                x.error("E_CONSTITUTION", node.value, f"{GUARDS[name]} 한도가 거래 헌법의 {money(most * MICRO)}보다 느슨해요.",
                        "전략의 한도는 거래 헌법과 같거나 더 엄격해야 해요.",
                        fixes=[replace(f"{money(most * MICRO)}으로 바꾸기", node.value.span, f"{most}KRW")])

    # ---- on 블록 --------------------------------------------------------------

    def _interval(self, node: Expr) -> int:
        """봉의 길이(분). 틀렸으면 오류를 적고 1분봉으로 보고 이어서 검사한다."""
        if isinstance(node, Literal):
            if MICRO <= node.value <= MAX_INTERVAL * MICRO:
                return node.value // MICRO
            self._x.error("E_ARGUMENT", node, f"봉의 길이는 1분부터 {MAX_INTERVAL}분까지만 쓸 수 있어요.", "on bar_close(1m)처럼 쓰세요.")
        return 1

    def _block(self, body: tuple[Statement, ...], inside: bool) -> tuple[Step, ...]:
        """블록 하나의 문장들. 블록 안에서 정한 이름은 블록 밖에서 쓸 수 없다."""
        x = self._x
        x.scopes.append({})
        x.later.append(_names(body))
        steps = [step for node in body if (step := self._statement(node, inside))]
        x.later.pop()
        closed = x.scopes.pop()
        x.closed |= {name: binding.span for name, binding in closed.items()}
        return tuple(steps)

    def _statement(self, node: Statement, inside: bool) -> Step | None:
        match node:
            case Assign():
                value = self._define(node, self._x.check(node.value))
                return Bind(node.name, value, node) if value else None
            case Signal():
                draw = self._charts.signal(node)
                self._define(node, draw.value if draw else self._x.bad(node.value), signal=True)
                return draw
            case If():
                condition = self._x.condition(node.condition, "if 뒤에는")
                body = self._block(node.body, inside=True)
                return None if condition.type == UNKNOWN else Branch(condition, body, node)
            case Action():
                return self._action(node, inside)
            case BrokenStatement():
                self._define_unknown(node)
                self._orders.unread.add(node.calls)
        return None

    def _action(self, node: Action, inside: bool) -> Step | None:
        name = node.call.function
        if name in ORDERS:
            return self._orders.order(node, inside)
        if name in EXITS:
            return self._orders.exit(node, inside)
        if name in CHARTS:
            return self._charts.statement(node)
        x = self._x
        if name in FUNCTIONS or name in x.functions:
            x.error("E_SYNTAX", node, "계산만 하고 결과를 쓰지 않는 줄이에요.", "이름 = 식처럼 이름을 붙이거나 signal로 내보내세요.")
        elif name not in x.broken_functions:
            known = [*ACTIONS, *FUNCTIONS, *x.functions]
            unknown_function(x, node.call, known)
            self._orders.unread.add(closest(x, name, known) or name)  # stoploss 라고 적었으면 손절이 없다고까지 하지 않는다
        return None

    # ---- 이름 ----------------------------------------------------------------

    def _define(self, node: Assign | Signal, value: Value, *, signal: bool = False) -> Value | None:
        """이름을 정하고, 그 이름이 가리키는 값을 돌려준다. 오류가 있으면 None."""
        x = self._x
        x.later[-1].pop(node.name, None)
        x.define(node.name, node.name_span, value, signal=signal)
        binding = x.scopes[-1].get(node.name)
        if binding is None or binding.span is not node.name_span or binding.value.type == UNKNOWN:
            return None
        self.phrases.names.setdefault(binding.value, node.name)
        return binding.value

    def _define_unknown(self, node: BrokenStatement) -> None:
        """읽지 못한 문장이 정하려던 이름. 뒤에서 이 이름을 읽어도 다시 나무라지 않는다."""
        if node.defines and not self._x.find(node.defines):
            self._x.later[-1].pop(node.defines, None)
            self._x.define(node.defines, node.span, self._x.bad(node))

    # ---- 마무리 ---------------------------------------------------------------

    def _symbols(self, handler: Handler | None) -> tuple[str, ...]:
        """봉이 필요한 종목. 종목을 정하지 않은 프로그램은 차트에 띄운 종목 하나다."""
        if self._x.declares_stock or self._x.found or handler is None:
            return tuple(self._x.found)
        stocks.chart_stock(self._x, handler.interval)
        return tuple(self._x.found)

    def _facts(self) -> None:
        """통과한 검사 옆에 보여 줄 말."""
        facts, universe = self._report.facts, self._env.universe
        facts["stock"] = listed([universe.name(s) for s in self._plan.symbols])
        limits = [f"{GUARDS[g.name]} {money(g.value.const)}까지" for g in self._plan.limits]
        facts["constitution"] = ", ".join(limits) or "거래 헌법을 그대로 지켜요."


def _names(body: tuple[Statement, ...]) -> dict[str, Span]:
    """이 블록이 정하는 이름과 정하는 자리."""
    return {n.name: n.name_span for n in reversed(body) if isinstance(n, Assign | Signal)}
