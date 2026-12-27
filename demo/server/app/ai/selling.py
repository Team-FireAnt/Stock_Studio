"""파는 규칙, 최대 매수 가격, 한도를 코드에 쓴다."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from ..alchemy.korean import josa, money
from ..alchemy.nodes import Expr
from ..alchemy.words import EXITS
from ..contracts import MICRO
from .amounts import Amount
from .code import INDENT, Code, argument, spell, terms_of
from .pieces import Subject
from .spots import spots
from .wishes import Condition, Wish
from .work import Ask, Cannot, NotYet, Work, joined, spoken, spoken_code

SELLS = (*EXITS, "sell")
EXIT_NAMES = {"take_profit": "익절", "stop_loss": "손절", "max_hold": "최대 보유 시간"}
LIMIT_NAMES = {"daily_loss_limit": "하루 손실 한도", "daily_buy_limit": "하루 매수 한도", "max_order_amount": "주문 한 건 한도"}


def traded_by(work: Work, given: Subject | None = None) -> list[tuple[str, Subject]]:
    """파는 규칙을 붙이거나 양을 바꿀 (이름, 종목). 종목을 말했으면 그 종목만."""
    traded = work.code.traded()
    if not traded:
        raise NotYet("아직 사는 규칙이 없어서 파는 규칙을 붙일 곳이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    if given is None:  # "삼성전자가 2% 오르면 사고 손절은 5%로"의 5%는 삼성전자의 것이다
        return [(name, subject) for name, subject in traded if subject in work.new + work.meant] or traded
    wanted = work.real(given)
    if chosen := [(name, subject) for name, subject in traded
                  if wanted in (subject, work.real(subject)) or wanted.kind == "stocks" and subject.key in wanted.key]:
        return chosen
    called = work.called(work.real(given))
    if work.real(given).kind == "stock" and any(subject.is_group for _, subject in traded):  # "네이버만 손절 3%로"
        raise Cannot(f"묶음에서 골라 사는 전략이라서 {called}만 따로 정하지는 못해요.")
    raise Cannot(f"이 전략은 {josa(called, '을/를')} 사지 않아요.")


def sell(work: Work, wish: Wish) -> None:
    """ "3% 오르거나 1.5% 떨어지면"은 익절과 손절로, "산 지 30분이 지나면"은 max_hold 로, 나머지는 if 로 쓴다."""
    traded = traded_by(work, wish.target)
    if not wish.conditions:
        raise Ask("sell_too" if work.code.statements(*SELLS) else "sell")
    conditions = work.ready(wish.conditions, [subject for _, subject in traded], selling=True)
    exits: list[tuple[str, Amount]] = []
    for rule in alternatives(conditions):
        own = [(name, subject) for name, subject in traded if subject == rule[0].subject]  # "리노공업이 2% 떨어지면"
        if len(rule) == 1 and not wish.before and (own or not rule[0].subject) and (exit := exit_of(rule[0])):
            exits.append(exit)
            traded = own or traded
        elif rest := traded if wish.before or len(rule) > 1 or not rule[0].is_time else _retimed(work, rule[0], traded):
            _sell_when(work, wish, rule, rest)
    set_exits(work, exits, traded)
    work.heed(conditions, traded[0][1])


def alternatives(conditions: list[Condition]) -> list[list[Condition]]:
    """ "A거나 B고 C면"을 [[A], [B, C]] 로 나눈다."""
    out: list[list[Condition]] = [[]]
    for c in conditions:
        out[-1].append(c)
        if c.joint == "or":
            out.append([])
    return [rule for rule in out if rule]


def timed(work: Work) -> list[tuple[Subject, Expr]]:
    """시각만 보고 파는 규칙들: (파는 종목, 그 시간대의 식)."""
    out = []
    for sale in work.code.statements("sell"):
        terms = [t for node in work.around(sale) for t in terms_of(node) if not work.code.cut(t).startswith("holding(")]
        subject = work.code.trades(sale.call)
        if len(terms) == 1 and subject and not subject.is_group and work.code.cut(terms[0]).startswith("between_time("):
            out.append((subject, terms[0]))
    return out


def _retimed(work: Work, condition: Condition, traded: list[tuple[str, Subject]]) -> list[tuple[str, Subject]]:
    """ "3시에 팔아 줘": 이미 시각으로 파는 종목은 그 시각만 바꾼다. 아직 그런 규칙이 없는 종목들을 돌려준다."""
    rules = [(subject, node) for subject, node in timed(work) if subject in [s for _, s in traded]]
    if rules:
        old, new = work.phrase(work.code.cut(rules[0][1])), spell(condition.code, "", work.minutes)
        told = work.phrase(new)
        work.code = work.code.respelled(work.code.cut(rules[0][1]), new, [node for _, node in rules])
        work.said.append(f"파는 시각을 바꿨어요: {old} → {told}." if old != told else f"파는 시각은 이미 그래요: {told}.")
    return [(name, subject) for name, subject in traded if subject not in [s for s, _ in rules]]


def exit_of(condition: Condition) -> tuple[str, Amount] | None:
    """산 가격이나 산 시간만 보는 조건이면 (정해진 파는 규칙의 이름, 값)."""
    if condition.held:
        return "max_hold", condition.held
    if condition.move:
        return "take_profit" if condition.move > 0 else "stop_loss", Amount(abs(condition.move), "%")
    return None


def set_exits(work: Work, exits: list[tuple[str, Amount]], traded: list[tuple[str, Subject]] | None = None) -> None:
    """익절, 손절, 최대 보유 시간을 정한다. 이미 있는 종목은 값만 바꾼다."""
    fresh, traded = [], traded or traded_by(work)
    many = len(work.code.traded()) > 1  # 여러 종목을 살 때만 누구의 규칙인지 말한다
    whose = f"{', '.join(work.called(s) for _, s in traded)} " if many else ""
    for kind, amount in exits:
        changed: dict[str, str] = {}  # 바꾸기 전의 값들
        for name, subject in traded:
            own = (s for s in work.code.statements(kind) if work.code.subject(argument(s.call, "stock", 0)) == subject)
            old = next(own, None)
            if old:
                value = argument(old.call, "", 1)
                changed[work.code.cut(value)] = name
                work.code = work.code.replaced(value, amount.code)
            else:
                work.code = work.code.with_statement(f"{kind}({name}, {amount.code})", "exit")
                fresh += [] if (kind, amount) in fresh else [(kind, amount)]
        if changed:
            called, value, were = EXIT_NAMES[kind], spoken(amount), ", ".join(spoken_code(old) for old in changed)
            called = whose + called
            work.said.append(f"{josa(called, '은/는')} 이미 {josa(value, '이에요/예요')}." if set(changed) == {amount.code} else
                             f"{josa(called, '을/를')} {were}에서 {josa(value, '으로/로')} 바꿨어요.")
    moves = {"take_profit": "오르", "stop_loss": "내리"}
    whens = [f"{spoken(amount)} {moves[kind]}" for kind, amount in fresh if kind in moves]
    whens = [f"산 가격보다 {whens[0]}", *whens[1:]] if whens else []
    whens += [f"산 지 {josa(spoken(amount), '이/가')} 지나" for kind, amount in fresh if kind == "max_hold"]
    if whens:
        work.said.append(f"{whose and f'{whose.strip()}: '}{'거나 '.join(whens)}면 모두 파는 규칙을 더했어요.")


def _sell_when(work: Work, wish: Wish, rule: list[Condition], traded: list[tuple[str, Subject]]) -> None:
    """그 밖의 조건: `if holding(target) and 조건 { sell(target) }`."""
    was, before = work.code, work.ready(wish.before)
    names = work.names_in(before + rule)
    whole = {subject: name for name, subject in work.code.traded()}
    for _, target in traded:
        target = target if target in whole else work.real(target)
        name = whole[target]
        mine = names if work.code.follows_chart else names | {target: name}
        own = [replace(c, code=c.bought) if c.bought and c.subject in (None, target) else c for c in rule]
        chosen = [c for c in own if target.is_group and (c.subject or target) == target and "@" in c.code]
        terms = joined((work.term(c, mine, target), c.joint) for c in own if c not in chosen)
        if before and wish.window:
            first = " and ".join(joined((work.term(c, mine, target), c.joint) for c in before))
            terms.insert(0, f"within({first}, {wish.window.code})")
        lines = []
        if target.is_group:
            leaving = work.code.free_name("leaving")
            members = ["holding(stock)", *joined((spell(c.code, "", work.minutes), c.joint) for c in chosen)]
            lines = [f"{leaving} = {name} where {' and '.join(members)}"]
            terms, name = [f"count({leaving}) > 0", *terms], leaving
        else:
            terms.insert(0, f"holding({name})")
        lines += [f"if {' and '.join(terms)} {{", f"{INDENT}sell({name})", "}"]
        work.code = work.code.with_statement("\n".join(lines), "sell")
    if len(rule) == 1 and rule[0].is_time and not before:
        work.asks["late"] = rule[0].code.split('"')[1]
    told = [text for text in work.added(was, "sell") if not text.endswith(("갖고 있음", "매도", "0종목보다 많음"))]
    work.said.append(f"파는 규칙을 더했어요: {', '.join(told)}.")


def max_slip(work: Work, wish: Wish) -> None:
    if not work.code.buys():
        raise NotYet("아직 사는 규칙이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    mine = _owners(work, wish)
    work.code = work.code.with_option("buy", "max_slip", wish.amount.code, mine)
    work.said.append(f"{_of(work, mine)}신호가 난 가격보다 {wish.amount.code} 넘게 비싸지면 사지 않아요.")


def _owners(work: Work, wish: Wish) -> list[Subject]:
    """ "기아는 팔리지 않으면 알려 줘"처럼 말한 종목. 말하지 않았으면 비어 있고, 모든 종목의 것이다."""
    return [subject for _, subject in traded_by(work, wish.target)] if wish.target else []


def _of(work: Work, subjects: list[Subject]) -> str:
    return f"{josa(', '.join(work.called(work.real(s)) for s in subjects), '은/는')} " if subjects else ""


def if_unfilled(work: Work, wish: Wish) -> None:
    if traded_by(work) and not work.code.statements(*SELLS):
        raise Ask("unfilled")
    mine = _owners(work, wish)
    for kind in SELLS:
        work.code = work.code.with_option(kind, "if_unfilled", wish.text, mine)
    how = "팔리지 않으면 알려 드려요." if wish.text == "alert" else "팔리지 않으면 가격을 고쳐서 다시 내요."
    work.said.append(_of(work, mine) + how)


def shifted(now: Amount, by: Amount, step: int) -> Amount:
    """지금 값에서 by 만큼 늘리거나(step 1) 줄인(-1) 값."""
    if by.unit not in (now.unit, ""):
        raise Cannot(f"지금 값이 {josa(spoken(now), '이라서/라서')} {spoken(by)}만큼 바꿀 수 없어요. 새 값을 말해 주세요.")
    value = now.value + step * by.value
    if value <= 0:
        taken = spoken(replace(by, unit=now.unit))
        raise Cannot(f"지금 값이 {josa(spoken(now), '이라서/라서')} {taken}만큼 줄이면 남는 것이 없어요. 새 값을 말해 주세요.")
    return Amount(value, now.unit)


def told_shift(old: Amount, by: Amount, step: int, new: Amount) -> str:
    """ "10주에서 3주 늘려 13주로"."""
    by = replace(by, unit=by.unit or old.unit)
    return f"{spoken(old)}에서 {spoken(by)} {'늘려' if step > 0 else '줄여'} {josa(spoken(new), '으로/로')}"


def like_the_others(work: Work, before: Code) -> None:
    """이번에 더한 파는 규칙도, 다른 파는 규칙이 모두 똑같이 정한 "팔리지 않으면"을 따른다."""
    def rules(code: Code) -> dict[tuple[str, Subject | None], str | None]:
        return {(s.call.function, code.trades(s.call)): next((code.cut(a.value) for a in s.call.arguments if a.name == "if_unfilled"), None)
                for s in code.statements(*SELLS)}

    now, old = rules(work.code), rules(before)
    kept = {before.cut(s.call) for s in before.statements(*SELLS)}  # 묶음을 바꿔 끼우면 종목은 달라져도 줄은 그대로다
    added = {(s.call.function, work.code.trades(s.call)) for s in work.code.statements(*SELLS) if work.code.cut(s.call) not in kept}
    fresh = {rule for rule, how in now.items() if how is None and rule not in old and rule in added}
    others = {how for rule, how in now.items() if rule not in fresh}
    if not fresh or len(others) != 1 or None in others:
        return
    [how] = others
    for kind, subject in fresh:
        work.code = work.code.with_option(kind, "if_unfilled", how, [subject])
    work.said.append("새로 더한 파는 규칙도 다른 규칙처럼 팔리지 않으면 " + ("알려 드려요." if how == "alert" else "가격을 고쳐서 다시 내요."))


def guard(work: Work, wish: Wish) -> None:
    """이 전략에만 거는 한도. 거래 헌법보다 엄격한 것만 된다."""
    limit, name = getattr(work.env.limits, wish.place), LIMIT_NAMES[wish.place]
    how = ""
    if wish.step:  # "하루 손실 한도를 1만 원 줄여 줘"
        spot = next((s for s in spots(work.code) if s.place == wish.place), None)
        now = spot.amount if spot else Amount(Decimal(limit), "원")
        amount = shifted(now, wish.amount, wish.step)
        how, wish = told_shift(now, wish.amount, wish.step, amount), replace(wish, amount=amount)
    value = spoken(wish.amount)
    if wish.amount.value > limit:
        raise Cannot(f"거래 헌법의 {josa(name, '은/는')} {money(limit * MICRO)}이에요. 전략에는 이보다 엄격한 한도만 걸 수 있어요. "
                     "헌법은 내 투자에서 직접 바꿔 주세요.")
    if not work.code.buys():
        raise NotYet("한도를 걸 전략이 아직 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    if found := work.code.guard(wish.place):
        old = work.code.cut(found.value)
        work.code = work.code.replaced(found.value, wish.amount.code)
        work.said.append(f"이 전략의 {josa(name, '은/는')} 이미 {josa(value, '이에요/예요')}." if old == wish.amount.code else
                         f"이 전략의 {josa(name, '을/를')} {how or f'{spoken_code(old)}에서 {josa(value, "으로/로")}'} 바꿨어요.")
        return
    work.code = work.code.with_guard(f"guard {wish.place} = {wish.amount.code}")
    rule = {"daily_loss_limit": f"하루 손실이 {josa(value, '을/를')} 넘으면 더 사지 않는",
            "daily_buy_limit": f"하루에 {value}까지만 사는", "max_order_amount": f"주문 한 건을 {value}까지로 막는"}
    work.said.append((f"{josa(name, '을/를')} {how} 바꿨어요. " if how else "") + f"{rule[wish.place]} 한도를 한 줄 더했어요.")
