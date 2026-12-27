"""고치고 있는 코드와 답에 쓸 말. 바라는 일을 적용하는 네 파일(buying, selling, drawing, editing)이 함께 쓴다."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from ..alchemy import compile
from ..alchemy.functions import quoted
from ..alchemy.korean import josa, money
from ..alchemy.nodes import Binary, Call, Expr, Group, If, Literal, Logic, Name, Node, Unary, walk
from ..alchemy.phrases import MARKET_NAMES
from ..contracts import MICRO, Card, CompileEnv, CompileResult
from .amounts import Amount, plain
from .code import INDENT, Buy, Code, argument, spell, squeezed, stock_call
from .conditions import REACHES
from .pieces import Subject
from .spots import level_of, prefix, shape
from .wishes import Condition

_WINDOW = re.compile(r'between_time\("\d\d:\d\d",\s*"(\d\d:\d\d)"\)')
TWICE = "E_DUPLICATE_ORDER"
NO_STOP = "E_STOP_LOSS"  # 손절이 빠진 것은 대화로 채워 가는 중이라 오류로 치지 않는다
ROLES = {"stock": "조건을 보는 종목", "suppliers": "납품하는 회사들. 지식 그래프에서 가져온다", "theme": "테마에 속한 종목들", "stocks": "사고파는 종목들"}


class Cannot(Exception):
    """이 일은 코드로 옮길 수 없다. 글자는 사용자에게 보여 줄 까닭이다."""


class NotYet(Cannot):
    """아직 사는 규칙이 없어서 붙일 곳이 없다. 사는 규칙이 생기면 그때 넣는다(memory)."""


class Ask(Exception):
    """물어봐야 옮길 수 있다. id 는 질문의 이름(questions.py), about 은 질문에 넣을 말, said 는 물어봐야 하는 문장.

    size 는 사용자가 말한 사는 양이고, usual 은 말하지 않았을 때 보기에 적을 양이다. unnamed 는 종목을 말하지 않아서
    차트에 열려 있는 종목으로 물어보는 것인지다. pick 은 묶음에서 무엇을 고를지 말한 것이다: "가장 많이 오른 1종목".
    within 은 조건은 몰라도 알아들은 시간대다: "오전에만".
    """

    def __init__(self, id: str, about: str = "", choices: Iterable[tuple[str, str]] = (), size: str = "", usual: str = "",
                 unnamed: bool = False, pick: str = "", within: str = ""):
        super().__init__(id)
        self.unnamed, self.pick, self.within = unnamed, pick, within
        self.id, self.about, self.choices, self.said = id, about, tuple(choices), ""
        self.size, self.usual = size, usual


@dataclass(slots=True)
class Work:
    env: CompileEnv
    code: Code
    minutes: int  # 봉의 길이
    every: int = 1  # 새 전략을 쓸 때의 봉의 길이. 이번 말에서 정했으면 그 길이다
    said: list[str] = field(default_factory=list)  # 무엇을 바꿨는지
    asks: dict[str, str] = field(default_factory=dict)  # 되물을 것 → 질문에 넣을 말
    new: list[Subject] = field(default_factory=list)  # 이번에 새로 사기로 한 종목
    meant: list[Subject] = field(default_factory=list)  # 이번 말이 사는 규칙을 고친 종목
    labels: list[str] = field(default_factory=list)  # 이 말이 부른, 선과 표시에 붙은 이름
    sized: Subject | None = None  # 얼마나 살지 말하지 않아서 1주로 적어 둔 종목
    _results: dict[str, CompileResult] = field(default_factory=dict)

    @classmethod
    def on(cls, source: str, env: CompileEnv) -> Work:
        code = Code(source, env.universe)
        return cls(env, code, code.interval)

    # ---- 컴파일 ----------------------------------------------------------------

    def compiled(self, code: Code | None = None) -> CompileResult:
        text = (code or self.code).text
        if text not in self._results:
            self._results[text] = compile(text, self.env)
        return self._results[text]

    def check(self, before: Code) -> None:
        """before 에서 고친 것이 새 오류를 만들었으면 Cannot. 까닭은 컴파일러가 말한 그대로다."""
        known = {(d.code, d.message) for d in self.compiled(before).diagnostics}
        for d in self.compiled().diagnostics:
            if d.is_error and d.code != NO_STOP and (d.code, d.message) not in known:
                raise Cannot("이미 사는 종목이 새 규칙에도 들어 있어서 함께 둘 수 없어요. '새 전략으로 …'라고 말하면 따로 써 드려요."
                             if d.code == TWICE else f"{d.message} {d.hint or ''}".strip())

    def cards(self) -> list[tuple[Card, str]]:
        """지금 코드의 조건 카드와 그 문장."""
        return [(card, card.text) for card in self.compiled().cards]

    def added(self, before: Code, *sections: str) -> list[str]:
        """before 에는 없던 카드의 문장들. sections 는 컴파일러가 카드를 나눈 갈래다."""
        known = {card.text for card in self.compiled(before).cards}
        fresh = [text for card, text in self.cards() if text not in known and card.section in sections]
        return list(dict.fromkeys(fresh))

    def phrase(self, term: str) -> str:
        """조건 식을 한국어로: "SK하이닉스가 전날보다 3% 이상 오름". 이 조건으로 사는 문장을 잠깐 붙여 보고 컴파일러가 만든 카드를 읽는다."""
        stock = "stock" if self.code.follows_chart else stock_call(next(iter(self.env.universe.by_name)))
        rule = f"if {term} {{\n{INDENT}buy({stock}, 1shares)\n}}"
        probe = self.code.framed(self.minutes).with_statement(rule, "chart")
        spans = [node.span for node in probe.reached(probe.body[-1].condition)]
        env = replace(self.env, has_data=lambda _: True)  # 붙여 본 종목에 시세가 없어도 조건은 읽을 수 있다
        told = [c.text for c in compile(probe.text, env).cards
                if c.section == "when" and any(s.start <= c.span.start and c.span.end <= s.end for s in spans)]
        if not told:  # 묶음에서 고르는 where 조건은 홀로 읽을 수 없어서, 지금 코드의 카드에서 찾는다
            wanted = squeezed(term).strip("()")
            told = [card.text for card in self.compiled().cards if squeezed(self.code.cut(card)).strip("()") == wanted][:1]
        return ", ".join(dict.fromkeys(told)) or term

    def retold(self, was: Code) -> None:
        """조건을 그대로 적어 둔 알림의 글자를 was 에서 바뀐 조건에 맞게 고친다. 직접 지은 말은 그대로 두고 알려 준다."""
        for kind, called in (("alert", "알림"), ("mark", "표시")):
            self._retold(was, kind, called)

    def _retold(self, was: Code, kind: str, called: str) -> None:
        before = was.statements(kind)
        if was.text == self.code.text or len(before) != len(self.code.statements(kind)):
            return
        old = replace(self, code=was)
        for at, statement in enumerate(before):
            call = self.code.statements(kind)[at].call
            asked, now, text = (argument(c, name, n) for c, name, n in (
                (statement.call, "condition", 0), (call, "condition", 0), (call, "text", 1)))
            if not asked or not now or not isinstance(text, Literal):
                continue
            then, told = old.phrase(was.cut(asked)), self.phrase(self.code.cut(now))
            if then != told and text.value == then:
                self.code = self.code.with_drawing(call, "text", 1, quoted(told))
                self.said = [text.replace(f"“{bare(then)}”", f"“{bare(told)}”") for text in self.said]
            elif then != told and re.search(r"\d", str(text.value)):
                self.said.append(f"{called}에 적은 말 “{bare(str(text.value))}”{ending(str(text.value), '은/는')} 그대로예요.")

    # ---- 종목 -----------------------------------------------------------------

    def sizes(self, subject: Subject | None) -> list[str]:
        """보기로 낼 사는 양들. 주문 한 건의 한도를 넘거나 한 주도 살 수 없는 것은 넣지 않는다."""
        limit, key = self.env.limits.max_order_amount, self.env.symbol
        if subject and subject.kind != "chart":
            key = subject.key if subject.kind == "stock" else None
        group = self._members(subject) if subject and subject.is_group else [key] if key else []
        price = max((self.env.price_of(s) or 0 for s in group), default=0)
        shares = [f"{n}주" for n in (10, 5, 2) if n * price * 1005 <= limit * 1000][:1]
        return shares + [f"{won}만원어치" for won in (50, 100) if price <= won * 10_000 <= limit]

    def _members(self, group: Subject) -> list[str]:
        if group.kind == "stocks":
            return list(group.key)
        found = self.env.relations.theme(group.key) if group.kind == "theme" else self.env.relations.suppliers(group.key)
        return [m.symbol for m in found or ()]

    def usual(self, subject: Subject | None) -> str:
        """사는 양을 말하지 않았을 때 보기에 적을 양."""
        return next(iter(self.sizes(subject)), "1주")

    def called(self, subject: Subject) -> str:
        """종목을 부르는 말."""
        name = self.env.universe.name
        match subject.kind:
            case "suppliers":
                return f"{name(subject.key)} 공급사"
            case "theme":
                return f"{subject.key} 테마 종목"
            case "stocks":
                return ", ".join(name(s) for s in subject.key)
            case "index":
                return MARKET_NAMES[subject.key.upper()]
        return name(subject.key)

    def real(self, subject: Subject) -> Subject:
        """ "이 종목"을 차트에 띄운 종목으로 바꾼다."""
        if subject == Subject("suppliers"):
            raise Cannot("어느 회사의 공급사인지 알려 주세요.")
        if subject.kind != "chart":
            return subject
        if not self.env.symbol:
            raise Cannot("어느 종목인지 알려 주세요.")
        return Subject("stock", self.env.symbol)

    def is_chart(self, subject: Subject) -> bool:
        """차트를 따라가는 코드에서 차트에 띄운 종목인지. 그러면 이름 없이 close 처럼 쓴다."""
        return self.code.follows_chart and (subject.kind == "chart" or subject.key == self.env.symbol)

    def declare(self, subjects: Iterable[Subject], target: Subject | None = None) -> dict[Subject, str]:
        """종목마다 코드에서 부르는 이름. 없는 종목은 정하는 줄을 더한다. target 은 사고팔 종목이다."""
        wanted: list[Subject] = []
        for subject in subjects:
            wanted += [Subject("stock", subject.key), subject] if subject.kind == "suppliers" else [subject]
        if self.code.follows_chart and self.code.body:
            self._settle(target)
        names: dict[Subject, str] = {}
        lines: list[tuple[str, str]] = []
        for subject in dict.fromkeys(wanted):
            if name := self.code.name_of(subject):
                names[subject] = name
                continue
            traded, watched = ("targets", "group") if subject.is_group else ("target", "leader")
            base = traded if subject == target else watched
            names[subject] = self.code.free_name(base, names.values())
            lines.append((self._declaration(names, subject), "사고파는 종목" if base == "target" else ROLES[subject.kind]))
        if lines:
            self.code = self.code.with_stocks(lines)
        return names

    def _settle(self, target: Subject | None) -> None:
        """차트를 따라가던 코드에 종목을 정해 넣는다. 종목을 하나라도 정하면 나머지 줄도 어느 종목인지 적어야 한다."""
        chart = self.real(Subject("chart"))
        name = "target" if chart == target else self.code.free_name("shown")
        role = "사고파는 종목" if chart == target else "차트에 그리는 종목"
        self.code = self.code.settled(name).with_stocks([(self._declaration({chart: name}, chart), role)])
        self.said.append(f"차트를 따라가던 줄은 {josa(self.called(chart), '으로/로')} 정했어요.")

    def _declaration(self, names: dict[Subject, str], subject: Subject) -> str:
        called = self.env.universe.name
        match subject.kind:
            case "theme":
                value = f'theme("{subject.key}").members'
            case "suppliers":
                value = f"{names[Subject('stock', subject.key)]}.suppliers"
            case "stocks":
                value = f"[{', '.join(stock_call(called(s)) for s in subject.key)}]"
            case _:
                value = stock_call(called(subject.key))
        return f"{names[subject]} = {value}"

    # ---- 조건 -----------------------------------------------------------------

    def ready(self, conditions: Iterable[Condition], traded: Iterable[Subject] = (),
              selling: bool = False) -> list[Condition]:
        """종목을 정한 조건들. selling 은 파는 조건인지다.

        "하이닉스와 삼성전자가 3% 오르면"은 종목마다 하나씩 나누어 모두 맞아야 한다. 그 묶음을 그대로 사고팔 때(traded)는
        나누지 않고 맞는 종목만 고른다. "둘 다 오르면"이라고 했으면 그때도 나눈다.
        """
        traded = list(traded)
        out: list[Condition] = []
        for c in conditions:
            subject = c.subject and (c.subject if c.subject.kind == "index" else self.real(c.subject))
            split = subject and subject.kind == "stocks" and (c.among == "every" or subject not in traded)
            each = [Subject("stock", key) for key in subject.key] if split else [subject]
            inner = "or" if c.among == "any" else "and"  # 종목끼리 잇는 말. 마지막 종목은 다음 조건과 이어진다
            out += [self._aimed(replace(c, subject=s, joint=inner), selling) for s in each[:-1]]
            out.append(self._aimed(replace(c, subject=each[-1]), selling))
        return out

    def _aimed(self, condition: Condition, selling: bool) -> Condition:
        """ "7만 원이 되면"은 지금 가격에서 그 값으로 가는 쪽으로 정한다. 파는 값은 사는 값을 말했으면 그것과 견준다."""
        if REACHES not in condition.code:
            return condition
        traded = [s for _, s in self.code.traded()] + [Subject("stock", self.env.symbol or "")]
        subject = condition.subject or traded[0]
        level = int(re.search(r"(\d+)KRW", condition.code)[1])
        paid = self._buying_price(subject) if selling else None
        price = paid or (self.env.price_of(subject.key) if subject.kind == "stock" else None)
        falls = price is not None and price > level
        seen = "사는" if paid else "지금"
        way = "낮아서 그 값까지 내릴" if falls else "높아서 그 값까지 오를"
        note = f"{money(level * MICRO)}은 {seen} 가격보다 {way} 때로 봤어요." if price else ""
        return replace(condition, code=condition.code.replace(REACHES, "<=" if falls else ">="), note=note)

    def _buying_price(self, subject: Subject) -> int | None:
        """사는 조건에 적은 가격 하나. "9만 5천 원을 넘으면 사고"의 95000."""
        for buy in self.code.buys():
            base = self.code.base(buy.target)
            if buy.inside and self.code.subject(base) == subject:
                condition = buy.inside.condition
                named = [self.code.assigned(n.name) for n in walk(condition) if isinstance(n, Name)]
                texts = [self.code.cut(condition), *(self.code.cut(made.value) for made in named if made)]
                close = rf"(?<![\w.])(?:{re.escape(self.code.cut(base))}\.)?close\s*(?:[<>]=?|,)\s*(\d+)KRW"
                levels = {int(level) for text in texts for level in re.findall(close, text)}
                return levels.pop() if len(levels) == 1 else None
        return None

    def names_in(self, conditions: list[Condition]) -> dict[Subject, str]:
        """조건들에 나오는 종목의 이름. 종목을 말하지 않은 조건뿐이면 비어 있다."""
        return self.named(conditions) if any(c.subject and c.subject.kind != "index" for c in conditions) else {}

    def named(self, conditions: Iterable[Condition], *others: Subject,
              target: Subject | None = None) -> dict[Subject, str]:
        """조건들과 others 에 나오는 종목의 이름. 차트를 따라가는 코드에서 차트 종목만 쓰면 아무 이름도 만들지 않는다."""
        subjects = [*(c.subject for c in conditions if c.subject and c.subject.kind != "index"), *others]
        return {} if self.code.body and all(self.is_chart(s) for s in subjects) else self.declare(subjects, target)

    def term(self, condition: Condition, names: dict[Subject, str], default: Subject | None) -> str:
        """조건을 코드로. default 는 문장에 종목이 없을 때의 종목이고, None 이면 차트에 띄운 종목이다."""
        subject = condition.subject or default
        if "@" not in condition.code or subject is None or subject.kind == "index":
            return spell(condition.code, "", self.minutes)
        if subject.is_group:
            return f"count({names[subject]} where {spell(condition.code, '', self.minutes)}) >= {condition.many}"
        return spell(condition.code, names.get(subject, ""), self.minutes)

    def same(self, condition: Condition, buying: bool = False, among: Iterable[Node] | None = None) -> Expr | None:
        """코드에 있는, 숫자만 다르고 모양과 종목이 같은 조건. buying 이면 살지 말지를 정하는 식에서만 찾는다."""
        wanted = shape(condition.code)
        if among is None:
            among = self.decides() if buying else walk(self.code.module)
        for node in among:
            if isinstance(node, Binary | Call | Unary) and shape(text := self.code.cut(node)) == wanted:
                if text.startswith("not ") and not _shares_time(text, condition.code):
                    continue  # "점심시간에는 사지 마" 뒤에 "2시 이후에는 사지 마"라고 하면 둘 다 지킨다
                if condition.subject is None or "@" not in condition.code or self.about(text, condition.subject):
                    return node
        return None

    def alike(self, condition: Condition) -> Expr | None:
        """같은 종목의 같은 값을 보는 조건이 하나뿐이면 그것. 부등호의 방향은 달라도 된다: "오를 때"를 "떨어질 때로"."""
        wanted, found = level_of(spell(condition.code, "", self.minutes)), {}
        for node in walk(self.code.module):
            level = level_of(self.code.cut(node)) if isinstance(node, Binary | Call) else None
            if wanted and level and level.what == wanted.what and (
                    condition.subject is None or "@" not in condition.code or self.about(self.code.cut(node), condition.subject)):
                found[squeezed(self.code.cut(node))] = node
        return next(iter(found.values())) if len(found) == 1 else None

    def decides(self, *buys: Buy) -> Iterable[Node]:
        """사는 문장의 if 와 살 종목을 이루는 식들. 칠하거나 알리기만 하는 식은 들어 있지 않다. buys 가 없으면 모든 규칙을 본다."""
        asked: list[Node] = []
        for buy in buys or self.code.buys():
            asked += [*self.around(buy.call), buy.target]
        return self.code.reached(*asked)

    def around(self, node: Node) -> list[Expr]:
        """이 문장을 감싼 if 들의 조건."""
        start, end = node.span.start, node.span.end
        ifs = [n for n in walk(self.code.module) if isinstance(n, If)]
        return [n.condition for n in ifs if n.span.start <= start and end <= n.span.end]

    def needed(self, buy: Buy, earlier: bool = False) -> list[Expr]:
        """이 문장으로 사려면 꼭 맞아야 하는 조건들. "또는"의 안쪽은 들어 있지 않다. earlier 면 within 의 안쪽까지 본다."""
        where = self.code.where(buy.target)
        waiting, out, known = self.around(buy.call) + ([where.condition] if where else []), [], set()
        while waiting:
            term = waiting.pop(0)
            made = self.code.made(term.name) if isinstance(term, Name) and term.name not in known else None
            if made:
                known.add(term.name)
                waiting.append(made)
            elif isinstance(term, Group):
                waiting.append(term.inner)
            elif isinstance(term, Logic) and term.operator == "and":
                waiting += term.terms
            elif earlier and isinstance(term, Call) and term.function == "within":
                waiting.append(term.arguments[0].value)
            else:
                out.append(term)
        return out

    def about(self, text: str, subject: Subject) -> bool:
        """이 식이 그 종목의 것인지."""
        if subject.kind == "index":
            return subject.key in text
        return self.code.stocks.get(prefix(text)) == subject or not prefix(text) and self.is_chart(subject)

    def heed(self, conditions: Iterable[Condition], default: Subject | None = None) -> None:
        """대신 정한 숫자는 되묻고, 어떻게 알아들었는지 말할 것은 답에 적는다. default 는 종목을 말하지 않은 조건의 종목이다."""
        for c in conditions:
            if c.vague:
                whose = c.subject or default
                self.asks[c.vague] = self.called(whose) if whose and whose.kind in ("stock", "index") else ""
            if c.note and c.note not in self.said:
                self.said.append(c.note)


    def buys_after(self, clock: str) -> bool:
        """이 시각부터도 새로 살 수 있는지. 사는 조건에 그 전에 끝나는 시간대가 들어 있으면 아니다."""
        ends = [[found[1] for term in self.needed(buy) if (found := _WINDOW.fullmatch(self.code.cut(term)))] for buy in self.code.buys()]
        return clock < "15:19" and any(all(end >= clock for end in each) for each in ends)  # 3시 20분부터는 어차피 사지 않는다


def _shares_time(a: str, b: str) -> bool:
    """두 시간대의 시작이나 끝이 같은지. 시간대가 아니면 언제나 참이다."""
    times = [re.findall(r"\d\d:\d\d", code) for code in (a, b)]
    return not all(times) or any(x == y for x, y in zip(*times))


def joined(terms: Iterable[tuple[str, str]]) -> list[str]:
    """(식, 다음 조건과 잇는 말) → and 로 이을 식들. "3% 오르거나 거래량이 늘고"의 앞 둘은 괄호로 묶는다."""
    out: list[str] = []
    run: list[str] = []
    for code, joint in terms:
        run.append(code)
        if joint == "and":
            out.append(_either(run))
            run = []
    return out + ([_either(run)] if run else [])


def _either(run: list[str]) -> str:
    return run[0] if len(run) == 1 else f"({' or '.join(run)})"


def spoken(amount: Amount) -> str:
    """답에 쓸 말: 3%, 10주, 100만원, 30분."""
    match amount.unit:
        case "원":
            return money(int(amount.value) * MICRO)
        case "주":
            return f"{amount.value:,f}주"
        case "%":
            return amount.code
    return f"{plain(amount.value)}{amount.unit}"


def bought(amount: Amount) -> str:
    """사는 양: 10주, 100만원어치."""
    return spoken(amount) + ("어치" if amount.unit == "원" else "")


def bare(text: str) -> str:
    """따옴표로 감싸서 다시 말할 수 있는 글."""
    return " ".join(re.sub(r"[\"'“”‘’「」『』]", "", text).split())


def ending(word: str, pair: str) -> str:
    """받침에 맞는 조사나 어미만: ending("2%", "으로/로") → "로"."""
    return josa(word, pair)[len(word):]


def spoken_code(code: str) -> str:
    """코드의 값을 말로: 30m → 30분, 10shares → 10주, 30000KRW → 3만원."""
    if won := re.fullmatch(r"(\d+)KRW", code):
        return money(int(won[1]) * MICRO)
    return re.sub("shares$", "주", re.sub(r"(?<=\d)m$", "분", code))
