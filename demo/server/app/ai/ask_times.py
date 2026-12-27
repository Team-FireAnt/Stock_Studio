"""물음에 적힌 날과 기간을 읽는다: "지난주 금요일", "작년 3월", "12월 초", "최근 5일", "지난주보다".

해를 말하지 않은 날과 달은 지나간 것으로 읽는다. 시세를 묻는 말이기 때문이다. 하루 가운데의 때("오전", "10시")는
ask_hours.py 가 읽는다. **새 표현은 PERIODS 에 한 줄을 더한다.**
"""
from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta

from ..market import rules
from . import ask_words as words
from .facts_base import Span
from .facts_words import SHOWN

_DAY, WEEK = timedelta(1), timedelta(7)
_MOST = 10  # 물음 하나에서 읽는 때의 수
_COUNTS = {"한": 1, "일": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6}
NATIVE_DAYS = {"하루": 1, "이틀": 2, "사흘": 3, "나흘": 4, "닷새": 5, "열흘": 10}
FIXED = {"크리스마스 이브": (12, 24), "크리스마스이브": (12, 24), "크리스마스": (12, 25), "성탄절": (12, 25), "신정": (1, 1),
         "삼일절": (3, 1), "노동절": (5, 1), "어린이날": (5, 5), "현충일": (6, 6), "광복절": (8, 15), "개천절": (10, 3),
         "한글날": (10, 9), "연말": (12, 31)}
# 언제인지 모르는 때. 해마다 날짜가 다르거나, 어느 날부터라고 정해져 있지 않다
MOVING = (r"(?<![가-힣])설(?:날|\s?연휴|(?=\s?(?:전|이후|지나|끝나|때)))|구정|추석|한가위|명절|연휴|석가탄신일|부처님\s?오신\s?날|공휴일|선거일|수능"
          r"|(?:코로나|팬데믹|금융\s?위기|IMF)(?!\s?(?:때문|땜))(?:\s?(?:때|시절|시기))?")
_PARTS_OF_MONTH = {"초": (1, 7), "초반": (1, 7), "초순": (1, 10), "중순": (11, 20), "하순": (21, 31), "말": (21, 31)}
_WEEKS = {"첫": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4, "다섯": 5}
_YEARS_AGO = {"재작년": 2, "작년": 1, "지난해": 1, "올해": 0, "금년": 0, "내년": -1}


# ---- 달력 셈 ----------------------------------------------------------------------


def _year_of(said: str | None, today: date) -> int:
    """ "2024년", "24년", "작년"이 가리키는 해. 말하지 않았으면 올해다."""
    ago = _YEARS_AGO.get(said.replace(" ", "")) if said else 0
    if ago is not None:
        return today.year - ago
    number = int(said[:-1])
    return number + (0 if number > 99 else 1900 if number > 50 else 2000)


def _months_before(day: date, months: int) -> date:
    """몇 달 앞의 같은 날. 그 달에 없는 날이면 그 달의 마지막 날이다. months 가 음수면 뒤의 날이다."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _months_from(first: date, months: int, today: date) -> Span:
    """first 부터 몇 달. 오늘이 그 안에 있으면 오늘까지다."""
    last = _months_before(first, -months) - _DAY
    return Span(first, today if first <= today < last else last)


def _on(year: int, month: int, day: int) -> Span | None:
    """그날. 달력에 없는 날이면 None."""
    try:
        return Span.of(date(year, month, day))
    except ValueError:
        return None


def _dated(year: str | None, month: int, day: int, today: date) -> Span | None:
    """ "작년 3월 5일", "12월 23일". 해를 말하지 않았는데 올해의 그 달이 아직 오지 않았으면 작년이다."""
    return _on(_year_of(year, today) - (not year and month > today.month), month, day)


def _month(year: str | None, number: str | None, word: str | None, today: date) -> Span:
    """ "작년 11월"의 작년과 11, "지난 달"의 지난이 가리키는 달. 아무것도 없으면 이번 달이다."""
    if number:
        first = date(_year_of(year, today) - (not year and int(number) > today.month), int(number), 1)
    else:
        first = _months_before(today.replace(day=1), 1 if word in ("지난", "저번") else 0)
    return _months_from(first, 1, today)


def _day_of_month(day: int, word: str | None, today: date) -> Span | None:
    """ "지난달 18일". 달을 말하지 않았는데 이번 달의 그날이 아직 오지 않았으면 지난달의 것이다. 지난달에 없는 날이면 이번 달에서 찾는다."""
    ago = word in ("지난", "저번") if word else day > today.day
    month = _months_before(today.replace(day=1), int(ago))
    return _on(month.year, month.month, day) or _on(today.year, today.month, day)


def off_calendar(text: str, today: date) -> str:
    """달력에 없는 날을 말했으면 그렇다는 문장: "11월 31일은 2026년 달력에 없는 날이에요.". 아니면 빈 글."""
    hit = _DATE.search(text)
    if not hit or not 1 <= int(hit[2]) <= 12 or _dated(hit[1], int(hit[2]), int(hit[3]), today):
        return ""
    return f"{hit[2]}월 {hit[3]}일은 {_month(hit[1], hit[2], None, today).since.year}년 달력에 없는 날이에요."


def _part_of_month(month: Span, part: str) -> Span:
    """ "12월 초"의 이레. 이번 달이면 오늘까지만 본다."""
    first, last = _PARTS_OF_MONTH[part]
    since = month.since.replace(day=first)
    return Span(since, max(since, min(month.until, month.since + timedelta(last - 1))))


def _last_of_month(month: Span) -> Span:
    """그 달의 마지막 거래일. 이번 달이면 오늘까지에서 찾는다."""
    return Span.of(month.until if rules.is_trading_day(month.until) else rules.prev_trading_day(month.until))


def _part_of_year(year: str | None, months: int, number: int, today: date) -> Span:
    """한 해를 months 달씩 나눈 것의 number 번째: "하반기", "작년 3분기". 해를 말하지 않았는데 아직 시작하지 않았으면 작년이다."""
    first = date(_year_of(year, today), (number - 1) * months + 1, 1)
    return _months_from(first if year or first <= today else _months_before(first, 12), months, today)


def _quarter(ago: int, today: date) -> Span:
    """이번 분기(0)나 지난 분기(1)."""
    return _months_from(_months_before(date(today.year, (today.month - 1) // 3 * 3 + 1, 1), 3 * ago), 3, today)


def _year(said: str | None, today: date, days: int = 366) -> Span:
    """그 해. 올해면 오늘까지다. days 를 주면 처음 며칠만이다."""
    whole = _months_from(date(_year_of(said, today), 1, 1), 12, today)
    return Span(whole.since, min(whole.until, whole.since + (days - 1) * _DAY))


def _week(weeks: int, today: date, base: date | None = None) -> Span:
    """base(비우면 오늘)가 든 주에서 몇 주 뒤의 한 주. 오늘이 그 안에 있으면 오늘까지다."""
    base = base or today
    monday = base - timedelta(base.weekday()) + weeks * WEEK
    return Span(monday, today if monday <= today < monday + WEEK else monday + 6 * _DAY)


def _week_of_month(month: Span, word: str, today: date) -> Span:
    """ "12월 둘째 주". 국가표준(KS X ISO 8601)처럼 그 달의 첫 목요일이 든 주가 첫째 주다."""
    if word == "마지막":
        last = _months_before(month.since, -1) - _DAY
        return _week(0, today, last - timedelta((last.weekday() - 3) % 7))
    return _week(_WEEKS[word] - 1, today, month.since + timedelta((3 - month.since.weekday()) % 7))


def _weekday(week: str | None, name: str, today: date, shown: date) -> Span:
    """ "지난주 금요일". 주를 말하지 않았으면 가장 가까운 지난 그 요일이다. 오늘이 그 요일이어도 아직 시세가 없으면 한 주 앞이다."""
    weeks = {"다음": 1, "지난": -1, "저번": -1}.get(week or "", 0)
    day = _week(weeks, today).since + timedelta("월화수목금토일".index(name))
    return Span.of(day if week or day < today or day == shown else day - WEEK)


def _last(count: int, shown: date) -> Span:
    """화면에 보이는 날까지의 거래일 count 일."""
    since = shown
    for _ in range(count - 1):
        since = rules.prev_trading_day(since)
    return Span(since, shown)


def _ago(count: str, unit: str, before: str | None, today: date, shown: date) -> Span:
    """ "3개월"은 화면에 보이는 날까지의 석 달이고, "3개월 전"은 그 하루다."""
    many = _COUNTS.get(count) or int(count)
    months = many * {"개월": 1, "달": 1, "년": 12}.get(unit, 0)

    def back(day: date) -> date:
        return _months_before(day, months) if months else day - many * WEEK

    return Span.of(back(today)) if before else Span(back(shown) + _DAY, today)


def first_since(since: date, said: str, day: date) -> date:
    """ "수요일", "10일", "3월 5일"처럼 되풀이되는 날 가운데 since 부터 처음 오는 것. "어제"나 "작년 3월 5일"처럼 하루뿐이면 그대로다."""
    if re.fullmatch(r".(?:요일|욜)", said):
        return since + timedelta((day.weekday() - since.weekday()) % 7)
    if re.fullmatch(r"\d{1,2}일", said):
        months = [_months_before(since.replace(day=1), -n) for n in range(3)]  # 31일은 다음 달에 없을 수 있다
    elif re.fullmatch(rf"\d{{1,2}}월.*|\d+[/.]\d+|{'|'.join(FIXED)}", said):
        months = [date(since.year + n, day.month, 1) for n in range(2)]
    else:
        return day
    found = (_on(month.year, month.month, day.day) for month in months)
    return next((span.since for span in found if span and span.since >= since), day)


def _between(since: date, said: str, end: Span, today: date) -> Span:
    """since 부터, "까지"가 붙은 때(said)의 끝까지. 해나 달을 적지 않았으면 since 뒤에 처음 오는 것이다: "작년 12월 1일부터 10일까지"."""
    if since > end.until:  # "20일부터 5일까지"나 "12월부터 2월까지"처럼 달이나 해를 넘겼으면 앞의 때도 지난달이나 작년의 것이다
        if re.fullmatch(r"\d{1,2}일", said):
            since = _months_before(since, int(since.day > end.until.day))
        elif re.fullmatch(r".(?:요일|욜)", said):
            since -= WEEK if since.weekday() > end.until.weekday() else timedelta()
        else:
            since = _months_before(since, 12 * ((since.month, since.day) > (end.until.month, end.until.day)))
    first = first_since(since, said, end.since)
    month = re.fullmatch(r"\d{1,2}월", said)
    return Span(since, _months_from(first, 1, today).until if month else first + (end.until - end.since))


# ---- 때를 가리키는 말의 표 ------------------------------------------------------------

_Make = Callable[[re.Match[str], date, date], Span | None]
_YEAR = r"(?:((?<!\d)(?:19|20)?\d\d년|재작년|작년|지난\s?해|올해|금년|내년)\s?(?:의\s?)?)"
_MONTH = _YEAR + r"?(?:(?<!\d)(1[0-2]|[1-9])월|(?<![가-힣])(?:(이번|지난|저번)\s?달|이달|월))\s?(?:의\s?)?"
_DATE = re.compile(_YEAR + r"?(?<!\d)(\d{1,2})월\s?(\d{1,2})일")
# "5일 연속"이나 "20일선"처럼 며칠 동안을 말하는 것은 날짜가 아니다
_DAY_OF_MONTH = r"일(?!\s?(?:뒤|후|째|치|차|연속|이상|이하|이내|안에|만에|평균|이동|내리|선|봉|이평|정도|넘게|마다|씩)|선)"
_LONG = r"\d{1,2}|[한두세석네넉일]|다섯|여섯"  # "3개월", "두 달", "일 년"
_SINCE = r"\s?(?:대비|보다|부터|이후|이래|에\s?비해)"
# 때를 가리키는 말과 그 기간. today 는 달력의 오늘이고 shown 은 화면에 보이는 거래일이다. 앞에 있는 것부터 본다
PERIODS: list[tuple[re.Pattern[str], _Make]] = [(re.compile(pattern), make) for pattern, make in (
    (_DATE.pattern, lambda m, today, _: _dated(m[1], int(m[2]), int(m[3]), today)),
    (r"(?<![\d./-])((?:19|20)?\d\d)[./-]\s?(\d{1,2})[./-]\s?(\d{1,2})(?![\d./-])",  # "2020.3.19", "24-03-05"
     lambda m, today, _: _dated(f"{m[1]}년", int(m[2]), int(m[3]), today)),
    (_YEAR + r"?(?<![\d.,/])(\d{1,2})(?:/(\d{1,2})|\.(\d{2}))(?![\d./]|\s?(?:%|프로|퍼|배|원|만|천|억|조|주|점|년))",
     lambda m, today, _: _dated(m[1], int(m[2]), int(m[3] or m[4]), today)),
    (rf"(?:(?<![가-힣\d])월|(?:이번\s?|이)달\s?)초(?={_SINCE})", lambda m, today, _: _month(None, None, None, today)),  # "월초 대비"
    (_MONTH + r"(초(?:반|순)?|중순|하순|말(?!고))",
     lambda m, today, _: _part_of_month(_month(m[1], m[2], m[3], today), m[4])),
    (_MONTH + r"마지막\s?(?:거래일|날)", lambda m, today, _: _last_of_month(_month(m[1], m[2], m[3], today))),
    (_MONTH + rf"({'|'.join(_WEEKS)}|마지막)\s?(?:번?째)?\s?주(?!일)",
     lambda m, today, _: _week_of_month(_month(m[1], m[2], m[3], today), m[4], today)),
    (_YEAR + r"?(?<!\d)(1[0-2]|[1-9])월(?!물|\s?결산|\s?\d{1,2}일)", lambda m, today, _: _month(m[1], m[2], None, today)),
    (r"(?<!\d)(\d{1,3})일\s?전", lambda m, today, _: Span.of(today - int(m[1]) * _DAY)),
    # "지난 18일에"는 날짜를 말한 것이다
    (r"(?:최근|지난(?!\s?\d+일에))\s?(\d{1,3})\s?(?:거래)?일|(?<!\d)(\d{1,3})\s?(?:거래)?일\s?(?:동안|간|사이|내내)",
     lambda m, _, shown: _last(int(m[1] or m[2]), shown)),
    (rf"({'|'.join(NATIVE_DAYS)})\s?(?:(전)|동안|간|사이|내내)",
     lambda m, today, shown: Span.of(today - NATIVE_DAYS[m[1]] * _DAY) if m[2] else _last(NATIVE_DAYS[m[1]], shown)),
    (r"(?<![가-힣])보름(\s?전)?",
     lambda m, today, shown: Span.of(today - 15 * _DAY) if m[1] else Span(shown - 14 * _DAY, today)),
    (rf"(이번|지난|저번)\s?달\s?(\d{{1,2}}){_DAY_OF_MONTH}", lambda m, today, _: _day_of_month(int(m[2]), m[1], today)),
    (rf"(?<![\d.,월])(?<!월\s)(?<!상위)(?<!상위\s)(?:(?<![은른린진던큰]\s)|(?=[123]\d))(\d{{1,2}}){_DAY_OF_MONTH}",  # "18일이랑"
     lambda m, today, _: _day_of_month(int(m[1]), None, today)),
    (_YEAR + rf"?({'|'.join(FIXED)})", lambda m, today, _: _dated(m[1], *FIXED[m[2]], today)),
    (rf"(?:최근|지난)\s?({_LONG})\s?(개월|달|년|주일?)", lambda m, today, shown: _ago(m[1], m[2], None, today, shown)),
    # 한 해와 그 한때. 두 자리 해("24년")는 길이로 읽힐 수 있어서, 시세가 있을 만한 해이고 뒤에 "동안" 같은 말이 없을 때만 해로 본다
    (_YEAR + r"(?:이맘때|이\s?때|이\s?무렵|오늘)",
     lambda m, today, _: Span.of(_months_before(today, 12 * (today.year - _year_of(m[1], today))))),
    (rf"(?:(?<![가-힣])[연년]|(?:올해|금년)\s?)초(?={_SINCE})|(?<![가-힣])연중", lambda m, today, _: _year(None, today)),  # "연초 대비"
    (rf"(?:{_YEAR}|(?<![가-힣])[연년])초(?:반|순)?", lambda m, today, _: _year(m[1], today, days=7)),
    (_YEAR + r"(?:말(?!고)|마지막\s?(?:거래일|날))",
     lambda m, today, _: Span.of(rules.prev_trading_day(date(_year_of(m[1], today) + 1, 1, 1)))),
    (_YEAR + r"?([상하])반기", lambda m, today, _: _part_of_year(m[1], 6, "상하".index(m[2]) + 1, today)),
    (_YEAR + r"?(?<!\d)([1-4])\s?분기(?!\s?보고서)", lambda m, today, _: _part_of_year(m[1], 3, int(m[2]), today)),
    (r"(?:(이번)|지난|저번|(?<![가-힣])전)\s?분기", lambda m, today, _: _quarter(0 if m[1] else 1, today)),
    (r"((?<!\d)(?:19|20)\d\d년|(?<!\d)(?:1[7-9]|2\d)년(?!\s?(?:전|동안|간|치|만에|째|넘|이상|내내|사이|뒤|후|연속))|재작년|작년|지난\s?해|올해|금년|내년)",
     lambda m, today, _: _year(m[1], today)),
    (rf"(?<!\d)({_LONG})\s?(개월|달|년|주일|주(?=\s?(?:동안|간|사이|내내|전|수익률|신[고저]가|최[고저]|[고저]점)))"
     r"(\s?전(?:\s?(?:오늘|이맘때))?)?", lambda m, today, shown: _ago(m[1], m[2], m[3], today, shown)),
    (r"(?<![가-힣])반\s?년(\s?전)?", lambda m, today, shown: _ago("6", "개월", m[1], today, shown)),
    (r"(?:(이번|지난|저번|다음)\s?주\s?)?([월화수목금토일])(?:요일|욜)", lambda m, today, shown: _weekday(m[1], m[2], today, shown)),
    (r"오늘(?!\s?같은|처럼|만큼)|금일|당일", lambda m, today, _: Span.of(today)),
    (r"어제|어저께", lambda m, today, _: Span.of(today - _DAY)),
    (r"엊?그제|그저께", lambda m, today, _: Span.of(today - 2 * _DAY)),
    (r"내일(?!\s?모레)", lambda m, today, _: Span.of(today + _DAY)),
    (r"(?:내일\s?)?모레", lambda m, today, _: Span.of(today + 2 * _DAY)),
    (r"(?<![가-힣])글피", lambda m, today, _: Span.of(today + 3 * _DAY)),
    (r"(?<![가-힣])(?:전일|전날|(?:직전|전|지난)\s?거래일)", lambda m, _, shown: Span.of(rules.prev_trading_day(shown))),
    (r"이번\s?주|금주", lambda m, today, _: _week(0, today)),
    (r"(?:지난|저번)\s?주|(?<![가-힣])전주", lambda m, today, _: _week(-1, today)),
    (r"다음\s?주", lambda m, today, _: _week(1, today)),
    (r"(이번)\s?달|(?<![가-힣])이달|금월", lambda m, today, _: _month(None, None, None, today)),
    (r"(?:지난|저번)\s?달|(?<![가-힣])전월", lambda m, today, _: _month(None, None, "지난", today)),
    (r"다음\s?(?:거래일|개장일)", lambda m, today, _: Span.of(rules.next_trading_day(today))),
    (r"역대|사상|상장\s?(?:이후|하고|한\s?(?:뒤|이래))|몇\s?(?:년|개월|달|주)\s?만에?", lambda m, today, _: Span(date.min, today)),
    (r"요즘|요새|(?<!가장\s)(?<!제일\s)(?<!젤\s)최근|근래|매일|(?<!요)일별|(?:며칠|몇\s?일)(?=\s?(?:새|사이|동안|간|전|내내))",
     lambda m, _, shown: _last(SHOWN, shown)),
)]
TIMES = re.compile("|".join(pattern.pattern for pattern, _ in PERIODS))
YESTERDAY = r"어제|어저께|전일|전날"
LOOSE = r"요즘|요새|최근|근래|매일|일별|며칠|몇\s?일"  # 언제부터인지 알 수 없는 말. 시세를 물을 때만 최근 며칠로 답한다
AHEAD = rf".(?:요일|욜)|연말|(?:{_LONG})\s?(?:개월|달|년|주일?)"  # 앞으로 올 때일 수도 있는 말: "3개월 뒤에 오를까"
_THAN = (r"\s?(?:평균\s?)?(?:종가|주가|시세|가격|거래량|거래\s?대금)?\s?(?:평균)?\s?"
         r"(?:보다|대비|에\s?비해|(?:이?랑|하고|[과와])\s?(?:\S+\s?)?(?:비교|차이))")
# "어제보다"라고 했을 때 어제의 것도 보여 줄 값. "어제보다 비싸게 거래되고 있어?"는 거래량을 물은 것이 아니다
_OF_THAT_DAY = r"많이\s?거래|거래(?![되돼됐된하할한해했]|\s?중)|종가|체결|총액|시총"
# "지난주보다 얼마나 올랐어?"는 그때의 끝부터 얼마나 올랐는지 물은 것이다. "더 올랐어?"는 그때와 그 뒤를 견주어 달라는 말이다
_ROSE_SINCE = rf"\s?(?:주가\S?\s?)?(?:얼마(?:나|큼|만큼)?|몇\s?(?:%|프로|퍼센트|퍼)\S*)\s?(?:{words.RISES}|{words.FALLS}|뛰었)"
# "어제 샀는데 왜 떨어져?"는 어제의 시세를 물은 것이 아니다
BOUGHT = rf"에?\s?(?!{words.MANY_BUY})(?:\S+\s(?!{words.MANY_BUY}))?(?:샀|산\s|매수|들어갔|들어간|넣었|투자)"
_TO_SELL, _SOLD = r"에?\s?(?:\S+\s)?(?:사서|사고|샀다가)\s", r"에?\s?(?:\S+\s)?(?:팔|판)"  # "월요일에 사서 수요일에 팔았으면?"
_IF_BOUGHT = r"샀(?:으면|다면|었으면)\W*$"  # "지난주에 샀으면?". 얼마가 되었는지 묻는 말이다
# 때를 나타내는 말이 꾸밀 수 있는 것: "어제 종가랑 최근 공시"의 "최근"은 공시에 붙는다
_SUBJECTS = [(name, re.compile(pattern)) for name, pattern in (
    ("papers", words.words_of({"news", "filings"})), ("lists", words.words_of(words.LIST_TOPICS)),
    ("missing", "|".join(pattern for what, pattern, _ in words.MISSING if not what.startswith("시각"))),  # 시각은 시세를 물은 말이다
    ("prices", rf"{words.DAY_FACTS}|{words.PEAKS}|{words.RISES}|{words.FALLS}|{words.OPENING}|고가|저가|이래|뛰|뛴|튀|움직|거래|수익률"),
)]


@dataclass(frozen=True, slots=True)
class When:
    """물음에 적힌 날이나 기간."""

    said: str  # 물음에 적은 말: "지난주"
    span: Span
    of: str  # 그때의 무엇을 물었는지. _SUBJECTS 의 이름이고, 모르면 빈 글이다
    bought: date | None = None  # "어제 샀으면"의 어제. 그러면 span 은 그다음 날부터다

    @property
    def of_prices(self) -> bool:
        return self.of in ("prices", "")

    @property
    def exact(self) -> bool:
        """날짜를 콕 집어 말했는지. "1년 전"이나 "작년 말"이면 쉬는 날이어도 그 무렵의 거래일로 답하면 된다."""
        return not re.search(r"(?:개월|달|년|주일?)\s?전|연말|[년해]\s?말|마지막|이맘때|이\s?때|무렵", self.said)


def whens_in(text: str, today: date, shown: date) -> list[When]:
    """물음에 적힌 때들, 나온 차례대로."""
    text, found = _with_units(text), []
    after: list[When] = []  # "지난주보다"라고 해서 나란히 보는 그 뒤
    at, bought = 0, None  # 사서 판 때면 산 날
    while at < len(text) and len(found) < _MOST:
        hits = ((hit, make(hit, today, shown)) for pattern, make in PERIODS if (hit := pattern.match(text, at)))
        hit, span = next((pair for pair in hits if pair[1]), (None, None))
        if not hit or not span:
            at += 1
            continue
        ahead, rest = text[:at], text[hit.end():]
        when, at = When(hit[0], span, subject_of(text, at, hit.end())), hit.end()
        if re.match(r"\s?(?:부터|이후|[~∼])", rest):  # "12월 1일부터 10일까지". 뒤의 날은 다음 차례에 읽는다
            found.append(replace(when, span=Span(span.since, today)))
        elif re.match(r"\s?까지", rest) or re.search(r"[~∼]\s?$", ahead):
            since = found.pop().span.since if found else None
            found.append(replace(when, span=_between(since, hit[0], span, today) if since else Span(date.min, span.until)))
        elif (than := re.match(_THAN, rest)) and not TIMES.search(than[0]) and span.until < shown:  # "지난주보다"
            # "어제보다 올랐어?"는 그 뒤의 등락률이 그 답이다. 거래대금처럼 그 값이 따로 있는 것은 어제의 것도 보여 준다
            alone = re.match(_ROSE_SINCE, rest[than.end():])  # "지난주보다 얼마나 올랐어?"
            if span.since < span.until and not alone or re.search(_OF_THAT_DAY, text):
                found.append(when)
            after.append(replace(when, span=Span(span.until + _DAY, shown)))
            found.append(after[-1])
        elif re.match(_TO_SELL, rest) and re.search(_SOLD, rest):
            bought = span.until
        elif bought and re.match(_SOLD, rest) and bought < span.until:
            found.append(replace(when, said=f"산 날부터 {hit[0]}까지", span=Span(bought + _DAY, span.until), bought=bought))
        elif re.match(BOUGHT, rest):  # "지난주에 샀는데 얼마 벌었어?"는 그날의 종가부터 지금까지를 물은 것이다
            if re.search(f"{words.EARNED}|{_IF_BOUGHT}", text) and not re.search(words.WHY, text) and span.until < shown:
                found.append(When(hit[0], Span(span.until + _DAY, shown), "prices", bought=span.until))
        elif when.of_prices or not re.fullmatch(LOOSE, hit[0]):
            found.append(when)  # "최근 공시"는 따로 가리지 않아도 최근 것부터 보여 준다
    named = [when.span.since for when in found if when not in after]  # "지난주보다 어제 거래량이 많아?"는 어제와만 견준다
    return [when for when in found if when not in after or not any(day >= when.span.since for day in named)]


def _with_units(text: str) -> str:
    """ "12월 1~10일", "3~5월", "2020~2023년"의 앞의 때에도 단위를 적은 글."""
    text = re.sub(r"(\d월\s?\d{1,2})(?=\s?[~∼])", r"\1일", text)
    return re.sub(r"(?<![\d./월일])(?<![월일]\s)(\d{1,4})(?=\s?[~∼]\s?\d{1,4}([년월]))", r"\1\2", text)


def subject_of(text: str, start: int, end: int) -> str:
    """때를 나타내는 말이 꾸미는 것. 바로 뒤에 오는 것이고, 뒤에 없으면 바로 앞의 것이다."""
    after = [(hit.start(), name) for name, pattern in _SUBJECTS if (hit := pattern.search(text, end))]
    before = [(-hit.end(), name) for name, pattern in _SUBJECTS for hit in pattern.finditer(text, 0, start)]
    return min(after or before or [(0, "")])[1]
