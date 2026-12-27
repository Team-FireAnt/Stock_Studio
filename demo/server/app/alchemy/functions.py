"""내장 함수의 인자를 검사한다(데모 문법 5절, v0 명세 7장)."""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..contracts import MICRO, Fix
from . import stocks
from .arguments import swap
from .guesses import number_for, with_unit
from .korean import josa
from .nodes import Argument, Call, Name
from .operators import warn_never
from .report import change, replace
from .source import quoted, show
from .units import BOOL, DURATION, KRW, LABELS, NUMBER, NUMERIC, PRICE, QUANTITY, STRING, UNKNOWN, common, mismatch
from .values import Value

if TYPE_CHECKING:
    from .expressions import Expressions

_TIME = re.compile(r"([0-9]{1,2}):([0-9]{2})")
_DIGITS = re.compile(r"(1?[0-9]|2[0-3])([0-5][0-9])")  # 1450


def check(x: Expressions, node: Call, *args: Argument) -> Value:
    """인자의 개수와 이름은 맞은 호출. args 는 words.FUNCTIONS 에 적힌 순서다."""
    match node.function:
        case "sma" | "highest" | "lowest" | "ema" | "rsi" | "stdev":
            return _window(x, node, *args)
        case "crosses_above" | "crosses_below":
            return _cross(x, node, *args)
        case "abs" | "tick_size":
            return _one_number(x, node, *args)
        case "min" | "max":
            return _two_numbers(x, node, *args)
        case "within":
            return _within(x, node, *args)
        case "between_time":
            return _between_time(x, node, *args)
        case "holding" | "position":
            return stocks.held(x, node, *args)
        case "stock":
            return stocks.by_name(x, node, *args)
        case "theme":
            return stocks.theme(x, node, *args)
        case "top":
            return stocks.top(x, node, *args)
    return x.make("count", NUMBER, node, (stocks.several(x, args[0].value, "count에는"),))


def number(x: Expressions, argument: Argument, place: str) -> Value:
    """숫자 계열이 와야 하는 자리."""
    return numeric(x, x.check(argument.value), argument, place)


def numeric(x: Expressions, value: Value, argument: Argument, place: str) -> Value:
    """이미 검사한 값이 숫자 계열인지. 아니면 오류를 적는다."""
    if value.type in NUMERIC or value.type == UNKNOWN:
        return value
    hint, fixes = number_for(x, value, argument.value)
    return x.error(mismatch(value.type), argument,
                   f"{place} 가격이나 거래량 같은 숫자가 와야 해요. {x.what(value, argument.value)}", hint, fixes=fixes)


def _window(x: Expressions, node: Call, series: Argument, bars: Argument) -> Value:
    name = node.function
    value = number(x, series, f"{name}의 첫 번째 자리에는")
    size = x.bars(bars.value, f"{name}의 두 번째 자리에는")
    if value.type == UNKNOWN or size is None:
        return x.bad(node)
    count = size.const // MICRO
    if value.const is not None:
        return x.error("E_TYPE", series, f"{name}에는 봉마다 달라지는 값을 넣어야 해요.", f"{name}(close, {count})처럼 쓰세요.")
    if name in ("sma", "highest", "lowest") and value.type not in (PRICE, QUANTITY):  # v0 명세 7장의 T
        hint = f"이 값의 평균은 ema({x.text(series)}, {count})로 볼 수 있어요." if name == "sma" else "close나 volume을 넣으세요."
        return x.error("E_UNIT", series, f"{josa(name, '은/는')} 가격과 수량에만 쓸 수 있어요. {x.what(value, series.value)}", hint)
    more = count if name == "rsi" else count - 1  # 변화를 보려면 봉이 하나 더 있어야 한다
    return x.make(name, NUMBER if name == "rsi" else value.type, node, (value,), count, given=(size,),
                  warmup=value.warmup + more, cells=count)


def _same_unit(x: Expressions, node: Call, a: Argument, b: Argument) -> tuple[Value, Value, str] | None:
    """단위가 같아야 하는 두 값과 그 타입. 틀렸으면 오류를 적고 None."""
    left, right = number(x, a, f"{node.function}에는"), number(x, b, f"{node.function}에는")
    if UNKNOWN in (left.type, right.type):
        return None
    if type_ := common(left.type, right.type):
        return left, right, type_
    x.error("E_UNIT", node, f"{josa(LABELS[left.type], '과/와')} {josa(LABELS[right.type], '은/는')} 비교할 수 없어요.",
            "단위가 같은 두 값을 넣으세요.")
    return None


def _cross(x: Expressions, node: Call, a: Argument, b: Argument) -> Value:
    pair = _same_unit(x, node, a, b)
    if pair is None:
        return x.bad(node)
    left, right, _ = pair
    if left.const is not None and right.const is not None:
        return x.error("E_TYPE", node, "둘 다 변하지 않는 값이라 넘어설 수 없어요.", "하나는 close처럼 봉마다 달라지는 값이어야 해요.")
    if node.function_span.start < a.span.start:  # 두 값 사이에 쓴 것은 파서가 [1] 까지 넣은 고칠 코드를 이미 알려 줬다
        warn_never(x, node, left, right, ">" if node.function == "crosses_above" else "<")
    return x.make(node.function, BOOL, node, (left, right), warmup=max(left.warmup, right.warmup) + 1, cells=2)


def _one_number(x: Expressions, node: Call, argument: Argument) -> Value:
    value = number(x, argument, f"{node.function}에는")
    if node.function == "abs":
        return x.make("abs", value.type, node, (value,))
    if value.type in (PRICE, KRW, UNKNOWN):
        return x.make("tick_size", PRICE, node, (value,))
    return x.error("E_UNIT", argument, f"tick_size에는 가격이 와야 해요. {x.what(value, argument.value)}",
                   "tick_size(close)처럼 쓰세요.")


def _two_numbers(x: Expressions, node: Call, a: Argument, b: Argument) -> Value:
    pair = _same_unit(x, node, a, b)
    return x.bad(node) if pair is None else x.make(node.function, pair[2], node, pair[:2])


def duration(x: Expressions, argument: Argument, place: str) -> Value | None:
    """0 보다 긴 정해진 시간. 틀렸으면 오류를 적고 None."""
    value, node = x.check(argument.value), argument.value
    if value.type == UNKNOWN:
        return None
    if value.type != DURATION:
        fixes = with_unit(x, node, "m") if value.whole else []
        x.error(mismatch(value.type), argument, f"{place} 시간이 와야 해요. {x.what(value, node)}", "10분은 10m으로 쓰세요.",
                fixes=fixes)
    elif value.const is None or value.const <= 0:
        x.error("E_ARGUMENT", argument, f"{place} 0분보다 긴 정해진 시간이 와야 해요.", "10분은 10m으로 쓰세요.")
    else:
        return value
    return None


def _within(x: Expressions, node: Call, condition: Argument, time: Argument) -> Value:
    value = x.condition(condition.value, "within의 첫 번째 자리에는")
    length = duration(x, time, "within의 두 번째 자리에는")
    if length is None:
        return x.bad(node)
    return x.make("within", BOOL, node, (value,), length.const // MICRO * 60, given=(length,), cells=2)


def _between_time(x: Expressions, node: Call, start: Argument, end: Argument) -> Value:
    times = [_time_of_day(x, a) for a in (start, end)]
    if None in times:
        return x.bad(node)
    (first, minute), (second, last) = times
    if minute > last:
        return x.error("E_ARGUMENT", node, "시작하는 시각이 끝나는 시각보다 늦어요.",
                       'between_time("09:05", "14:50")처럼 이른 시각을 먼저 쓰세요.', fixes=[swap(x, start.value, end.value)])
    return x.make("between_time", BOOL, node, data=(minute, last), given=(first, second))


def _time_of_day(x: Expressions, argument: Argument) -> tuple[Value, int] | None:
    """시각을 적은 글자와, 그 시각이 0시부터 몇 분인지."""
    fixes = []
    if digits := _DIGITS.fullmatch(x.text(argument.value)):
        written = f'"{digits[1]:0>2}:{digits[2]}"'
        fixes = [change(argument.value.span, written)]
    value = constant_text(x, argument, "between_time에는 시각을 큰따옴표로 감싸 넣어요.", '"09:05"처럼 쓰세요.', fixes)
    if value is None:
        return None
    found = _TIME.fullmatch(value.const)
    if found and int(found[1]) < 24 and int(found[2]) < 60:
        hour, minute = found.groups()
        if len(hour) == 2:
            return value, int(hour) * 60 + int(minute)
        written = f'"0{value.const}"'
        x.error("E_ARGUMENT", argument, "시각은 두 자리씩 써야 해요.", f"{written}처럼 쓰세요.",
                fixes=[replace("앞에 0 넣기", value.span, written)])
    else:
        x.error("E_ARGUMENT", argument, f"{josa(quoted(show(value.const)), '은/는')} 시각이 아니에요.", '"09:05"처럼 쓰세요.')
    return None


def constant_text(x: Expressions, argument: Argument, message: str, hint: str = "",
                  fixes: Sequence[Fix] = ()) -> Value | None:
    """정해진 글자가 와야 하는 자리. 아니면 오류를 적고 None."""
    node = argument.value
    if isinstance(node, Name) and x.never_defined(node.name):  # 큰따옴표를 빠뜨렸다
        x.error("E_TYPE", argument, message, hint, fixes=[replace("큰따옴표로 감싸기", node.span, quoted(node.name))])
        return None
    value = x.check(node)
    if value.type == STRING and value.const is not None:
        return value
    if value.type != UNKNOWN:
        x.error("E_TYPE", argument, message, hint, fixes=fixes)
    return None
