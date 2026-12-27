"""이미 있는 사는 규칙에 조건을 더한다: "코스피가 오를 때만 사 줘", "10시 전에는 사지 마".

지금 조건이 벌써 지키는 말이면 그대로 두고, 함께 맞을 수 없는 말이면 바꿔 쓰고, 모양이 같은 조건이 있으면 숫자만 바꾼다.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from ..alchemy.nodes import Expr
from ..contracts import TextEdit
from .amounts import Clock, clock_at
from .code import spell, squeezed
from .pieces import Subject
from .spots import Level, level_of, prefix, shape
from .wishes import LAST_BUY, Condition, Wish
from .work import Cannot, Work, ending, joined

Names = dict[Subject, str]
_WINDOW = re.compile(r'(not )?\(?between_time\("(\d\d:\d\d)",\s*"(\d\d:\d\d)"\)\)?')


def add_conditions(work: Work, wish: Wish, whose: Subject | None = None) -> None:
    """사는 규칙마다 조건을 더한다. whose 가 있으면 그 종목을 사는 규칙에만 더한다."""
    before = work.ready(wish.before)
    # "10시가 되면 사 줘"는 지금 조건에 더하는 것이라서 그때부터 계속이다
    told = [c.onward() for c in work.ready(wish.conditions, [subject for _, subject in work.code.traded()])]
    if wish.half and told:
        raise Cannot("“또는”으로 이은 조건 가운데 옮기지 못한 것이 있어서, 나머지도 더하지 않았어요. 조건을 다시 말해 주세요.")
    rules, left = _rules(work, whose), {}
    for at in rules:
        fitter = _Fitter(work, at, alone=len(rules) == 1 and len(_rules(work, None)) == 1)
        left[at] = [group for group in _groups(told) if not fitter.settles(group, wish.only, wish.own == "both")]
    groups = [group for group in _groups(told) if any(group in one for one in left.values())]
    fresh = [c for group in groups for c in group]
    if not fresh and not before:
        return
    was, names = work.code, work.names_in(before + fresh)
    for at in rules:
        _add(work, at, wish, before, [c for group in left[at] for c in group], names)
    many = len(groups) + bool(before)
    called = f"{work.called(whose)} " if whose and (wish.target or len(work.code.traded()) > 1) else ""
    how = "에 한 줄을" if many == 1 else f"을 {many}가지"
    # 같은 조건이 "10분 안에"의 안쪽에 있으면 새 카드가 없어서 직접 읽는다
    added = work.added(was, "when") or [_Fitter(work, rules[0], alone=True).read(group) for group in groups]
    work.said.append(f"{called}매수 조건{how} 더했어요: {', '.join(added)}.")
    work.heed(fresh)


def barriers(work: Work, condition: Condition) -> list[Expr]:
    """condition 이 맞는 때에도 사지 못하게 막는 조건들. "코스피가 떨어져도"라면 코스피가 올라야 산다는 조건이다."""
    out = [node for at in _rules(work, None) for node in _Fitter(work, at, alone=True).barred(condition)]
    return list({node.span: node for node in out}.values())


def clash(work: Work, conditions: Iterable[Condition]) -> bool:
    """지금 사는 조건과 함께 맞을 수 없는지. "RSI 30 이하"와 "RSI가 30을 넘어서는 순간"처럼."""
    fitter = _Fitter(work, 0, alone=True)
    return any(len(group) == 1 and fitter.clash(group[0]) is not None for group in _groups(work.ready(conditions)))


def widened(old: str, new: str) -> str:
    """두 시간대 가운데 아무 때나를 뜻하는 식. 하루 내내이거나 시간대가 아니면 빈 글자다. "오전에만 사 줘" 뒤에 "3시까지도 사 줘"."""
    times = [_WINDOW.fullmatch(text) for text in (old, new)]
    if not all(times) or times[0][1]:
        return ""
    (start, end), (since, until) = ([clock_at(found[n], 0)[0].minute for n in (2, 3)] for found in times)
    if since > end + 1 or start > until + 1:
        return f"({old} or {new})"
    first, last = Clock(min(start, since)), Clock(max(end, until))
    return "" if first.code <= "09:01" and last.code >= LAST_BUY else f'between_time("{first.code}", "{last.code}")'


def _rules(work: Work, whose: Subject | None) -> list[int]:
    """사는 문장들의 차례. 한 if 에서 여럿을 사면 첫 문장만이다."""
    buys = work.code.buys()
    first = [at for at, buy in enumerate(buys) if not at or buy.inside is None or buy.inside is not buys[at - 1].inside]
    return [at for at in first if whose is None or work.code.subject(work.code.base(buys[at].target)) == whose]


def _groups(conditions: Iterable[Condition]) -> list[list[Condition]]:
    """ "또는"으로 이은 조건끼리 묶는다. 묶음끼리는 모두 맞아야 한다."""
    out: list[list[Condition]] = [[]]
    for condition in conditions:
        out[-1].append(condition)
        if condition.joint == "and":
            out.append([])
    return [group for group in out if group]


def is_pick(condition: Condition, target: Subject) -> bool:
    """묶음에서 살 종목을 고르는 조건인지."""
    return target.is_group and (condition.subject or target) == target and "@" in condition.code


def _add(work: Work, at: int, wish: Wish, before: Sequence[Condition], fresh: Sequence[Condition], names: Names) -> None:
    """사는 문장 하나를 감싼 if 에 조건을 잇는다. 묶음에서 종목을 고르는 조건이면 where 에 잇는다."""
    rule = work.code.buys()[at]
    target, mine = work.code.subject(work.code.base(rule.target)), _named(work, at, names)
    chosen = [c for c in fresh if target and is_pick(c, target)]
    terms = joined((work.term(c, mine, target), c.joint) for c in fresh if c not in chosen)
    if before:
        first = " and ".join(joined((work.term(c, mine, target), c.joint) for c in before))
        terms.insert(0, f"within({first}, {wish.window.code})" if wish.window else first)
    if terms:
        if rule.inside is None:
            raise Cannot("사는 문장이 if 안에 없어서 조건을 붙일 곳이 없어요.")
        work.code = work.code.with_terms(rule.inside.condition, terms)
    if chosen:
        where = work.code.where(work.code.buys()[at].target)
        if where is None:
            raise Cannot("종목을 고르는 where 조건이 없어서 붙일 곳이 없어요.")
        picks = joined((spell(c.code, "", work.minutes), c.joint) for c in chosen)
        work.code = work.code.with_terms(where.condition, picks)


def _named(work: Work, at: int, names: Names) -> Names:
    """조건에 쓸 이름들에, 이 규칙이 사는 종목의 이름을 더한다."""
    base = work.code.base(work.code.buys()[at].target)
    target = work.code.subject(base)
    return names if work.code.follows_chart or target is None else names | {target: work.code.cut(base)}


class _Fitter:
    """새 조건을 규칙 하나에 이미 있는 조건과 견준다."""

    def __init__(self, work: Work, at: int, alone: bool):
        self._work, self._at, self._alone = work, at, alone  # alone 은 전략에 사는 규칙이 이것뿐인지다

    @property
    def _target(self) -> Subject | None:
        return self._work.code.subject(self._work.code.base(self._work.code.buys()[self._at].target))

    def settles(self, group: list[Condition], refrain: bool, both: bool = False) -> bool:
        """새로 적지 않아도 되게 했는지. refrain 은 "떨어지면 사지 마"에서, both 는 "지금 조건이 맞고 …"에서 온 조건인지다."""
        if refrain or both:
            for condition in group:
                if held := next((n for n in self._needed() if self._holds(n, condition)), None):
                    now, new = self._phrase(held), self.read(group)
                    self._say(f"이 조건은 이미 있어요: {now}." if now == new else
                              f"지금도 “{now}”일 때만 사서, “{new}”{ending(new, '은/는')} 따로 더하지 않았어요.")
                    return True
        if len(group) > 1:
            return not refrain and self._widened(group)
        condition = group[0]
        if against := self.clash(condition):
            if both:
                now = self._phrase(against)
                raise Cannot(f"지금 조건 “{now}”{ending(now, '과/와')} 함께 맞을 수 없어서 더하지 않았어요.")
            self._rewrite(against, condition)
            return True
        same = self._work.same(condition, among=self._decides())
        if same is None or refrain and self._holds(same, condition, anyone=True):  # "10분 안에 3% 오른 적이 있음"은 지금도 올라 있다는 말이 아니다
            return False
        renumber(self._work, same, condition, self._spare(same))
        return True

    def clash(self, condition: Condition) -> Expr | None:
        """지금 조건 가운데 condition 과 함께 맞을 수 없는 것."""
        return next((n for n in self._decides() if self._clashes(n, condition)), None)

    def _widened(self, group: list[Condition]) -> bool:
        """ "코스피가 오르거나 코스닥이 오를 때만": 이미 있는 코스피 조건을 둘 가운데 하나로 넓힌다."""
        work, names = self._work, self._work.names_in(group)
        found = [n for n in self._needed() if any(self._alike(n, c) for c in group)]
        if not found:
            return False
        if len(found) > 1:
            raise Cannot("이미 따로 지키는 조건들이라서 ‘또는’으로 묶지 못했어요. 조건을 모두 한 문장으로 다시 말해 주세요.")
        self._spare(found[0])
        mine, told, target = _named(work, self._at, names), self._phrase(found[0]), self._target
        where = work.code.where(work.code.buys()[self._at].target)
        inside = where and where.condition.span.start <= found[0].span.start < where.condition.span.end  # 묶음에서 고르는 조건
        terms = [spell(c.code, "", work.minutes) if inside and is_pick(c, target) else work.term(c, mine, target) for c in group]
        new = f"({' or '.join(terms)})"
        work.code = work.code.edited([TextEdit(found[0].span.start, found[0].span.end, new)])
        self._say(f"조건을 바꿨어요: {told} → {work.phrase(new)}.")
        work.heed(group)
        return True

    def _rewrite(self, clash: Expr, condition: Condition) -> None:
        """함께 맞을 수 없는 조건을 새 조건으로 바꾼다."""
        work, old = self._work, self._work.code.cut(clash)
        new, told = spell(condition.code, prefix(old), work.minutes), self._phrase(clash)
        nodes = self._spare(clash)
        work.code = work.code.respelled(old, new, nodes)
        self._say(f"조건을 바꿨어요: {told} → {work.phrase(new)}.")
        work.heed([condition])

    def _spare(self, node: Expr) -> list[Expr] | None:
        """고쳐 쓸 곳. 규칙이 하나면 칠하거나 알리는 줄까지 모두라서 None 이고, 여럿이면 이 규칙의 식들이다."""
        if self._alone:
            return None
        work = self._work
        spans = {n.span for at in _rules(work, None) if at != self._at for n in work.decides(work.code.buys()[at])}
        if node.span in spans:
            raise Cannot("다른 종목을 사는 규칙도 같은 조건을 함께 써서 한쪽만 바꾸지 못했어요. 코드에서 조건을 나누어 적어 주세요.")
        wanted = squeezed(work.code.cut(node))
        return [n for n in self._decides() if isinstance(n, Expr) and squeezed(work.code.cut(n)) == wanted]

    # ---- 견주기 ---------------------------------------------------------------

    def barred(self, condition: Condition) -> list[Expr]:
        """꼭 맞아야 사는 조건 가운데, condition 이 맞아도 맞는다고 할 수 없는 것들."""
        found = [n for n in self._needed(earlier=True) if self._bars(n, condition)]
        if not found and any(self._bars(n, condition) for n in self._decides() if isinstance(n, Expr)):
            raise Cannot("그 조건은 다른 조건과 묶여 있어서 따로 풀지 못했어요. 코드에서 직접 고쳐 주세요.")
        return found

    def _bars(self, node: Expr, condition: Condition) -> bool:
        times = [_WINDOW.fullmatch(text) for text in (self._work.code.cut(node), spell(condition.code, "", 1))]
        if all(times):
            (no, start, end), (_, since, until) = (found.groups() for found in times)
            return since <= end and start <= until if no else since < start or end < until
        levels = self._levels(node, condition, anyone=condition.subject is None)
        return bool(levels) and levels[0].what == levels[1].what and not levels[1].implies(levels[0])

    def _decides(self) -> list[Expr]:
        return list(self._work.decides(self._work.code.buys()[self._at]))

    def _needed(self, earlier: bool = False) -> list[Expr]:
        return self._work.needed(self._work.code.buys()[self._at], earlier)

    def _levels(self, node: Expr, condition: Condition, anyone: bool = False) -> tuple[Level, Level] | None:
        """(코드의 조건, 새 조건). 서로 다른 종목의 것이거나 수와 견주는 조건이 아니면 None. anyone 이면 종목은 따지지 않는다."""
        text = self._work.code.cut(node)
        if not anyone and not self._is_about(text, condition):
            return None
        old, new = level_of(text), level_of(spell(condition.code, prefix(text), self._work.minutes))
        return (old, new) if old and new else None

    def _is_about(self, text: str, condition: Condition) -> bool:
        """코드의 이 식이 새 조건과 같은 종목의 것인지. 새 조건에 종목이 없으면 사는 종목이다."""
        who = condition.subject or self._target
        if "@" not in condition.code or who is None or who.kind == "index":
            return True
        if name := prefix(text):
            return self._work.code.stocks.get(name) == who
        return self._work.is_chart(who) or who.is_group

    def _holds(self, node: Expr, condition: Condition, anyone: bool = False) -> bool:
        """node 가 맞으면 새 조건도 언제나 맞는지."""
        levels = self._levels(node, condition, anyone)
        return bool(levels) and levels[0].implies(levels[1])

    def _clashes(self, node: Expr, condition: Condition) -> bool:
        levels = self._levels(node, condition)
        return bool(levels) and levels[0].clashes(levels[1])

    def _alike(self, node: Expr, condition: Condition) -> bool:
        text = self._work.code.cut(node)
        return shape(text) == shape(condition.code) and self._is_about(text, condition)

    # ---- 답에 쓸 말 -------------------------------------------------------------

    def _phrase(self, node: Expr) -> str:
        return self._work.phrase(self._work.code.cut(node))

    def read(self, group: list[Condition]) -> str:
        """새 조건을 한국어로."""
        names = _named(self._work, self._at, self._work.names_in(group))
        told = self._work.phrase(" or ".join(self._work.term(c, names, self._target) for c in group))
        return told.removesuffix(", 조건에 맞는 종목이 1종목 이상")  # 묶음에서 고르는 조건을 홀로 읽으면 붙는 말이다

    def _say(self, text: str) -> None:
        if text not in self._work.said:
            self._work.said.append(text)


def renumber(work: Work, same: Expr, condition: Condition, nodes: Sequence[Expr] | None = None) -> None:
    """모양이 같은 조건을 새 숫자로 고쳐 쓴다. 같은 식을 여러 곳에 썼으면 모두 고친다. nodes 가 있으면 그곳만 고친다."""
    old = work.code.cut(same)
    new = spell(condition.code, prefix(old), work.minutes)
    if condition.unsaid:  # "1시까지만 사 줘"는 끝나는 시각만 바꾼다
        kept, given = re.findall(r'"[^"]*"', old), re.findall(r'"[^"]*"', new)
        at = 0 if condition.unsaid == "start" else 1
        new = new.replace(given[at], kept[at])
    told = work.phrase(old)
    if old == new or condition.vague and shape(old) == shape(new):  # "오를 때"라고만 했으면 이미 정한 숫자를 따른다
        if not any(said.endswith(f"→ {told}.") for said in work.said):  # 규칙이 여럿이고 앞의 규칙에서 바꾼 식이다
            work.said.append(f"이 조건은 이미 있어요: {told}.")
        return
    work.code = work.code.respelled(old, new, nodes)
    work.said.append(f"조건을 바꿨어요: {told} → {work.phrase(new)}.")
