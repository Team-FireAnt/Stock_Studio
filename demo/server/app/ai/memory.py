"""사는 규칙이 생기기 전에 한 말을 기억한다: "삼성전자 10주 사 줘. 손절 2%" 다음의 "3% 오르면"에 손절도 넣는다.

서버는 앞의 대화를 저장하지 않는다. 화면이 함께 보낸 앞의 말들을 다시 읽어서, 붙일 곳이 없어 미뤄 둔 일을 찾는다.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace

from .orders import EXITS, LIMITS
from .pieces import Subject
from .selling import alternatives, exit_of
from .wishes import Condition, Request, Wish
from .work import Cannot, Work

_KINDS = ("sell", "guard", "max_slip", "if_unfilled", "interval", "rename")
_PLACES = (*EXITS, *LIMITS, "amount", "count")


def waits(wish: Wish) -> bool:
    """사는 규칙이 있어야 적을 수 있는 말인지."""
    if wish.kind == "change":
        return wish.place in _PLACES and not wish.step
    if wish.kind == "buy":  # "오전에만 사 줘", "코스피가 떨어지면 사지 마"
        return wish.only or wish.only_when
    return wish.kind in _KINDS


def bought_by(work: Work, wish: Wish) -> Subject | None:
    """이 말로 사는 종목. 말하지 않았으면 차트에 열려 있는 종목이다."""
    try:
        return work.real(wish.target or wish.subject or Subject("chart"))
    except Cannot:
        return None


def recall(earlier: Iterable[Request], now: Request, work: Work, sized: bool, writes: Callable[[Request], bool]) -> list[Wish]:
    """이번 말로 처음 사는 종목에 함께 넣을, 앞에서 미뤄 둔 일들. 이번에 새로 정한 것이나 나중에 바꿔 말한 것은 넣지 않는다.

    earlier 는 앞의 말들이고 나중에 한 말이 먼저 온다. sized 는 사는 양을 이번에 말했는지다. 되물은 질문의 보기에 든 양이면 거짓이다.
    writes 는 그 말만으로 사는 규칙이 써지는지. 그런 말보다 앞은 다른 전략의 이야기다.
    """
    traded = [subject for _, subject in work.code.traded()]
    buys = {s: w for w in now.wishes if _starts(w) and (s := bought_by(work, w)) and s not in traded}
    if not buys:
        return []
    known = {key for w in now.wishes for key in _keys(w) if key != "amount" or sized or w.kind != "buy"}
    found: list[Wish] = []
    for request in earlier:
        rules = [w for w in request.wishes if w.kind == "buy" and not waits(w)]
        if any(_starts(w) for w in rules) and writes(request):
            break
        asked = {s: w for w in rules if not _starts(w) and (s := bought_by(work, w))}  # 언제 살지 되물은 종목
        for wish in reversed(request.wishes):
            left = _left(wish, known) if waits(wish) and wish.kind != "if_unfilled" else None  # "팔리지 않으면"은 rules 가 따로 넣는다
            if left and left.failed:
                left = replace(left, failed=False)  # 옮기지 못한 조건은 그때 말해 주었다. 함께 말한 시간만 더한다
            known |= _keys(wish) if waits(wish) or wish.kind == "remove" else set()
            whose = left and left.target and bought_by(work, left)
            if left is None or left.kind == "interval" and work.code.handler or traded and whose not in buys:
                continue
            gone = {s for s in asked if s not in buys} if not traded else set()  # "아니 카카오 5주 사 줘"라고 바꿔 말한 종목
            if whose is None or whose in buys or whose in gone:
                found.append(_moved(work, left, gone))
        for subject, wish in asked.items():
            if rule := buys.get(subject):
                rule.amount, rule.rank, rule.count = rule.amount or wish.amount, rule.rank or wish.rank, rule.count or wish.count
    return found[::-1]


def _starts(wish: Wish) -> bool:
    """언제 살지까지 말해서 규칙을 쓸 수 있는 말인지."""
    return wish.kind == "buy" and not waits(wish) and bool(wish.conditions or wish.before)


def _keys(wish: Wish) -> set[str]:
    """이 말이 정하는 것의 이름들. 이름이 같으면 나중에 한 말이 이긴다."""
    match wish.kind:
        case "change" | "remove" | "guard":
            return {wish.place}
        case "sell":
            return {_key(rule) for rule in alternatives(wish.conditions)}
        case "buy" if waits(wish):
            return {"hours"} if wish.only_when else {_key(wish.conditions)}
        case "buy":
            timed = {"hours"} if any(c.is_time for c in wish.conditions) else set()
            return timed | {name for name in ("amount", "count") if getattr(wish, name)}
    return {wish.kind}


def _key(rule: list[Condition]) -> str:
    if len(rule) == 1 and (exit := exit_of(rule[0])):
        return exit[0]
    return "sell hours" if len(rule) == 1 and rule[0].is_time else " and ".join(c.code for c in rule)


def _left(wish: Wish, known: set[str]) -> Wish | None:
    """known 에 든 것을 뺀 나머지. "3% 오르거나 2% 떨어지면 팔아 줘" 뒤에 "손절은 1%"라고 했으면 앞의 익절만 남는다."""
    if wish.kind != "sell" or wish.before:
        return None if _keys(wish) & known else wish
    rules = [rule for rule in alternatives(wish.conditions) if _key(rule) not in known]
    return replace(wish, conditions=[c for rule in rules for c in rule]) if rules else None


def _moved(work: Work, wish: Wish, gone: set[Subject]) -> Wish:
    """사려던 종목을 바꿔 말했으면, 그 종목에 붙이려던 것은 새로 사는 종목의 것이다."""
    def kept(subject: Subject | None) -> Subject | None:
        return None if subject and work.real(subject) in gone else subject

    return replace(wish, target=kept(wish.target), conditions=[replace(c, subject=kept(c.subject)) for c in wish.conditions])
