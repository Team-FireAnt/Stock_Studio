"""식의 이름을 풀고 타입을 검사한다(v0 명세 3장과 4장, 데모 문법 3~5장).

이름, 지난 봉, fn 은 여기에서 본다. 연산은 operators, 내장 함수는 functions, 종목과 묶음은 stocks 가 맡고, arguments 는 부를 때 넣은
값을 인자에 맞추고, guesses 는 잘못 적은 이름의 뜻을 짐작한다. 이 파일들의 함수는 첫 인자로 여기의 Expressions 를 받는다.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from ..contracts import MICRO, CompileEnv, Fix, Span, TextEdit
from . import arguments, functions, guesses, operators, stocks
from .fixed import OPERATIONS, RunError
from .korean import josa, named
from .nodes import (
    Attribute, Binary, Broken, Call, Expr, Function, Group, Index, ListOf, Literal, Logic, Name, Node, Unary, Where,
    walk,
)
from .report import Reporter, change, replace
from .source import show
from .units import (
    BOOL, DURATION, KRW, LABELS, MARKET, MEASURED, NUMBER, POSITION, QUANTITY, RATIO, STOCK, STOCKS, STRING,
    THEME, UNKNOWN,
)
from .values import Value
from .words import ACTIONS, FIELDS, FUNCTIONS, MARKETS, RESERVED

MAX_BARS = 65_535  # 창 크기와 이력. v0 의 바이트코드가 u16 에 담는 범위
MAX_CELLS = 500_000  # 지표들이 기억하는 값의 수를 모두 더한 것
MAX_NODES = 20_000  # fn 을 펼친 뒤의 식의 크기. 두 번씩 부르는 fn 을 겹치면 짧은 코드도 끝없이 커진다
MAX_DEPTH = 120  # 식이 식 안에 든 깊이. fn 을 부른 깊이까지 더한다

_KINDS = {"number": NUMBER, "krw": KRW, "shares": QUANTITY, "ratio": RATIO, "minutes": DURATION, "string": STRING,
          "bool": BOOL}


@dataclass(slots=True)
class Binding:
    """이름 하나가 가리키는 것. 정의가 틀렸으면 value 의 타입이 UNKNOWN 이다."""

    value: Value
    span: Span
    signal: bool = False


class Expressions:
    def __init__(self, env: CompileEnv, report: Reporter, declares_stock: bool):
        self.env = env
        self.report = report
        self.declares_stock = declares_stock
        self.scopes: list[dict[str, Binding]] = [{}]
        self.later: list[dict[str, Span]] = [{}]  # 지금 블록에서 정하는 이름들. 정하기 전에 읽으면 그 자리를 알려 준다
        self.closed: dict[str, Span] = {}  # 이미 끝난 if 블록 안에서 정한 이름들
        self.functions: dict[str, Function] = {}
        self.broken_functions: set[str] = set()
        self.found: list[str] = []  # 코드에 나온 종목. 나온 순서다
        self.declared: set[str] = set()  # 그 가운데 stock("…") 으로 직접 적은 종목
        self.chart_missing = False  # 차트에 띄운 종목을 쓸 수 없다고 이미 알렸는지
        self.since: dict[str, date] = {}  # 관계로 찾은 종목이 처음 알려진 날
        self.uses_index = False
        self.in_chart = False  # 차트 문장의 인자를 읽는 중. 여기서만 신호 이름을 값으로 쓴다
        self.members = 0  # where 나 by 안이면 그 묶음의 종목 수
        self._calls: list[tuple[Call, Function]] = []  # 펼치고 있는 fn
        self._cells = 0
        self._nodes = 0  # 지금까지 검사한 식의 수
        self._depth = 0

    # ---- 오류 ---------------------------------------------------------------

    def error(self, code: str, where: Node | Span, message: str, hint: str = "", *, fixes: Sequence[Fix] = (),
              related: Sequence[tuple[str, Span]] = (), check: str = "") -> Value:
        """오류를 적고, 뒤에서 다시 나무라지 않을 값을 돌려준다."""
        span = where if isinstance(where, Span) else where.span
        bad = self.bad(Broken(span))
        if self._calls:  # fn 의 몸통은 멀쩡하고, 부른 쪽의 인자나 자리가 안 맞은 것이다
            call, function = self._calls[0]
            message = f"{josa(function.name, '을/를')} 이렇게 부르면 계산할 수 없어요. {message}"
            related, span, fixes = (("fn 안의 이 식", span),), call.span, ()
        self.report.error(code, span, message, hint, fixes=fixes, related=related, check=check)
        return bad

    def bad(self, node: Expr) -> Value:
        return Value("bad", UNKNOWN, node)

    def text(self, node: Node) -> str:
        """소스에 적힌 글자. 안내 문장에 넣는다."""
        return show(self.report.source.cut(node.span))

    def what(self, value: Value, node: Node) -> str:
        """"volume은 수량이에요." 처럼 무엇이 왔는지 알려 주는 말."""
        text = self.text(node)
        return f"{josa(text, '은/는') if len(text) <= 20 else '이 값은'} {josa(LABELS[value.type], '이에요/예요')}."

    # ---- 값 만들기 ------------------------------------------------------------

    def make(self, op: str, type_: str, node: Expr, args: tuple[Value, ...] = (), data: object = None, *,
             given: tuple[Value, ...] = (), symbols: tuple[str, ...] = (), member: bool = False, warmup: int = 0,
             cells: int = 0) -> Value:
        """값을 만들고 상수면 미리 계산한다. cells 는 지난 값을 몇 개 기억해야 하는지."""
        if any(a.type == UNKNOWN for a in args):
            return self.bad(node)
        for arg in args:
            symbols += tuple(s for s in arg.symbols if s not in symbols)
        member = member or op not in ("where", "top") and any(a.member for a in args)
        if cells:
            over = self._cells > MAX_CELLS
            self._cells += cells * (max(self.members, 1) if member else 1)
            if over:  # 처음 넘을 때 이미 알렸다
                return self.bad(node)
            if self._cells > MAX_CELLS:
                return self.error("E_WINDOW", node, f"지표가 기억할 값이 모두 {MAX_CELLS:,}개를 넘어요.", "봉 수나 지표를 줄이세요.")
        value = Value(op, type_, node, args, data, given, symbols=symbols, member=member,
                      warmup=max([warmup, *(a.warmup for a in args)]))
        if op in OPERATIONS and all(a.const is not None for a in args):
            try:
                value.const = OPERATIONS[op](*(a.const for a in args))
            except RunError as e:  # 0 으로 나누는 것은 앞에서 걸렀으므로 범위를 넘은 것이다
                return self.error("E_ARGUMENT", node, str(e), "숫자를 줄이세요.")
            value.whole = op in ("add", "sub", "mul", "neg") and all(a.whole for a in args)
        return value

    def check(self, node: Expr) -> Value:
        self._nodes += 1
        if self._nodes > MAX_NODES:  # 처음 넘을 때만 알리고, 그 뒤로는 더 펼치지 않는다
            if self._nodes > MAX_NODES + 1:
                return self.bad(node)
            return self.error("E_ARGUMENT", node, "식이 너무 커요.", "식을 줄이고, fn 안에서 fn을 겹쳐 부르는 곳을 줄이세요.")
        self._depth += 1
        try:
            if self._depth > MAX_DEPTH:
                return self.error("E_ARGUMENT", node, "식이 너무 깊어요.", "중간 결과에 이름을 붙여 여러 줄로 나누세요.")
            return self._check(node)
        finally:
            self._depth -= 1

    def _check(self, node: Expr) -> Value:
        match node:
            case Literal():
                return Value("const", _KINDS[node.kind], node, const=node.value,
                             whole=node.kind == "number" and node.whole)
            case Name():
                return self._name(node)
            case Attribute():
                return self._attribute(node)
            case Index():
                return self._history(node)
            case Call():
                return self._call(node)
            case Unary(operator="not"):
                return self.make("not", BOOL, node, (self.condition(node.operand, "not 뒤에는"),))
            case Unary():
                return operators.negative(self, node)
            case Binary():
                return operators.binary(self, node)
            case Logic():
                return self.make(node.operator, BOOL, node,
                                 tuple(self.condition(t, f"{node.operator} 양쪽에는") for t in node.terms))
            case Group():
                return self.check(node.inner)
            case ListOf():
                return stocks.listed_stocks(self, node)
            case Where():
                return stocks.where(self, node)
        return self.bad(node)

    def condition(self, node: Expr, place: str) -> Value:
        """조건이 와야 하는 자리. place 는 "if 뒤에는" 같은 말."""
        value = self.check(node)
        if value.type in (BOOL, UNKNOWN):
            return value
        hint = "close > open처럼 두 값을 비교하는 식을 쓰세요."
        if value.type in MEASURED:
            hint = "무엇과 비교할지 쓰세요. 예: volume > 1000shares"
        return self.error("E_TYPE", node, f"{place} 참과 거짓으로 나뉘는 조건이 와야 해요. {self.what(value, node)}", hint)

    # ---- 이름 ---------------------------------------------------------------

    def find(self, name: str) -> Binding | None:
        return next((scope[name] for scope in reversed(self.scopes) if name in scope), None)

    def never_defined(self, name: str) -> bool:
        """코드 어디에서도 정하지 않은, 사전에도 없는 이름인지."""
        return not (self.find(name) or name in FIELDS or name in MARKETS or name in ("stock", "market")
                    or any(name in later for later in self.later))

    def define(self, name: str, span: Span, value: Value, *, signal: bool = False) -> None:
        """이름을 정한다. 이미 있는 이름이면 오류다."""
        if old := self.find(name):
            self.error("E_NAME", span, f"{named(name, '은/는')} 이미 정한 이름이에요.", "한 번 정한 이름의 값은 바꿀 수 없어요. 다른 이름을 쓰세요.",
                       related=(("먼저 정한 자리", old.span),))
        elif name in RESERVED:
            self.error("E_NAME", span, f"{named(name, '은/는')} 이미 뜻이 정해진 이름이에요.", f"{RESERVED[name]} 다른 이름을 쓰세요.")
        else:
            self.scopes[-1][name] = Binding(value, span, signal)

    def _name(self, node: Name) -> Value:
        name = node.name
        if binding := self.find(name):
            if binding.signal and not self.in_chart and binding.value.type != UNKNOWN:
                return self._signal_in_expression(node, binding)
            return binding.value
        if name in FIELDS:
            return stocks.own_field(self, name, node)
        if name == "stock":
            return stocks.own_stock(self, node)
        if name in MARKETS:
            return self.make("index", MARKET, node, data=MARKETS[name])
        if name == "market":
            return self.make("market", MARKET, node)
        return guesses.unknown_name(self, node)

    def _signal_in_expression(self, node: Name, binding: Binding) -> Value:
        """신호 이름은 식에서 다시 쓸 수 없다(v0 명세 4장). 조건을 변수로 먼저 정하도록 고쳐 준다."""
        source = self.report.source
        word, name = binding.span.start - len("signal "), source.index(binding.span.start)
        fixes = []
        if source.text[source.index(word) : name] == "signal ":
            end = source.utf16(source.line_end(source.index(binding.value.span.end)))
            again = f"\n{source.indent(name)}signal {node.name}_signal = {node.name}"
            fixes = [Fix("변수로 먼저 정하기", (TextEdit(word, binding.span.start, ""), TextEdit(end, end, again)))]
        return self.error("E_NAME", node, f"{named(node.name, '은/는')} 내보내는 신호의 이름이라 식에서 다시 쓸 수 없어요.",
                          "조건에 먼저 이름을 붙이고, signal과 이 식에서 그 이름을 쓰세요.", fixes=fixes,
                          related=(("신호를 정한 자리", binding.span),))

    def _attribute(self, node: Attribute) -> Value:
        if isinstance(node.target, Name) and not self.find(node.target.name):
            if bad := guesses.unsupported_member(self, node, node.target.name):
                return bad
        target = self.check(node.target)
        if target.type == UNKNOWN:
            return self.bad(node)
        return stocks.attribute(self, node, target)

    def names_of(self, type_: str) -> list[str]:
        """지금 쓸 수 있는 이름 가운데 이 타입인 것."""
        return [n for scope in self.scopes for n, b in scope.items() if b.value.type == type_]

    # ---- 이력 ---------------------------------------------------------------

    def _history(self, node: Index) -> Value:
        series, offset = self.check(node.target), self.check(node.offset)
        if UNKNOWN in (series.type, offset.type):
            self.report.cannot_judge("future")
            return self.bad(node)
        if series.type == STOCKS:
            return self.error("E_TYPE", node, "종목 묶음에서 [ ]로 종목을 꺼낼 수는 없어요.", "top(묶음, 1, by=volume)처럼 고르세요.")
        if series.type in (STOCK, THEME, MARKET, POSITION):
            return self.error("E_TYPE", node, f"{josa(LABELS[series.type], '은/는')} 봉마다 달라지는 값이 아니에요.",
                              "[ ]는 close처럼 봉마다 달라지는 값 뒤에 붙이세요.")
        if series.const is not None:
            return self.error("E_HISTORY", node, "변하지 않는 값에는 지난 봉의 값이 없어요.", "[ ]는 close처럼 봉마다 달라지는 값 뒤에 붙이세요.")
        if offset.const is None:
            return self.error("E_HISTORY", node.offset, "몇 봉 전인지는 정해진 숫자로 써야 해요.",
                              "close[1]처럼 쓰세요. 봉마다 달라지는 값은 쓸 수 없어요.")
        if offset.type != NUMBER:
            return self.not_bars(node.offset, offset, "[ ] 안에는")
        if offset.const < 0:
            now = replace("[1]로 바꾸기", node.offset.span, "1")
            return self.error("E_HISTORY", node, "아직 오지 않은 봉은 읽을 수 없어요.", "바로 앞 봉은 [1]이에요. 앞날의 값은 백테스트에서도 볼 수 없어요.",
                              fixes=[now])
        bars = offset.const // MICRO
        if not offset.whole or bars > MAX_BARS:
            return self.error("E_HISTORY", node.offset, f"몇 봉 전인지는 0부터 {MAX_BARS:,}까지의 정수로 써야 해요.", "close[1]처럼 쓰세요.")
        return self._lagged(node, series, offset, bars)

    def _lagged(self, node: Index, series: Value, offset: Value, bars: int) -> Value:
        if bars == 0:
            return series
        if series.op == "field":
            symbol, name, before = series.data
            if before + bars <= MAX_BARS:
                return self.make("field", series.type, node, data=(symbol, name, before + bars),
                                 given=(*series.given, offset), symbols=series.symbols, member=series.member,
                                 warmup=series.warmup + bars, cells=bars)
        return self.make("lag", series.type, node, (series,), bars, given=(offset,), warmup=series.warmup + bars,
                         cells=bars)

    def not_bars(self, node: Expr, value: Value, place: str) -> Value:
        """봉이나 종목의 수를 쓸 자리에 단위가 있는 값이 왔다."""
        message = f"{place} 단위 없는 수가 와야 해요. {self.what(value, node)}"
        if value.type not in MEASURED:
            return self.error("E_TYPE", node, message, "20처럼 정수로 쓰세요.")
        fixes = []
        if isinstance(node, Literal) and value.const % MICRO == 0:
            fixes = [change(node.span, str(value.const // MICRO))]
        return self.error("E_UNIT", node, message, "봉은 20처럼 개수로 세요.", fixes=fixes)

    def bars(self, node: Expr, place: str) -> Value | None:
        """창 크기. 1 이상의 정수 상수가 아니면 오류를 적고 None."""
        value = self.check(node)
        if value.type == UNKNOWN:
            return None
        if value.const is None and value.type in MEASURED:
            self.error("E_WINDOW", node, "봉 수는 정해진 숫자로 써야 해요.", "20처럼 쓰세요. 봉마다 달라지는 값은 쓸 수 없어요.")
        elif value.type != NUMBER:
            self.not_bars(node, value, place)
        elif not value.whole or not MICRO <= value.const <= MAX_BARS * MICRO:
            self.error("E_WINDOW", node, f"봉 수는 1부터 {MAX_BARS:,}까지의 정수로 써야 해요.", "20처럼 쓰세요.")
        else:
            return value
        return None

    # ---- 부르기 --------------------------------------------------------------

    def _call(self, node: Call) -> Value:
        name = node.function
        if name in self.functions:
            return self._expand(node, self.functions[name])
        if name in self.broken_functions:
            return self.bad(node)
        if name in FUNCTIONS:
            found = arguments.match(self, node, FUNCTIONS[name], len(FUNCTIONS[name]))
            return self.bad(node) if found is None else functions.check(self, node, *found.values())
        if name in ACTIONS:
            return self.error("E_TYPE", node, f"{josa(name, '은/는')} 값을 내지 않는 문장이라 식에 넣을 수 없어요.", "한 줄에 따로 쓰세요.")
        return guesses.unknown_function(self, node, [*FUNCTIONS, *self.functions, "not"])

    # ---- fn -----------------------------------------------------------------

    def define_function(self, node: Function) -> None:
        name = node.name
        if name in self.functions or name in self.broken_functions:
            self.error("E_NAME", node.name_span, f"{named(name, '은/는')} 이미 만든 함수예요.", "다른 이름을 쓰세요.")
        elif name in FUNCTIONS or name in ACTIONS or name in RESERVED:
            self.error("E_NAME", node.name_span, f"{named(name, '은/는')} 이미 있는 이름이라 다시 만들 수 없어요.", "다른 이름을 쓰세요.")
        elif self._names_known(node):
            self.functions[name] = node
        else:
            self.broken_functions.add(name)

    def _names_known(self, node: Function) -> bool:
        """몸통에 나온 이름이 모두 있는지 본다. 타입은 부를 때 인자를 넣어 검사한다."""
        names = [p.name for p in node.parameters]
        for p in node.parameters:
            if names.count(p.name) > 1:
                self.error("E_NAME", p, f"{named(p.name, '을/를')} 두 번 썼어요.", "괄호 안의 이름을 서로 다르게 지으세요.")
                return False
        known, wrong = (*FUNCTIONS, *ACTIONS, *self.functions, *self.broken_functions), 0
        values = {*names, *FIELDS, *MARKETS, "stock", "market", "position"}
        for part in walk(node.body):
            if isinstance(part, Broken):
                wrong += 1
            elif isinstance(part, Call) and part.function == node.name:
                self.error("E_NAME", part, "fn은 자기 자신을 부를 수 없어요.", "부른 자리에 펼쳐 넣는 식이라 되풀이할 수 없어요.")
                wrong += 1
            elif isinstance(part, Call) and part.function not in known:
                guesses.unknown_function(self, part, known)
                wrong += 1
            elif isinstance(part, Name) and part.name not in values and not self.find(part.name):
                guesses.unknown_name(self, part)
                wrong += 1
        return not wrong

    def _expand(self, node: Call, function: Function) -> Value:
        """부른 자리에 몸통을 펼쳐 넣는다."""
        names = [p.name for p in function.parameters]
        found = arguments.match(self, node, names, len(names))
        if found is None:
            return self.bad(node)
        values = {n: self.check(a.value) for n, a in found.items()}
        if any(v.type == UNKNOWN for v in values.values()):
            return self.bad(node)
        outer = self.scopes
        self.scopes = [outer[0], {n: Binding(v, node.span) for n, v in values.items()}]  # 몸통은 on 블록 밖의 이름과 인자만 본다
        self._calls.append((node, function))
        try:
            return self.check(function.body)
        finally:
            self._calls.pop()
            self.scopes = outer
