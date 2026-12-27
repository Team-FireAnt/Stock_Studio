"""바로 앞의 말을 가리키는 말을 읽는다: "방금 그 조건 5%로 바꿔", "아냐 다시 3%로"."""
from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import replace
from decimal import Decimal

from .amounts import Amount
from .orders import EXITS
from .pieces import Subject
from .wishes import Condition, Request, Wish

_THAT = re.compile(r"방금|아까|금방|(?<![가-힣])(?:그거|그걸|그건|그것|그\s?(?:조건|값|규칙|줄)|아냐|아니(?:야|다)?(?=[\s,]))|다시\s?(?:넣|더|추가)")
_AGAIN = re.compile(r"(?:다시\s?)?(?:넣어|더해|추가해)\s?(?:줘|주세요)?")
_VALUE = re.compile(r"(\* )?(-?\d[\d.]*)(%|KRW|shares)?\)?$")  # 조건이 견주는 값: "… >= 3%", "… * 3", "crosses_above(…, 30)"
_UNITS = {"%": "%", "KRW": "원", "shares": "주"}


def point(request: Request, before: Sequence[Wish], traded: Collection[Subject]) -> None:
    """어디인지 말하지 않고 값만 바꾸라는 말이면, 앞에서 말한 곳을 채워 넣는다.

    before 는 바로 앞의 말이 바란 일들이고, traded 는 코드가 사는 종목들이다. 사지 않는 종목의 값은 손절일 수 없다.
    """
    for at, wish in enumerate(request.wishes):  # "기아 손절 2%로" 다음의 "현대차는 3%로"는 현대차의 손절이다
        was = before[-1] if before else None
        bare = wish.kind == "change" and wish.subject and wish.amount and not (wish.place or wish.old or wish.line or wish.text)
        ours = bare and wish.subject in traded
        if ours and was and was.kind == "change" and was.place in EXITS and was.target not in (None, wish.subject):
            if wish.amount.unit in ("분" if was.place == "max_hold" else "%", ""):
                request.wishes[at] = replace(wish, place=was.place, target=wish.subject, subject=None)
    if not _THAT.search(request.text):
        return
    for at, wish in enumerate(request.wishes):
        named = wish.place or wish.old or wish.line or wish.subject or wish.text or wish.target
        if wish.kind != "change" or not wish.amount or wish.step or named:
            continue
        if meant := next((found for was in reversed(before) if (found := _pointed(wish, was))), None):
            request.wishes[at] = meant
            request.unread = [u for u in request.unread if not _AGAIN.fullmatch(u.said.strip())]


def _pointed(wish: Wish, was: Wish) -> Wish | None:
    """앞에서 바란 일이 정한 값을 wish 의 값으로 바꾸는 일. 단위가 다르면 그 일의 이야기가 아니다."""
    if was.place in EXITS and was.kind in ("change", "remove") and wish.amount.unit in ("분" if was.place == "max_hold" else "%", ""):
        return replace(wish, place=was.place, target=was.target)
    if was.kind == "change" and was.amount and not was.step and _fits(wish.amount, was.amount):
        return replace(wish, place=was.place, target=was.target, subject=was.subject, line=was.line, old=was.amount)
    if was.kind == "sell" and len(was.conditions) == 1 and (c := was.conditions[0]) and (c.move or c.held):  # "4% 오르면 팔아 줘"
        place = "max_hold" if c.held else "take_profit" if c.move > 0 else "stop_loss"
        return replace(wish, place=place, target=was.target or c.subject) if wish.amount.unit in ("분" if c.held else "%", "") else None
    told = [(c, value) for c in was.conditions if (value := _value(c)) and _fits(wish.amount, value)]
    if len(told) == 1:
        [(condition, value)] = told
        return replace(wish, place="condition", subject=condition.subject, old=value)
    return None


def _fits(new: Amount, old: Amount) -> bool:
    return new.unit in (old.unit, "")


def _value(condition: Condition) -> Amount | None:
    """조건이 견주는 값. 부호는 떼고 찾는다: "1% 넘게 빠지는 날은 사지 마"는 코드에 -1% 로 적혀 있다."""
    found = _VALUE.search(condition.code)
    if not found:
        return None
    unit = "배" if found[1] else _UNITS.get(found[3] or "", "")
    return Amount(abs(Decimal(found[2])), unit)
