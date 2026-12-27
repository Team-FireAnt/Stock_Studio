"""구문 트리. 파서가 만들고 검사기가 읽는다.

모든 노드의 `span` 은 소스에서 차지한 자리다(UTF-16 번호). 코드를 고치는 쪽(AI, 조건 카드)은 이 자리만 바꾸면
주석과 띄어쓰기를 그대로 둘 수 있다. 문법이 틀린 자리에는 `Broken` 이 들어가고, 뒤 단계는 그 자리를 다시 나무라지 않는다.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal as OneOf

from ..contracts import Span


@dataclass(frozen=True, slots=True, eq=False)
class Node:
    span: Span


# ---- 식 --------------------------------------------------------------------


@dataclass(frozen=True, slots=True, eq=False)
class Literal(Node):
    """숫자, 문자열, 참·거짓. 숫자의 value 는 1,000,000 을 곱한 정수이고 분은 분 단위다."""

    kind: OneOf["number", "krw", "shares", "ratio", "minutes", "string", "bool"]
    value: int | str | bool
    whole: bool = False  # 소수점 없이 쓴 숫자인지. 봉 개수 자리에는 이런 숫자만 온다


@dataclass(frozen=True, slots=True, eq=False)
class Name(Node):
    name: str


@dataclass(frozen=True, slots=True, eq=False)
class Attribute(Node):
    """`target.name`"""

    target: Expr
    name: str
    name_span: Span


@dataclass(frozen=True, slots=True, eq=False)
class Index(Node):
    """`target[offset]`"""

    target: Expr
    offset: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Argument(Node):
    """호출의 인자 하나. `max_slip=0.5%` 처럼 이름을 붙이지 않았으면 name 은 None."""

    name: str | None
    value: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Call(Node):
    function: str
    function_span: Span
    arguments: tuple[Argument, ...]


@dataclass(frozen=True, slots=True, eq=False)
class Unary(Node):
    operator: OneOf["-", "not"]
    operand: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Binary(Node):
    """사칙연산과 비교."""

    operator: OneOf["+", "-", "*", "/", "==", "!=", "<", "<=", ">", ">="]
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Logic(Node):
    """`a and b and c` 는 항 셋을 가진 노드 하나다."""

    operator: OneOf["and", "or"]
    terms: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False)
class Group(Node):
    """괄호로 묶은 식."""

    inner: Expr


@dataclass(frozen=True, slots=True, eq=False)
class ListOf(Node):
    """`[stock("…"), stock("…")]`"""

    items: tuple[Expr, ...]


@dataclass(frozen=True, slots=True, eq=False)
class Where(Node):
    """`base where condition`"""

    base: Expr
    condition: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Broken(Node):
    """문법이 틀려 읽지 못한 식."""


Expr = Literal | Name | Attribute | Index | Call | Unary | Binary | Logic | Group | ListOf | Where | Broken


# ---- 문장 ------------------------------------------------------------------


@dataclass(frozen=True, slots=True, eq=False)
class Assign(Node):
    name: str
    name_span: Span
    value: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Signal(Node):
    name: str
    name_span: Span
    value: Expr


@dataclass(frozen=True, slots=True, eq=False)
class If(Node):
    condition: Expr
    body: tuple[Statement, ...]


@dataclass(frozen=True, slots=True, eq=False)
class Action(Node):
    """주문, 청산, 차트처럼 호출 하나로 된 문장."""

    call: Call


@dataclass(frozen=True, slots=True, eq=False)
class BrokenStatement(Node):
    """문법이 틀려 읽지 못한 문장. 무엇을 정의하거나 불렀는지는 알 때만 적는다."""

    defines: str = ""
    calls: str = ""


Statement = Assign | Signal | If | Action | BrokenStatement


# ---- 핸들러 밖 ---------------------------------------------------------------


@dataclass(frozen=True, slots=True, eq=False)
class StrategyName(Node):
    """`strategy "이름"`"""

    name: Literal


@dataclass(frozen=True, slots=True, eq=False)
class Guard(Node):
    """`guard daily_loss_limit = 30000KRW`"""

    name: str
    name_span: Span
    value: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Function(Node):
    """`fn gap(a, b) = (a - b) / b`"""

    name: str
    name_span: Span
    parameters: tuple[Name, ...]
    body: Expr


@dataclass(frozen=True, slots=True, eq=False)
class Handler(Node):
    """`on bar_close(1m) { … }`"""

    interval: Expr
    body: tuple[Statement, ...]


Top = Assign | Guard | Function | BrokenStatement


@dataclass(frozen=True, slots=True, eq=False)
class Module(Node):
    """소스 하나."""

    strategy: StrategyName | None
    top: tuple[Top, ...]
    handler: Handler | None


def children(node: Node) -> tuple[Node, ...]:
    """바로 아래의 노드들. 소스에 나온 순서다."""
    match node:
        case Attribute(target=x) | Group(inner=x) | Unary(operand=x) | Argument(value=x):
            return (x,)
        case Assign(value=x) | Signal(value=x) | Guard(value=x) | Function(body=x) | Action(call=x):
            return (x,)
        case Index(target=a, offset=b) | Binary(left=a, right=b) | Where(base=a, condition=b):
            return (a, b)
        case Call(arguments=many) | Logic(terms=many) | ListOf(items=many):
            return many
        case If(condition=head, body=body) | Handler(interval=head, body=body):
            return (head, *body)
        case Module(strategy=name, top=top, handler=handler):
            return tuple(n for n in (name, *top, handler) if n is not None)
    return ()


def walk(node: Node) -> Iterator[Node]:
    """자신과 그 아래의 모든 노드. 소스에 나온 순서다."""
    waiting = [node]
    while waiting:
        node = waiting.pop()
        yield node
        waiting.extend(reversed(children(node)))
