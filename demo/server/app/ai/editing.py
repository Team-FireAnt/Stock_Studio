"""있는 코드를 고친다: 숫자 바꾸기, 조건 빼기, 종목 바꾸기, 이름 바꾸기, 설명하기.

고칠 곳이 여럿이면 짐작하지 않고 어느 것인지 묻는다. 고르면 보낼 문장에는 카드의 문장이 따옴표로 들어 있어서, 그 문장만으로 다시 찾을 수 있다.
"""
from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal
from math import ceil

from ..alchemy.functions import quoted
from ..alchemy.korean import josa, listed, money
from ..alchemy.nodes import Action, Assign, Attribute, Call, ListOf, Literal, walk
from ..alchemy.trim import without_statements
from ..alchemy.words import CHARTS, COLOR_NAMES, COLORS, EXITS
from ..contracts import MICRO, Card, TextEdit
from .adding import add_conditions, barriers, renumber, widened
from .amounts import Amount, Clock, clock_at
from .buying import buy, drop, owner, resize
from .code import Code, argument, spell, squeezed, stock_call
from .conditions import opposite
from .phrasebook import BAND_BOTTOM, BAND_TOP, Line
from .pieces import Subject
from .selling import EXIT_NAMES, LIMIT_NAMES, exit_of, max_slip, set_exits, shifted, timed, told_shift, traded_by
from .spots import Spot, mentions, prefix, put, spots
from .wishes import LAST_BUY, Condition, Wish
from .work import ROLES, Ask, Cannot, NotYet, Work, bare, ending, spoken, spoken_code

_AVERAGED = ("sma", "ema", "rsi", "stdev", "highest", "lowest")  # 봉 수를 적는 함수
_NAMED = {"amount": "사는 양", "count": "종목 수", "max_slip": "최대 매수 가격", "window": "기다리는 시간",
          "alert text": "알림 문구", "mark text": "표시 글자", **EXIT_NAMES, **LIMIT_NAMES}
# 차트에서 빼 달라고 한 것의 종류 → 그것을 그리는 함수들. 칠한 것을 "표시"라고도 부른다
_DRAWN = {"drawing": ("plot", "hline", "mark", "highlight"), "hline": ("hline",), "plot": ("plot", "hline"),
          "mark": ("mark", "highlight"), "highlight": ("highlight", "mark"), "alert": ("alert",)}
_DRAWN_WORDS = re.compile("선|그래프|표시|화살표|마커|색|칠|하이라이트|알림|알람")
_WINDOW = re.compile(r'between_time\("(\d\d:\d\d)",\s*"(\d\d:\d\d)"\)')
_SECTIONS = {"when": "조건", "buy": "사기", "sell": "팔기", "guard": "한도", "chart": "차트", "signal": "신호"}


# ---- 값 바꾸기 ------------------------------------------------------------------


def change(work: Work, wish: Wish) -> None:
    wish = _paced(work, wish)
    if wish.old and not wish.target and wish.place in ("amount", *EXITS):  # "손절 1%를 3%로"는 손절이 1%인 종목의 말이다
        mine, was = _owned(work, wish), (abs(wish.old.value), wish.old.unit)
        meant = dict.fromkeys(owner(work, s) for s in mine if (abs(s.amount.value), s.amount.unit) == was)
        if meant and len(meant) < len({owner(work, s) for s in mine}):
            for one in meant:
                change(work, replace(wish, target=one, old=None))
            return
    match wish.place:
        case "amount" if wish.amount.unit == "배":
            _multiply(work, wish)
        case place if place in EXITS and wish.amount.unit == "배":
            _scale(work, wish)
        case place if wish.step and place in _NAMED:
            _shift(work, wish)
        case "stop_loss" | "take_profit" | "max_hold":
            mine = traded_by(work, wish.target) if wish.target else None
            set_exits(work, [(wish.place, _fitting(wish, "분" if wish.place == "max_hold" else "%"))], mine)
        case "amount":
            resize(work, Wish("buy", wish.said, target=wish.target, amount=_fitting(wish, "주", "원")))
        case "count":
            resize(work, Wish("buy", wish.said, count=int(wish.amount.value)))
        case "max_slip":
            max_slip(work, wish)
        case "interval":
            interval(work, wish)
        case "color":
            _recolor(work, wish)
        case "line":
            _redraw(work, wish)
        case "average":
            _change_average(work, wish)
        case "base":
            _change_base(work, wish)
        case "alert text" | "mark text":
            _reword(work, wish)
        case "condition" if wish.conditions:
            _replace_conditions(work, wish)
        case _:
            _renumber_spot(work, wish)


def _fitting(wish: Wish, *units: str) -> Amount:
    """이 자리에 맞는 단위의 값. "손절을 2로"처럼 단위를 안 붙였으면 첫 단위로 본다."""
    if wish.amount.unit in units:
        return wish.amount
    if wish.amount.unit == "":
        return Amount(wish.amount.value, units[0])
    raise Cannot(f"{josa(_NAMED[wish.place], '은/는')} {_EXAMPLES[units[0]]}처럼 말해 주세요.")


_EXAMPLES = {"%": "'2%'", "분": "'30분'", "주": "'10주'나 '50만 원'"}


def _multiply(work: Work, wish: Wish) -> None:
    """ "수량을 두 배로", "두 배 늘려 줘", "절반으로 줄여 줘", "절반 늘려 줘"."""
    found, times = _owned(work, wish), wish.amount.value
    if wish.step < 0 and times >= 1:
        raise Cannot("얼마로 줄일지 알려 주세요. '수량을 절반으로 줄여 줘'나 '수량을 5주로 바꿔 줘'처럼요.")
    if not found:
        raise Cannot(_nothing(wish) if work.code.buys() else "아직 사는 규칙이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    sizes = [s.amount.value * (1 + times if wish.step > 0 and times < 1 else times) for s in found]
    if any(n != int(n) or n < 1 for n in sizes):
        raise Cannot("사는 양을 정수로 맞출 수 없어요. '수량을 20주로 바꿔 줘'처럼 말해 주세요.")
    news = [Amount(Decimal(int(n)), s.unit) for n, s in zip(sizes, found)]
    if len(set(news)) == 1:
        resize(work, Wish("buy", target=wish.target, amount=news[0]))
    else:
        told = [f"{spoken(s.amount)}에서 {josa(spoken(new), '으로/로')}" for s, new in zip(found, news)]
        _rewrite(work, wish, found, news, told)


def _scale(work: Work, wish: Wish) -> None:
    """ "손절을 두 배로", "익절을 반으로 줄여 줘"."""
    found = _owned(work, wish)
    if not found:
        raise Cannot(_nothing(wish))
    news = [_scaled(wish, s.amount) for s in found]
    _rewrite(work, wish, found, news, [f"{spoken(s.amount)}에서 {josa(spoken(new), '으로/로')}" for s, new in zip(found, news)])


def _scaled(wish: Wish, now: Amount) -> Amount:
    """지금 값의 몇 배. "절반 늘려 줘"는 1.5배다."""
    times = wish.amount.value
    if wish.step < 0 and times >= 1:
        raise Cannot("얼마로 줄일지 알려 주세요. '손절을 1%로 바꿔 줘'처럼요.")
    new = now.value * (1 + times if wish.step > 0 and times < 1 else times)
    if new != round(new, 2 if now.unit == "%" else 0):
        raise Cannot(f"지금 값이 {josa(spoken(now), '이라서/라서')} 그렇게 바꾸면 딱 떨어지지 않아요. 새 값을 말해 주세요.")
    return replace(now, value=new)


def _owned(work: Work, wish: Wish) -> list[Spot]:
    """고칠 곳의 값들. 종목을 말했으면 그 종목의 것만."""
    mine = [subject for _, subject in traded_by(work, wish.target)] if wish.target else None
    return [s for s in spots(work.code) if s.place == wish.place and (mine is None or owner(work, s) in mine)]


def _shift(work: Work, wish: Wish) -> None:
    """ "수량을 3주 늘려 줘", "손절을 0.5% 올려 줘": 지금 값에서 그만큼 옮긴다."""
    if not work.code.buys():
        raise Cannot("아직 사는 규칙이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    found = _owned(work, wish)
    if not found:
        raise Cannot(_nothing(wish))
    by = replace(wish.amount, unit=wish.amount.unit or found[0].unit)
    if wish.place == "stop_loss" and _LEVEL.search(wish.said) and len({s.amount for s in found}) == 1:
        rates = [shifted(found[0].amount, by, step) for step in (-1, 1)]  # "손절가를 올려 줘"는 더 일찍 파는 것이다
        raise Ask("how", f"지금은 산 가격보다 {spoken(found[0].amount)} 내리면 팔아요. 어떻게 바꿀까요?",
                  [(f"{spoken(rate)} 내리면 팔기", f"손절을 {josa(spoken(rate), '으로/로')} 바꿔 줘") for rate in rates])
    news = [shifted(s.amount, by, wish.step) for s in found]
    _rewrite(work, wish, found, news, [told_shift(s.amount, by, wish.step, new) for s, new in zip(found, news)])


def _rewrite(work: Work, wish: Wish, found: list[Spot], news: list[Amount], told: list[str]) -> None:
    """값마다 따로 정한 새 값으로 바꾼다. told 는 "10주에서 3주 늘려 13주로" 같은 말이다."""
    name, owners = _NAMED[wish.place], [owner(work, s) for s in found]
    each = [f"{work.called(of)} {how}" if of else how for of, how in zip(owners, told)]
    work.code = work.code.edited(TextEdit(s.span.start, s.span.end, new.code) for s, new in zip(found, news))
    if len(set(told)) == 1:
        work.said.append(f"{_whose(work, wish.target)}{josa(name, '을/를')} {told[0]} 바꿨어요.")
    else:
        work.said.append(f"{josa(name, '을/를')} 바꿨어요: {', '.join(each)}.")


def _whose(work: Work, target: Subject | None) -> str:
    """ "기아 익절 규칙"의 "기아 ". 종목을 말하지 않았으면 빈 글자."""
    return f"{', '.join(work.called(s) for _, s in traded_by(work, target))} " if target else ""


_LEVEL = re.compile(r"손절\s?(?:가|선|라인)")  # 비율이 아니라 파는 가격을 부르는 말


def _renumber_spot(work: Work, wish: Wish) -> None:
    """코드 속의 숫자 하나를 바꾼다."""
    if wish.amount.unit == "배" and wish.amount.value < 1 and not (wish.place or wish.old or wish.line or wish.text):
        raise Cannot("무엇을 절반으로 할지 알려 주세요. '수량을 절반으로 줄여 줘'처럼요.")
    if wish.step and wish.old and wish.old.value < 0 and re.search("올[려리]|높[여이]|내[려리]|낮[춰추]", wish.said):
        wish = replace(wish, step=-wish.step)  # "-3%에서 1% 더 내려 줘"는 -4%다
    found = [s for s in spots(work.code) if _fits(work, s, wish)]
    if not found:
        raise Cannot(_nothing(wish))
    if wish.text:  # 보기에서 카드 하나를 골랐어도, 같은 식을 쓰는 다른 줄은 함께 바꾼다
        same = {_expression(work, s) for s in found}
        found = [s for s in spots(work.code) if _expression(work, s) in same]
    groups = _alike(work, found)
    if wish.step and wish.amount.unit == groups[0][0].unit == "배":  # "거래량 기준을 두 배 올려 줘"가 3배에 2배를 더하라는 말인지, 3배의 두 배인지
        _ask_times(work, wish, [group[0] for group in groups])
    if len(groups) > 1:  # 이미 그 값이거나 그 값을 쓸 수 없는 곳은 고를 것이 아니다
        groups = [group for group in groups if _possible(work, wish, group[0])] or groups
    if len(groups) > 1:
        which = josa(spoken(wish.old) if wish.old else "값", "을/를")
        how = f"{spoken(wish.amount)} {'늘릴까요' if wish.step > 0 else '줄일까요'}" if wish.step else (
            f"{josa(spoken(wish.amount), '으로/로')} 바꿀까요")
        raise Ask("which", f"어느 {which} {how}?",
                  [(_told(work, spot), _message(work, spot, _new_amount(work, wish, spot))) for spot, *_ in groups])
    chosen = groups[0]
    old, new = chosen[0].amount, _new_amount(work, wish, chosen[0])
    if old == new:
        work.said.append(f"이미 {josa(spoken(new), '이에요/예요')}.")
        return
    flips = chosen[0].sign == ">" and new.value < 0 <= old.value or chosen[0].sign == "<" and old.value < 0 <= new.value
    if chosen[0].unit == "%" and flips:
        _ask_side(work, chosen[0], new)
    was = work.code
    work.code = put(work.code, chosen, new)
    told = [text for text in work.added(was, *_SECTIONS) if not text.startswith("위 조건")]
    where = f": {listed(told, 3, '곳')}" if told else ""
    how = f"{josa(spoken(old), '을/를')} {josa(spoken(new), '으로/로')}"
    if wish.step:
        how = told_shift(old, wish.amount, wish.step, new)
    work.said.append(f"{how} 바꿨어요{where}.")


def _ask_times(work: Work, wish: Wish, found: list[Spot]) -> None:
    """ "두 배 올려 줘"에 맞는 새 값들을 보기로 묻는다."""
    if len(found) > 1:
        raise Cannot("몇 배를 몇 배로 바꿀지 알려 주세요. '3배를 5배로 바꿔 줘'처럼요.")
    now, by = found[0].amount, wish.amount.value
    news = [now.value + wish.step * by, now.value * by if wish.step > 0 else now.value / by if by else now.value]
    news = [n for n in dict.fromkeys(news) if n > 0 and n != now.value and n == round(n, 2)]
    raise Ask("how", f"지금은 {spoken(now)}예요. 몇 배로 바꿀까요?",
              [(f"{spoken(Amount(n, '배'))}로 바꾸기", _message(work, found[0], Amount(n, "배"))) for n in sorted(news)])


def _ask_side(work: Work, spot: Spot, new: Amount) -> None:
    """ "1% 이상 오를 때"의 1%를 -2%로 바꾸라는 말이 "2% 이상 떨어질 때"인지 "-2%보다 높을 때"인지 묻는다."""
    found, down = _MOVED.fullmatch("".join(spot.topic.split())), new.value < 0
    if not found:
        raise Cannot(f"{josa(spoken(new), '으로/로')} 바꾸면 오르고 내리는 쪽이 반대가 돼요. '2% 이상 떨어지면 팔아 줘'처럼 조건으로 말해 주세요.")
    who = work.called(Subject("index", found[1])) if found[1] in ("kospi", "kosdaq") else (
        work.called(work.code.stocks[found[1]]) if found[1] in work.code.stocks else "")
    size, now = spoken(replace(new, value=abs(new.value))), _told(work, spot)
    turned = f"{size} 이상 {'떨어질' if down else '오를'} 때"
    above = f"등락률이 {spoken(new)} {'이상' if down else '이하'}일 때"
    raise Ask("how", f"지금 조건은 “{now}”{ending(now, '이에요/예요')}. {josa(spoken(new), '은/는')} 어느 쪽인가요?", [
        (turned, f"{josa(who, '이/가') + ' ' if who else ''}{turned}로 바꿔 줘"),
        (above, f"{who + ' ' if who else ''}{above}로 바꿔 줘")])


_MOVED = re.compile(r"(?:([^\W\d]\w*)\.)?change_from_prev_close_pct")


def _new_amount(work: Work, wish: Wish, spot: Spot) -> Amount:
    """이 자리에 새로 적을 값. 부호를 말하지 않았으면 "3% 이상 떨어지면"의 -3%를 "5%로" 바꾼 값은 -5%다."""
    amount, now = _as_unit(work, wish.amount, spot.unit) or wish.amount, spot.amount  # 10주를 100만 원어치로도 바꾼다
    falls = spot.minus is not None or spot.sign == "<" and spot.unit == "%" and now.value == 0
    if spot.unit == "배" and amount.value == Decimal("0.5") and re.search("절반|반으로", wish.said):
        return replace(now, value=now.value / 2)  # "거래량 기준을 반으로"는 0.5배가 아니라 지금의 절반이다
    if (wish.amount.unit, spot.unit) == ("배", "%"):  # "등락률 조건을 두 배로"
        return _scaled(wish, now)
    if wish.step:
        amount = shifted(replace(now, value=abs(now.value)), amount, wish.step)
    elif spot.place in EXITS:  # "손절을 -2%로"
        return replace(amount, value=abs(amount.value))
    return replace(amount, value=-amount.value) if falls and not amount.signed else amount


def _possible(work: Work, wish: Wish, spot: Spot) -> bool:
    """이 자리를 말한 값으로 바꿀 수 있고, 바꾸면 달라지는지."""
    try:
        new = _new_amount(work, wish, spot)
    except Cannot:
        return False
    whole = new.unit in ("%", "배", "") or new.value == int(new.value)  # 1.5분이나 2.5주는 없다
    return whole and new != spot.amount


def _fits(work: Work, spot: Spot, wish: Wish) -> bool:
    """바꾸려는 숫자일 수 있는 자리인지."""
    if wish.place in CHARTS:  # "알림도 70 말고 75에서 울리게"
        seen = [argument(s.call, "condition", 0) for s in work.code.statements(wish.place)]
        if spot.holder not in work.code.reached(*(node for node in seen if node)):
            return False
    elif wish.place and wish.place not in ("condition", "entry") and spot.place != wish.place:
        return False
    if wish.place in ("condition", "entry") and spot.place not in ("condition", "bars", "window"):
        return False
    if wish.line and not (spot.place == (wish.place or "condition") and _measures(spot.topic, wish.line)):
        return False
    if wish.subject and not work.about(work.code.cut(spot.holder), wish.subject) and not (
            wish.old and owner(work, spot) == work.real(wish.subject)):  # "기아 3%를 5%로"는 기아의 익절일 수도 있다
        return False
    if wish.text and bare(_told(work, spot)) != bare(wish.text):
        return False
    scaled = wish.line is not None and (wish.amount.unit, spot.unit) == ("배", "%")
    if not scaled and not _as_unit(work, wish.amount, spot.unit) and not (spot.place == "amount" and wish.amount.unit in ("주", "원")):
        return False
    return not wish.old or _agrees(spot, _as_unit(work, wish.old, spot.unit))


def _measures(text: str, line: Line) -> bool:
    """이 식이 line 을 재는지. "거래대금"은 "오늘 거래대금"을 부르는 말이기도 하다."""
    daily = line.code in ("@volume", "@traded_value")
    return mentions(text, line.code) or daily and mentions(text, line.code.replace("@", "@day_"))


def _agrees(spot: Spot, old: Amount | None) -> bool:
    """말한 옛 값이 이 자리의 값인지. "3% 이상 떨어지면"의 -3%를 "3%"라고도 부른다."""
    if old is None:
        return False
    return spot.amount == old if old.signed and spot.place not in EXITS else abs(spot.amount.value) == abs(old.value)


def _as_unit(work: Work, amount: Amount, unit: str) -> Amount | None:
    """이 자리의 단위로 바꾼 값. "20분"은 1분봉에서 20봉이고, 단위 없는 숫자는 그 자리의 단위로 본다. 맞지 않으면 None."""
    if amount.unit in (unit, ""):
        return replace(amount, unit=unit)
    if (amount.unit, unit) == ("분", "봉"):
        return Amount(Decimal(ceil(amount.value / work.minutes)), unit)
    return None


def _alike(work: Work, found: list[Spot]) -> list[list[Spot]]:
    """같은 식에 든 것끼리 묶는다. 거래량 조건과 그 구간을 칠하는 줄은 숫자를 함께 바꿔야 어긋나지 않는다."""
    groups: dict[str, list[Spot]] = {}
    for spot in found:
        groups.setdefault(_expression(work, spot), []).append(spot)
    return list(groups.values())


def _expression(work: Work, spot: Spot) -> str:
    """이 숫자가 든 식. 띄어쓰기는 보지 않는다."""
    return squeezed(work.code.cut(spot.holder)) + spot.place


def _told(work: Work, spot: Spot) -> str:
    """이 숫자가 든 카드의 문장."""
    if spot.place == "interval":  # 담은 것이 코드 전체라서 그대로 보여 줄 수 없다
        return f"{spoken(spot.amount)}봉"
    span, cards = spot.span, [(card, text) for card, text in work.cards() if card.section != "stocks"]
    around = [(card.span.end - card.span.start, text) for card, text in cards
              if card.span.start <= span.start and span.end <= card.span.end]
    if around:
        return min(around)[1]
    made = [n for n in walk(work.code.module) if isinstance(n, Assign)]  # 이름을 붙여 둔 식이면 그 이름을 쓴 카드다
    names = [n.name for n in made if n.span.start <= span.start and span.end <= n.span.end]
    while more := [n.name for n in made if n.name not in names and any(_uses(work.code.cut(n.value), name) for name in names)]:
        names += more
    using = [(card.section == "chart", len(text), text) for card, text in cards
             if any(_uses(work.code.source.cut(card.span), name) for name in names)]
    return min(using)[2] if using else work.code.cut(spot.holder)


def _uses(text: str, name: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", text) is not None


def _message(work: Work, spot: Spot, amount: Amount) -> str:
    return f"“{bare(_told(work, spot))}”의 {josa(spoken(spot.amount), '을/를')} {josa(spoken(amount), '으로/로')} 바꿔 줘"


def _nothing(wish: Wish) -> str:
    if wish.old:
        return f"코드에 {josa(spoken(wish.old), '이/가')} 없어서 바꾸지 못했어요."
    if wish.line:
        return f"코드에 {wish.line.name} 조건이 없어서 바꾸지 못했어요."
    if wish.place == "window":
        return ("조건이 맞은 지 얼마나 지났는지는 지금 코드가 보지 않아요. '하이닉스가 3% 오르면 10분 안에 한미반도체가 1% 오를 때 사 줘'처럼 "
                "기다리는 시간을 넣어 말해 주세요.")
    if wish.place in _NAMED:
        return f"코드에 {josa(_NAMED[wish.place], '을/를')} 정한 곳이 없어요."
    return "어느 값을 바꿀지 찾지 못했어요. '손절을 2%로 바꿔 줘'처럼 말해 주세요."


def _replace_conditions(work: Work, wish: Wish) -> None:
    """ "SK하이닉스가 5% 오를 때로 바꿔 줘": 모양이 같은 조건의 숫자를 바꾼다. "떨어질 때로"처럼 방향이 바뀌기도 한다."""
    before, told = work.code, len(work.said)
    for condition in work.ready(wish.before + wish.conditions):
        if condition.is_time and work.code.buys():
            condition = _sided(work, condition)
        same = work.same(condition, buying=True) or work.same(condition) or work.alike(condition)
        if same is None and condition.is_time and work.code.buys():  # 시간대를 정하지 않은 전략에 "매수 끝은 2시로"
            add_conditions(work, Wish("buy", wish.said, [condition]))
            continue
        if same is None:
            raise Cannot("바꿀 조건을 찾지 못했어요. 새 조건이면 '…할 때만 사 줘'라고 말하고, 뺄 조건은 '거래량 조건은 빼 줘'처럼 말해 주세요."
                         if work.code.buys() else "아직 사는 규칙이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
        was = work.code
        renumber(work, same, condition)
        if work.code is not was:
            work.heed([condition])
    if work.code is not before:  # "떨어질 때를 오를 때로"의 앞은 지금 있는 조건을 부른 말이다
        work.said[told:] = [text for text in work.said[told:] if not text.startswith("이 조건은 이미 있어요")]


def _sided(work: Work, condition: Condition) -> Condition:
    """시간대의 한쪽만 말한 조건. "11시 말고 1시로"의 1시는 11시를 적은 쪽이고, "10시로 바꿔 줘"라고만 하면 어느 쪽인지 묻는다."""
    if condition.unsaid or not condition.replaces and not condition.one_bar:
        return condition
    clock = clock_at(condition.code.split('"')[1], 0)[0]
    aim, sells = josa(clock.spoken, "으로/로"), timed(work)
    if not condition.replaces:
        raise Ask("how", f"{josa(clock.spoken, '을/를')} 어디에 쓸까요?", [
            (f"{clock.spoken}부터 사기", f"매수 시작을 {aim} 바꿔 줘"), (f"{clock.spoken}까지만 사기", f"매수 끝을 {aim} 바꿔 줘"),
            *([(f"{clock.spoken}부터 팔기", f"파는 시간을 {aim} 바꿔 줘")] if sells else [])])
    old = clock_at(condition.replaces, 0)[0]
    windows = [found.groups() for node in work.decides() if (found := _WINDOW.fullmatch(work.code.cut(node)))]
    if any(start == old.code for start, _ in windows):
        return replace(condition, code=f'between_time("{clock.code}", "{LAST_BUY}")', unsaid="end")
    if any(end in (old.code, Clock(old.minute - 1).code) for _, end in windows):
        return replace(condition, code=f'between_time("09:00", "{clock.code}")', unsaid="start")
    raise Cannot(f"사는 시간에 {josa(old.spoken, '이/가')} 없어서 바꾸지 못했어요. '매수 시작을 {aim} 바꿔 줘'처럼 말해 주세요.")


def _drawing(work: Work, line: Line, sized: bool) -> list[Action]:
    """이 값을 그린 줄들. "20봉 평균"을 그린 줄이 있으면 그것이고, 없으면 그 값을 보는 표시나 칠이다."""
    drawn = [(s, _spelled_out(work, work.code.cut(s.call.arguments[0].value))) for s in work.code.statements(*CHARTS) if s.call.arguments]
    spelled = [(s, squeezed(text), squeezed(spell(line.code, prefix(text), work.minutes))) for s, text in drawn]
    exact = [s for s, text, told in spelled if text == told]
    near = [s for s, text, told in spelled if told in text] if sized else [s for s, text in drawn if _measures(text, line)]
    return exact or near


def _is_band(work: Work, code: str) -> bool:
    """볼린저밴드를 그린 줄인지. 가운데 선은 그 이름이 붙은 것만이다. 따로 그린 20봉 평균은 밴드가 아니다."""
    spelled = squeezed(_spelled_out(work, code))
    return "볼린저" in code or any(squeezed(spell(line.code, prefix(code), work.minutes)) in spelled for line in (BAND_TOP, BAND_BOTTOM))


def _recolor(work: Work, wish: Wish) -> None:
    if not wish.color:  # "색을 두 배로"
        raise Cannot("무슨 색으로 바꿀지 알려 주세요. '빨간색으로 바꿔 줘'처럼 말하면 돼요.")
    band = wish.every and wish.line is not None  # "볼린저밴드 파란색으로"
    if band:
        drawings = [s for s in work.code.statements("plot") if _is_band(work, work.code.cut(s.call))]
    else:
        drawings = _drawing(work, wish.line, _sized(wish)) if wish.line else work.code.statements(*CHARTS)
    if not drawings and wish.line:
        raise Cannot(f"차트에 {josa('볼린저밴드' if band else wish.line.name, '을/를')} 그린 줄이 없어요.")
    values = [a.value for s in drawings for a in s.call.arguments]
    colors = [node for node in values if work.code.cut(node) in COLORS]
    old, new = COLOR_NAMES.get(wish.old_color, ""), josa(COLOR_NAMES[wish.color], "으로/로")
    if wish.old_color:
        colors = [node for node in colors if work.code.cut(node) == wish.old_color]
    if not colors:
        raise Cannot(f"{josa(old, '으로/로')} 그린 줄이 없어요." if old else "색을 정한 줄이 없어요. 무엇을 칠할지 먼저 알려 주세요.")
    drawn = list(dict.fromkeys(COLOR_NAMES[work.code.cut(node)] for node in colors))
    if len(drawn) > 1 and not band:
        raise Ask("which", f"어느 색을 {new} 바꿀까요?", [(name, f"{josa(name, '을/를')} {new} 바꿔 줘") for name in drawn])
    if drawn == [COLOR_NAMES[wish.color]]:
        work.said.append(f"이미 {josa(drawn[0], '이에요/예요')}.")
        return
    work.code = work.code.edited([TextEdit(node.span.start, node.span.end, wish.color) for node in colors])
    whose = "볼린저밴드의 " if band else f"{wish.line.name}의 " if wish.line else ""
    work.said.append(f"{whose}{josa(old or '색', '을/를')} {new} 바꿨어요.")


def _change_average(work: Work, wish: Wish) -> None:
    """ "이평 말고 지수이평으로": 가격의 이동평균을 모두 다른 종류로 바꾼다. 거래량의 평균은 그대로다."""
    names = {"sma": "이동평균", "ema": "지수이동평균"}
    [old] = names.keys() - {wish.text}
    calls = [n for n in walk(work.code.module) if isinstance(n, Call) and n.function == old and "close" in work.code.cut(n)]
    if not calls:
        raise Cannot(f"지금 코드에는 가격의 {josa(names[old], '이/가')} 없어요.")
    work.code = work.code.edited(TextEdit(n.span.start, n.span.start + len(old), wish.text) for n in calls)
    work.said.append(f"{josa(names[old], '을/를')} 모두 {josa(names[wish.text], '으로/로')} 바꿨어요. 봉 수는 그대로예요.")


def _change_base(work: Work, wish: Wish) -> None:
    """사는 조건에서 움직인 폭을 재는 기준을 바꾼다: "시가 말고 전일 종가 기준으로"의 새 기준은 wish.text 에 있다."""
    texts = {work.code.cut(node) for node in work.decides()}
    if wish.text == "day_open":
        found = {m[0]: f"({m[1]}close - {m[1]}day_open) / {m[1]}day_open" for text in texts for m in _FROM_BEFORE.finditer(text)}
        old, new = "전날 종가", "오늘 시가"
    else:
        found = {m[0]: f"{m[1]}change_from_prev_close_pct" for text in texts for m in _FROM_OPEN.finditer(text)}
        old, new = "오늘 시가", "전날 종가"
    if not found:
        raise Cannot(f"사는 조건에 {josa(old, '과/와')} 견주는 것이 없어서 바꾸지 못했어요.")
    was = work.code
    for text, spelled in found.items():
        work.code = work.code.respelled(text, spelled)
    work.said.append(f"{josa(old, '이/가')} 아니라 {josa(new, '과/와')} 견주도록 바꿨어요: {', '.join(work.added(was, 'when'))}.")


_FROM_OPEN = re.compile(r"\(((?:[^\W\d]\w*\.)?)close - \1day_open\) / \1day_open")
_FROM_BEFORE = re.compile(r"(?<![\w.])((?:(?!kospi|kosdaq)[^\W\d]\w*\.)?)change_from_prev_close_pct")


def _reword(work: Work, wish: Wish) -> None:
    """알림이나 표시에 적은 말을 바꾼다. "표시 글자 “위로” 말고 “돌파”로"의 “위로”는 wish.which 에 있다."""
    kind = wish.place.split()[0]
    called, name = "알림" if kind == "alert" else "표시", _NAMED[wish.place]
    calls = [s.call for s in work.code.statements(kind)]
    told = [str(text.value) if isinstance(text := argument(call, "text", 1), Literal) else "" for call in calls]
    if wish.which:
        calls = [call for call, text in zip(calls, told) if bare(text) == bare(wish.which)]
    if not calls:
        what = f"“{wish.which}”{ending(wish.which, '이라고/라고')} 적은 {called}" if wish.which else called
        raise Cannot(f"지금 코드에는 {josa(what, '이/가')} 없어요.")
    if len(calls) > 1:
        new = f"“{wish.text}”{ending(wish.text, '으로/로')}"
        raise Ask("which", f"어느 {called}에 적은 말을 바꿀까요?",
                  [(text, f"{name} “{bare(text)}” 말고 {new} 바꿔 줘") for text in dict.fromkeys(told) if text])
    work.code = work.code.with_drawing(calls[0], "text", 1, quoted(wish.text))
    work.said.append(f"{josa(name, '을/를')} “{wish.text}”{ending(wish.text, '으로/로')} 바꿨어요.")


def _redraw(work: Work, wish: Wish) -> None:
    """ "20봉 평균을 60봉 평균으로": 같은 값을 쓴 곳을 모두 바꾼다. 선에 붙인 이름도 따라간다."""
    old, new = wish.old_line, wish.line
    calls = [work.code.cut(n) for n in walk(work.code.module) if isinstance(n, Call)]
    texts = {text for text in calls if squeezed(text) == squeezed(spell(old.code, prefix(text), work.minutes))}
    if texts:
        for text in texts:
            work.code = work.code.respelled(text, spell(new.code, prefix(text), work.minutes))
        work.code = work.code.respelled(quoted(old.name), quoted(new.name))
    elif found := [s for s in spots(work.code) if s.place == "bars" and _bars(s.topic) == _bars(old.code)]:
        work.code = put(work.code, found, Amount(Decimal(_bars(new.code)[1]), "봉"))  # "20봉 평균"이 거래량의 평균이었다
    else:
        raise Cannot(f"코드에 {josa(old.name, '이/가')} 없어서 바꾸지 못했어요.")
    work.said.append(f"{josa(old.name, '을/를')} {josa(new.name, '으로/로')} 바꿨어요.")


def _paced(work: Work, wish: Wish) -> Wish:
    """ "짧은 평균", "긴 평균"이 코드의 어느 평균인지 찾는다. 가격의 평균 가운데 봉 수가 가장 적은 것이나 가장 많은 것이다."""
    line = wish.old_line or wish.line
    if not wish.pace or not line:
        return wish
    kind, was = _bars(line.code)
    calls = [work.code.cut(n) for n in walk(work.code.module) if isinstance(n, Call) and n.function == kind]
    used = sorted({int(bars) for call in calls if "close" in call and (bars := _bars(call)[1])})
    if len(used) < 2:
        raise Cannot("지금 코드에는 짧은 평균과 긴 평균이 함께 있지 않아요. '20봉 평균'처럼 봉 수로 말해 주세요.")
    now = str(used[0] if wish.pace == "short" else used[-1])
    line = replace(line, code=line.code.replace(was, now), name=line.name.replace(was, now))
    return replace(wish, exact=True, **({"old_line": line} if wish.old_line else {"line": line}))


def _bars(call: str) -> tuple[str, str]:
    """`sma(leader.volume[1], 20)` 에서 (sma, 20)."""
    return call.split("(")[0], re.sub(r"\D", "", call.rsplit(",")[-1])


# ---- 빼기 ---------------------------------------------------------------------


def remove(work: Work, wish: Wish) -> None:
    if wish.place not in _DRAWN:
        wish = _paced(work, wish)
    if wish.place in LIMIT_NAMES:
        _remove_guard(work, wish.place)
    elif wish.place in EXIT_NAMES:
        _remove_exit(work, wish)
    elif wish.place in ("max_slip", "window", "interval", "amount", "count", "name", "alert text", "mark text"):
        raise Cannot(f"{josa(_NAMED.get(wish.place, '이 값'), '은/는')} 뺄 수 없고, 다른 값으로 바꿀 수 있어요.")
    elif wish.place == "stock":
        _remove_stock(work, wish)
    elif wish.place == "sell":
        _remove_sell(work, wish)
    elif wish.place == "band":
        _remove_band(work)
    elif wish.place == "entry":
        raise Cannot("사는 조건을 모두 빼면 언제 살지가 남지 않아요. '거래량 조건은 빼 줘'처럼 하나씩 말해 주세요.")
    else:
        _remove_cards(work, wish)


def _remove_stock(work: Work, wish: Wish) -> None:
    """ "현대차는 빼 줘", "현대차는 사지 마"."""
    traded, subject = [subject for _, subject in work.code.traded()], work.real(wish.subject)
    called, about = work.called(subject), replace(wish, place="condition")
    gone = [s for s in traded if s == subject or subject.kind == "stocks" and s.key in subject.key]
    if gone and len(gone) < len(traded):
        drop(work, gone)
    elif all(_leave_group(work, Subject("stock", key)) for key in (subject.key if subject.kind == "stocks" else [subject.key])):
        return
    elif gone:
        example = "한미반도체" if gone[0].key == "000660" else "SK하이닉스"
        other = f"'{work.called(gone[0])} 말고 {example}로 바꿔 줘'처럼 다른 종목으로 바꿀 수는 있어요."
        raise Cannot(f"사는 종목이 {called}뿐이라서 뺄 수 없어요." + ("" if gone[0].is_group else f" {other}"))
    elif "빼" in wish.said and any(_means(work, card, text, about) for card, text in work.cards()):
        _remove_cards(work, about)  # 조건을 보기만 하는 종목이다
    elif any(s.kind == "stocks" and s.key == (subject.key,) for s in traded):
        raise Cannot(f"사는 종목이 {called}뿐이라서 뺄 수 없어요.")
    elif any(s.is_group and (s.kind != "stocks" or subject.key in s.key) for s in traded) and not subject.is_group:
        raise Cannot(f"묶음에서 골라 사는 전략이라서 {called}만 빼지는 못해요.")
    else:
        raise Cannot(f"이 전략은 {josa(called, '을/를')} 사지 않아서 바꿀 것이 없어요.")


def _leave_group(work: Work, stock: Subject) -> bool:
    """손으로 적은 묶음에서 종목 하나를 뺀다. 그런 묶음에 든 종목이 아니면 하지 않는다."""
    traded = [subject for _, subject in work.code.traded()]
    lists = [n for n in walk(work.code.module) if isinstance(n, ListOf) and work.code.subject(n) in traded]
    at = [(n.items, i) for n in lists for i, item in enumerate(n.items) if work.code.subject(item) == stock]
    if len(at) != 1 or len(at[0][0]) < 2:
        return False
    [(items, i)] = at
    start, end = (items[i].span.start, items[i + 1].span.start) if i + 1 < len(items) else (items[i - 1].span.end, items[i].span.end)
    work.code = work.code.edited([TextEdit(start, end, "")])
    work.said.append(f"사는 묶음에서 {josa(work.called(stock), '을/를')} 뺐어요.")
    return True


def _remove_guard(work: Work, place: str) -> None:
    name = LIMIT_NAMES[place]
    rest = f"거래 헌법의 {name}({money(getattr(work.env.limits, place) * MICRO)})는 그대로예요. 헌법은 내 투자에서 직접 바꿔 주세요."
    found = work.code.guard(place)
    if not found:
        raise Cannot(f"이 전략에 따로 건 {josa(name, '은/는')} 없어요. {rest}")
    work.code = work.code.edited(without_statements(work.code.source, [found.span]))
    work.said.append(f"이 전략에 건 {name} 한 줄을 뺐어요. {rest}")


def _remove_exit(work: Work, wish: Wish) -> None:
    kind, found = wish.place, work.code.statements(wish.place)
    if wish.target:
        mine = [subject for _, subject in traded_by(work, wish.target)]
        found = [s for s in found if work.code.subject(argument(s.call, "stock", 0)) in mine]
    called = _whose(work, wish.target) + EXIT_NAMES[kind]
    if not found:
        raise Cannot(f"지금 코드에는 {josa(called, '이/가')} 없어요.")
    if kind == "stop_loss":
        raise Cannot("손절이 없는 전략은 켤 수 없어서 빼지 않았어요. 대신 '손절을 3%로 바꿔 줘'처럼 숫자를 바꿀 수 있어요.")
    work.code = work.code.edited(without_statements(work.code.source, [s.span for s in found]))
    work.said.append(f"{called} 규칙을 뺐어요.")


def _remove_sell(work: Work, wish: Wish) -> None:
    """ "60봉 평균이 깨지면 파는 거 없애 줘"."""
    [condition] = work.ready(wish.conditions)[:1]
    if exit := exit_of(condition):  # "3% 오르면 파는 거 빼 줘"
        _remove_exit(work, Wish("remove", wish.said, place=exit[0], target=wish.subject))
        return
    found = _sells(work, condition)
    if not found:
        raise Cannot("지금 코드에는 그럴 때 파는 규칙이 없어요.")
    if len(found) > 1 and not wish.every:
        raise Cannot("그럴 때 파는 규칙이 여러 개예요. '기아가 60봉 평균 아래로 내려가면 파는 규칙은 빼 줘'처럼 종목까지 말해 주세요.")
    work.code = work.code.without(edit for card, _ in found for edit in card.remove)
    work.said.append(f"파는 규칙을 뺐어요: {', '.join(dict.fromkeys(text for _, text in found))}.")


def _sells(work: Work, condition: Condition) -> list[tuple[Card, str]]:
    """이 조건으로 파는 규칙마다 (파는 문장의 카드, 조건의 문장). 카드의 지우는 편집은 if 까지 지운다."""
    cards, out = [(card, text) for card, text in work.cards() if card.section == "sell"], []
    for sale in work.code.statements("sell"):
        spans = [n.span for n in work.around(sale)]
        when = [text for card, text in cards if any(s.start <= card.span.start and card.span.end <= s.end for s in spans)
                and _names(work, card, condition)]
        rule = next((card for card, _ in cards if card.span.start == sale.span.start), None)
        if when and rule and rule.remove:
            out.append((rule, when[0]))
    return out


def _names(work: Work, card: Card, condition: Condition) -> bool:
    """말한 조건이 이 카드의 것인지. 숫자까지 말했으면 숫자도 같아야 한다."""
    code = _spelled_out(work, work.code.source.cut(card.span))
    if not mentions(code, condition.code) or condition.subject and not work.about(code, condition.subject):
        return False
    told, written = (set(_NUMBERS.findall(text)) for text in (spell(condition.code, "", work.minutes), code))
    return bool(condition.vague or condition.note or condition.is_time) or told <= written


_NUMBERS = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")


def give_up(work: Work, wish: Wish, before: Code) -> None:
    """ "A일 때 말고 B일 때"의 A를 뺀다. B를 적으면서 이미 A를 고쳐 썼으면 할 일이 없다. before 는 B를 적기 전의 코드다."""
    then = replace(work, code=before)
    if wish.place == "sell":
        [condition] = then.ready(wish.conditions)[:1]
        kind = exit_of(condition)
        if kind and len(before.statements(kind[0])) != len(work.code.statements(kind[0])) or not kind and not _sells(then, condition):
            return  # 없던 규칙이거나, 같은 규칙의 값을 바꾼 것이다
        _remove_sell(work, wish)
        return
    meant = _texts(_meant(then, wish))
    if not meant and before.buys():
        what = wish.conditions[0].said if wish.conditions else wish.line.name if wish.line else work.called(work.real(wish.subject))
        raise Cannot(f"지금 코드에는 “{bare(what)}” 조건이 없어서 바꾸지 못했어요.")
    if len(meant) > 1:
        raise Cannot("‘말고’ 앞에서 말한 조건이 코드에 여러 개라서 바꾸지 못했어요. 뺄 조건을 먼저 '거래량 조건은 빼 줘'처럼 말해 주세요.")
    if left := [(card, text) for card, text in _meant(work, wish) if text in meant]:
        _take_out(work, left)
        work.said.append(f"{'한 줄을' if len(left) == 1 else f'{len(left)}줄을'} 뺐어요: {', '.join(_texts(left))}.")


def _meant(work: Work, wish: Wish) -> list[tuple[Card, str]]:
    """이 말이 가리키는 카드들. 사는 규칙에도 차트에도 있는 조건이면 사는 규칙의 것이다."""
    matches = [(card, text) for card, text in work.cards() if _means(work, card, text, wish)
               and (not wish.conditions or _names(work, card, wish.conditions[0]))]
    rules = [m for m in matches if m[0].section != "chart"]
    return rules if rules and wish.place == "condition" else matches


def _remove_cards(work: Work, wish: Wish) -> None:
    """말한 조건이 든 카드를 찾아 뺀다. 카드마다 컴파일러가 정해 둔 지우는 편집을 그대로 쓴다."""
    matches = [(card, text) for card, text in work.cards() if _means(work, card, text, wish)]
    if wish.place in _DRAWN:  # 선에 붙인 이름으로 말했으면 그 선이다
        asked = _DRAWN_WORDS.split(wish.said)[0].strip()
        labels = [(_label(work, card), (card, text)) for card, text in work.cards() if _is_drawn(work, card, wish)]
        named = [(label, match) for label, match in labels if label and (label in wish.said or asked and asked in label)]
        if not named and wish.pace:  # "긴 평균선"이라는 이름이 없으면 봉 수로 찾는다
            wish = _paced(work, wish)
            matches = [(card, text) for card, text in work.cards() if _means(work, card, text, wish)]
        matches = [match for _, match in named] or matches
        work.labels += [label for label, _ in named]
    if wish.place == "mark" and not matches and not wish.line:  # "표시 다 빼 줘"인데 선만 있으면 선을 말한 것이다
        wish = replace(wish, place="drawing")
        matches = [(card, text) for card, text in work.cards() if _means(work, card, text, wish)]
    if wish.place in _DRAWN and not matches:  # "최고가 선 빼 줘"인데 그런 선이 없으면, 조건을 말한 것인지 묻는다
        meant = Wish("remove", wish.said, place="condition", line=wish.line, subject=wish.subject)
        others = [(card, text) for card, text in work.cards() if card.section != "chart"]
        texts = dict.fromkeys(text for card, text in others if _means(work, card, text, meant))
        if texts:
            raise Ask("how", "차트에는 그런 것이 없어요. 이 조건을 뺄까요?", [(text, f"“{bare(text)}” 조건을 빼 줘") for text in texts])
    rules = [m for m in matches if m[0].section != "chart"]
    found = rules if rules and wish.place == "condition" else matches
    if wish.exact and wish.line:  # "60분선 조건"은 20분선 조건이 아니다
        exact = [(card, text) for card, text in found if _spells(work, card, wish.line)]
        found = exact if exact or _sized(wish) else found
    times = wish.place == "condition" and wish.conditions and all(c.is_time for c in wish.conditions)
    if not found and times and work.code.buys():  # "5주 사 줘. 단 점심시간은 빼고": 뺄 시간 조건이 없으면, 그때는 사지 말라는 말이다
        buy(work, Wish("buy", wish.said, [replace(c, code=opposite(c.code)) for c in wish.conditions], only=True))
        return
    if not found:
        kinds = {"alert": "알림이", "hline": "가로선이", "plot": "그런 선이", "mark": "그런 표시가", "highlight": "그렇게 칠한 구간이", "color": "그 색으로 그린 것이"}
        about = wish.line.name if wish.line else work.called(work.real(wish.subject)) if wish.subject else ""
        what = f"{about} 조건이" if about else ""
        raise Cannot(f"지금 코드에는 {kinds.get(wish.place) or what} 없어요." if wish.place in kinds or what else
                     "뺄 것을 찾지 못했어요. '거래량 조건은 빼 줘'처럼 코드에 있는 조건을 말해 주세요.")
    texts = _texts(found)
    whole = wish.place in _DRAWN and not wish.line and not wish.subject  # "표시 빼 줘"
    if len(texts) > 1 and wish.place != "color" and not whole and not wish.every:
        raise Ask("which", "어느 것을 뺄까요?", [(text, f"“{bare(text)}” 조건을 빼 줘") for text in texts])
    _take_out(work, found)
    work.said.append(f"{'한 줄을' if len(found) == 1 else f'{len(found)}줄을'} 뺐어요: {', '.join(texts)}.")


def _remove_band(work: Work) -> None:
    found = [(card, text) for card, text in work.cards() if card.section == "chart" and _is_band(work, work.code.source.cut(card.span))
             and work.code.source.cut(card.span).startswith("plot")]
    if not found:
        raise Cannot("차트에 볼린저밴드를 그린 줄이 없어요. 조건을 빼려면 ‘볼린저밴드 하단 조건은 빼 줘’처럼 말해 주세요.")
    _take_out(work, found)
    work.said.append(f"볼린저밴드를 그린 {'한 줄을' if len(found) == 1 else f'{len(found)}줄을'} 뺐어요.")


def _sized(wish: Wish) -> bool:
    """몇 봉인지("60봉선")나 어느 쪽인지("긴 평균선")까지 말했는지. 그러면 봉 수가 다른 것은 말한 그것이 아니다."""
    bars = re.findall(r"\d+", wish.line.code)
    return bool(wish.pace) or bool(bars) and bars[-1] in re.findall(r"\d+", wish.said)


def _spells(work: Work, card: Card, line: Line) -> bool:
    """이 카드의 식에 봉 수까지 같은 값이 있는지."""
    code = _spelled_out(work, work.code.source.cut(card.span))
    return squeezed(spell(line.code, prefix(code), work.minutes)) in squeezed(code)


def _texts(found: list[tuple[Card, str]]) -> list[str]:
    return list(dict.fromkeys(text for _, text in found))


def _take_out(work: Work, found: list[tuple[Card, str]]) -> None:
    """카드의 조건들을 뺀다. 언제 살지가 남지 않으면 Cannot."""
    text, was = found[0][1], work.code
    for at, (card, told) in enumerate(found):
        if at:  # 하나를 지우면 자리가 바뀐다. 앞의 것과 함께 사라졌으면 더 지울 것이 없다
            card = next((other for other, text in work.cards() if (other.section, text) == (card.section, told)), None)
        if card and not card.remove:
            break
        work.code = work.code.without(card.remove if card else [])
    else:
        if not _buys_at_once(work, work.code) or _buys_at_once(work, was):
            return
    work.code = was
    raise Cannot(f"“{text}”{ending(text, '을/를')} 빼면 언제 살지가 남지 않아서 그대로 두었어요. 다른 조건을 먼저 더해 주세요.")


def loosen(work: Work, wish: Wish) -> None:
    """ "코스피가 떨어져도 사 줘", "코스피는 상관없이 사 줘": 그럴 때 사지 못하게 막는 조건을 뺀다."""
    traded = [subject for _, subject in work.code.traded()]
    if not traded or wish.target and work.real(wish.target) not in traded:
        whom = work.real(wish.target or Subject("chart"))
        raise Ask("also" if traded else "when", work.called(whom), usual=work.usual(whom))
    cards = [(card, text) for card, text in work.cards() if card.section == "when"]
    if not wish.conditions:
        about = wish.line.name if wish.line else work.called(work.real(wish.subject)) if wish.subject else wish.text
        found = [(card, text) for card, text in cards if _means(work, card, text, wish)]
        _free(work, found, f"{josa(about, '을/를')} 보는 조건은 없어요.", f"{josa(about, '은/는')} 보지 않고")
        return
    for condition in work.ready(wish.conditions, traded):
        spans = [node.span for node in barriers(work, condition)]
        found = [(card, text) for card, text in cards if any(s.start <= card.span.start and card.span.end <= s.end for s in spans)]
        if found and condition.move and condition.subject and condition.subject.kind != "index":
            ways = [("이 조건을 빼기", f"“{bare(found[0][1])}” 조건을 빼 줘")] if len(found) == 1 else []
            if size := _one_size(work):
                ways.append(("그때도 따로 사기", f"추가로 {condition.said} {josa(work.called(traded[0]), '을/를')} {size} 사 줘"))
            raise Ask("how", f"지금은 “{', '.join(_texts(found))}”일 때만 사요. 어떻게 할까요?", ways)
        new = widened(work.code.cut(found[0][0]), spell(condition.code, "", 1)) if len(found) == 1 else ""
        if new:  # "10시부터 11시까지만" 뒤에 "오후에도 사 줘"
            work.code = work.code.edited([TextEdit(found[0][0].span.start, found[0][0].span.end, new)])
            work.said.append(f"조건을 바꿨어요: {found[0][1]} → {work.phrase(new)}.")
            continue
        _free(work, found, f"“{condition.said}” 사요. 그것을 막는 조건은 없어요.", f"“{condition.said}”")


def _one_size(work: Work) -> str:
    """한 종목만 사는 전략이 한 번에 사는 양: "10주". 그런 전략이 아니면 빈 글자다."""
    amounts = {work.code.cut(size) for buy in work.code.buys() if (size := argument(buy.call, "amount", 1))}
    if len(amounts) != 1 or len(work.code.traded()) != 1 or work.code.traded()[0][1].is_group:
        return ""
    size = spoken_code(amounts.pop())
    return size + ("어치" if size.endswith("원") else "")


def _free(work: Work, found: list[tuple[Card, str]], free: str, told: str) -> None:
    """found 가 없으면 이미 그렇다고 답한다."""
    if found:
        _take_out(work, found)
    work.said.append(f"{told} 사도록 조건을 뺐어요: {', '.join(_texts(found))}." if found else free)


def _buys_at_once(work: Work, code: Code) -> bool:
    """언제 살지 정한 조건이 하나도 없는 매수가 있는지."""
    return any(d.code == "W_NO_ENTRY" for d in work.compiled(code).diagnostics)


def _is_drawn(work: Work, card: Card, wish: Wish) -> bool:
    """말한 종류(선, 표시, 색, 알림)의 차트 카드인지."""
    return card.section == "chart" and work.code.source.cut(card.span).startswith(_DRAWN[wish.place])


def _label(work: Work, card: Card) -> str:
    """`plot(vwap, name="평균 가격")`의 평균 가격. 없으면 빈 글자."""
    found = re.search(r'\b(?:name|text)="([^"]+)"', work.code.source.cut(card.span))
    return found[1] if found else ""


def _spelled_out(work: Work, code: str) -> str:
    """`slow = sma(…)`처럼 선에 붙인 이름을 원래 식으로 푼다. 그래야 "20봉 평균"이 `plot(slow)`를 찾는다."""
    def line(word: re.Match[str]) -> str:
        made = work.code.assigned(word[0])
        lined = made and isinstance(made.value, Call) and made.value.function in _AVERAGED
        return work.code.cut(made.value) if lined else word[0]
    return re.sub(r"(?<![\w.\"])[^\W\d]\w*(?![\w(.])", line, code)


def _means(work: Work, card: Card, text: str, wish: Wish) -> bool:
    """이 카드가 빼 달라고 한 것인지."""
    if card.section in ("stocks", "guard"):
        return False
    code = _spelled_out(work, work.code.source.cut(card.span))
    if wish.text:
        return bare(text) == bare(wish.text)
    if wish.place == "color":
        return re.search(rf"\b{wish.color}\b", code) is not None and card.section == "chart"
    if wish.place in _DRAWN:
        same_line = not wish.line or mentions(code, wish.line.code) or wish.line.name in text
        return _is_drawn(work, card, wish) and same_line and (not wish.subject or work.about(code, wish.subject))
    if wish.place == "time":
        return "between_time" in code and card.section == "when"
    if wish.conditions and not mentions(code, wish.conditions[0].code):
        return False
    if wish.line and not _measures(code, wish.line):
        return False
    if card.section not in ("when", "chart", "signal") or wish.subject and not work.about(code, wish.subject):
        return False
    return bool(wish.conditions or wish.line or wish.subject)


# ---- 종목과 이름 -----------------------------------------------------------------


def swap(work: Work, wish: Wish) -> None:
    """종목을 바꾼다. 종목을 정하는 줄만 고치므로 조건은 그대로다. "한미반도체 말고 테크윙을 5주 사 줘"면 사는 양도 바꾼다."""
    unnamed = wish.subject == Subject("suppliers")  # "공급사 말고 HBM 테마로"
    known = next((s for s in work.code.stocks.values() if s.kind == "suppliers"), None) if unnamed else None
    bought = list(dict.fromkeys(subject for _, subject in work.code.traded()))
    if not wish.subject and len(bought) != 1:  # "리노공업으로 바꿔 줘", "종목을 테크윙으로 바꿔 줘"의 종목은 사는 종목이다
        raise Cannot("어느 종목을 바꿀지 함께 알려 주세요. '한미반도체를 리노공업으로 바꿔 줘'처럼요." if bought else
                     "지금 코드에는 바꿀 종목이 없어요. 언제 무엇을 살지 먼저 알려 주세요.")
    old, new = known or work.real(wish.subject or bought[0]), work.real(wish.target)
    if not wish.place or not {old, new} <= set(bought):  # 둘 다 사고 있으면 값만 바꾼다
        _swap(work, old, new)
    if wish.amount:
        resize(work, Wish("buy", wish.said, target=wish.target, amount=wish.amount))


def _swap(work: Work, old: Subject, new: Subject) -> None:
    if old.is_group != new.is_group or old.kind != new.kind and "index" in (old.kind, new.kind):
        raise Cannot("한 종목과 종목 묶음, 지수는 쓰는 자리가 달라서 서로 바꿔 끼울 수 없어요. 새 문장으로 말해 주세요.")
    if old.kind == "index":
        _swap_index(work, old, new)
        return
    if {old, new} <= {subject for _, subject in work.code.traded()}:  # "현대차 말고 기아만 사 줘"
        drop(work, [old], new)
        return
    if old.is_group:
        _swap_group(work, old, new)
        return
    if any(s.kind == "stocks" and {old.key, new.key} <= set(s.key) for s in work.code.stocks.values()):
        raise Cannot(f"{josa(work.called(new), '은/는')} 이미 그 묶음에 있어요. '{josa(work.called(old), '은/는')} 빼 줘'처럼 말해 주세요.")
    calls = [n for n in walk(work.code.module) if isinstance(n, Call) and n.function == "stock"]
    found = [n for n in calls if work.code.subject(n) == old]
    if not found:
        raise Cannot(f"지금 코드에는 {josa(work.called(old), '이/가')} 없어요.")
    text = work.code.cut(found[0])
    _rename_drawn(work, work.called(old), work.called(new))
    work.code = work.code.respelled(text, stock_call(work.called(new)))


def _swap_group(work: Work, old: Subject, new: Subject) -> None:
    """묶음을 정하는 식을 바꾼다. 그 줄에 적어 둔 우리 주석도 새 묶음의 것으로 바꾼다."""
    code, found = work.code, []
    for node in walk(code.module):  # 바깥의 식이 먼저 나온다: theme("HBM").members 안의 theme("HBM")은 따로 바꾸지 않는다
        if isinstance(node, Attribute | ListOf | Call) and getattr(node, "function", "theme") == "theme" and code.subject(node) == old:
            if not any(n.span.start <= node.span.start and node.span.end <= n.span.end for n in found):
                found.append(node)
    if not found:
        raise Cannot(f"지금 코드에는 {josa(work.called(old), '이/가')} 없어요.")
    edits = []
    for node in found:
        end = code.source.index(node.span.end)
        said = code.text.find(ROLES[old.kind], end, code.source.line_end(end))
        if said >= 0:
            edits.append(TextEdit(*(code.source.utf16(at) for at in (said, said + len(ROLES[old.kind]))), ROLES[new.kind]))
        edits.append(TextEdit(node.span.start, node.span.end, _group(work, new)))
    work.code = code.without(edits)
    _rename_drawn(work, work.called(old), work.called(new))


def _group(work: Work, group: Subject) -> str:
    """묶음을 정하는 식."""
    name = work.env.universe.name
    if group.kind == "suppliers":
        customer = Subject("stock", group.key)
        return f"{work.code.name_of(customer) or stock_call(name(group.key))}.suppliers"
    return f"theme({quoted(group.key)}).members" if group.kind == "theme" else f"[{', '.join(stock_call(name(s)) for s in group.key)}]"


def _rename_drawn(work: Work, name: str, called: str) -> None:
    """차트에 적은 글 속의 이름을 바꾸고, 전략의 이름에도 남아 있으면 묻는다."""
    drawn = [a.value for s in work.code.statements(*CHARTS) for a in s.call.arguments
             if isinstance(a.value, Literal) and a.value.kind == "string"]
    work.code = work.code.edited(
        TextEdit(text.span.start, text.span.end, quoted(_renamed(str(text.value), name, called))) for text in drawn)
    work.said.append(f"{josa(name, '을/를')} {josa(called, '으로/로')} 바꿨어요.")
    if (title := _renamed(work.code.title, name, called)) != work.code.title:
        work.asks["title"] = title


_PARTICLES = {p: pair for pair in ("이/가", "은/는", "을/를", "과/와", "으로/로") for p in pair.split("/")}


def _renamed(text: str, old: str, new: str) -> str:
    """차트에 붙인 이름 속의 종목. "SK하이닉스가 급등"은 "테크윙이 급등"이 된다. "하이닉스"처럼 앞의 영문을 뺀 이름도 찾는다."""
    short = re.sub(r"^[A-Za-z&]+", "", old)
    names = "|".join(re.escape(n) for n in (old, short) if len(n) > 1)
    particle = rf"({'|'.join(sorted(_PARTICLES, key=len, reverse=True))})(?![가-힣])"
    return re.sub(rf"(?:{names})(?:{particle})?", lambda m: josa(new, _PARTICLES[m[1]]) if m[1] else new, text)


def _swap_index(work: Work, old: Subject, new: Subject) -> None:
    changed = work.code.respelled(old.key, new.key)
    if changed.text == work.code.text:
        raise Cannot(f"지금 코드에는 {work.called(old)} 조건이 없어요.")
    work.code = changed
    work.said.append(f"{josa(work.called(old), '을/를')} {josa(work.called(new), '으로/로')} 바꿨어요.")


def interval(work: Work, wish: Wish) -> None:
    minutes = int(wish.amount.value)
    work.minutes = work.every = minutes
    if work.code.handler is None or not work.code.body and work.code.interval == minutes:
        return
    if work.code.interval == minutes:
        work.said.append(f"이미 {minutes}분봉이에요.")
        return
    work.code = work.code.replaced(work.code.handler.interval, f"{minutes}m")
    bars = any(isinstance(n, Call) and n.function in _AVERAGED for n in walk(work.code.module))
    work.said.append(f"{minutes}분봉으로 바꿨어요." + (f" 봉 수로 적은 값은 그대로라서, 20봉은 이제 {minutes * 20}분이에요." if bars else ""))


def rename(work: Work, wish: Wish) -> None:
    if not work.code.body:
        raise NotYet("아직 이름을 붙일 규칙이 없어요. 언제 무엇을 할지 먼저 알려 주세요.")
    if work.code.title == wish.text:
        work.said.append(f"전략 이름은 이미 “{wish.text}”{ending(wish.text, '이에요/예요')}.")
        return
    work.code = work.code.titled(wish.text)
    work.said.append(f"전략 이름을 “{wish.text}”{ending(wish.text, '으로/로')} 바꿨어요.")


def keep(work: Work, wish: Wish) -> None:
    """ "손절은 그대로 두고": 아무것도 바꾸지 않았다고 답한다."""
    work.said.append(f"{josa(wish.text or '코드', '은/는')} 그대로 두었어요.")


def explain(work: Work, wish: Wish) -> None:
    lines = ["지금 코드는 이런 전략이에요."]
    for section, name in _SECTIONS.items():
        if texts := dict.fromkeys(text for card, text in work.cards() if card.section == section):
            lines += ["", name, *(f"· {text}" for text in texts)]
    if len(lines) == 1:
        raise Cannot("아직 설명할 규칙이 없어요.")
    work.said.append("\n".join(lines))
