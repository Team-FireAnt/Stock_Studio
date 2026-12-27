"""이름이나 값을 잘못 적었을 때 무엇을 뜻했는지 짐작해서, 고칠 방법과 함께 알려 준다."""
from __future__ import annotations

from collections.abc import Iterable
from difflib import get_close_matches
from itertools import chain
from typing import TYPE_CHECKING

from ..contracts import MICRO, Fix, Span, TextEdit
from .korean import josa, listed, named
from .nodes import Attribute, Call, Expr, Literal, Name, Node, Unary
from .report import change, replace
from .source import plain, quoted, show
from .units import MARKET, POSITION, STOCK, STOCKS, THEME
from .values import Value
from .words import ACTIONS, FIELDS, FUNCTIONS, MARKETS, OTHER_NAMES, RENAMED, UNSUPPORTED

if TYPE_CHECKING:
    from .expressions import Expressions

# 숫자가 올 자리에 온 것 → (그 대신 쓸 코드, 권하는 말). {} 에는 코드에 적은 글자가 들어간다
_PARTS = {STOCK: ("{}.close", "처럼 종목의 어느 값인지 쓰세요."), STOCKS: ("count({})", "처럼 종목 수를 세어 쓰세요."),
          THEME: ("count({}.members)", "처럼 종목 수를 세어 쓰세요."),
          MARKET: ("{}.change_from_prev_close_pct", "처럼 등락률로 쓰세요.")}

# ---- 이름 --------------------------------------------------------------------


def closest(x: Expressions, name: str, candidates: Iterable[str]) -> str | None:
    """이름을 잘못 적었을 때 뜻했을 만한 이름."""
    if x.report.full:
        return None
    known = {c.lower(): c for c in candidates}
    name = name.lower()
    meant = OTHER_NAMES.get(name)
    if meant in known:
        return meant
    if swapped := next((c for c in known if sorted(c) == sorted(name)), None):  # sam → sma
        return known[swapped]
    begun = [c for c in known if c.startswith(name)]
    if len(begun) == 1 and len(name) > 2:  # 적다 만 이름. change_ → change_from_prev_close_pct
        return known[begun[0]]
    found = get_close_matches(name, known, n=1, cutoff=0.7)
    return known[found[0]] if found else None


def unknown_name(x: Expressions, node: Name) -> Value:
    name = node.name
    if known := _unsupported(x, name, node, node.span):
        return known
    for later in reversed(x.later):
        if name in later:
            return x.error("E_NAME", node, f"{named(name, '을/를')} 정하기 전에 읽었어요.", "정하는 줄을 이 줄 위로 옮기세요.",
                           related=(("정하는 자리", later[name]),))
    if name in x.closed:
        return x.error("E_NAME", node, f"{named(name, '은/는')} if 블록 안에서만 쓸 수 있는 이름이에요.", "if 앞에서 먼저 정하세요.",
                       related=(("정한 자리", x.closed[name]),))
    if name in FUNCTIONS or name in x.functions:
        return x.error("E_NAME", node, f"{named(name, '은/는')} 함수예요.", f"{name}( )처럼 괄호를 붙여 부르세요.")
    if name in ACTIONS:
        return x.error("E_NAME", node, f"{named(name, '은/는')} 값이 아니라 문장이에요.", "한 줄에 따로 쓰세요.")
    if x.env.universe.find(name):
        right = f"stock({quoted(name)})"
        return x.error("E_NAME", node, f"{named(name, '은/는')} 종목 이름이라 그대로 쓸 수 없어요.", f"{right}처럼 쓰세요.",
                       fixes=[replace(f"{right} 쓰기", node.span, right)])
    fields = () if x.declares_stock and not x.members else FIELDS
    meant = closest(x, name, chain(*x.scopes, fields, ("stock", "true", "false"), MARKETS))
    hint = f"{named(meant, '을/를')} 쓰려던 것인지 보세요." if meant else "먼저 이름 = 식으로 정하거나 철자를 확인하세요."
    return x.error("E_NAME", node, f"{named(show(name), '이라는/라는')} 이름을 찾을 수 없어요.", hint,
                   fixes=[change(node.span, meant)] if meant else [])


def unknown_function(x: Expressions, node: Call, known: Iterable[str]) -> Value:
    name, span = node.function, node.function_span
    if missing := _unsupported(x, name, node, span):
        return missing
    if name in FIELDS or x.find(name):
        index = node.arguments[0].value if len(node.arguments) == 1 else None
        fixes = []
        if isinstance(index, Literal) and index.kind == "number":
            fixes = [Fix("[ ]로 바꾸기", (TextEdit(span.end, node.span.end, f"[{x.text(index)}]"),))]
        return x.error("E_NAME", span, f"{named(name, '은/는')} 함수가 아니라 값이에요.", "지난 봉의 값은 close[1]처럼 대괄호로 읽어요.",
                       fixes=fixes)
    meant = closest(x, name, known)
    hint = f"{meant}( )를 쓰려던 것인지 보세요." if meant else "철자를 확인하거나 fn으로 먼저 만드세요."
    return x.error("E_NAME", span, f"{named(show(name), '이라는/라는')} 함수를 찾을 수 없어요.", hint,
                   fixes=[change(span, meant)] if meant else [])


def no_attribute(x: Expressions, node: Attribute, names: Iterable[str], place: str, owner: str = "") -> Value:
    """점 뒤에 없는 이름을 썼다. owner 가 있으면 다른 언어에서 쓰는 이름인지도 본다."""
    if owner and (known := _unsupported(x, f"{owner}.{node.name}", node, node.name_span)):
        return known
    message = f"{place} {named(show(node.name), '이라는/라는')} 값이 없어요."
    if meant := closest(x, node.name, names):
        return x.error("E_NAME", node.name_span, message, f"{named(meant, '을/를')} 쓰려던 것인지 보세요.",
                       fixes=[change(node.name_span, meant)])
    usable = listed([*names], 8, "개")
    return x.error("E_NAME", node.name_span, message, f"쓸 수 있는 값: {usable}" if usable else "점과 뒤의 이름을 지우세요.")


def unsupported_member(x: Expressions, node: Attribute, owner: str) -> Value | None:
    """`stock.vi`, `account.day_pnl`, `position.quantity` 처럼 앞의 낱말만 보고도 없는 것을 아는 이름."""
    if owner == "position":
        field = RENAMED.get(node.name, node.name)
        stock = "stock" if not x.declares_stock else next(iter(x.names_of(STOCK)), "target")
        right = f"position({stock}).{field}"
        return x.error("E_UNSUPPORTED", node, "position에는 어느 종목인지 적어야 해요.", f"{right}처럼 쓰세요.",
                       fixes=[replace("종목 넣기", node.span, right)], check="type")
    path = f"{owner}.{node.name}"
    return _unsupported(x, path, node, node.name_span) if path in UNSUPPORTED else None


def _unsupported(x: Expressions, path: str, node: Expr, name_span: Span) -> Value | None:
    """이 언어에 없지만 무엇을 뜻했는지 아는 이름. path 의 앞부분은 stock 이나 market 으로 통일한다."""
    if path in UNSUPPORTED:
        why, instead = UNSUPPORTED[path]
        return x.error("E_UNSUPPORTED", node, why, instead, check="type")
    name = path.rpartition(".")[2]
    if name in RENAMED:
        new = RENAMED[name]
        return x.error("E_UNSUPPORTED", node, f"{josa(name, '은/는')} 없는 이름이에요.", f"{josa(new, '을/를')} 쓰세요.",
                       fixes=[change(name_span, new)], check="type")
    return None


# ---- 숫자 --------------------------------------------------------------------


def number_for(x: Expressions, value: Value, node: Node) -> tuple[str, list[Fix]]:
    """숫자가 와야 하는 자리에 온 것을 어떻게 고칠지."""
    if value.type == POSITION:
        return f"{x.text(node)}.quantity나 {x.text(node)}.return_pct처럼 어느 값인지 쓰세요.", []
    if value.type not in _PARTS or value.op == "market":
        return "close나 volume처럼 숫자로 된 값을 쓰세요.", []
    code, advice = _PARTS[value.type]
    right = code.format(x.report.source.cut(node.span))
    return show(right) + advice, [change(node.span, right)]


def is_written(node: Expr) -> bool:
    """값을 바로 적은 자리인지. 음수는 빼기 부호까지다."""
    return isinstance(node.operand if isinstance(node, Unary) else node, Literal)


def as_percent(value: Value) -> list[str]:
    """비율이 올 자리에 단위 없이 적은 숫자가 뜻했을 비율. 0.03 이라고 적은 사람은 3% 를 뜻했을 때가 많다."""
    times, same = (plain(value.const * n) + "%" for n in (100, 1))
    return [same] if abs(value.const) >= MICRO or not value.const else [times, same]


def with_unit(x: Expressions, node: Expr, unit: str) -> list[Fix]:
    """단위 없이 쓴 숫자에 단위를 붙이는 고칠 방법. 바로 적은 숫자가 아니면 붙일 자리가 없다."""
    return [change(node.span, x.report.source.cut(node.span) + unit)] if is_written(node) else []
