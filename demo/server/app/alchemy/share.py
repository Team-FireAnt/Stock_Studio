"""차트 공유: 매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 빼고 나머지 그림만 남긴다."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator

from ..contracts import CompileEnv
from .cards import Cards
from .checker import Checker
from .compiler import MAX_SOURCE, read
from .nodes import Action, Assign, Call, Function, Guard, If, Module, Name, Node, walk
from .nouns import said
from .report import Reporter, TooLarge
from .source import Source, apply_edits, show
from .trim import without_statements
from .values import Branch, Draw, Plan, Step, Value, every_step
from .words import EXITS, ORDERS

_PREFACE = re.compile(r"\A(?:[ \t]*(?://[^\n]*)?\n)+")  # 첫 문장보다 위에 적은 주석


_COMMENT = re.compile(r'("(?:[^"\\]|\\.)*")|[ \t]*//.*?(?=\r?$)')  # 글자 안의 // 는 주석이 아니므로 글자를 먼저 찾는다
_EXTRA_BLANKS = re.compile(r"(\A|\{[ \t\r]*\n|\n[ \t\r]*\n)(?:[ \t\r]*\n)+")
_BLANKS_AT_END = re.compile(r"\n(?:[ \t\r]*\n)+(?=[ \t]*\}|\Z)")


def chart_only(source: str, env: CompileEnv) -> tuple[str, list[str]]:
    """남에게 보여 줄 차트. (매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 뺀 소스, 뺀 문장의 설명). 뺄 것이 없으면 그대로다.

    매매 규칙이 있던 소스는 주석도 모두 뺀다. 주석은 어디에 있든 뺀 규칙을 말로 적은 것일 수 있다. 매매 규칙이 없던 소스의 주석은
    뺀 그림에 붙은 것만 빼고 남긴다.
    """
    return without_rules(source, env, comments=False)


def without_rules(source: str, env: CompileEnv, comments: bool = True) -> tuple[str, list[str]]:
    """chart_only 와 같은 것을 뺀다. comments 면 매매 규칙이 있던 소스에서도 남은 문장의 주석은 둔다.

    문법이 틀렸거나 너무 커서 읽을 수 없는 소스는 그대로 돌려준다.
    """
    report = Reporter(Source(source))
    if len(source) > MAX_SOURCE:
        return source, []
    try:
        module = read(report)
        rules = [n for n in walk(module) if isinstance(n, Guard) or isinstance(n, Action)
                 and n.call.function in (*ORDERS, *EXITS)]
        if report.failed:
            return source, []
        checker = Checker(module, env, report)
        plan = checker.run()
        cards = Cards(plan, module, checker.phrases, report.source).cards
    except (RecursionError, TooLarge):
        return source, []
    gone = sorted([*rules, *_about_holdings(plan.steps)], key=lambda n: n.span.start)
    if not gone:
        return source, []
    told = {c.span.start: said(c.parts) for c in cards if c.section not in ("stocks", "when")}
    removed = [told.get(n.span.start) or show(report.source.cut(n.span)) for n in gone]
    edits = without_statements(report.source, [n.span for n in _leftovers(module, gone, plan)])
    left = apply_edits(report.source.text, edits)
    if not rules:
        return left, removed
    left = _PREFACE.sub("", left)  # 맨 위의 주석은 전략을 말로 설명한 것이라, 두면 뺀 규칙이 글로 남는다
    return (left if comments else _without_comments(left)), removed


def _about_holdings(steps: tuple[Step, ...], inside: bool = False) -> Iterator[Node]:
    """가진 종목이나 산 가격을 보고 그리는 문장. 매매가 없으면 아무것도 그리지 않거나, 언제 사고파는지를 대신 말해 준다."""
    for step in steps:
        if isinstance(step, Branch):
            yield from _about_holdings(step.body, inside or _reads_holding(step.condition))
        elif isinstance(step, Draw) and (inside or _reads_holding(step.value)):
            yield step.node


def _reads_holding(value: Value) -> bool:
    waiting, seen = [value], set()
    while waiting:
        value = waiting.pop()
        if value.op in ("holding", "position"):
            return True
        if value not in seen:
            seen.add(value)
            waiting += value.args
    return False


def _without_comments(text: str) -> str:
    """주석뿐이던 줄은 줄째 지운다. 그 자리에 빈 줄이 겹쳐 남지 않게 한다."""
    lines = text.split("\n")
    left = [_COMMENT.sub(lambda found: found[1] or "", line) for line in lines]
    kept = "\n".join(new for old, new in zip(lines, left, strict=True) if new.strip() or new == old)
    kept = _EXTRA_BLANKS.sub(r"\1", kept)
    return _BLANKS_AT_END.sub("\n", kept)


def _leftovers(module: Module, rules: list[Node], plan: Plan) -> list[Node]:
    """뺄 문장들과, 그 문장들만 쓰던 이름과 빈 if.

    종목을 읽지 않는 그림은 첫 종목의 차트에 그린다. 그래서 그런 그림이 있으면 첫 종목은 쓰는 곳이 없어져도 남긴다.
    """
    stocks = [n for n in module.top if isinstance(n, Assign)
              and any(isinstance(part, Call) and part.function in ("stock", "theme") for part in walk(n))]
    gone = unread(module, rules)
    floating = any(isinstance(step, Draw) and not step.value.symbols for step in every_step(plan.steps))
    if stocks and stocks[0] in gone and (floating or all(n in gone for n in stocks)):
        gone = unread(module, rules, stocks[0].name)
    return gone


def unread(module: Module, rules: list[Node], kept: str = "") -> list[Node]:
    """rules 를 지우면 함께 지울 문장들. 처음부터 아무도 읽지 않던 이름과 kept 는 남긴다."""
    reads = Counter(name for part in walk(module) if (name := _read_name(part)))
    reads[kept] += 1
    defined: dict[str, list[Node]] = defaultdict(list)
    parent: dict[Node, If] = {}
    for part in walk(module):
        if isinstance(part, Assign | Function):
            defined[part.name].append(part)
        elif isinstance(part, If):
            parent |= dict.fromkeys(part.body, part)
    left = Counter(parent.values())  # if → 남은 문장의 수
    gone: set[Node] = set()  # 지운 문장과 그 안의 모든 노드
    out, waiting = [], list(rules)
    while waiting:
        node = waiting.pop()
        if node in gone:
            continue
        out.append(node)
        for part in walk(node):
            if part not in gone:
                gone.add(part)
                if name := _read_name(part):
                    reads[name] -= 1
                    if not reads[name]:
                        waiting += defined[name]
        if around := parent.get(node):
            left[around] -= 1
            if not left[around]:
                waiting.append(around)
    return [n for n in out if parent.get(n) not in gone]


def _read_name(node: Node) -> str:
    return node.name if isinstance(node, Name) else node.function if isinstance(node, Call) else ""
