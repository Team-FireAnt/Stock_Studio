"""Alchemy 코드를 글자로 고친다. 사람이 쓴 줄과 주석은 그대로 두고 필요한 자리만 바꾼다."""

from __future__ import annotations

import re

_HIDDEN = re.compile(r'//[^\n]*|"(?:[^"\\\n]|\\.)*"')
_HANDLER = re.compile(r"\bon\s+(?:candle|bar_close)\s*\(\s*(\d+)m\s*\)\s*\{")
_GUARD = re.compile(r"\bguard\s*\{")
_STOP_LOSS = re.compile(r"\bstop_loss\s*=\s*([^\s}]+)")
_TAKE_PROFIT = re.compile(r"\bif\s+position\.return_pct\s*>=?\s*(\d+(?:\.\d+)?%)\s*\{\s*sell\s*\(\s*position\.shares\s*\)\s*\}")
_NAME = re.compile(r"[^\W\d]\w*")

EMPTY = "on candle(1m) {\n}\n"


class CannotEdit(Exception):
    """`on candle(…) { … }`을 찾지 못해서 어디를 고칠지 알 수 없다."""


def _code_only(source: str) -> str:
    """주석과 문자열을 같은 길이의 빈칸으로 바꾼다. 그 안의 글자를 코드로 읽지 않으면서 자리는 그대로다."""
    return _HIDDEN.sub(lambda found: " " * len(found[0]), source)


def started(source: str) -> str:
    """비어 있는 코드면 뼈대를 붙인다."""
    if _code_only(source).strip():
        return source
    comments = source.strip()
    return f"{comments}\n{EMPTY}" if comments else EMPTY


def minutes(source: str) -> int:
    """봉 길이(분)"""
    found = _HANDLER.search(_code_only(source))
    return int(found[1]) if found else 1


def is_chart_only(source: str) -> bool:
    """첫 문장이 `chart`라서 주문을 쓸 수 없는지."""
    return _code_only(source).split(maxsplit=1)[:1] == ["chart"]


def count_buys(source: str) -> int:
    """사는 주문의 수"""
    return len(re.findall(r"\bbuy\s*\(", _code_only(source)))


def has_signal(source: str, condition: str) -> bool:
    """이름이 달라도 조건이 같은 신호가 이미 있는지."""
    return re.search(rf"\bsignal\s+\w+\s*=\s*{re.escape(condition)}\s*(?:\n|\}}|//|$)", source) is not None


def add_line(source: str, line: str) -> str:
    """봉마다 하는 일의 맨 끝에 한 줄을 더한다."""
    code = _code_only(source)
    found = _HANDLER.search(code)
    if found is None:
        raise CannotEdit
    end = _closing(code, found.end())
    before = source[:end].rstrip()
    line = "\n".join(f"    {row}" for row in line.splitlines())
    return f"{before}\n{line}\n{source[end:]}"


def add_new_line(source: str, line: str) -> str:
    """같은 줄이 이미 있으면 그대로 둔다. 띄어쓰기는 보지 않는다."""
    return source if _packed(line) in _packed(source) else add_line(source, line)


def stop_loss(source: str) -> str | None:
    """지금 코드의 손절. `3%`처럼 적힌 그대로다."""
    place = _stop_loss_place(source)
    return source[slice(*place)] if place else None


def with_stop_loss(source: str, pct: str) -> str:
    place = _stop_loss_place(source)
    if place:
        return source[: place[0]] + pct + source[place[1] :]
    found = _HANDLER.search(_code_only(source))
    if found is None:
        raise CannotEdit
    return f"{source[: found.start()]}guard {{ stop_loss = {pct} }}\n\n{source[found.start() :]}"


def take_profit(source: str) -> str | None:
    """`if position.return_pct >= 3% { sell(position.shares) }`의 3%. 이런 줄이 하나일 때만 답한다."""
    found = list(_TAKE_PROFIT.finditer(_code_only(source)))
    return found[0][1] if len(found) == 1 else None


def with_take_profit(source: str, pct: str) -> str:
    found = list(_TAKE_PROFIT.finditer(_code_only(source)))
    if len(found) == 1:
        start, end = found[0].span(1)
        return source[:start] + pct + source[end:]
    return add_line(source, f"if position.return_pct >= {pct} {{ sell(position.shares) }}")


def with_order(source: str, condition: str, order: str) -> str:
    """조건이 똑같은 같은 쪽 주문이 있으면 수량만 바꾸고, 없으면 한 줄을 더한다."""
    side = order.split("(", 1)[0]
    same = re.compile(rf"\bif\s+{re.escape(condition)}\s*\{{\s*({side}\s*\([^()]*\))\s*\}}")
    found = same.search(_code_only(source))
    if found:
        start, end = found.span(1)
        return source[:start] + order + source[end:]
    return add_line(source, f"if {condition} {{ {order} }}")


def unused_name(source: str, name: str) -> str:
    """이름은 한 번만 정할 수 있어서, 이미 쓴 이름이면 뒤에 번호를 붙인다."""
    used = set(_NAME.findall(_code_only(source)))
    number, free = 2, name
    while free in used:
        free, number = f"{name}_{number}", number + 1
    return free


def _stop_loss_place(source: str) -> tuple[int, int] | None:
    code = _code_only(source)
    guard = _GUARD.search(code)
    if guard is None:
        return None
    found = _STOP_LOSS.search(code, guard.end(), _closing(code, guard.end()))
    return found.span(1) if found else None


def _closing(code: str, start: int) -> int:
    """start 바로 앞에서 열린 중괄호가 닫히는 자리."""
    depth = 1
    for place in range(start, len(code)):
        depth += {"{": 1, "}": -1}.get(code[place], 0)
        if depth == 0:
            return place
    raise CannotEdit


def _packed(text: str) -> str:
    return re.sub(r"\s+", "", text)
