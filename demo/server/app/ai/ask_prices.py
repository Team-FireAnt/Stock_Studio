"""한 종목의 시세를 물은 것의 답: 지난 날과 기간, 골라 달라고 한 날, 하루 가운데의 때, 값과 셈.

물음의 말(ask_words.py)을 보고 어느 사실(facts_*.py)로 답할지 고르기만 한다.
"""
from __future__ import annotations

import re
from datetime import date, time
from functools import partial

from ..market import rules
from ..market.quotes import MARKET_NAMES
from . import ask_words as words
from .amounts import number
from .ask_hours import AROUND_CLOSE, END, NOON, START
from .ask_question import Asked
from .ask_times import NATIVE_DAYS
from .facts import Block, Facts, Line
from .facts_base import Span


def prices(facts: Facts, stock: str, asked: Asked) -> list[Block]:
    """물음에 적은 때나 크기, 값으로 답하는 시세."""
    spans, why, lines = asked.spans, asked.why, []
    eve = asked.tells_eve or asked.eve and asked.says("고가|저가")  # "오늘 저가가 어제 종가보다 낮아?"는 두 값을 나란히 적는다
    eve = eve and not asked.bought  # "어제 종가에 10주 샀으면"의 답에는 그 종가가 들어 있다
    if not facts.stored(stock):
        lines = [facts.eve_close(stock)] if eve else []
        lines += _without_days(facts, stock, asked)
        return [Block("물어본 값", tuple(lines))] if lines else []
    if picked := _days_picked(facts, stock, asked):
        return [picked]
    if eve:
        lines.append(facts.eve_close(stock))
    for told in (_moments, _sums, _counts, _values):
        lines += told(facts, stock, asked)
    out = [Block("물어본 값", tuple(lines))] if lines else []
    index = "values" in asked.topics and asked.says(words.INDEX)
    # 하루의 기록이 답이 아닌 물음
    each_day = all(span.one_day for span in spans) and asked.says(words.ROSE_TO, words.FELL_TO)
    answered = asked.picked and not (asked.older and asked.within_day)
    answered = answered or asked.moment or asked.undated or asked.says(words.LIMITS, words.DAY_RANGE) or each_day
    for span in () if answered and not why else spans:
        if span.one_day:
            out.append(facts.on(stock, span.since, why or index and not asked.older, asked.lines))
        elif asked.says(words.PEAKS, words.ROSE_TO, words.FELL_TO, "고가|저가"):
            low = asked.says(r"저[가점]|낮|(?<!비)[쌌쌀싼]|밑|아래|깨|바닥|떨어져|내려가|빠져", words.FELL_TO) and not asked.says(r"고[가점]")
            out.append(facts.peaks(stock, span, low, close=asked.says(r"종가|마감\s?가")))
        else:
            closes = asked.says(words.CLOSES) and not asked.says(words.BUYS)  # "샀으면 지금 얼마야?"는 날마다의 종가를 묻지 않는다
            out.append(facts.over(stock, span, why, asked.lines, closes, total=asked.says(words.TOTAL)))
    markets = [market for market, name in MARKET_NAMES.items() if name in asked.text]  # "시장"이라고만 하면 둘 다다
    return out + ([facts.beside_market(stock, markets or list(MARKET_NAMES))] if index and not spans else [])


def _without_days(facts: Facts, stock: str, asked: Asked) -> list[Line]:
    """시세를 모으지 않는 종목이거나, 저장된 첫날의 정규장이 아직 열리지 않았을 때도 답할 수 있는 것."""
    lines, known = [], words.OF_ANY_STOCK
    if facts.unopened(stock):
        lines = _sums(facts, stock, asked)
        # "10시까지 거래량"이나 "장 끝나고 거래량", "거래량 제일 많은 날"은 정규장이 열리기 전의 것으로 답하지 않는다
        others = asked.hours and asked.hours.since >= START or asked.seeks_days or asked.says(words.RANK)
        others = others or asked.says(words.FROM_OPENING) and not asked.says(words.BEFORE_OPEN)
        early = not others and all(when.span == Span.of(facts.day) for when in asked.whens)
        known = words.BEFORE_OPENING + (words.EARLY_TRADES if early else [])
    return lines + [tell(facts, stock) for pattern, _, tell in known if asked.says(pattern)]


def _days_picked(facts: Facts, stock: str, asked: Asked) -> Block | None:
    """크기나 차례로 골라 달라고 한 날들. 때끼리 견주어 달라고 한 것도 여기서 답한다."""
    span = asked.spans[0] if asked.spans else None
    period = span is not None and not span.one_day
    if asked.says(words.LIMIT_HIT if period else words.LIMIT_DAYS) and (period or not span):
        return facts.limit_days(stock, asked.says(r"하한가"), span)
    if move := asked.big_move:
        least = float(move[1] or move[3]) if move[1] or move[3] else None
        up = None if move[4] else not re.search(words.FALLS, move[2])  # "5% 이상 움직인 날"은 어느 쪽인지 말하지 않았다
        return facts.big_days(stock, up, least, span, asked.limit or 0)
    if every := re.search(words.WEEKDAYS, asked.text):
        return facts.by_weekday(stock, every[1] or every[2] or "", span)
    by = words.measured_by(asked.text)
    if beyond := asked.beyond:
        if by in ("value", "volume") or asked.says(r"\d\s?[천만억]*\s?주"):
            by = "value" if by == "value" else "volume"
        else:
            by = "close" if asked.says(r"종가|마감") else "price"
        above, first = beyond[2] not in words.BELOW, asked.says("처음")
        return facts.days_beyond(stock, by, words.amount(beyond[1]), above, span, first)
    if asked.says(words.BUSY_DAYS, words.WIDEST):
        by = "swing" if asked.says(words.WIDEST) else "value" if by == "value" else "volume"
        return facts.busy_days(stock, by, span, asked.limit or 3, asked.says(words.LEAST))
    return facts.days(stock, words.price_by(asked.text), asked.versus) if asked.versus else None


def _moments(facts: Facts, stock: str, asked: Asked) -> list[Line]:
    """시각이나 오전, 오후처럼 하루 가운데의 때를 말했으면 그때의 가격. 시각을 물었으면 그 시각이다."""
    day = asked.spans[0].until if asked.spans else facts.day
    if asked.older or asked.bought:  # 그날의 기록이나 셈(_bought)이 대신 답한다
        return []
    if passed := asked.passed:
        return [facts.first_at(stock, day, words.amount(passed[1]), passed[2] not in words.BELOW)]
    if tell := next((tell for pattern, tell in words.WHEN_IN_DAY if asked.says(pattern)), None):
        return [tell(facts, stock, day)]
    if "today" not in asked.topics:
        return []
    return list(dict.fromkeys(line for moment in filter(None, asked.moments) for line in _moment(facts, stock, asked, *moment)))


def _moment(facts: Facts, stock: str, asked: Asked, day: date, *times: time | None) -> list[Line]:
    """그날 times 의 처음부터 끝까지 물은 값: 가격, 가장 높았던 값과 낮았던 값, 거래량. 둘이 같으면 그 시각이고, 끝이 None 이면 지금까지다."""
    peaks = asked.says(words.PEAKS, "고가|저가") and not asked.holds  # "오전 최고가는?"
    stretch = partial(facts.stretch, eve=asked.says(words.THAN_EVE))
    if times[1] is None:
        return [(facts.peaks_between if peaks else stretch)(stock, day, times[0])]
    several = asked.hours.rest and not asked.says("[고저][가점]")  # "9시, 10시, 11시 중에 언제가 제일 비쌌어?"는 그 시각들의 가격이 답이다
    if peaks and times[0] == times[1] and not several:  # "10시 최고가는?"은 10시부터 한 시간을 본다
        return [facts.peaks_between(stock, day, times[0], min(times[0].replace(hour=times[0].hour + 1), END))]
    both = asked.hours.said in ("오전에", "오후에") and asked.says("오전") and asked.says("오후")
    early = both and rules.now() < rules.at(day, NOON)
    out, by = [Line("오후는 아직 오지 않았어요.")] if early else [], words.measured_by(asked.text)
    for since, until in [(START, NOON), (NOON, END)] if both and not early else [times]:
        if peaks and since != until:
            out.append(facts.peaks_between(stock, day, since, until))
            continue
        price = facts.clock(stock, day, since) if since == until else stretch(stock, day, since, until)
        if by not in words.WITHIN_DAY and not asked.says(words.VOLUME):
            out.append(price)
            continue
        traded = facts.traded(stock, day, since, until, by if by in words.WITHIN_DAY else "volume")
        out += [price, traded] if asked.why or asked.says(r"종가|가격|주가", words.RISES, words.FALLS) else [traded]
    return out


def _sums(facts: Facts, stock: str, asked: Asked) -> list[Line]:
    """산 가격이나 주식 수, 돈을 적고 얼마인지 물었으면 셈한 값."""
    text = asked.text
    if asked.reckons and not asked.says(words.TO_PRICE):
        paid, shares = re.search(words.PAID, text), re.search(words.SHARES, text)
        price = words.amount(next(filter(None, paid.groups())))
        return [facts.against_paid(stock, price, int(number(shares[1])) if shares else 1)] if price else []
    if asked.says(words.TO_PRICE) and (money := re.search(words.MONEY, text)):  # "본전"이면 산 가격까지다
        return [facts.to_price(stock, words.amount(money[1]))]
    if money := re.search(words.BUYABLE, text):
        return [facts.buyable(stock, words.amount(money[1]))]
    if move := re.search(words.IF_MOVED, text):
        return [facts.if_moved(stock, float(move[1]) * (-1 if re.search(words.FALLS, move[2]) else 1))]
    if asked.bought:
        return _bought(facts, stock, asked)
    held = asked.says(words.HELD) and asked.says(words.EARNED)
    shares = re.search(words.SHARES if held else words.WORTH, text)
    return [facts.worth(stock, int(number(shares[1])), held)] if shares else []


def _bought(facts: Facts, stock: str, asked: Asked) -> list[Line]:
    """언제 몇 주나 얼마어치를 샀는지 적었으면 지금 얼마가 되었는지. 산 가격을 알 수 없으면 그만큼이 지금 얼마인지만 말한다."""
    shares, spent = re.search(words.BOUGHT_SHARES, asked.text), re.search(words.SPENT, asked.text)
    many, money = int(number(shares[1])) if shares else 0, words.amount(spent[1]) if spent else 0
    ahead, _, rest = asked.text.partition((shares or spent)[0])
    day = next((when.bought or when.span.until for when in asked.whens), facts.day)
    clocks = [clock for clock in (asked.moment or ())[1:] if clock]  # 산 시각과 판 시각
    at, sold = _named_price(ahead) or next(iter(clocks), None), re.search("팔|판", rest)
    if at and (paid := facts.price_at(stock, day, at)):
        to = (_named_price(rest) or clocks[-1:] and clocks[-1]) if sold else None
        return [facts.bought_at(stock, day, paid, facts.price_at(stock, day, to) if to and to != at else None, many, money)]
    until = asked.spans[0].until if asked.spans and sold else facts.day
    since = None if at or asked.hours or not asked.whens else facts.since_bought(stock, day, until, many, money)
    today = re.search(words.TODAY, rest) is not None and not sold  # "10주 샀는데 오늘 얼마 벌었어?"는 하루에 번 돈이다
    return [since] if since else [facts.worth(stock, many, today)] if many else []


def _named_price(text: str) -> str:
    """ "시가에", "제일 비쌀 때"처럼 사거나 판 가격을 부른 말(BOUGHT_AT)이 있으면 그 이름. 없으면 빈 글."""
    return next((key for key, pattern in words.BOUGHT_AT if re.search(pattern, text)), "")


def _counts(facts: Facts, stock: str, asked: Asked) -> list[Line]:
    """며칠 올랐는지, 며칠째인지, 하루에 보통 얼마나 움직이는지처럼 날을 세어 답하는 것."""
    span, lines = asked.spans[0] if asked.spans else None, []
    if runs := re.search(words.RUNS, asked.text):
        least = NATIVE_DAYS.get(runs[1]) or (int(number(runs[1])) if runs[1] else 2)
        latest = asked.says(r"마지막|(?:가장|제일|젤)\s?최근")
        return [facts.runs(stock, not asked.says(words.FALLS), least, span, latest)]
    if asked.says(words.STREAK):
        lines.append(facts.streak(stock))
    if last := re.search(words.LAST_MOVED, asked.text):
        lines.append(facts.last_moved(stock, re.search(words.RISES, last[0]) is not None, span))
    if asked.says(words.MOVED_DAYS):
        lines.append(facts.up_days(stock, span))
    if asked.says(words.SWINGS):
        lines.append(facts.swings(stock, span))
    elif asked.says(words.MOVED_USUAL) and words.measured_by(asked.text) == "change_pct":
        lines.append(facts.swings(stock))
    return lines


def _values(facts: Facts, stock: str, asked: Asked) -> list[Line]:
    """상한가나 시가총액처럼 값 하나로 답하는 것(words.VALUES)."""
    spans = asked.spans
    outside = asked.says(words.BEFORE_OPEN, words.AFTER_HOURS)  # "장전에 10주 샀으면"의 장전 가격은 셈(_bought)에 없다
    if asked.themes or asked.stands or asked.bought and not outside:  # "HBM 중에 시총 제일 큰 데"는 이 종목의 값을 물은 것이 아니다
        return []
    if asked.says(words.LIMIT_HIT, words.LIMIT_DAYS):
        return [facts.touched(stock, asked.says(r"하한가"), spans[0].since if spans else None)]
    if asked.than_day:
        return [facts.against(stock, asked.than_day, spans[0].until)]
    if spans and not asked.now and asked.says(words.OPENING_GAP):
        return [facts.opened(stock, spans[0].until)]
    days = (*spans, *([Span.of(facts.day)] if asked.now or not spans else ()))
    if (moved := re.search(words.MOVED_BY, asked.text)) and not asked.moment:  # "5% 넘게 올랐어?"의 답은 종가가 아니라 고가에 있을 수 있다
        lows = [False] if re.search(words.SAID_UP, moved[0]) else [True] if re.search(words.SAID_DOWN, moved[0]) else [False, True]
        return [facts.reached(stock, day.until, low) for day in days if day.one_day for low in lows]
    if spans and asked.says(words.ROSE_TO, words.FELL_TO):
        return [facts.reached(stock, day.until, asked.says(words.FELL_TO)) for day in days if day.one_day]
    if spans and asked.says(words.LIMITS, words.DAY_RANGE):
        each = (facts.width(stock, day) if asked.says(words.DAY_RANGE) else facts.limits(stock, day.until) for day in days)
        return list(dict.fromkeys(each))
    past = spans and not (asked.now or asked.undated)
    until = asked.moment and words.measured_by(asked.text) in words.WITHIN_DAY
    papers = asked.topics & {"news", "filings"} and asked.says(AROUND_CLOSE)  # "장 마감 후에 나온 공시 있어?"
    if past or until or papers:
        return []
    known = (tell for pattern, _, tell in words.VALUES if asked.says(pattern) and not (asked.moment and pattern == words.BY_WON))
    return [tell(facts, stock) for tell in known]  # "10시보다 몇 원 올랐어?"는 전날과 견준 것이 아니다
