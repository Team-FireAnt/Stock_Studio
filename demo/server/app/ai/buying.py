"""사는 규칙을 코드에 쓴다. 새 규칙의 모양은 data/examples 의 하이닉스 전략 두 개를 따른다."""
from __future__ import annotations

import re
from collections.abc import Sequence

from ..alchemy import compile
from ..alchemy.korean import josa
from ..alchemy.nodes import Call, ListOf, walk
from ..alchemy.share import unread
from ..alchemy.trim import without_statements
from ..alchemy.words import EXITS, ORDERS
from ..contracts import TextEdit
from . import own
from .adding import add_conditions, clash, is_pick
from .amounts import Amount
from .code import INDENT, Code, argument, spell, stock_call, terms_of
from .orders import WITH_OWN
from .own import Own
from .pieces import Subject
from .selling import traded_by
from .spots import Spot, put, spots
from .wishes import Condition, Wish
from .work import Ask, Cannot, NotYet, Work, bought, joined, spoken_code

DEFAULT_COUNT = 2  # 묶음에서 몇 종목까지 살지 말하지 않았을 때
RANKED = {"volume": "거래량이 많은", "change_from_prev_close_pct": "많이 오른", "traded_value": "거래대금이 많은"}  # 묶음에서 고르는 순서
_MOST = {"volume": "거래량이 가장 많은", "change_from_prev_close_pct": "가장 많이 오른", "traded_value": "거래대금이 가장 많은"}
_BETWEEN = re.compile(r'between_time\("(\d\d:\d\d)", "(\d\d:\d\d)"\)')
_NEW = re.compile(r"새 전략(?: \d+)?")  # 화면이 새 전략에 붙이는 이름. 사용자가 지은 이름은 바꾸지 않는다


def _must_fit(work: Work, whom: Subject, wish: Wish) -> None:
    """언제 살지 묻기 전에 그만큼 살 수 있는지부터 본다. 골라도 막힐 보기는 내지 않는다."""
    if whom.kind != "stock" or not wish.amount:
        return
    trial = compile(f'x = stock("{work.env.universe.name(whom.key)}")\non bar_close(1m) {{\nif x.close > 0 {{\nbuy(x, {wish.amount.code})\n}}\n}}\n', work.env)
    stops = ("E_ORDER_LIMIT", "W_ORDER_LIMIT") if wish.amount.unit == "원" else ("E_ORDER_LIMIT",)  # 뒤의 것은 1주도 살 수 없는 금액이다
    if over := next((d for d in trial.diagnostics if d.code in stops), None):
        raise Cannot(f"{over.message} {over.hint}".strip())


def buy(work: Work, wish: Wish) -> None:
    """새 규칙을 쓰거나, 있는 규칙에 조건을 더하거나, 사는 양을 바꾼다."""
    fresh = wish.fresh and not work.new  # 같은 말에서 두 번째로 쓰는 규칙은 첫 규칙을 지우지 않는다
    traded = [] if fresh else work.code.traded()
    given = wish.target and work.real(wish.target)
    conditions = work.ready(wish.before + wish.conditions, [given or wish.subject])
    within = ""
    if wish.failed and all(c.is_time for c in conditions):  # "9시 반부터 …하면"에서 시각만 알아들었으면, 그때부터 언제나 사는 규칙이 된다
        within, conditions = " ".join(map(_hours, conditions)), []
    if wish.failed and not conditions and traded:  # "테슬라가 5% 오르면 20주 사 줘"로 지금 사는 종목의 양을 바꾸지 않는다
        raise Cannot("말한 조건을 옮기지 못해서 사는 규칙은 그대로 두었어요.")
    if traded and wish.now and given in (None, *(subject for _, subject in traded)):
        size = wish.amount and bought(wish.amount)
        if not size:
            raise Cannot("바로 주문을 내는 일은 하지 않아요. 지금 사려면 종목 화면의 주문 칸을 써 주세요.")
        for _, subject in traded:
            _must_fit(work, subject, wish)
        raise Ask("now", choices=[(f"{size}{'으로' if size[-1] == '원' else '로'} 바꾸기", f"수량을 {josa(size, '으로/로')} 바꿔 줘")])
    known = given is None or given in [subject for _, subject in traded]
    if wish.own == "drawn" or wish.own == "both" and (not traded or not known or wish.also):  # "조건이 맞고 코스피가 오르면 사 줘"
        raise Cannot(WITH_OWN)
    if wish.own and not conditions and (not traded or not known):
        _buy_as_kept(work, wish, given)
        return
    if wish.sole and given and known and len(traded) > 1:  # "기아만 사 줘"
        if conditions:
            raise Cannot("말한 때에 한 종목만 사는 규칙은 아직 쓰지 못해요. 다른 종목은 아예 사지 않으려면 "
                         f"'{work.called(given)}만 사 줘'라고 말해 주세요.")
        drop(work, [subject for _, subject in traded if subject != given], given)
        if not wish.amount:
            return
    if wish.only and traded and not known:
        raise Cannot(f"묶음에서 골라 사는 전략이라서 {work.called(given)}에만 조건을 붙이지는 못해요." if traded[0][1].is_group else
                     f"이 전략은 {josa(work.called(given), '을/를')} 사지 않아서 바꿀 것이 없어요.")
    whose = _whose(work, wish, given)
    if traded and not wish.also and (not wish.joined or whose and whose not in work.new):
        ours = known and all(_watched(work, c.subject) for c in conditions)
        limits = wish.only or wish.own == "both" or ours and any(c.said.endswith("만") for c in conditions)  # "코스닥이 오를 때만 20주 사 줘"
        plain = not wish.amount and (ours or not conditions)  # "테크윙이 오르면 사 줘"는 테크윙을 사라는 새 규칙일 수 있다
        said_only = any(c.said.endswith("만") for c in conditions)
        alone = known and len(traded) == 1 and not traded[0][1].is_group
        if wish.afresh and conditions and alone:
            _condition_afresh(work, wish)
            return
        turned = wish.turned and not (wish.own or wish.gone or said_only or _renumbers(work, conditions))
        if known and not turned and (limits or plain or said_only and not wish.amount
                                     or all(work.same(c, buying=True) for c in conditions)):
            work.meant += [whose] if whose else []
            if conditions:
                add_conditions(work, wish, whose)
            if wish.amount or wish.count or wish.rank or not conditions:
                resize(work, wish, whose)
            return
        if conditions:
            raise Ask("rewrite", ", ".join(work.called(work.real(subject)) for _, subject in traded), _ways(work, wish, ours, turned and alone))
    unnamed = not given and not wish.amount and conditions and not any("@" in c.code for c in conditions)
    if not traded and (wish.only or unnamed):  # "오르면 사지 마", "10시 전에만 사 줘"
        raise NotYet("아직 사는 규칙이 없어서 붙일 곳이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    target = given or (traded[0][1] if traded and not wish.subject else work.real(wish.subject or Subject("chart")))
    if not conditions and wish.also and target.kind == "stock" and _join_group(work, target):  # "카카오뱅크도 넣어 줘"
        return
    unnamed = not (given or wish.subject or traded)
    if not conditions:
        _must_fit(work, target, wish)
        raise Ask("also" if traded and not wish.now else "when", work.called(target),
                  size=bought(wish.amount) if wish.amount else "", usual=work.usual(target), unnamed=unnamed,
                  pick=_picked(wish) if target.is_group else "", within=within)
    if fresh:
        work.code, work.minutes = Code("", work.env.universe), work.every
    if target in [subject for _, subject in traded]:
        _either_rule(work, wish, target)
    else:
        _write_rule(work, wish, target, another=bool(traded))
        if unnamed:
            work.said.append("종목을 말하지 않아서 차트에 열려 있는 종목으로 적었어요.")
    work.new.append(target)
    work.heed(conditions, target)


def _hours(time: Condition) -> str:
    """시간대를 규칙이 다시 읽을 수 있는 말로: "09:30부터 10:30까지"."""
    found = _BETWEEN.fullmatch(time.code)
    return f"{found[1]}부터 {found[2]}까지" if found else time.said


def _picked(wish: Wish) -> str:
    """묶음에서 무엇을 고를지 말한 것: "가장 많이 오른 1종목", "거래량이 가장 많은 종목부터"."""
    if not wish.rank:
        return f"{wish.count}종목" if wish.count else ""
    return f"{_MOST[wish.rank]} {f'{wish.count}종목' if wish.count else '종목부터'}"


def _watched(work: Work, subject: Subject | None) -> bool:
    """이 전략이 이미 보고 있는 종목인지. 처음 나온 종목의 조건이면 그 종목을 사라는 새 규칙일 수 있다."""
    return subject is None or subject.kind == "index" or work.code.name_of(work.real(subject)) is not None


def _renumbers(work: Work, conditions: list[Condition]) -> bool:
    """ "5% 오르면 사는 걸로 바꿔 줘"처럼 지금 있는 조건의 숫자나 방향만 바꾸는 말인지."""
    return all(c.joint == "and" for c in conditions[:-1]) and all(work.same(c, buying=True) or work.alike(c) for c in conditions)


def _ways(work: Work, wish: Wish, ours: bool, turned: bool = False) -> list[tuple[str, str]]:
    """새로 말한 규칙을 지금 전략에 넣는 길들: (보기, 그 말 앞에 붙일 말). ours 는 지금 사는 종목의 규칙일 수 있는지다."""
    if turned:  # "거래량이 5배 넘으면 사는 걸로 바꿔 줘"
        [(_, target)] = work.code.traded()
        both = [] if clash(work, wish.conditions) else [("지금 조건까지 모두 맞을 때 사기", "조건이 맞고")]
        return [("지금 조건 대신 이때만 사기", "지금 조건 대신"), *both,
                ("지금 조건과 따로 이때도 사기", f"추가로 {josa(work.called(target), '을/를')}")]
    ways, traded = [("지금 전략에 더하기", "추가로")], work.code.traded()
    if not wish.amount:
        ways.append(("지금 조건까지 모두 맞을 때 사기", "조건이 맞고"))
    elif ours:
        size = argument(work.code.buys()[0].call, "amount", 1)
        apart = len(traded) == 1 and not traded[0][1].is_group and size and work.code.cut(size) == wish.amount.code
        ways = [("지금 조건까지 모두 맞을 때 사기", "조건이 맞고"), *([("지금 조건과 따로 이때도 사기", "추가로")] if apart else [])]
    return [*ways, ("새 전략으로 다시 쓰기", "새 전략으로")]


def drop(work: Work, subjects: Sequence[Subject], kept: Subject | None = None) -> None:
    """이 종목들을 사고파는 문장과, 그 문장만 쓰던 이름과 빈 if 를 지운다. 차트에 그리는 줄은 남긴다."""
    code = work.code
    rules = [s for s in code.statements(*ORDERS, *EXITS)
             if (stock := argument(s.call, "stock", 0)) and code.subject(code.base(stock)) in subjects]
    work.code = code.edited(without_statements(code.source, [n.span for n in unread(code.module, rules)]))
    names = josa(", ".join(work.called(subject) for subject in subjects), "을/를")
    work.said.append(f"{names} 사고파는 규칙을 모두 " + (f"빼고 {work.called(kept)}만 남겼어요." if kept else "뺐어요."))


def _whose(work: Work, wish: Wish, given: Subject | None) -> Subject | None:
    """지금 사고 있는 종목 가운데 이 말이 가리키는 하나. "기아 거래량이 3배일 때만 사 줘"는 현대차의 규칙을 건드리지 않는다."""
    traded = [subject for _, subject in work.code.traded()]
    told = {given} if given else {work.real(c.subject) for c in wish.before + wish.conditions if c.subject}
    found = [subject for subject in traded if subject in told]
    return found[0] if len(found) == 1 else None


def resize(work: Work, wish: Wish, whose: Subject | None = None) -> None:
    """있는 규칙의 수량이나 종목 수를 바꾼다. whose 가 있으면 그 종목의 수량만 바꾼다."""
    if not work.code.buys():
        raise NotYet("아직 사는 규칙이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    if wish.own and not wish.amount and not wish.count and not wish.rank:
        raise Cannot("지금도 조건이 맞으면 사요. 얼마나 살지 바꾸려면 '수량을 20주로 바꿔 줘'처럼 말해 주세요.")
    if not wish.amount and not wish.count and not wish.rank:
        raise Cannot("언제 살지, 얼마나 살지 알려 주세요.")
    traded = work.code.traded()
    each = "종목마다" if any(subject.is_group for _, subject in traded) else "한 번에"
    if wish.amount:
        mine = traded_by(work, wish.target or whose) if wish.target or whose else traded
        names = ", ".join(work.called(work.real(s)) for _, s in mine)
        called = f"{josa(names, '은/는')} " if len(mine) < len(traded) else f"{names} 모두 " if len(traded) > 1 else ""
        _set(work, "amount", wish.amount, f"{called}{each} {bought(wish.amount)}", [s for _, s in mine])
        work.asks.pop("amount", None)
    if wish.count:
        _set(work, "count", Amount(wish.count, "종목"), f"많아야 {wish.count}종목까지")
    if wish.rank:
        _reorder(work, wish.rank)


def owner(work: Work, spot: Spot) -> Subject | None:
    """이 값이 든 사거나 파는 문장의 종목. 그런 문장이 아니면 None."""
    call = getattr(spot.holder, "call", None)
    return call and call.arguments and work.code.subject(work.code.base(call.arguments[0].value)) or None


def _set(work: Work, place: str, amount: Amount, told: str, owners: Sequence[Subject] = ()) -> None:
    found = [s for s in spots(work.code) if s.place == place and (not owners or owner(work, s) in owners)]
    if not found:
        raise Cannot("종목 묶음에서 골라 사는 전략이 아니라서 종목 수를 정할 곳이 없어요." if place == "count" else
                     "사는 양을 숫자로 적은 곳이 없어서 바꾸지 못했어요.")
    changed = f"{told} 사도록 바꿨어요."
    if all(s.amount == amount for s in found):
        work.said += [f"이미 {told} 사고 있어요."] if changed not in work.said else []
        return
    work.code = put(work.code, found, amount)
    work.said.append(changed)


def _reorder(work: Work, rank: str) -> None:
    """ "가장 많이 오른 종목부터 사 줘"."""
    tops = [n for n in walk(work.code.module) if isinstance(n, Call) and n.function == "top"]
    if not tops:
        raise Cannot("종목 묶음에서 골라 사는 전략이 아니라서 순서를 정할 곳이 없어요.")
    orders = [a.value.span for call in tops for a in call.arguments if a.name == "by"]
    work.code = work.code.edited([TextEdit(span.start, span.end, rank) for span in orders])
    work.said.append(f"{RANKED[rank]} 순서로 고르도록 바꿨어요.")


# ---- 새 규칙 -------------------------------------------------------------------


def _buy_as_kept(work: Work, wish: Wish, given: Subject | None) -> None:
    """코드에 이미 있는 조건으로 산다. 칠하거나 알리기만 하던 코드에 "이 조건이 맞으면 10주 사 줘"라고 했을 때다."""
    size = f" {bought(wish.amount)}" if wish.amount else ""
    whom = f" {josa(work.called(given), '을/를')}" if given else ""
    found = own.meant(work, wish, "어느 조건이 맞을 때 살까요?", lambda met: f"{met}으면{whom}{size} 사 줘")
    if not found:
        whom = given or work.real(Subject("chart"))
        raise Ask("when", work.called(whom), size=size.strip(), usual=work.usual(whom))
    if len(found) > 1:
        raise Cannot("사는 규칙이 여럿이라서 어느 조건으로 살지 알 수 없어요. '기아 조건이 맞으면 …'처럼 종목을 함께 말해 주세요.")
    kept = found[0]
    if given is None and any(subject.is_group for subject in kept.subjects):
        raise Cannot("여러 종목을 함께 보는 조건이라서 무엇을 살지 알 수 없어요. "
                     "'조건이 맞으면 한미반도체를 10주 사 줘'처럼 종목을 말해 주세요.")
    seen = [subject for subject in kept.subjects if subject.kind == "stock"]
    if given is None and len(seen) > 1:
        raise Ask("how", "어느 종목을 살까요?", [
            (work.called(s), f"“{kept.label}” 조건이 맞으면 {josa(work.called(s), '을/를')}{size} 사 줘") for s in seen])
    target = given or (seen[0] if seen else work.real(Subject("chart")))
    _write_rule(work, wish, target, another=bool(work.code.buys()), kept=kept)
    work.new.append(target)
    if wish.own.endswith("!"):  # "알림 말고 10주 사 줘"
        gone = [s.span for s in work.code.statements(wish.own.rstrip("!"))]
        work.code = work.code.without(without_statements(work.code.source, gone))


def _write_rule(work: Work, wish: Wish, target: Subject, another: bool, kept: Own | None = None) -> None:
    """kept 는 새 조건 대신 쓸, 코드에 이미 있는 조건이다."""
    if wish.rank and not target.is_group:
        raise Cannot("순서대로 고르려면 종목 묶음이어야 해요. '공급사'나 'HBM 테마 종목'처럼 말해 주세요.")
    before, conditions = work.ready(wish.before), work.ready(wish.conditions, [target])
    drawn = bool(work.code.body)
    work.code = work.code.framed(work.minutes)
    names = work.named(before + conditions, target, target=target)
    name = names.get(target, "stock")
    if kept:  # 차트를 따라가던 코드에 종목을 정했으면 식의 글자가 달라졌다
        lines, ready, whole = [], own.again(work, kept).ready, name
    else:
        lines, ready, whole = _condition_lines(work, wish, before, conditions, target, names)
    amount = wish.amount.code if wish.amount else "1shares"
    count = wish.count or (len(target.key) if target.kind == "stocks" else DEFAULT_COUNT)
    if lines:  # 조건에 이름을 붙인 줄과 if 사이를 한 줄 띄운다
        lines.append("")
    if target.is_group:
        picked = f"top({whole}, {count}, by={wish.rank or 'volume'})"
        lines += [f"if {ready} {{", f"{INDENT}buy({picked}, {amount})", "}"]
    else:
        lines += [f"if {ready} and not holding({name}) {{", f"{INDENT}buy({name}, {amount})", "}"]
    work.code = work.code.with_statement("\n".join(lines), "buy")
    if not work.code.title or _NEW.fullmatch(work.code.title):
        watched = kept.subjects if kept else [c.subject for c in before + conditions]
        work.code = work.code.titled(_title(work, watched, target))
    if not wish.amount:
        work.asks["amount"] = work.called(target) if another else ""
        work.sized = target
    if target.is_group and target.kind != "stocks" and not wish.count:
        work.asks["count"] = RANKED[wish.rank or "volume"]
    work.asks["draft"] = ""
    size = (bought(wish.amount) if wish.amount else "1주") + ("씩" if target.is_group else "")
    what = f"{josa(work.called(target), '을/를')} {size} 사는"
    work.said.append(f"{what} 규칙을 하나 더했어요." if another or drawn else f"{what} 전략 초안을 썼어요.")


def _either_rule(work: Work, wish: Wish, target: Subject) -> None:
    """이미 사는 종목을 다른 조건에서도 산다. buy 는 종목마다 한 번만 쓸 수 있어서 조건을 or 로 잇는다."""
    if target.is_group:
        raise Cannot("종목 묶음에서 고르는 규칙은 하나만 둘 수 있어요. 새 전략으로 따로 만들어 주세요.")
    at = next(i for i, b in enumerate(work.code.buys()) if work.code.subject(work.code.base(b.target)) == target)
    rule = work.code.buys()[at]
    size = argument(rule.call, "amount", 1)
    if rule.inside is None or size is None:
        raise Cannot("사는 문장이 if 안에 없어서 조건을 이을 곳이 없어요.")
    if wish.amount and work.code.cut(size) != wish.amount.code:
        raise Cannot(f"한 종목은 한 가지 양으로만 살 수 있어요. 지금은 {spoken_code(work.code.cut(size))}씩 사요.")
    before, conditions = work.ready(wish.before), work.ready(wish.conditions)
    names = work.named(before + conditions, target, target=target)
    lines, ready, _ = _condition_lines(work, wish, before, conditions, target, names)
    rule = work.code.buys()[at]
    terms = [work.code.cut(t) for t in terms_of(rule.inside.condition)]
    held = [t for t in terms if "holding(" in t]
    old = " and ".join(t for t in terms if t not in held)
    work.code = work.code.replaced(rule.inside.condition, " and ".join([f"({old} or {ready})", *held])).above(at, lines)
    each = f" {bought(wish.amount)}" if wish.amount else ""
    work.said.append(f"이런 때에도 {josa(work.called(target), '을/를')}{each} 사도록 더했어요: {work.phrase(ready)}.")


def _condition_afresh(work: Work, wish: Wish) -> None:
    """한 종목을 사는 규칙의 조건을 통째로 바꾼다. 파는 규칙과 차트는 그대로 둔다."""
    rule, [(_, target)] = work.code.buys()[0], work.code.traded()
    if rule.inside is None or len(work.code.buys()) > 1:
        raise Cannot("사는 문장이 if 하나 안에 있지 않아서 조건을 바꿀 곳이 없어요.")
    was = [text for card, text in work.cards() if card.section == "when"]
    before, conditions = work.ready(wish.before, [target]), work.ready(wish.conditions, [target])
    names = work.named(before + conditions, target, target=target)
    lines, ready, _ = _condition_lines(work, wish, before, conditions, target, names)
    old = work.code.buys()[0].inside.condition
    held = [text for term in terms_of(old) if "holding(" in (text := work.code.cut(term))]
    work.code = work.code.above(0, lines)
    old = work.code.buys()[0].inside.condition
    work.code = work.code.without([TextEdit(old.span.start, old.span.end, " and ".join([ready, *held]))])
    if wish.amount:
        resize(work, Wish("buy", wish.said, target=target, amount=wish.amount))
    now = [text for card, text in work.cards() if card.section == "when"]
    gone, new = [t for t in dict.fromkeys(was) if t not in now], [t for t in dict.fromkeys(now) if t not in was]
    work.said.append(f"사는 조건을 바꿨어요: {', '.join(new) or now[0]}." + (f" 이 조건은 뺐어요: {', '.join(gone)}." if gone else ""))
    work.heed(conditions, target)


def _join_group(work: Work, stock: Subject) -> bool:
    """묶음으로 사는 전략에 종목 하나를 더한다. 손으로 적은 목록 하나로 사는 전략이 아니면 하지 않는다."""
    traded = [subject for _, subject in work.code.traded()]
    lists = [n for n in walk(work.code.module) if isinstance(n, ListOf) and n.items and work.code.subject(n) in traded]
    if len(lists) != 1 or len(traded) != 1:
        return False
    called = work.called(stock)
    if stock.key in traded[0].key:
        work.said.append(f"{josa(called, '은/는')} 이미 그 묶음에 있어요.")
        return True
    end = lists[0].items[-1].span.end
    work.code = work.code.edited([TextEdit(end, end, f", {stock_call(called)}")])
    work.said.append(f"사는 묶음에 {josa(called, '을/를')} 더했어요.")
    return True


def _condition_lines(work: Work, wish: Wish, before: list[Condition], conditions: list[Condition], target: Subject,
                     names: dict[Subject, str]) -> tuple[list[str], str, str]:
    """(조건에 이름을 붙이는 줄들, if 에 쓸 식, 살 종목의 이름)."""
    lines: list[str] = []
    terms: list[str] = []
    if before and wish.window:
        trigger = work.code.free_name("trigger")
        lines += _named(trigger, joined((work.term(c, names, target), c.joint) for c in before))
        terms.append(f"within({trigger}, {wish.window.code})")
    chosen = [c for c in conditions if is_pick(c, target)]
    terms += joined((work.term(c, names, target), c.joint) for c in conditions if c not in chosen)
    whole = names.get(target, "stock")
    if chosen:
        picks = work.code.free_name("picks")
        first, *more = joined((spell(c.code, "", work.minutes), c.joint) for c in chosen)
        pad = " " * len(f"{picks} = {whole} ")
        lines += [f"{picks} = {whole} where {first}", *(f"{pad}and {term}" for term in more)]
        whole = picks
    if target.is_group and len(terms) <= 1:
        return lines, terms[0] if terms else f"count({whole}) > 0", whole
    entry = work.code.free_name("entry")
    return lines + _named(entry, terms), entry, whole


def _named(name: str, terms: list[str]) -> list[str]:
    """`entry = 조건`. 조건이 여럿이면 다음 줄에 and 를 맞추어 쓴다."""
    return [f"{name} = {terms[0]}", *(f"{' ' * (len(name) + 3)}and {term}" for term in terms[1:])]


def _title(work: Work, watched: Sequence[Subject | None], target: Subject) -> str:
    called = work.env.universe.name
    if target.kind == "suppliers":
        return f"{called(target.key)} 공급사 따라 사기"
    what = f"{called(target.key[0])} 외 {len(target.key) - 1}종목" if target.kind == "stocks" else work.called(target)
    leader = next((work.called(s) for s in watched if s and s != target and s.kind == "stock"), "")
    return f"{leader} 따라 {what} 사기" if leader else f"{what} 사기"
