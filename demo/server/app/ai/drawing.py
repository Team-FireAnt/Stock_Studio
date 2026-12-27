"""차트에 칠하고, 그리고, 알리는 줄을 코드에 쓴다. 사고파는 규칙은 건드리지 않는다."""
from __future__ import annotations

import re
from dataclasses import replace

from ..alchemy.functions import quoted
from ..alchemy.korean import josa
from ..alchemy.nodes import Action
from ..alchemy.share import without_rules
from ..alchemy.words import COLOR_NAMES
from . import own
from .adding import renumber
from .buying import drop
from .code import Code, argument, spell, squeezed
from .orders import WITH_OWN
from .own import Own
from .phrasebook import BAND_MIDDLE
from .wishes import Condition, Wish
from .work import Ask, Cannot, Work, joined, spoken

_LINES = ("orange", "teal", "purple", "blue", "pink", "green", "red", "gray")  # 선을 더할 때마다 다음 색을 쓴다


def highlight(work: Work, wish: Wish) -> None:
    if wish.own and not wish.conditions:
        _draw_own(work, wish, "yellow", "구간을", "칠하")
        return
    if _redrawn(work, wish):
        return
    color, term = wish.color or "yellow", _condition(work, wish)
    if _shown(work, wish, term, color):
        return
    _draw(work, f"highlight({term}, color={color})")
    work.said.append(f"{josa(COLOR_NAMES[color], '으로/로')} 칠하는 한 줄을 더했어요: {work.phrase(term)}.")


def mark(work: Work, wish: Wish) -> None:
    if wish.own and not wish.conditions:
        _draw_own(work, wish, "red", "봉에", "표시하")
        return
    if _redrawn(work, wish):
        return
    color, term = wish.color or "red", _condition(work, wish)
    if _shown(work, wish, term, color):
        return
    text = f", text={quoted(wish.text)}" if wish.text else ""
    _draw(work, f"mark({term}{text}, color={color})")
    work.said.append(f"{josa(COLOR_NAMES[color], '으로/로')} 표시하는 한 줄을 더했어요: {work.phrase(term)}.")


def alert(work: Work, wish: Wish) -> None:
    if not wish.conditions:  # "조건이 맞으면 알려 줘", "알림도 같이 보내 줘"
        _alert_own(work, wish)
        return
    if _redrawn(work, wish):
        return
    term = _condition(work, wish)
    if _shown(work, wish, term):
        return
    _draw(work, f"alert({term}, {quoted(wish.text or work.phrase(term))})")
    work.said.append(f"조건이 맞으면 알리는 한 줄을 더했어요: {work.phrase(term)}.")
    if wish.kept and work.code.buys() and not work.new:
        work.said.append(f"{wish.kept} 규칙은 그대로 두었어요. " + (
            "사지 않고 알리기만 하려면 ‘사지 말고 알림만 줘’라고" if wish.kept == "사는" else "익절을 하지 않으려면 ‘익절은 빼 줘’라고") + " 말해 주세요.")


def plot(work: Work, wish: Wish) -> None:
    subject = work.real(wish.subject) if wish.subject else None
    if subject and subject.kind == "index":
        raise Cannot("코스피와 코스닥은 선으로 그릴 수 없어요. '코스피가 오를 때만 사 줘'처럼 조건으로는 쓸 수 있어요.")
    if subject and subject.is_group:
        raise Cannot("선은 한 종목씩만 그릴 수 있어요. 종목 하나를 말해 주세요.")
    names = work.named([], subject) if subject else {}
    viewed = names.get(subject, "") if subject else _viewed(work)
    code = re.sub(r"^(@day_(?:high|low))\[1\]$", r"\1", wish.line.code)  # 견줄 때는 바로 앞 봉까지의 고가지만, 선은 지금까지의 고가다
    term = spell(code, viewed, work.minutes)
    name = re.sub(r"(\d+)분", lambda m: spell(f"<{m[1]}분>", "", work.minutes) + "봉", wish.line.name)
    drawn = work.code.statements("plot")
    if any(work.code.cut(argument(s.call, "value", 0)) == term for s in drawn if s.call.arguments):
        if wish.line == BAND_MIDDLE:  # "20봉 평균"을 그린 뒤의 "볼린저밴드도 그려 줘"
            work.said.append("볼린저밴드의 가운데 선은 이미 그린 20봉 평균과 같아서 더하지 않았어요.")
            return
        raise Cannot(f"{josa(name, '은/는')} 이미 그리고 있어요.")
    used = {work.code.cut(a.value) for s in drawn for a in s.call.arguments if a.name == "color"}
    color = wish.color or next((c for c in _LINES if c not in used), _LINES[0])
    _draw(work, f"plot({term}, name={quoted(name)}, color={color})")
    work.said.append(f"{josa(name, '을/를')} {COLOR_NAMES[color]} 선으로 그리는 한 줄을 더했어요.")


def hline(work: Work, wish: Wish) -> None:
    _draw(work, f"hline({wish.amount.code}, color={wish.color or 'gray'})")
    work.said.append(f"{spoken(wish.amount)}에 가로선을 긋는 한 줄을 더했어요.")


def only_alert(work: Work, wish: Wish) -> None:
    """사고파는 규칙을 빼고, 사던 조건이 맞으면 알리기만 한다."""
    if not work.code.buys():
        _alert_own(work, wish)
        return
    said, mine = list(work.said), wish.subject and work.real(wish.subject)
    _alert_own(work, wish)
    work.said = said
    if mine and len(work.code.traded()) > 1:  # "기아는 사지 말고 알려 줘"는 현대차를 사는 규칙을 건드리지 않는다
        drop(work, [mine])
        work.said.append("대신 조건이 맞으면 알려 드려요.")
        return
    text, removed = without_rules(work.code.text, work.env)  # 남에게 보여 주는 것이 아니라서 남은 줄의 주석은 그대로 둔다
    work.code = Code(text, work.env.universe)
    work.said.append(f"사고파는 규칙 {len(removed)}개를 빼고, 조건이 맞으면 알리기만 하도록 바꿨어요.")


# ---- 코드에 이미 있는 조건을 그리고 알리기 --------------------------------------------


def _alert_own(work: Work, wish: Wish) -> None:
    """사는 조건이 맞으면 알린다. 사는 규칙이 여럿이면 규칙마다 한 줄씩 쓴다."""
    found = own.meant(work, wish, "어느 조건이 맞으면 알려 드릴까요?", lambda met: f"{met}으면 알려 줘")
    if not found:
        raise Ask("alert")
    added, renamed, buys = 0, 0, bool(work.code.buys()) and not found[0].label
    for one in found:
        names = ", ".join(work.called(subject) for subject in one.subjects)
        text = wish.text or (f"{names} 조건이 맞았어요" if buys else work.phrase(one.term))
        if same := _drawn_already(work, "alert", one):
            if wish.text and wish.text != argument(same.call, "text", 1).value:
                work.code, renamed = work.code.with_drawing(same.call, "text", 1, quoted(text)), renamed + 1
            continue
        _draw(work, f"alert({one.term}, {quoted(text)})")
        added += 1
    when = _told(work, found)
    work.said.append(f"{when} 맞으면 알리는 {_lines(added)} 더했어요." if added else
                     f"알릴 말을 “{wish.text}”{josa(wish.text, '으로/로')[len(wish.text):]} 바꿨어요." if renamed else
                     f"{when} 맞으면 이미 알리고 있어요.")


def _draw_own(work: Work, wish: Wish, usual: str, where: str, does: str) -> None:
    """사는 조건이 맞은 곳을 칠하거나 표시한다. 이미 그리고 있으면 색만 바꾼다. usual 은 말하지 않았을 때의 색이다."""
    again = f" {josa(COLOR_NAMES[wish.color or usual], '으로/로')} {does.removesuffix('하')}해 줘"
    found = own.meant(work, wish, f"어느 조건이 맞은 {where} {does}면 될까요?", lambda met: f"{met}은 {where}{again}")
    if not found:
        raise Cannot(_WHICH)
    added, recolored, kept = 0, 0, ""
    for one in found:
        color = wish.color or usual
        if same := _drawn_already(work, wish.kind, one):
            shown = argument(same.call, "color", 1 if wish.kind == "highlight" else 2)
            kept = work.code.cut(shown) if shown else usual
            if wish.color and kept != color:
                work.code, recolored = work.code.with_drawing(same.call, "color", 9, color), recolored + 1
            continue
        text = f", text={quoted(wish.text)}" if wish.text and wish.kind == "mark" else ""
        _draw(work, f"{wish.kind}({one.term}{text}, color={color})")
        added += 1
    when, painted = _told(work, found), josa(COLOR_NAMES[wish.color or usual], "으로/로")
    if added:
        work.said.append(f"{when} 맞은 {where} {painted} {does}는 {_lines(added)} 더했어요.")
    elif recolored:
        work.said.append(f"{when} 맞은 {where} {painted} {does}도록 바꿨어요.")
    else:
        work.said.append(f"{when} 맞은 {where} 이미 {josa(COLOR_NAMES[kept], '으로/로')} {does}고 있어요.")


def _told(work: Work, found: list[Own]) -> str:
    if found[0].label:
        return f"“{found[0].label}” 조건이"
    names = ", ".join(dict.fromkeys(work.called(subject) for one in found for subject in one.subjects))
    return f"{josa(names, '을/를')} 사는 조건이" if names else "사는 조건이"


def _lines(count: int) -> str:
    return "한 줄을" if count == 1 else f"{count}줄을"


def _shown(work: Work, wish: Wish, term: str, color: str = "") -> bool:
    """같은 조건으로 이미 그리거나 알리고 있으면 그렇다고 답한다. 색이나 알릴 말을 새로 말했으면 한 줄 더 쓴다."""
    same = _drawn_already(work, wish.kind, Own(term, term, "", ()))
    old = same and argument(same.call, "color", 1 if wish.kind == "highlight" else 2)
    if not same or wish.text or wish.color and (work.code.cut(old) if old else "") != color:
        return False
    work.said.append(f"이미 그렇게 하고 있어요: {work.phrase(term)}.")
    return True


def _drawn_already(work: Work, function: str, one: Own) -> Action | None:
    """이 조건으로 이미 그리거나 알리는 문장."""
    wanted = {squeezed(one.term), squeezed(one.ready)}
    drawn = [s for s in work.code.statements(function) if s.call.arguments]
    return next((s for s in drawn if squeezed(work.code.cut(argument(s.call, "condition", 0))) in wanted), None)


_WHICH = "어떤 조건일 때인지 알려 주세요. '거래량이 평소의 3배를 넘으면'처럼요."


# ---- 새 조건을 그리고 알리기 ---------------------------------------------------------


def _redrawn(work: Work, wish: Wish) -> bool:
    """ "5배 넘을 때만 칠해 줘", "3배 말고 5배 넘을 때 칠해 줘": 이미 그런 조건으로 그리고 있으면 숫자만 바꾼다."""
    if not wish.only and not wish.gone or len(wish.conditions) != 1 or wish.before:
        return False
    ready = work.ready(wish.conditions)
    if len(ready) != 1:  # "현대차랑 삼성전자가 오를 때만": 종목마다 하나씩이라 고칠 조건이 하나가 아니다
        return False
    [condition] = ready
    for statement in work.code.statements(wish.kind):
        drawn = argument(statement.call, "condition", 0)
        same = drawn and work.same(condition, among=work.code.reached(drawn))
        if same is None:
            continue
        if statement.span.start <= same.span.start and same.span.end <= statement.span.end:
            renumber(work, same, condition, [same])
        elif same.span in {node.span for node in work.decides()}:  # 사는 조건도 함께 쓰는 식이면 그리는 줄만 따로 적는다
            return False
        else:
            renumber(work, same, condition)
        wish.gone = []
        if wish.color and wish.kind != "alert":  # 알림에는 색이 없다
            again = next(s for s in work.code.statements(wish.kind) if s.span.start == statement.span.start)
            work.code = work.code.with_drawing(again.call, "color", 9, wish.color)
        work.heed([condition])
        return True
    return False


def _condition(work: Work, wish: Wish) -> str:
    if not wish.conditions:
        raise Cannot(_WHICH)
    if wish.own == "both" and (work.code.buys() or own.drawn(work)):  # "조건이 맞고 거래량이 5배를 넘으면"
        raise Cannot(WITH_OWN)
    conditions, before = work.ready([_any(work, c) for c in wish.conditions]), work.ready(wish.before)
    names = work.names_in(before + conditions)

    def written(c: Condition) -> str:
        if c.subject is None and c.vague and (same := work.same(c)):  # "거래량이 급증한 구간"은 이미 쓴 거래량 조건을 따른다
            return work.code.cut(same)
        if c.subject:
            return work.term(c, names, None)
        return spell(c.code, _viewed(work) if "@" in c.code else "", work.minutes)

    terms = joined((written(c), c.joint) for c in conditions)
    if before and wish.window:
        terms.insert(0, f"within({' and '.join(joined((written(c), c.joint) for c in before))}, {wish.window.code})")
    work.heed([c for c in conditions if c.subject or not c.vague or not work.same(c)])
    return " and ".join(terms)


def _any(work: Work, condition: Condition) -> Condition:
    """여러 종목을 말했으면 하나라도 맞을 때 알리고 그린다. "둘 다 오르면"이라고 했을 때만 모두 맞아야 한다."""
    if condition.among or not condition.subject or condition.subject.kind != "stocks":
        return condition
    names = work.called(condition.subject)
    note = condition.note or f"{names} 가운데 하나라도 맞으면 되는 것으로 봤어요. 모두 맞아야 하면 ‘모두 …하면’이라고 말해 주세요."
    return replace(condition, among="any", note=note)


def _viewed(work: Work) -> str:
    """말하지 않았을 때 볼 종목의 이름: 사는 종목, 없으면 처음 정한 종목. 차트를 따라가는 코드면 빈 글자다."""
    if work.code.follows_chart:
        return ""
    single = [name for name, subject in work.code.stocks.items() if subject.kind == "stock"]
    bought = [name for name, subject in work.code.traded() if name in single]
    if not single:
        raise Cannot("어느 종목의 차트에 그릴지 알려 주세요.")
    return (bought or single)[0]


def _draw(work: Work, statement: str) -> None:
    work.code = work.code.framed(work.minutes).with_statement(statement, "chart")
