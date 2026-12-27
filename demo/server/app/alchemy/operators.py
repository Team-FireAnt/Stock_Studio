"""사칙연산과 비교를 검사한다(v0 명세 3장). 단위가 안 맞는 식은 어떻게 고칠지도 알려 준다."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..contracts import MICRO, Fix, TextEdit
from .guesses import as_percent, is_written, number_for, with_unit
from .korean import josa, percent
from .nodes import Attribute, Binary, Expr, Name, Unary
from .report import change
from .source import plain
from .units import (
    BOOL, DURATION, LABELS, MARKET, MONEY, NUMBER, NUMERIC, POSITION, PRICE, QUANTITY, RATIO, STOCK, STOCKS, STRING,
    THEME, TIME, UNKNOWN, arithmetic, comparable, mismatch,
)
from .values import Value, is_change, is_level

if TYPE_CHECKING:
    from .expressions import Expressions

_OPERATORS = {"+": "add", "-": "sub", "*": "mul", "/": "div", "==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt",
              ">=": "ge"}
_VERBS = {"+": "더할", "-": "뺄", "*": "곱할", "/": "나눌"}
_SUFFIXES = {PRICE: "KRW", MONEY: "KRW", QUANTITY: "shares", DURATION: "m"}
_BOUNDS = {"highest": "high", "lowest": "low"}  # 이 봉의 어떤 가격도 넘을 수 없는 값
_DAY_RANGE = MICRO * 3 // 10  # 가격은 하루에 30% 까지만 움직인다


def negative(x: Expressions, node: Unary) -> Value:
    value = x.check(node.operand)
    if value.type in NUMERIC or value.type == UNKNOWN:
        return x.make("neg", value.type, node, (value,))
    hint, fixes = number_for(x, value, node.operand)
    if value.type == BOOL:
        hint = "조건을 뒤집으려면 not을 쓰세요."
    message = f"빼기 부호는 숫자에만 붙일 수 있어요. {x.what(value, node.operand)}"
    return x.error(mismatch(value.type), node, message, hint, fixes=fixes)


def binary(x: Expressions, node: Binary) -> Value:
    left, right = x.check(node.left), x.check(node.right)
    if UNKNOWN in (left.type, right.type):
        return x.bad(node)
    operator = node.operator
    if operator in _VERBS:
        type_ = arithmetic(operator, left.type, right.type)
        if type_ is None:
            return _cannot_combine(x, node, left, right)
        if operator == "/" and right.const == 0:
            return x.error("E_ARGUMENT", node.right, "0으로 나눌 수 없어요.", "나누는 값을 고치세요.")
        return x.make(_OPERATORS[operator], type_, node, (left, right))
    if not comparable(operator, left.type, right.type):
        return _cannot_combine(x, node, left, right)
    if operator in ("<", ">"):
        warn_never(x, node, left, right, operator)
    if operator in ("<", "<=", ">", ">="):
        _warn_tiny(x, node, left, right, up=operator[0] == ">")
        _warn_tiny(x, node, right, left, up=operator[0] == "<")
    return x.make(_OPERATORS[operator], BOOL, node, (left, right))


# ---- 섞을 수 없는 두 값 ----------------------------------------------------------


def _cannot_combine(x: Expressions, node: Binary, left: Value, right: Value) -> Value:
    verb = _VERBS.get(node.operator, "비교할")
    a, b = LABELS[left.type], LABELS[right.type]
    if left.type == right.type:
        message = f"{a}끼리는 {verb} 수 없어요."
    elif {left.type, right.type} == {MONEY, PRICE}:
        message = f"주당 가격과 총액은 {verb} 수 없어요."
    else:
        message = f"{josa(a, '과/와')} {josa(b, '은/는')} {verb} 수 없어요."
    hint, fixes = _advice(x, node, left, right)
    return x.error(mismatch(left.type, right.type), node, message, hint, fixes=fixes)


def _advice(x: Expressions, node: Binary, left: Value, right: Value) -> tuple[str, list[Fix]]:
    """두 값을 어떻게 고칠지. 한쪽만 고치면 되는지 먼저 보고, 아니면 두 타입에 맞는 말을 한다."""
    for value, written, other in ((right, node.right, left), (left, node.left, right)):
        if advice := _one_side(x, node.operator, value, written, other):
            return advice
    types = {left.type, right.type}
    if BOOL in types:
        return "조건은 and, or, not으로 이으세요.", []
    if STRING in types:
        return "글자는 ==와 !=로 같은지만 볼 수 있어요.", []
    if TIME in types:
        return "시각은 다른 시각과 비교하는 데만 쓸 수 있어요.", []
    if DURATION in types and node.operator in _VERBS:
        return "시간은 계산하지 말고 15m처럼 바로 쓰세요.", []
    if node.operator == "*" or left.type == right.type:
        return "둘 가운데 하나를 0.5처럼 단위 없는 숫자로 쓰세요.", []
    return "같은 단위끼리 쓰세요.", []


def _one_side(x: Expressions, operator: str, value: Value, written: Expr, other: Value) -> tuple[str, list[Fix]] | None:
    """written 자리에 쓴 value 를 other 와 맞게 고치는 방법."""
    if is_written(written) and operator not in "*/":
        if value.type == NUMBER and other.type == RATIO:
            return _as_percent(value, other)
        if value.type == RATIO and other.op == "rsi":
            text = plain(value.const * 100)
            return f"RSI는 0부터 100까지의 숫자예요. {text}처럼 % 없이 쓰세요.", [change(written.span, text)]
        if value.type == NUMBER and (suffix := _SUFFIXES.get(other.type)):
            return f"단위를 붙여 {josa(x.text(written) + suffix, '으로/로')} 쓰세요.", with_unit(x, written, suffix)
    if value.op == "market":
        return "시장의 이름은 market.name으로 읽어요.", [change(written.span, "market.name")]
    if value.type in (STOCK, STOCKS, THEME, MARKET, POSITION):
        return number_for(x, value, written)
    return None


def _as_percent(value: Value, other: Value) -> tuple[str, list[Fix]]:
    """비율과 비교한 단위 없는 숫자. 등락률에 적은 3 은 3% 를 뜻한 것이고, 나누어 구한 비율에 적은 3 은 3배라서 300% 다."""
    while len(other.args) == 1:  # abs 나 [1] 을 벗긴다
        other = other.args[0]
    if other.op in ("field", "index", "position") or is_change(other):
        return "등락률과 수익률은 3%처럼 %를 붙여 써요.", [change(value.span, text) for text in as_percent(value)]
    times = plain(value.const * 100) + "%"
    return f"비율은 %로 써요. {plain(value.const)}배는 {times}예요.", [change(value.span, times)]


# ---- 결과가 언제나 같은 비교 ------------------------------------------------------


def warn_never(x: Expressions, node: Expr, left: Value, right: Value, operator: str) -> None:
    """`close > highest(high, 20)` 처럼 지금 봉이 창에 들어 있어 절대 참이 될 수 없는 비교를 알린다."""
    smaller, larger = (left, right) if operator == "<" else (right, left)
    _warn_never(x, node, larger, smaller, "highest")
    _warn_never(x, node, smaller, larger, "lowest")


def _warn_never(x: Expressions, node: Expr, price: Value, window: Value, op: str) -> None:
    if window.op != op or price.op != "field" or window.args[0].op != "field":
        return
    (symbol, name, lag), (of, bound, before) = price.data, window.args[0].data
    inside = name == bound or bound == _BOUNDS[op] and name in ("open", "high", "low", "close")
    if symbol != of or lag != before or not inside:
        return
    series, fixes = window.args[0].node, []
    if isinstance(series, Name | Attribute):
        fixes = [Fix("[1] 넣기", (TextEdit(series.span.end, series.span.end, "[1]"),))]
    extreme, verb = ("최댓값", "넘을") if op == "highest" else ("최솟값", "밑돌")
    x.report.warn("W_NEVER_TRUE", node.span,
                  f"이 조건은 참이 될 수 없어요. {josa(extreme, '을/를')} 구하는 봉에 지금 봉도 들어 있어서 {verb} 수 없어요.",
                  f"직전 봉까지만 보려면 {x.text(series)}[1]처럼 쓰세요." if fixes else "창이 지금 봉을 빼고 보게 고치세요.",
                  fixes=fixes)


def _warn_tiny(x: Expressions, node: Expr, price: Value, part: Value, *, up: bool) -> None:
    """`close > open * 3%`. 3% 높은 가격을 뜻했겠지만, 시가의 3% 는 아주 작은 값이라 결과가 언제나 같다."""
    if part.op != "mul" or part.type != PRICE or part.symbols != price.symbols:
        return
    ratio, whole = part.args if part.args[0].type == RATIO else part.args[::-1]
    # 비율이 하루에 움직일 수 있는 폭보다 크면 최고가의 절반처럼 정말 그 값을 뜻했을 수 있다
    if not (is_level(price) and is_level(whole) and ratio.const and 0 < ratio.const <= _DAY_RANGE):
        return
    text, of = percent(ratio.const), x.text(whole.node)
    right = plain((MICRO + ratio.const if up else MICRO - ratio.const) * 100) + "%"
    fixes = [change(ratio.span, right)] if is_written(ratio.node) else []
    if up:
        x.report.warn("W_ALWAYS_TRUE", node.span,
                      f"이 조건은 언제나 참이에요. {of}의 {text}는 아주 낮은 가격이라 늘 그보다 높아요.",
                      f"{text} 높은 가격은 {of} * {right}로 쓰세요.", fixes=fixes)
    else:
        x.report.warn("W_NEVER_TRUE", node.span,
                      f"이 조건은 참이 될 수 없어요. {of}의 {text}까지는 하루에 떨어질 수 없어요.",
                      f"{text} 낮은 가격은 {of} * {right}로 쓰세요.", fixes=fixes)
