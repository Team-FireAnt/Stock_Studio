"""부를 때 넣은 값을 인자의 이름에 맞춘다. 빠졌거나 순서가 바뀐 것은 고칠 방법을 준다."""
from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..contracts import Fix, TextEdit
from .guesses import closest
from .korean import josa, named
from .nodes import Argument, Call, Literal, Node
from .source import show
from .units import STOCK, STOCKS
from .values import WINDOWS
from .words import EXAMPLES, EXITS, ORDERS, PARAMETERS

if TYPE_CHECKING:
    from .expressions import Expressions

# 첫 자리에 바로 적은 값이 올 수 없는 함수와 문장 → 그 자리에 왔을 때 잘못 놓았다고 볼 값의 종류
_OUT_OF_PLACE = {
    **dict.fromkeys((*WINDOWS, "top"), ("number",)), "within": ("minutes",), "alert": ("string",), "mark": ("string",),
    **dict.fromkeys((*ORDERS, *EXITS), ("number", "krw", "shares", "ratio", "minutes")),
}


def match(x: Expressions, node: Call, names: Sequence[str], required: int) -> dict[str, Argument] | None:
    """인자를 이름에 맞춘다. 개수나 이름이 틀렸으면 오류를 적고 None."""
    found: dict[str, Argument] = {}
    function = node.function
    first = node.arguments[0] if node.arguments else None
    if first and first.name is None and isinstance(first.value, Literal) and (
            first.value.kind in _OUT_OF_PLACE.get(function, ())):
        _misplaced(x, node, names)
        return None
    for place, argument in enumerate(node.arguments):
        name = argument.name
        if name is None:
            if place >= len(names):
                hint = _usage(function, names)
                if function == "stock":
                    hint = '여러 종목은 [stock("SK하이닉스"), stock("한미반도체")]처럼 목록으로 쓰세요.'
                x.error("E_ARGUMENT", argument, f"{function}에 넣은 값이 너무 많아요.", hint)
                return None
            if any(a.name for a in node.arguments[:place]):
                x.error("E_ARGUMENT", argument, "이름을 붙인 값 뒤에는 이름 없는 값을 쓸 수 없어요.", "순서를 바꾸거나 이름을 붙이세요.")
                return None
            name = names[place]
        elif name not in names:
            fixes = []
            if meant := closest(x, name, names):
                edit = TextEdit(argument.span.start, argument.value.span.start, f"{meant}=")
                fixes = [Fix(f"{josa(meant, '으로/로')} 바꾸기", (edit,))]
            x.error("E_ARGUMENT", argument, f"{function}에는 {named(show(name), '이라는/라는')} 값을 넣을 수 없어요.",
                    f"쓸 수 있는 이름: {', '.join(names)}" if names else "괄호를 비우세요.", fixes=fixes)
            return None
        if name in found:
            x.error("E_ARGUMENT", argument, f"{josa(name, '을/를')} 두 번 넣었어요.", "하나를 지우세요.",
                    related=(("먼저 넣은 자리", found[name].span),))
            return None
        found[name] = argument
    if missing := [n for n in names[:required] if n not in found]:
        _missing(x, node, names, missing[0])
        return None
    return {n: found[n] for n in names if n in found}


def _missing(x: Expressions, node: Call, names: Sequence[str], name: str) -> None:
    """name 자리의 인자가 빠졌다. 무엇을 넣을지 짐작할 수 있으면 고칠 방법도 준다."""
    function, given = node.function, node.arguments
    label = PARAMETERS.get(name, name) if function in EXAMPLES else name
    fixes = []
    if name == "by":
        end = given[-1].span.end
        fixes = [Fix("거래량 순서로 고르기", (TextEdit(end, end, ", by=volume"),))]
    elif name == names[0] and (text := likely(x, name)):
        at, new = (given[0].span.start, f"{text}, ") if given else (node.span.end - 1, text)
        fixes = [Fix(f"{text} 넣기", (TextEdit(at, at, new),))]
    x.error("E_ARGUMENT", node, f"{function}에 {josa(label, '이/가')} 빠졌어요.", _usage(function, names), fixes=fixes)


def _misplaced(x: Expressions, node: Call, names: Sequence[str]) -> None:
    """`sma(20)` 이나 `within(10m, 조건)` 처럼 첫 자리에 바로 적은 값이 왔다. 첫 인자가 빠졌거나 순서가 바뀐 것이다."""
    first, second = (*node.arguments, None)[:2]
    if second is None or second.name or isinstance(second.value, Literal):
        _missing(x, node, names, names[0])
        return
    x.error("E_ARGUMENT", node, f"{node.function}에 넣은 값의 순서가 바뀌었어요.", _usage(node.function, names),
            fixes=[swap(x, first, second)])


def swap(x: Expressions, a: Node, b: Node) -> Fix:
    """두 자리의 코드를 서로 바꾸는 고칠 방법."""
    cut = x.report.source.cut
    return Fix("순서 바꾸기", (TextEdit(a.span.start, a.span.end, cut(b.span)),
                           TextEdit(b.span.start, b.span.end, cut(a.span))))


def likely(x: Expressions, parameter: str) -> str:
    """빠진 자리에 넣어 줄 만한 코드. 짐작할 수 없으면 빈 글자."""
    stocks = x.names_of(STOCK)
    if parameter == "target":
        return next(iter([*stocks, *x.names_of(STOCKS)][::-1]), "" if x.declares_stock else "stock")
    if parameter == "series":
        return f"{stocks[-1]}.close" if stocks and not x.members else "" if x.declares_stock else "close"
    return ""


def _usage(function: str, names: Sequence[str]) -> str:
    """부르는 법. 내장 함수와 문장은 사전에 적은 예를 보여 준다."""
    return f"{EXAMPLES.get(function) or f'{function}({', '.join(names)})'}처럼 쓰세요."
