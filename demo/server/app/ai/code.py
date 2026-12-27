"""지금 코드를 읽고 고치는 도구. 구문 트리의 자리만 바꾸므로 주석, 이름, 띄어쓰기는 그대로 남는다.

Code 는 바뀌지 않는다. 고치면 새 Code 가 나온다.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from math import ceil

from ..alchemy.compiler import parse
from ..alchemy.functions import quoted
from ..alchemy.nodes import (
    Action, Argument, Assign, Attribute, Call, Expr, Group, Guard, If, ListOf, Literal, Logic, Name, Node, Signal,
    Statement, Where, walk,
)
from ..alchemy.source import Source, apply_edits
from ..alchemy.trim import without_statements
from ..alchemy.words import CHARTS, EXITS, FIELDS
from ..contracts import MICRO, Span, TextEdit
from ..market.universe import Universe
from .pieces import Subject

INDENT = "    "
_WIDE = 100  # 한 줄이 이보다 길어지면 다음 줄에 이어 쓴다
_ORDER = ("name", "buy", "sell", "exit", "chart")  # 핸들러 안에서 문장을 놓는 순서


@dataclass(frozen=True, slots=True)
class Buy:
    """사는 문장과, 그것을 감싼 if."""

    call: Call
    inside: If | None
    target: Expr


class Code:
    def __init__(self, text: str, universe: Universe):
        self.source = Source(text)
        self.text = self.source.text
        self.module = parse(self.text)
        self.handler = self.module.handler
        self._universe = universe
        self.stocks: dict[str, Subject] = {}  # 코드에서 쓰는 이름 → 종목이나 묶음
        for node in self.module.top:
            if isinstance(node, Assign) and (subject := self.subject(node.value)):
                self.stocks[node.name] = subject

    def edited(self, edits: Iterable[TextEdit]) -> Code:
        return Code(apply_edits(self.text, edits), self._universe)

    # ---- 읽기 -----------------------------------------------------------------

    @property
    def interval(self) -> int:
        """봉 하나가 몇 분인지."""
        node = self.handler and self.handler.interval
        known = isinstance(node, Literal) and node.kind == "minutes" and node.value >= MICRO
        return node.value // MICRO if known else 1

    @property
    def follows_chart(self) -> bool:
        """종목을 정하지 않아 차트에 띄운 종목을 따라가는 코드인지."""
        return not any(isinstance(n, Call) and n.function in ("stock", "theme") for n in walk(self.module))

    @property
    def body(self) -> tuple[Statement, ...]:
        return self.handler.body if self.handler else ()

    @property
    def title(self) -> str:
        return str(self.module.strategy.name.value) if self.module.strategy else ""

    def cut(self, node: Node) -> str:
        return self.source.cut(node.span)

    def subject(self, node: Expr) -> Subject | None:
        """식이 가리키는 종목이나 묶음."""
        told = node.arguments[0].value if isinstance(node, Call) and node.arguments else None
        match node:
            case Name(name=name):
                return Subject("chart") if name == "stock" else self.stocks.get(name)
            case Group(inner=inner):
                return self.subject(inner)
            case Call(function="stock") if isinstance(told, Literal) and told.kind == "string":
                stock = self._universe.find(told.value)
                return stock and Subject("stock", stock.symbol)
            case Call(function="theme") if isinstance(told, Literal):
                return Subject("theme", told.value)
            case Attribute(name="suppliers", target=of):
                customer = self.subject(of)
                return customer and Subject("suppliers", customer.key)
            case Attribute(name="members", target=of):
                return self.subject(of)
            case ListOf(items=items):
                found = [self.subject(i) for i in items]
                return Subject("stocks", tuple(s.key for s in found if s)) if all(found) else None
            case Where(base=base):
                return self.subject(base)
            case Call(function="top") if told:
                return self.subject(told)
        return None

    def base(self, node: Expr) -> Expr:
        """top 과 where 를 벗긴 묶음. 이름이면 그 이름이 가리키는 식까지 따라간다."""
        while True:
            match node:
                case Call(function="top", arguments=(first, *_)):
                    node = first.value
                case Where(base=inner) | Group(inner=inner):
                    node = inner
                case Name(name=name) if name not in self.stocks and isinstance(made := self.made(name), Where | Call):
                    node = made
                case _:
                    return node

    def buys(self) -> list[Buy]:
        found: list[Buy] = []

        def look(statements: Iterable[Statement], inside: If | None) -> None:
            for node in statements:
                if isinstance(node, If):
                    look(node.body, node)
                elif isinstance(node, Action) and node.call.function == "buy" and node.call.arguments:
                    found.append(Buy(node.call, inside, node.call.arguments[0].value))

        look(self.body, None)
        return found

    def traded(self) -> list[tuple[str, Subject]]:
        """사는 종목마다 (코드에서 쓰는 이름, 종목). 차트 종목이면 이름이 stock 이다."""
        found = [(self.cut(node), self.subject(node)) for buy in self.buys() for node in [self.base(buy.target)]]
        return list(dict.fromkeys((name, subject) for name, subject in found if subject))

    def trades(self, call: Call) -> Subject | None:
        """사거나 파는 문장의 종목."""
        return self.subject(self.base(call.arguments[0].value)) if call.arguments else None

    def name_of(self, subject: Subject) -> str | None:
        """이 종목을 코드에서 부르는 이름. 코드에 없으면 None."""
        return next((name for name, s in self.stocks.items() if s == subject), None)

    def statements(self, *functions: str) -> list[Action]:
        """이 이름의 문장들. if 안에 든 것도 찾는다."""
        return [n for n in walk(self.module) if isinstance(n, Action) and n.call.function in functions]

    def assigned(self, name: str) -> Assign | None:
        return next((n for n in walk(self.module) if isinstance(n, Assign) and n.name == name), None)

    def reached(self, *nodes: Node) -> Iterator[Node]:
        """이 식들의 모든 노드. 이름을 붙인 식은 그 식까지 따라가고, 종목의 이름에서는 멈춘다."""
        waiting, known = list(nodes), set(self.stocks)
        while waiting:
            for node in walk(waiting.pop(0)):
                yield node
                if isinstance(node, Name) and node.name not in known:
                    known.add(node.name)
                    named = (n for n in walk(self.module) if isinstance(n, Assign | Signal) and n.name == node.name)
                    waiting += [n.value for n in named]

    def made(self, name: str) -> Expr | None:
        """이름을 붙인 식."""
        made = self.assigned(name)
        return made and made.value

    def where(self, node: Expr) -> Where | None:
        """묶음에서 종목을 고르는 where. 이름을 붙여 둔 것도 찾는다."""
        for part in walk(node):
            if isinstance(part, Where):
                return part
            if isinstance(part, Name) and (made := self.assigned(part.name)) and (found := self.where(made.value)):
                return found
        return None

    def guard(self, name: str) -> Guard | None:
        return next((n for n in self.module.top if isinstance(n, Guard) and n.name == name), None)

    def free_name(self, name: str, others: Iterable[str] = ()) -> str:
        """코드와 others 에 없는 이름. entry 가 있으면 entry2 다."""
        taken = {n.name for n in walk(self.module) if isinstance(n, Assign | Signal | Name)} | set(others)
        return next(n for n in (name, *(f"{name}{i}" for i in range(2, 1000))) if n not in taken)

    def _reads(self) -> Counter[str]:
        return Counter(n.name for n in walk(self.module) if isinstance(n, Name))

    # ---- 틀과 종목 --------------------------------------------------------------

    def framed(self, interval: int) -> Code:
        """핸들러가 없으면 빈 핸들러를 만든다."""
        if self.handler:
            return self
        frame = f"on bar_close({interval}m) {{\n}}\n"
        return Code(f"{self.text.rstrip()}\n\n{frame}" if self.text.strip() else frame, self._universe)

    def titled(self, title: str) -> Code:
        if self.module.strategy:
            return self.replaced(self.module.strategy.name, quoted(title))
        return Code(f"strategy {quoted(title)}\n\n{self.text}", self._universe)

    def with_stocks(self, lines: list[tuple[str, str]]) -> Code:
        """종목을 정하는 줄들을 더한다. (식, 주석) 이고, 함께 넣는 주석은 세로로 맞춘다."""
        width = max(len(code) for code, _ in lines) + 4
        text = "\n".join(f"{code:<{width}}// {role}" for code, role in lines)
        return self._with_top(text, [n for n in self.module.top if isinstance(n, Assign)])

    def with_guard(self, line: str) -> Code:
        guards = [n for n in self.module.top if isinstance(n, Guard)]
        return self._with_top(line, guards) if guards else self._with_top(line, list(self.module.top[-1:]), gap="\n")

    def _with_top(self, text: str, after: list[Node], gap: str = "") -> Code:
        """핸들러 앞, after 의 마지막 문장 바로 뒤에 넣는다."""
        if after:
            return self._insert(self.source.line_end(self.source.index(after[-1].span.end)), f"\n{gap}{text}")
        if self.module.strategy:
            return self._insert(self.source.line_end(self.source.index(self.module.strategy.span.end)), f"\n\n{text}")
        first = min((n.span.start for n in (*self.module.top, self.handler) if n), default=0)
        return self._insert(self._above(self.source.index(first)), f"{text}\n\n")

    def _above(self, index: int) -> int:
        """바로 위에 붙여 쓴 주석의 첫 글자. 주석과 그 아래 문장 사이에 끼어들지 않으려는 것이다."""
        start = self.source.line_start(index)
        while start and self.text[self.source.line_start(start - 1) : start].strip().startswith("//"):
            start = self.source.line_start(start - 1)
        return start

    def settled(self, name: str) -> Code:
        """차트 종목을 따라가던 식을 name 의 것으로 바꾼다. close 는 target.close 가 되고 stock 은 target 이 된다."""
        inside = {part for n in walk(self.module) if isinstance(n, Where) for part in walk(n.condition)}
        inside |= {part for n in walk(self.module) if isinstance(n, Argument) and n.name == "by" for part in walk(n)}
        mine = {n.name for n in walk(self.module) if isinstance(n, Assign | Signal)}
        edits = []
        for node in walk(self.module):
            if not isinstance(node, Name) or node in inside or node.name in mine:
                continue
            if node.name == "stock":
                edits.append(TextEdit(node.span.start, node.span.end, name))
            elif node.name in FIELDS:
                edits.append(TextEdit(node.span.start, node.span.start, f"{name}."))
        return self.edited(edits)

    # ---- 문장 넣고 빼기 ------------------------------------------------------------

    def with_statement(self, text: str, kind: str) -> Code:
        """핸들러 안에 문장을 넣는다. 같은 갈래의 문장 뒤에 놓고, 없으면 _ORDER 에서 앞선 갈래의 뒤에 놓는다."""
        rank = _ORDER.index(kind)
        before = [n for n in self.body if _ORDER.index(_kind(n)) <= rank]
        block = "\n".join(INDENT + line if line else line for line in text.split("\n"))
        if not self.body:
            return self._into_empty(block)
        if not before:
            first = self._above(self.source.index(self.body[0].span.start))
            return self._insert(first, f"{block}\n" + ("" if _kind(self.body[0]) == kind else "\n"))
        last = before[-1]
        apart = _kind(last) != kind and not (_kind(last) in ("buy", "sell") and kind == "exit") or kind == "buy"
        end = self.source.index(last.span.end)
        line_end = self.source.line_end(end)
        gap = "\n" if apart else ""
        if "}" in self.text[end:line_end].split("//")[0]:  # on bar_close(1m) { … } 를 한 줄에 썼다
            return self._insert(end, f"\n{gap}{block}\n")
        return self._insert(line_end, f"\n{gap}{block}")

    def above(self, at: int, lines: list[str]) -> Code:
        """at 번째로 사는 문장의 if 바로 위에 줄들을 넣는다."""
        start = self.source.line_start(self.source.index(self.buys()[at].inside.span.start))
        return self._insert(start, "".join(f"{INDENT}{line}\n" for line in lines) + "\n")

    def _into_empty(self, block: str) -> Code:
        close = self.source.index(self.handler.span.end) - 1
        start = self.source.line_start(close)
        if self.text[start:close].strip():  # on bar_close(1m) { } 를 한 줄에 썼다
            return self._insert(close, f"\n{block}\n")
        opened = self.text.index("{", self.source.index(self.handler.span.start)) + 1
        if not self.text[opened:close].strip():  # 빈 줄뿐이면 그 자리에 쓴다
            return self.edited([TextEdit(self.source.utf16(opened), self.source.utf16(start), f"\n{block}\n")])
        return self._insert(start, f"{block}\n")

    def _insert(self, at: int, text: str) -> Code:
        spot = self.source.utf16(at)
        return self.edited([TextEdit(spot, spot, text)])

    def without(self, edits: Iterable[TextEdit]) -> Code:
        """지우고, 그 때문에 아무도 읽지 않게 된 이름도 함께 지운다."""
        code, before = self.edited(edits), self._reads()
        while True:
            now = code._reads()
            idle = [n for n in walk(code.module) if isinstance(n, Assign) and before[n.name] and not now[n.name]]
            if not idle:
                return code
            code = code.edited(without_statements(code.source, [n.span for n in idle]))

    # ---- 조건 더하기 -------------------------------------------------------------

    def with_terms(self, node: Expr, terms: list[str]) -> Code:
        """조건식에 and 로 조건을 더한다. 이름을 붙인 조건이고 여기서만 쓰면 그 이름을 정한 자리에 더한다."""
        for part in terms_of(node):
            if isinstance(part, Name) and (made := self.assigned(part.name)) and self._reads()[part.name] == 1:
                return self._extended(made.value, terms, self._column(made.value.span))
        return self._extended(node, terms, None)

    def _column(self, span: Span) -> int:
        start = self.source.index(span.start)
        return start - self.source.line_start(start)

    def _extended(self, node: Expr, terms: list[str], column: int | None) -> Code:
        """column 이 있으면 새 줄에 이어 쓰고, 없으면 같은 줄에 붙인다."""
        start, end = self.source.index(node.span.start), self.source.index(node.span.end)
        opened = [TextEdit(node.span.start, node.span.start, "("), TextEdit(node.span.end, node.span.end, ")")]
        wrap = opened if isinstance(node, Logic) and node.operator == "or" else []
        line_end = self.source.line_end(end)
        rest = self.text[end:line_end].split("//")[0].strip()
        if column is None or rest:
            added = "".join(f" and {t}" for t in terms)
            if len(self.text[self.source.line_start(start) : line_end]) + len(added) > _WIDE:
                pad = " " * self._column(node.span)
                added = "".join(f"\n{pad}and {t}" for t in terms)
            return self.edited([*wrap, TextEdit(node.span.end, node.span.end, added)])
        if isinstance(node, Logic) and node.operator == "and":  # 앞의 and 와 줄을 맞춘다
            line = self.text[self.source.line_start(self.source.index(node.terms[-1].span.start)) :]
            bare = line.lstrip(" \t")
            column = len(line) - len(bare) if bare.startswith("and") else column
        at = self.source.utf16(line_end)
        return self.edited([*wrap, TextEdit(at, at, "".join(f"\n{' ' * column}and {t}" for t in terms))])

    # ---- 인자 고치기 -------------------------------------------------------------

    def with_option(self, function: str, name: str, value: str, whose: Collection[Subject] = ()) -> Code:
        """이 문장들의 `max_slip=0.5%` 같은 인자를 고치거나 끝에 더한다. whose 가 있으면 그 종목들의 문장만이다."""
        mine = [s for s in self.statements(function) if not whose or self.trades(s.call) in whose]
        return self.edited(edit for s in mine for edit in _option(s.call, name, value))

    def with_drawing(self, call: Call, name: str, at: int, value: str) -> Code:
        """차트 문장 하나의 색이나 글자를 바꾼다. at 은 이름 없이 썼을 때의 자리다."""
        if found := argument(call, name, at):
            return self.replaced(found, value)
        return self.edited(_option(call, name, value))

    def replaced(self, node: Node, text: str) -> Code:
        return self.edited([TextEdit(node.span.start, node.span.end, text)])

    def respelled(self, old: str, new: str, nodes: Iterable[Node] | None = None) -> Code:
        """old 와 글자가 같은 식을 모두 new 로 바꾼다. 띄어쓰기는 달라도 된다. nodes 가 있으면 그 가운데서만 바꾼다."""
        wanted = squeezed(old)
        same = {n.span: n for n in (walk(self.module) if nodes is None else nodes)
                if isinstance(n, Expr) and squeezed(self.cut(n)) == wanted}
        return self.edited([TextEdit(span.start, span.end, new) for span in same])


def _kind(node: Statement) -> str:
    """문장의 갈래(_ORDER)."""
    match node:
        case If():
            calls = {n.call.function for n in walk(node) if isinstance(n, Action)}
            return "buy" if "buy" in calls else "sell" if "sell" in calls else "chart"
        case Action(call=Call(function=function)):
            return "exit" if function in EXITS else "chart" if function in CHARTS else "name"
        case Signal():
            return "chart"
    return "name"


def _option(call: Call, name: str, value: str) -> list[TextEdit]:
    """이름을 붙인 인자를 고치거나, 없으면 끝에 더하는 편집."""
    if found := next((a.value for a in call.arguments if a.name == name), None):
        return [TextEdit(found.span.start, found.span.end, value)]
    end = call.arguments[-1].span.end if call.arguments else None
    return [TextEdit(end, end, f", {name}={value}")] if end else []


def squeezed(text: str) -> str:
    """띄어쓰기를 뺀 식. 같은 식인지 견줄 때 쓴다."""
    return "".join(text.split())


def argument(call: Call, name: str, at: int) -> Expr | None:
    """이름을 붙였거나 at 번째에 쓴 인자."""
    named = next((a.value for a in call.arguments if a.name == name), None)
    plain = [a.value for a in call.arguments if a.name is None]
    return named or (plain[at] if at < len(plain) else None)


def spell(template: str, name: str, interval: int) -> str:
    """표현표의 식을 코드로 쓴다. name 은 종목의 이름이고, 차트 종목이거나 where 안이면 빈 글자다."""
    text = re.sub(r"@(?=\w)", f"{name}." if name else "", template).replace("@", name or "stock")
    text = re.sub(r"<([\d.]+)(분|봉)>", lambda m: str(ceil(float(m[1]) / (interval if m[2] == "분" else 1))), text)
    return re.sub(r"<(-?)(\d\d):(\d\d)>",
                  lambda m: _one_bar(int(m[2]) * 60 + int(m[3]), -interval if m[1] else interval), text)


def _one_bar(minute: int, interval: int) -> str:
    """minute 부터 봉 하나만 닫히는 시간의 다른 쪽 끝. "10시에"는 그때 닫히는 봉 하나를 뜻한다. interval 이 음수면 minute 이 끝이다."""
    other = minute + interval + (1 if interval < 0 else -1)
    return f"{other // 60:02d}:{other % 60:02d}"


def stock_call(name: str) -> str:
    return f"stock({quoted(name)})"


def terms_of(node: Expr) -> Iterator[Expr]:
    """and 로 이은 조건들."""
    if isinstance(node, Logic) and node.operator == "and":
        yield from node.terms
    else:
        yield node
