"""조건 카드: 전략을 한국어 문장으로 풀어 쓴 목록. 코드를 모르는 사람은 코드 대신 이것을 보고, 숫자를 눌러 고친다.

사는 조건은 and 로 쪼갠 가장 작은 조건마다 카드 하나와 신호등 하나를 만든다. 이름을 붙인 조건은 이름이 가리키는 식까지 풀어 쓴다.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace

from ..contracts import Card, Span, TextEdit, WatchSpec
from .korean import josa, percent
from .nodes import Name, Node, walk
from .nouns import Parts, join, said, tail
from .phrases import Phrases, bend
from .report import TooLarge
from .source import Source
from .trim import without_condition, without_statements, without_term
from .values import Branch, Declared, Draw, Exit, Limit, Order, Plan, Step, Value, base, most, possible_symbols
from .watch import Watch, describe
from .words import COLOR_NAMES

SECTIONS = ("stocks", "when", "buy", "sell", "guard", "chart", "signal")
DEEP = 3  # 조건 안의 조건을 이보다 깊이 풀어 쓰지 않는다
MAX_CARDS = 1_000  # if 를 겹쳐 쓰면 짧은 코드에서도 카드가 곱으로 늘어난다


@dataclass(frozen=True, slots=True)
class _Term:
    """and 로 쪼갠 조건 하나."""

    value: Value
    remove: tuple[TextEdit, ...] = ()
    group: Value | None = None  # where 의 조건이면 그 묶음


class Cards:
    """cards 와 watches 를 만든다. 틀린 문장은 Plan 에 없으므로 읽을 수 있었던 문장만 나온다."""

    def __init__(self, plan: Plan, module: Node, phrases: Phrases, source: Source):
        self.watches: list[Watch] = []
        self._plan = plan
        self._phrases = phrases
        self._source = source
        self._names = {n.name for n in walk(module) if isinstance(n, Name)}  # 어디선가 읽는 이름
        self._cards: dict[str, list[Card]] = defaultdict(list)
        self._lights: dict[tuple[Value, Value | None], str] = {}  # (조건, 묶음) → 신호등의 id
        self._split_already: dict[Branch, list[_Term]] = {}
        self._above: list[Value] | None = None  # 파는 문장을 적을 때, 바로 위에 적혀 있는 조건들
        self._write()
        self.cards = tuple(replace(c, id=f"c{i}")
                           for i, c in enumerate((c for s in SECTIONS for c in self._cards[s]), 1))

    def _write(self) -> None:
        plan = self._plan
        found = list(_with_branches(plan.steps, ()))
        buys = [(step, inside) for step, inside in found if isinstance(step, Order) and step.side == "buy"]
        self._bought = {s for order, _ in buys for s in possible_symbols(order.target)}
        self._stops = Counter(s for step, _ in found if isinstance(step, Exit) and step.rule.kind == "stop_loss"
                              for s in step.rule.symbols)
        for declared in plan.declared:
            self._stock(declared)
        if not plan.declared and plan.symbols and plan.on:
            self._add("stocks", ["차트에 띄운 종목"], plan.on)
        self._when(buys)
        for step, inside in found:
            match step:
                case Order(side="buy"):
                    self._add("buy", self._buy(step), step.node.span, remove=self._without(step, inside))
                case Order():
                    self._sell(step, inside)
                case Exit():
                    self._above = None
                    self._add("sell", self._exit(step), step.node.span,
                              remove=() if self._must_stay(step) else self._without(step, inside))
                case Draw(kind="signal"):
                    self._signal(step, inside, watched=not buys)
                case Draw():
                    self._add("chart", self._draw(step), step.node.span, remove=self._without(step, inside))
        for limit in plan.limits:
            self._add("guard", self._guard(limit), limit.node.span,
                      remove=without_statements(self._source, [limit.node.span]))

    def _add(self, section: str, parts: Parts, span: Span, *, watch: str | None = None,
             remove: tuple[TextEdit, ...] = (), depth: int = 0, text: str = "") -> None:
        if sum(map(len, self._cards.values())) >= MAX_CARDS:
            raise TooLarge(f"조건과 문장이 모두 {MAX_CARDS:,}개를 넘어요.")
        self._cards[section].append(Card("", section, tuple(parts), span, watch, remove, depth, text or said(parts)))

    # ---- 종목 ----------------------------------------------------------------

    def _stock(self, declared: Declared) -> None:
        value = declared.value
        role = "살펴보는 종목" if self._bought.isdisjoint(possible_symbols(value)) else "사고파는 종목"
        remove = () if declared.name in self._names else without_statements(self._source, [declared.node.span])
        self._add("stocks", join(f"{role}: ", self._declared(value)), declared.node.span, remove=remove)

    def _declared(self, value: Value) -> Parts:
        """코드에 적은 종목이나 묶음."""
        phrases = self._phrases
        if value.op == "stock":
            return phrases.chip(value.given[0], phrases.stock(value.data), "stock") if value.given else ["차트에 띄운 종목"]
        stocks = value.data
        if stocks.kind == "list":
            first, *rest = (self._declared(v) for v in value.given)
            return join(first, *(piece for stock in rest for piece in (", ", stock)))
        many = f"{len(stocks.members)}개"
        if stocks.kind == "theme":
            return join(phrases.chip(value.given[0], kind="theme"), " 테마 종목 ", many)
        return [f"{phrases.stock(stocks.of) or '이 종목'} 공급사 {many}"]

    # ---- 조건 ----------------------------------------------------------------

    def _when(self, buys: list[tuple[Order, tuple[Branch, ...]]]) -> None:
        """사는 조건. 사는 문장이 여럿이고 조건이 서로 다르면 무엇을 사는 조건인지 제목을 단다."""
        kinds: dict[tuple[Value, ...], list[Order]] = defaultdict(list)
        terms: dict[tuple[Value, ...], list[_Term]] = {}
        for order, inside in buys:
            found = self._inside(inside) + self._chosen(order.target)
            key = tuple(t.value for t in found)
            terms[key] = found
            kinds[key].append(order)
        for key, orders in kinds.items():
            depth = 0
            if len(kinds) > 1:
                depth = 1
                names = ", ".join(dict.fromkeys(said(self._phrases.group(base(o.target))) for o in orders))
                self._add("when", [f"{josa(names, '을/를')} 사는 조건"], orders[0].node.span)
            self._conditions("when", terms[key], depth, watched=True)

    def _conditions(self, section: str, terms: Iterable[_Term], depth: int, *, watched: bool) -> None:
        seen: set[Value] = set()
        for term in terms:
            if term.value not in seen:
                seen.add(term.value)
                self._condition(section, term, depth, watched)

    def _condition(self, section: str, term: _Term, depth: int, watched: bool) -> None:
        """조건 하나. 안에 든 조건은 한 칸 안쪽에 먼저 적는다."""
        inside = self._within(term) if depth < DEEP else []
        self._conditions(section, inside, depth + 1, watched=watched)
        with self._phrases.about(term.group):
            parts = self._phrases.sentence(term.value, above=bool(inside))
            text = self._phrases.told(term.value, above=bool(inside))
            watch = self._light(term, text) if watched else None
        self._add(section, parts, term.value.span, watch=watch, remove=term.remove, depth=depth, text=text)

    def _within(self, term: _Term) -> list[_Term]:
        """먼저 적어야 이 조건의 뜻이 통하는 조건들. within 의 조건과, count 가 세는 묶음의 조건이다."""
        value = term.value
        while value.op == "not":
            value = value.args[0]
        if value.op == "within":
            return self._split(value.args[0], group=term.group)
        return [t for arg in value.args if arg.op == "count" for t in self._chosen(arg.args[0])]

    def _light(self, term: _Term, text: str) -> str:
        value, key = term.value, (term.value, term.group)
        if key not in self._lights:
            self._lights[key] = id_ = f"w{len(self._lights) + 1}"
            spec = WatchSpec(id_, text, _seen_stock(value), value.member, value.span.line)
            self.watches.append(describe(spec, value, term.group, self._phrases))
        return self._lights[key]

    def _inside(self, branches: tuple[Branch, ...]) -> list[_Term]:
        """문장을 감싼 if 들의 조건."""
        for branch in branches:
            if branch not in self._split_already:
                self._split_already[branch] = self._split(branch.condition)
        return [t for branch in branches for t in self._split_already[branch]]

    def _split(self, value: Value, remove: tuple[TextEdit, ...] = (), group: Value | None = None) -> list[_Term]:
        """and 로 이은 조건을 쪼갠다. 이름을 붙인 조건도 그 안까지 쪼갠다."""
        waiting, seen, out = [_Term(value, remove)], set(), []
        while waiting:
            term = waiting.pop()
            value = term.value
            if value in seen:
                continue
            seen.add(value)
            if value.op == "and":
                waiting += reversed([_Term(a, without_term(self._source, value.node, i))
                                     for i, a in enumerate(value.args)])
            else:
                out.append(replace(term, group=group if value.member else None))
        return out

    def _chosen(self, target: Value) -> list[_Term]:
        """묶음에서 종목을 고르는 where 의 조건들."""
        out: list[_Term] = []
        while target.op in ("where", "top"):
            if target.op == "where":
                out = self._split(target.args[1], without_condition(target.node), target.args[0]) + out
            target = target.args[0]
        return out

    # ---- 주문과 청산 -------------------------------------------------------------

    def _buy(self, order: Order) -> Parts:
        phrases, target = self._phrases, order.target
        size = phrases.chip(order.size) if order.quantity is not None else join(phrases.chip(order.size), "어치")
        each = "" if most(target) == 1 else "씩"
        return join(phrases.group(target), " ", size, f"{each} 매수, 신호 가격보다 ", self._slip(order), " 넘게 비싸면 사지 않음")

    def _slip(self, order: Order | Exit) -> Parts:
        micro = order.max_slip_micro if isinstance(order, Order) else order.rule.max_slip_micro
        return self._phrases.chip(order.slip) if order.slip else [percent(micro)]

    def _sell(self, order: Order, inside: tuple[Branch, ...]) -> None:
        terms = self._inside(inside) + self._chosen(order.target)
        if self._above != (above := [t.value for t in terms]):  # 한 if 안에서 여러 번 팔면 조건은 한 번만 적는다
            self._conditions("sell", terms, 1, watched=False)
            self._above = above
        parts = join("위 조건이 맞으면 ", self._sell_what(order), self._unfilled(order, order.if_unfilled))
        self._add("sell", parts, order.node.span, remove=self._without(order, inside))

    def _sell_what(self, order: Order) -> Parts:
        name = self._phrases.group(order.target)
        many = order.target.op != "stock"
        name = join(name, " 가운데 갖고 있는 것을") if many else name
        if order.size is None:
            return join(name, " 모두 매도")
        of = " " if many or order.quantity is not None else " 보유 수량의 "
        return join(name, of, self._phrases.chip(order.size), "씩 매도" if many else " 매도")

    def _unfilled(self, order: Order | Exit, if_unfilled: str) -> Parts:
        slip = join(", 신호 가격보다 ", self._slip(order), " 넘게 싸게는 팔지 않음") if order.slip else []
        return join(slip, ", 안 팔리면 가격을 고쳐 다시 주문함" if if_unfilled == "reprice" else "")

    def _exit(self, step: Exit) -> Parts:
        name, value = tail(self._phrases.group(step.target), "을/를"), self._phrases.chip(step.size)
        if step.rule.kind == "max_hold":
            when = join(name, " 산 지 ", tail(value, "이/가"), " 지나면")
        else:
            when = join(name, " 산 가격보다 ", value, " 오르면" if step.rule.kind == "take_profit" else " 내리면")
        return join(when, " 모두 매도", self._unfilled(step, step.rule.if_unfilled))

    def _must_stay(self, step: Exit) -> bool:
        """지우면 손절 없이 사는 종목이 생기는지."""
        return step.rule.kind == "stop_loss" and any(self._stops[s] == 1 for s in step.rule.symbols & self._bought)

    def _guard(self, limit: Limit) -> Parts:
        amount = self._phrases.chip(limit.value)
        match limit.name:
            case "daily_loss_limit":
                return join("하루 손실이 ", tail(amount, "을/를"), " 넘으면 새로 사지 않음")
            case "daily_buy_limit":
                return join("하루에 ", amount, "까지만 매수")
        return join("주문 한 건은 ", amount, "까지")

    # ---- 차트와 신호 -------------------------------------------------------------

    def _draw(self, draw: Draw) -> Parts:
        phrases = self._phrases
        color = COLOR_NAMES[draw.color]
        color = [phrases.colored(draw.colored, color) if draw.colored else color]
        text = join("“", phrases.chip(draw.text), "”") if draw.text else []
        name = join(", 이름은 ", text) if text else []
        if draw.kind == "plot":
            return join(tail(phrases.noun(draw.value), "을/를"), " ", color, " 선으로 그림", name)
        if draw.kind == "hline":
            return join(phrases.noun(draw.value), "에 ", color, " 가로선을 그림", name)
        when = bend(phrases.sentence(draw.value), "꾸밈")
        if draw.kind == "highlight":
            return join(when, " 구간을 ", tail(color, "으로/로"), " 칠함", name)
        if draw.kind == "mark":
            return join(when, " 봉에 ", tail(color, "으로/로"), " ", text, " " if text else "", "표시")
        return join(when, " 순간 ", text, " 알림")

    def _signal(self, draw: Draw, inside: tuple[Branch, ...], *, watched: bool) -> None:
        """신호. 조건이 여럿이면 하나씩 나누어 먼저 적는다. 사는 문장이 없는 전략은 이 조건들이 신호등이 된다."""
        terms = self._inside(inside) + self._split(draw.value)
        remove = () if draw.name in self._names else self._without(draw, inside)
        if len(terms) == 1 and not self._within(terms[0]):
            parts = self._phrases.sentence(terms[0].value)
            watch = self._light(terms[0], self._phrases.told(terms[0].value)) if watched else None
            self._add("signal", join(bend(parts, "꾸밈"), f" 봉마다 {draw.name} 신호를 냄"), draw.node.span, watch=watch,
                      remove=remove)
            return
        self._conditions("signal", terms, 1, watched=watched)
        self._add("signal", [f"위 조건이 모두 맞는 봉마다 {draw.name} 신호를 냄"], draw.node.span, remove=remove)

    # ---- 지우기 ---------------------------------------------------------------

    def _without(self, step: Order | Exit | Draw, inside: tuple[Branch, ...]) -> tuple[TextEdit, ...]:
        """문장 하나를 지우는 편집. if 안에 이 문장뿐이면 if 까지 지운다."""
        node: Node = step.node
        for branch in reversed(inside):
            if len(branch.node.body) > 1:
                break
            node = branch.node
        return without_statements(self._source, [node.span])


def _seen_stock(value: Value) -> str | None:
    """조건이 보는 종목. 묶음을 세거나 종목마다 따로 보는 조건은 어느 한 종목의 것이 아니다."""
    while value.op in ("not", "within"):
        value = value.args[0]
    if value.member or not value.symbols or any(a.op == "count" for a in value.args):
        return None
    return value.symbols[0]


def _with_branches(steps: tuple[Step, ...], inside: tuple[Branch, ...]) -> Iterable[tuple[Step, tuple[Branch, ...]]]:
    """모든 문장과, 그 문장을 감싼 if 들."""
    for step in steps:
        if isinstance(step, Branch):
            yield from _with_branches(step.body, (*inside, step))
        else:
            yield step, inside
