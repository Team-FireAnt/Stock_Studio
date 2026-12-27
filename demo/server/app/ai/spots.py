"""코드에서 말로 고칠 수 있는 값들: 손절의 2%, 거래량 조건의 3배, 20봉 평균의 20."""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from ..alchemy.nodes import Action, Assign, Binary, Call, Expr, Guard, Literal, Node, Unary, walk
from ..alchemy.words import EXITS
from ..contracts import MICRO, Span, TextEdit
from .amounts import Amount
from .code import Code, argument
from .conditions import arguments

UNITS = {"number": "", "krw": "원", "shares": "주", "ratio": "%", "minutes": "분"}
_BARS = ("sma", "ema", "stdev", "highest", "lowest", "rsi")
_COMPARES = (">", ">=", "<", "<=", "==", "!=")


@dataclass(frozen=True, slots=True)
class Spot:
    place: str  # phrasebook.PLACES 의 이름. 조건에서 견주는 값이면 "condition", 봉 수면 "bars"
    unit: str  # Amount 의 단위
    node: Literal  # 바꿀 글자의 자리
    holder: Node  # 이 값이 든 조건이나 문장
    topic: str = ""  # 견주는 값의 식
    minus: Unary | None = None  # `-2%`처럼 빼기가 붙었으면 빼기까지

    @property
    def amount(self) -> Amount:
        value = Decimal(self.node.value) / MICRO * (100 if self.unit == "%" else 1)
        return Amount(-value if self.minus else value, self.unit)

    @property
    def span(self) -> Span:
        """새 값을 적을 자리. 빼기가 붙었으면 빼기부터다."""
        return (self.minus or self.node).span

    @property
    def sign(self) -> str:
        """견주는 식이면 부등호의 방향: > 나 <. 아니면 빈 글자."""
        return self.holder.operator[0] if isinstance(self.holder, Binary) else ""


def spots(code: Code) -> Iterator[Spot]:
    if code.handler and isinstance(code.handler.interval, Literal):
        yield Spot("interval", "분", code.handler.interval, code.handler)
    for node in walk(code.module):
        match node:
            case Guard(name=name, value=Literal() as value):
                yield Spot(name, "원", value, node)
            case Action(call=Call(function=function) as call) if function in EXITS:
                yield from _spot(function, argument(call, "", 1), node)
            case Action(call=Call(function="buy") as call):
                yield from _spot("amount", argument(call, "amount", 1), node)
                yield from _spot("max_slip", argument(call, "max_slip", 2), node)
            case Call(function="top"):
                yield from _spot("count", argument(node, "count", 1), node, "종목")
            case Call(function="within"):
                yield from _spot("window", argument(node, "time", 1), node)
            case Call(function="crosses_above" | "crosses_below", arguments=(first, second)):
                yield from _spot("condition", second.value, node, topic=code.cut(first))
            case Call(function=function) if function in _BARS:
                yield from _spot("bars", argument(node, "bars", 1), node, "봉", topic=code.cut(node))
            case Binary(operator=operator, left=left, right=right) if operator in _COMPARES:
                if isinstance(right, Binary) and right.operator == "*":
                    yield from _spot("condition", right.right, node, "배", topic=code.cut(left))
                else:
                    yield from _spot("condition", right, node, topic=code.cut(left))
            case Assign(value=Literal() | Unary() as value):  # 사용자가 이름을 붙인 상수
                yield from _spot("constant", value, node)


def _spot(place: str, value: Expr | None, holder: Node, unit: str = "", topic: str = "") -> Iterator[Spot]:
    minus = value if isinstance(value, Unary) and value.operator == "-" else None
    value = minus.operand if minus else value
    if isinstance(value, Literal) and value.kind in UNITS:
        yield Spot(place, unit or UNITS[value.kind], value, holder, topic, minus)


def put(code: Code, found: list[Spot], amount: Amount) -> Code:
    """값들을 amount 로 바꾼다."""
    return code.edited([TextEdit(s.span.start, s.span.end, amount.code) for s in found])


# ---- 식의 모양 견주기 -----------------------------------------------------------


def prefix(text: str) -> str:
    """`leader.volume > …` 의 leader."""
    found = re.search(r"\b([^\W\d]\w*)\.(?=[a-z])", text)
    return found[1] if found else ""


def shape(text: str) -> str:
    """숫자와 종목 이름을 지운 식의 모양. `>`와 `>=`는 같은 것으로 본다."""
    text = re.sub(r"\b(?!kospi|kosdaq)[^\W\d]\w*\.(?=[a-z])|@", "", text)
    text = re.sub(r'"[^"]*"|<[\d.:]+[분봉]?>|(?<![\w.])-?\d[\d.]*(?:%|KRW|shares|m)?', "#", text)
    return "".join(text.split()).replace(">=", ">").replace("<=", "<")


@dataclass(frozen=True, slots=True)
class Level:
    """정해진 수와 견주는 조건. 다른 값과 견주면 at 은 그 값의 몇 배인지이고, 그 값까지 what 에 든다."""

    what: str  # 재는 것
    sign: str  # > >= < <=
    at: Decimal

    def implies(self, other: Level) -> bool:
        """이 조건이 맞으면 other 도 언제나 맞는지."""
        if self.what != other.what or self.sign[0] != other.sign[0]:
            return False
        if self.at == other.at:
            return self.sign == other.sign or other.sign.endswith("=")
        return (self.at > other.at) == (self.sign[0] == ">")

    def clashes(self, other: Level) -> bool:
        """둘이 함께 맞을 수 없는지."""
        if self.what != other.what or self.sign[0] == other.sign[0]:
            return False
        low, high = (self, other) if self.sign[0] == ">" else (other, self)
        return low.at > high.at or low.at == high.at and not (low.sign.endswith("=") and high.sign.endswith("="))


_CROSSES = re.compile(r"crosses_(above|below)\((.+)\)", re.DOTALL)
_SIDES = re.compile(r"([^<>]+?)([<>]=?)([^<>]+)")
_LAST_NUMBER = re.compile(r"(?<![\w.])(-?\d[\d.]*)(?:%|KRW|shares|m)?$")


def level_of(text: str) -> Level | None:
    """견주는 식 하나를 읽는다. "넘어서는 순간"은 넘어선 값이기도 하다. 견주는 식이 아니면 None."""
    text = re.sub(r"\b(?!kospi|kosdaq)[^\W\d]\w*\.(?=[a-z])", "", "".join(text.split()))
    if (crossing := _CROSSES.fullmatch(text)) and len(sides := arguments(crossing[2])) == 2:
        text = f"{sides[0]}{'>' if crossing[1] == 'above' else '<'}{sides[1]}"
    if text.startswith("not") or not (found := _SIDES.fullmatch(text)):
        return None
    left, sign, right = found.groups()
    number = _LAST_NUMBER.search(right)
    than = right[: number.start()].removesuffix("*") if number else right
    return Level(f"{left}?{than}", sign, Decimal(number[1] if number else 1))


def mentions(text: str, template: str) -> bool:
    """text 가 표현표의 식(template)을 담고 있는지. 숫자와 종목은 달라도 된다."""
    return re.search(rf"(?<![\w]){re.escape(shape(template))}(?![\w])", shape(text)) is not None
