"""물음에 적힌 하루 가운데의 때를 읽는다: "10시에", "오전에", "장 시작하고 10분 동안"."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import time

from ..market import rules
from . import ask_words as words
from .amounts import Clock, clock_at
from .ask_times import TIMES, subject_of
from .facts_words import spoken

START, NOON, END = rules.REGULAR_OPEN, time(12, 0), rules.REGULAR_CLOSE
HOURS_OF_DAY = [(re.compile(pattern), since, until) for pattern, since, until in (
    (rf"{words.MARKET}\s?(?:초(?:반|에|엔|부터)|(?:열리|시작하)(?!{words.AT_ONCE})자|시작하고|시작\s?직후)|아침"
     rf"|(?:개장|오픈)(?:하고|하(?!{words.AT_ONCE})자|\s?직후|\s?초)", START, time(10, 0)),
    (r"오전", START, NOON),
    (r"(?:마지막|막판)\s?(?:한|1)\s?시간", time(14, 30), END), (r"(?:첫|처음|초반)\s?(?:한|1)?\s?시간", START, time(10, 0)),
    (r"점심\S{0,2}\s?(?:이후|지나|뒤|먹고)", time(13, 0), END), (r"점심(?:\s?시간)?", NOON, time(13, 0)),
    (rf"(?!{words.AUCTION_TIME})동시\s?호가", time(15, 20), END),
    (r"오후", NOON, END),
    (rf"{words.MARKET}\s?(?:막판|후반|마감(?=\s?(?:때|쯤|즈음|에))|마감\s?(?:직전|전|무렵)|끝날\s?(?:때|무렵|쯤|즈음)|끝나기\s?(?:직전|전))|막판",
     time(15, 0), END),
)]
_ONWARD = r"\s?(?:이후|부터|넘어서|지나서|지나고|뒤로|후로)"
_UNTIL_NOW = r"(?:지금|현재|이제)\s?까지"  # "장 시작하고 지금까지", "10시에서 지금까지"
_THAN = r"\S{0,2}?\s?(?:보다|대비|에?\s?비[해하교])"  # "아침보다 올랐어?", "10시보다 떨어졌어?"는 그때부터 지금까지를 물은 것이다
_ADDS_UP = rf"{words.VOLUME}|{words.TURNOVER}|체결\s?강도"  # "10시보다 거래량 많아?"는 그때까지의 것과 지금까지의 것을 견주어 달라는 말이다
_JOINS = r"\s?(?:부터|에서|[~∼-])\s?"  # 사이에 이 말이 있는 두 시각은 그 사이를 물은 것이다
_MOST = 10  # 물음 하나에서 답하는 때의 수
_SINCE_OPEN = r"\s?(?:동안|만에|간|사이|내내|안에)"
# 언제부터 언제까지인지 알 수 없는 때. 그때의 일만 따로 고르지 못한다
VAGUE = (r"방금|아까|새벽|저녁|밤(?=에|\s)|조금\s?전|\d+\s?(?:분|시간)\s?전|주말"
         r"|몇\s?(?:년|개월|달|주)\s?전|(?<![가-힣])(?:올|지난|이번)?\s?(?:여름|가을(?!까)|겨울)|봄(?=에|\s?(?:동안|내내|주가))")
LENGTH = r"\d\s?(?:분|시간)\s?(?:동안|만에|사이|새|안에|간(?!격))"  # 얼마나 되는 동안인지만 말하고 언제인지는 말하지 않은 것
AROUND_CLOSE = r"장\s?(?:마감|종료|끝난|끝나고)\s?(?:이?후|뒤)?|장\s?(?:시작|열리기)\s?전|장중"  # 공시와 기사가 나온 때를 말할 때만 본다
_AFTER_NEWS = r"(?:뉴스|기사)\S?\s?(?:나오고|나온\s?(?:뒤|후|다음)|뜨고|뜬\s?(?:뒤|후)|이후|뒤로)"


@dataclass(frozen=True, slots=True)
class Hours:
    """물음에 적힌 하루 가운데의 때. 시각 하나면 since 와 until 이 같다."""

    said: str  # 문장에 쓰는 말: "10시에", "9시 30분부터 10시까지", "오전에"
    since: time
    until: time
    rest: tuple[Hours, ...] = ()  # 시각을 셋 이상 말했으면 나머지 때들: "9시, 10시, 11시에 얼마였어?"
    than: bool = False  # 그때까지의 거래량을 지금까지의 것과 견주어 달라고 했는지

    @property
    def each(self) -> tuple[Hours, ...]:
        return self, *self.rest


def _clock(text: str, at: int) -> tuple[Clock, int] | None:
    """at 에서 시작하는 시각과 그 끝. "시작한 시각"이나 "급등한 시점"의 "한 시"는 시각이 아니다."""
    ending = at and text[at] == "한" and "가" <= text[at - 1] <= "힣"
    return None if ending else clock_at(text, at)


def hours_in(text: str) -> Hours | None:
    """물음에 적힌 시각이나 오전, 오후 같은 때. 시각이 둘이면 그 사이이고, 셋 이상이면 하나씩 본다. 없으면 None."""
    found: list[tuple[int, int, time]] = []
    at = 0
    while at < len(text):
        hit = _clock(text, at)
        if hit:
            found.append((at, hit[1], time(*divmod(hit[0].minute, 60))))
        at = hit[1] if hit else at + 1
    to_now = re.search(_UNTIL_NOW, text) is not None
    if not found:
        return next((_part_of_day(text, hit, *part, to_now) for pattern, *part in HOURS_OF_DAY if (hit := pattern.search(text))), None)
    (start, end, first), *more = found
    if len(more) > 1:
        return _several(text, found)
    if more:
        since, until = sorted((first, more[0][2]))
        return Hours(f"{spoken(since)}부터 {spoken(until)}까지", since, until)
    since_then, than = _compared(text, end)
    if to_now or re.match(_ONWARD, text[end:]) or since_then and first >= START:  # 정규장이 열리기 전의 어느 시각에 얼마였는지는 모른다
        return Hours(f"{spoken(first)} 이후에", first, max(first, END))
    if first > START and re.match(r"\s?까지", text[end:]):
        return Hours(f"{spoken(START)}부터 {spoken(first)}까지", START, first)
    from_open = re.match(r"(?:오늘\s?)?장|개장|시작", text[start:end]) and re.match(_SINCE_OPEN, text[end:])  # "장 시작하고 10분 동안"
    return Hours(f"{spoken(first)}에", START if from_open and first > START else first, first, than=than)


def _part_of_day(text: str, hit: re.Match[str], since: time, until: time, to_now: bool) -> Hours:
    """ "오전에", "장 초반에"처럼 시각을 적지 않고 부른 때(hit)."""
    since_then, than = _compared(text, hit.end())
    between = "오전" in text and "오후" in text  # "오전보다 오후에 거래량 많았어?"는 둘끼리 견주어 달라는 말이다
    after = "마자" if hit[0].endswith("자") else " 나서" if hit[0].endswith("고") else "에"  # "장 열리자마자", "장 시작하고 나서"
    return Hours(f"{hit[0]}{after}", since, END if to_now or since_then else until, than=than and not between)


def _compared(text: str, end: int) -> tuple[bool, bool]:
    """end 에서 끝난 때를 지금과 견주어 달라고 했는지. 앞의 것은 그때부터 지금까지를 볼지이고, 뒤의 것은 그때까지의 거래량을 지금까지의 것과 나란히 볼지다."""
    than, adds_up = re.match(_THAN, text[end:]) is not None, re.search(_ADDS_UP, text) is not None
    return than and not adds_up, than and adds_up


def _several(text: str, found: list[tuple[int, int, time]]) -> Hours:
    """시각 셋 이상. "10시부터 11시, 1시부터 2시"처럼 이어 말한 둘은 그 사이이고, 나머지는 하나씩이다."""
    out, left = [], found
    while left:
        (_, end, since), *left = left
        until = since
        if left and re.fullmatch(_JOINS, text[end:left[0][0]]):
            (_, _, until), *left = left
        since, until = sorted((since, until))
        said = f"{spoken(since)}에" if since == until else f"{spoken(since)}부터 {spoken(until)}까지"
        out.append(Hours(said, since, until))
    first, *rest = sorted(dict.fromkeys(out), key=lambda hours: (hours.since, hours.until))[:_MOST]
    return replace(first, rest=tuple(rest))


def without_times(text: str) -> str:
    """때를 모두 "오늘"로 바꾼 글. "이번 달에 얼마나"의 "달에"나 "1시 반에"의 "반에"를 모르는 낱말로 보지 않게 한다."""
    out, at = "", 0
    while at < len(text):
        hit = _clock(text, at)
        space = " " if text[at] == " " else ""  # 시각은 앞의 빈칸부터 읽는다
        out, at = (f"{out}{space}오늘", hit[1]) if hit else (out + text[at], at + 1)
    return re.sub("|".join([TIMES.pattern, *(pattern.pattern for pattern, _, _ in HOURS_OF_DAY)]), "오늘", out)


def vague_in(text: str) -> str:
    """언제인지 알 수 없는 때를 문장에 쓰는 말: "방금", "저녁에". 없으면 빈 글."""
    if re.search(_AFTER_NEWS, text):
        return "기사가 나온 뒤에"
    said = next((hit[0] for hit in re.finditer(VAGUE, text) if subject_of(text, *hit.span()) != "missing"), "")
    return said if said in ("방금", "아까", "") else f"{said}에"
