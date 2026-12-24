from dataclasses import dataclass
from fractions import Fraction
import json
import re

from .lexer import CompileError
from .parser import Parser


SCALE = 1_000_000
FIELDS = {
    **dict.fromkeys("open high low close prev_day_close reference_price day_open day_high day_low".split(), "price"),
    **dict.fromkeys("volume day_volume position.shares".split(), "quantity"),
    **dict.fromkeys("traded_value day_traded_value".split(), "money"),
    **dict.fromkeys("stock.ticker stock.exchange market.name".split(), "string"),
    **dict.fromkeys("bar_open_time bar_close_time".split(), "timestamp"),
    "change_from_prev_close_pct": "ratio",
    "position.return_pct": "ratio",
    "position.avg_entry_price": "price",
}
NUMERIC = {"number", "ratio", "price", "money", "quantity", "krw"}
WINDOWS = {"sma", "highest", "lowest"}
CROSSES = {"crosses_above", "crosses_below"}
RESERVED = set(FIELDS) | {"stock", "market", "position", "bar_close", "candle", "stop_loss",
                          "plot", "plot_marker", "buy", "sell"} | WINDOWS | CROSSES
OPS = {"+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "==": "EQ", "!=": "NE",
       ">": "GT", ">=": "GE", "<": "LT", "<=": "LE", "and": "AND", "or": "OR"}
COMPARISONS = {"==", "!=", ">", ">=", "<", "<="}


@dataclass(frozen=True)
class Value:
    index: int
    type: str
    series: bool = False
    fixed: int | None = None


def literal(token):
    if token.kind in {"true", "false"}:
        return "bool", token.kind
    if token.kind == "string":
        return "string", json.loads(token.text)
    raw, suffix = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(.*)", token.text).groups()
    number = Fraction(raw)
    if suffix in ("m", "shares") and "." in raw:
        raise CompileError(token, "E_LITERAL", "분과 주 수량은 정수여야 합니다.")
    if suffix in ("", "m", "shares", "%", "KRW"):
        kind = {"": "number", "m": "duration", "shares": "quantity", "%": "ratio", "KRW": "krw"}[suffix]
        if kind == "ratio":
            number /= 100
    else:
        multiplier = suffix.rstrip("원주")
        number *= {"": 1, "천": 1_000, "만": 10_000, "천만": 10_000_000, "억": 100_000_000}[multiplier]
        kind = "quantity" if suffix.endswith("주") else "krw"
        if kind == "quantity" and number.denominator != 1:
            raise CompileError(token, "E_LITERAL", "주 수량은 정수여야 합니다.")
    scaled = number * SCALE
    if scaled.denominator != 1 or not -(2**63) <= scaled < 2**63:
        raise CompileError(token, "E_LITERAL", "소수 6자리 또는 수치 범위를 초과했습니다.")
    return kind, int(scaled)


class Compiler:
    def __init__(self):
        self.nodes = []
        self.outputs = []
        self.bindings = {}
        self.names = set()
        self.guard = None

    def node(self, kind, series, opcode, *operands, fixed=None):
        result = Value(len(self.nodes), kind, series, fixed)
        self.nodes.append(" ".join(map(str, (opcode, *operands))))
        return result

    def expression(self, expr):
        token = expr.token
        if expr.op == "literal":
            kind, value = literal(token)
            if kind == "string":
                return self.node(kind, False, "TEXT", "x" + value.encode().hex())
            if kind == "bool":
                return self.node(kind, False, "FLAG", value)
            return self.node(kind, False, "NUM", value, fixed=value)
        if expr.op == "name":
            name = expr.args[0]
            if name in self.bindings:
                return self.bindings[name]
            if name in FIELDS:
                return self.node(FIELDS[name], True, "FIELD", name)
            raise CompileError(token, "E_NAME", f"정의되지 않은 변수: {name}")
        if expr.op == "history":
            value, offset = map(self.expression, expr.args)
            lag = self.integer(offset, token, 0, "E_HISTORY")
            if not value.series:
                raise CompileError(token, "E_HISTORY", "시계열만 이력을 참조할 수 있습니다.")
            return self.node(value.type, True, "LAG", value.index, lag)
        if expr.op == "call":
            return self.function(expr)
        if expr.op in {"neg", "not"}:
            value = self.expression(expr.args[0])
            if expr.op == "neg" and value.type in NUMERIC:
                return self.node(value.type, value.series, "NEG", value.index,
                                 fixed=None if value.fixed is None else -value.fixed)
            if expr.op == "not" and value.type == "bool":
                return self.node("bool", value.series, "NOT", value.index)
            raise CompileError(token, "E_TYPE", "단항 연산자의 인자 타입이 맞지 않습니다.")
        left, right = map(self.expression, expr.args)
        result = self.binary_type(expr.op, left.type, right.type, token)
        fixed = None
        if expr.op == "/" and right.fixed == 0:
            raise CompileError(token, "E_ZERO", "0으로 나눌 수 없습니다.")
        if left.fixed is not None and right.fixed is not None and expr.op in {"+", "-", "*"}:
            fixed = {"+": lambda: left.fixed + right.fixed, "-": lambda: left.fixed - right.fixed,
                     "*": lambda: round(Fraction(left.fixed * right.fixed, SCALE))}[expr.op]()
            if not -(2**63) <= fixed < 2**63:
                raise CompileError(token, "E_RANGE", "상수 연산의 범위를 초과했습니다.")
        return self.node(result, left.series or right.series, OPS[expr.op], left.index, right.index, fixed=fixed)

    @staticmethod
    def integer(value, token, minimum, code):
        if (value.type != "number" or value.fixed is None or value.fixed % SCALE
                or not minimum <= value.fixed // SCALE <= 65535):
            raise CompileError(token, code, f"{minimum}~65535 범위의 정수 상수가 필요합니다.")
        return value.fixed // SCALE

    @staticmethod
    def binary_type(op, a, b, token):
        if a == "krw" and b in ("price", "money"):
            a = b
        if b == "krw" and a in ("price", "money"):
            b = a
        if op in ("and", "or") and a == b == "bool":
            return "bool"
        if op in COMPARISONS and a == b and (a in NUMERIC or a == "timestamp" or op in {"==", "!="}):
            return "bool"
        if op in {"+", "-"} and a == b and a in NUMERIC:
            return a
        if op == "*":
            if a == "number" and b in NUMERIC:
                return b
            if b == "number" and a in NUMERIC:
                return a
            if {a, b} == {"price", "quantity"}:
                return "money"
            if a == "ratio" and b in {"price", "money", "quantity", "krw"}:
                return b
            if b == "ratio" and a in {"price", "money", "quantity", "krw"}:
                return a
        if op == "/":
            if b == "number" and a in NUMERIC:
                return a
            if a == b and a in {"price", "money", "quantity", "krw"}:
                return "ratio"
            if a == "money" and b == "quantity":
                return "price"
        raise CompileError(token, "E_UNIT", f"{a} {op} {b}: 호환되지 않는 타입입니다.")

    def function(self, expr):
        token = expr.token
        name = token.text
        if name not in WINDOWS | CROSSES:
            raise CompileError(token, "E_NAME", f"지원하지 않는 값 반환 함수: {name}")
        if len(expr.args) != 2:
            raise CompileError(token, "E_ARITY", f"{name}에는 인자 두 개가 필요합니다.")
        a, b = map(self.expression, expr.args)
        if name in WINDOWS:
            size = self.integer(b, token, 1, "E_WINDOW" if b.type == "number" else "E_UNIT")
            if not a.series or a.type not in {"price", "quantity"}:
                raise CompileError(token, "E_TYPE", "가격 또는 거래량 시계열이 필요합니다.")
            return self.node(a.type, True, name.upper(), a.index, size)
        if not a.series or not b.series or a.type != b.type or a.type not in NUMERIC:
            raise CompileError(token, "E_UNIT", "단위가 같은 두 수치 시계열이 필요합니다.")
        return self.node("bool", True, name.upper(), a.index, b.index)

    def statements(self, statements, condition=None):
        for kind, token, expr in statements:
            name = token.text
            if kind == "if":
                if condition is not None or any(item[0] != "call" for item in expr[1]) or not expr[1]:
                    raise CompileError(token, "E_SYNTAX", "if 본문에는 매수·매도만 쓸 수 있습니다.")
                test = self.expression(expr[0])
                if test.type != "bool":
                    raise CompileError(token, "E_TYPE", "if 조건에는 논리식이 필요합니다.")
                self.statements(expr[1], test.index)
                continue
            if kind == "call":
                self.action(token, expr.args, condition)
                continue
            if name in RESERVED or name in self.names or "." in name:
                raise CompileError(token, "E_NAME", f"이미 사용 중인 이름: {name}")
            value = self.expression(expr)
            self.names.add(name)
            if kind == "signal":
                if value.type != "bool":
                    raise CompileError(token, "E_TYPE", "신호에는 논리식이 필요합니다.")
                self.outputs.append(f"SIGNAL x{name.encode().hex()} {value.index}")
            else:
                kind = "money" if value.type == "krw" else value.type
                self.bindings[name] = Value(value.index, kind, value.series, value.fixed)
                self.outputs.append(f"EVAL {value.index}")

    def action(self, token, args, condition):
        name = token.text
        if name == "plot" and condition is None and len(args) == 1:
            value = self.expression(args[0])
            if value.type not in NUMERIC or not value.series:
                raise CompileError(token, "E_TYPE", "plot에는 수치 시계열이 필요합니다.")
            label = args[0].args[0] if args[0].op == "name" else f"plot_{token.line}_{token.column}"
            self.outputs.append(f"PLOT x{label.encode().hex()} {value.index}")
            return
        if name in {"buy", "sell"} and condition is not None and len(args) == 1:
            value = self.expression(args[0])
            if value.type != "quantity" or value.fixed is None or value.fixed < SCALE or value.fixed % SCALE:
                raise CompileError(token, "E_UNIT", "주문 수량은 1주 이상의 정수 상수여야 합니다.")
            if name == "buy" and self.guard is None:
                raise CompileError(token, "E_GUARD", "매수에는 guard { stop_loss = 3% }가 필요합니다.")
            self.outputs.append(f"{name.upper()} {condition} {value.fixed // SCALE}")
            return
        raise CompileError(token, "E_CALL", f"{name} 호출의 위치 또는 인자 수를 확인하세요.")

    def compile(self, source):
        period, guard, statements = Parser(source).program()
        kind, minutes = literal(period)
        if kind != "duration" or not 1 <= minutes // SCALE <= 65535:
            raise CompileError(period, "E_TYPE", "양의 정수 분 주기가 필요합니다.")
        if guard is not None:
            value = self.expression(guard)
            if value.type != "ratio" or value.fixed is None or not 0 < value.fixed < SCALE:
                raise CompileError(guard.token, "E_GUARD", "손절은 0% 초과, 100% 미만의 상수여야 합니다.")
            self.guard = value.fixed
        self.statements(statements)
        return "\n".join([f"ALCHEMY 1 {minutes // SCALE} {self.guard or 0}",
                           *self.nodes, "OUTPUTS", *self.outputs, ""])


def compile_source(source):
    return Compiler().compile(source)
