"""코드에 이미 있는 조건을 찾는다: "조건이 맞으면 알려 줘", "살 때 표시해 줘", "이때 10주 사 줘".

사는 규칙이 있으면 그 규칙의 조건이고, 없으면 칠하거나 표시하거나 알리는 조건이다.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from ..alchemy.korean import josa
from ..alchemy.nodes import Action, Attribute, Call, Expr, If, Logic, Name, Node, Signal, walk
from .code import Buy, argument, squeezed, terms_of
from .pieces import Subject
from .wishes import Wish
from .work import Ask, Cannot, Work, bare

_NOT_HELD = re.compile(r"not\s+holding\(.*\)", re.DOTALL)
_LABELS = {"highlight": ("name", 2), "mark": ("text", 1), "alert": ("text", 1)}  # 문장에 붙인 이름이 든 인자


@dataclass(frozen=True, slots=True)
class Own:
    """코드에 이미 있는 조건 하나."""

    term: str  # 차트에 그리는 문장에 쓸 식
    ready: str  # if 에 쓸 식. 신호의 이름은 신호를 정한 줄 뒤에서만 쓸 수 있어서 풀어 쓴다
    label: str  # 여럿 가운데 하나를 고를 때 부르는 말
    subjects: tuple[Subject, ...]  # 이 조건으로 사는 종목. 그리기만 하는 조건이면 그 조건이 보는 종목들


def meant(work: Work, wish: Wish, question: str, again: Callable[[str], str]) -> list[Own]:
    """이 말이 가리키는 조건들. 사는 규칙이 여럿이면 모두다.

    그리기만 하는 조건이 여럿이면 question 으로 묻는다. again 은 고른 이름으로 다시 보낼 문장을 만든다.
    """
    kind = wish.own.rstrip("!")
    if kind in ("", "own") and (found := _bought(work)):
        return _of(work, found, wish.subject)
    found = drawn(work, "" if kind in ("", "own") else kind)
    if not found and wish.own.endswith("!"):  # 알림이 없는 코드에 "조건이 맞으면 알림 말고 10주 사 줘"
        found = drawn(work)
    if wish.which:
        found = [one for one in found if one.label == wish.which]
    if len(found) > 1:
        raise Ask("how", question, [(one.label, again(f"“{one.label}” 조건이 맞")) for one in found])
    return found


def again(work: Work, kept: Own) -> Own:
    """코드를 고친 뒤의 같은 조건. 이름을 붙이지 않고 쓰던 식에 종목이 붙었으면 글자가 달라진다."""
    found = _bought(work) if not kept.label else drawn(work)
    return next((one for one in found if one.ready == kept.ready or kept.label and one.label == kept.label), kept)


def _of(work: Work, found: list[Own], subject: Subject | None) -> list[Own]:
    """ "기아 조건이 맞으면"은 기아를 사는 조건만."""
    if subject is None:
        return found
    wanted = work.real(subject)
    if mine := [one for one in found if wanted in one.subjects]:
        return mine
    raise Cannot(f"이 전략은 {josa(work.called(wanted), '을/를')} 사지 않아요. 어떤 조건일 때인지 말해 주세요.")


def _bought(work: Work) -> list[Own]:
    """사는 문장마다 그것을 감싼 if 의 조건. "이미 가지고 있지 않을 때"는 사지 않는 줄에는 뜻이 없어서 뺀다."""
    out: dict[str, Own] = {}
    for buy in work.code.buys():
        subject = work.code.subject(work.code.base(buy.target))
        terms = [term for term in _around(work, buy.call) if not _NOT_HELD.fullmatch(term)]
        if subject and subject.is_group and (count := _count(work, buy)) and all(count not in term for term in terms):
            terms.append(f"{count} > 0")  # 조건이 맞아도 고른 종목이 없으면 사지 않는다
        if not terms:
            continue
        term, others = " and ".join(terms), out.get(" and ".join(terms))
        owners = tuple(s and work.real(s) for s in (subject,) if s)
        out[term] = Own(term, term, "", (*others.subjects, *owners) if others else owners)
    return list(out.values())


def _count(work: Work, buy: Buy) -> str:
    """where 로 고른 종목의 수를 세는 식. 고르지 않고 묶음에서 바로 사면 빈 글자."""
    chosen = buy.target
    if isinstance(chosen, Call) and chosen.function == "top" and chosen.arguments:
        chosen = chosen.arguments[0].value
    return f"count({work.code.cut(chosen)})" if work.code.where(chosen) else ""


def _around(work: Work, node: Node) -> list[str]:
    """node 를 감싼 if 들의 조건을 and 로 이은 것마다 하나씩."""
    inside = [n for n in walk(work.code.module)
              if isinstance(n, If) and n.span.start <= node.span.start and node.span.end <= n.span.end]
    return [_joinable(work, term) for branch in inside for term in terms_of(branch.condition)]


def _joinable(work: Work, term: Expr) -> str:
    text = work.code.cut(term)
    return f"({text})" if isinstance(term, Logic) and term.operator == "or" else text


def drawn(work: Work, kind: str = "") -> list[Own]:
    """칠하고, 표시하고, 알리고, 신호로 내는 조건들. 소스에 나온 순서다. kind 가 있으면 그 문장(highlight, mark, alert)만."""
    code, out = work.code, {}
    signals = {n.name: n for n in walk(code.module) if isinstance(n, Signal)}
    for node in walk(code.module):
        if isinstance(node, Signal) and not kind:
            condition, label = node.value, node.name
        elif isinstance(node, Action) and node.call.function in ((kind,) if kind else _LABELS):
            condition, label = argument(node.call, "condition", 0), ""
        else:
            continue
        if condition is None:
            continue
        terms = [*_around(work, node), _joinable(work, condition)]
        ready = " and ".join(_spelled(work, term, signals) for term in terms)
        if squeezed(ready) not in out:
            term = node.name if isinstance(node, Signal) else " and ".join(terms)
            label = label or _label(work, node) or work.phrase(term)
            seen = (code.subject(n) for n in code.reached(condition) if isinstance(n, Name | Call | Attribute))
            out[squeezed(ready)] = Own(term, ready, _plain(label), tuple(dict.fromkeys(s for s in seen if s)))
    return list(out.values())


def _spelled(work: Work, term: str, signals: dict[str, Signal]) -> str:
    """신호의 이름을 그 식으로 푼다."""
    def value(word: re.Match[str]) -> str:
        made = signals.get(word[0])
        return word[0] if made is None else work.code.cut(made.value) if word[0] == term else f"({work.code.cut(made.value)})"
    return re.sub(r"(?<![\w.\"])[^\W\d]\w*(?![\w(\"])", value, term) if signals else term


def _label(work: Work, node: Action) -> str:
    """`highlight(surge, name="거래량 급증")`의 거래량 급증. 없으면 빈 글자."""
    written = argument(node.call, *_LABELS[node.call.function])
    return work.code.cut(written).strip('"') if written else ""


def _plain(label: str) -> str:
    """따옴표로 감싸서 다시 말할 수 있는 이름."""
    return bare(label)[:60].strip()
