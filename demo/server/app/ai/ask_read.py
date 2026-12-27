"""물음을 읽어 Asked 로 만든다. 어느 종목의 무엇을, 어느 때의 것을 물었는지 여기서 정한다."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from ..alchemy.korean import josa
from ..market import rules
from . import ask_words as words
from .ask_hours import END, START, Hours, hours_in
from .ask_missing import differences, gaps
from .ask_names import STOCK_OF, lost_theme, names_in, stocks_in, themes_among, themes_like, with_preferred
from .ask_question import Asked
from .ask_times import AHEAD, LOOSE, TIMES, WEEK, YESTERDAY, When, off_calendar, whens_in
from .facts import Facts
from .facts_base import Span
from .names import Names

_AUCTION = rf"(?:시가\s?)?(?!{words.AUCTION_TIME})동시\s?호가"
_THAN_CLOSE = r"종가\s?(?:보다|대비|에\s?비[해하]|(?:이?랑|하고|[과와])\s?(?:\S+\s)?(?:비교|차이))"


def read(facts: Facts, names: Names, page: str, text: str) -> Asked:
    """page 는 지금 보는 종목이다. 다른 종목을 말하지 않았으면 그 종목을 물은 것으로 읽는다."""
    without = tuple(stock for cut in re.finditer(words.EXCEPT, text) for stock in stocks_in(names, cut[0]))
    said, themes, text = names_in(names, re.sub(words.EXCEPT, "", text))
    said, text = with_preferred(facts, page, said, text)
    if re.search(words.VENUES, text):  # 두 거래소의 몫은 알 수 없어서, 합친 거래량으로 답한다
        text = re.sub(r"비중|점유율", "거래량", text)
    text = _around_regular(facts, text)
    if (kept := facts.recent((said or [page])[0])) and kept.one_day:
        text = words.in_the_day(text)
    stocks, topics = list(dict.fromkeys(said)), words.topics(text)
    whens = whens_in(text, rules.now_kst().date(), facts.day)
    if re.search(words.WEEKDAYS, text):  # "월요일마다"는 지난 월요일 하루가 아니다
        whens = [when for when in whens if not re.search(r"요일|욜", when.said)]
    if re.search(words.SHOW_ME, text) or not topics and re.search(words.VENUES, text):  # "하이닉스 알려 줘", "거래소별로 보여 줘"
        topics.add("today")
    if "predict" in topics:  # "월요일에 오를까"의 때는 하지 않는다는 말로 답이 된다
        whens = [when for when in whens if when.of and when.span.since <= facts.day and not re.fullmatch(AHEAD, when.said)]
    then = rf"(?:때|날|면|뒤)\s?{words.TOGETHER}(?:{words.RISES}|{words.FALLS}|움직)"
    if topics & {"companions", "related"} and re.search(then, text):
        topics = topics - {"related", "today"} | {"companions"}  # "5% 올랐을 때 같이 오른 관련주"는 지난 기록을 물은 것이다
    hours = None if "hours" in topics else hours_in(text)
    timed = any(when.of_prices for when in whens) or hours and not topics & {"news", "filings"}
    if timed and "hours" not in topics:
        topics.add("today")
    of_theme = not said or re.search(words.BELONGS, text)  # "○ 반도체 관련주야?"의 반도체도 테마의 이름이다
    themes = themes or themes_among(facts, text) or (themes_like(names, text) if of_theme else [])
    if re.search(words.ALONE, text) and facts.themes_of(stocks[0] if stocks else page):
        topics.add("themes")
    if themes and re.search(r"만[드들]", text):  # "HBM 누가 만들어?"는 이 종목의 공급사를 물은 것이 아니다
        topics.discard("partners")
    lost = lost_theme(names, text) if of_theme and not themes else ""
    lost = lost if topics & {"related", "themes"} or re.search(STOCK_OF, text) else ""
    if lost:  # 이 종목의 테마를 대신 보여 주면 물은 테마로 잘못 읽힌다
        topics = topics - {"related", "themes"} | {"lost"}
    about = _about(page, text, topics, stocks)
    group = _group(text, topics, themes) if about else ""
    pairs = [] if about else _pairs(page, text, said, stocks)
    asked = Asked(text, topics, about, pairs, list(dict.fromkeys(themes)), group, whens, hours, without, tuple(stocks))
    spans, notes, eve = _fitted(facts, page, asked)
    past, recent = tuple(span for span in spans if span != Span.of(facts.day)), facts.recent((about or [page])[0])
    older = bool(past and recent) and all(span.until < recent.since for span in past)
    asked = replace(asked, spans=past, eve=eve, older=older, now=len(past) < len(spans) or asked.says(words.NOW))
    asked = replace(asked, moments=tuple(_moment(facts, asked, each) for each in hours.each) if hours else ())
    asked = replace(asked, versus=_versus(facts, asked))
    asked = replace(asked, gaps=tuple(gaps(facts, names, page, asked, lost)))
    return replace(asked, notes=(*notes, *differences(facts, names, asked)))


def _around_regular(facts: Facts, text: str) -> str:
    """정규장의 앞뒤를 묻는 말을 지금이 언제인지에 맞추어 다르게 적은 글."""
    text = re.sub(rf"({words.BEFORE_OPEN})\S?\s?(?:종가|마감\s?가)", r"\1 마지막 가격", text)  # "프리마켓 종가"는 정규장의 종가가 아니다
    text = re.sub(words.SINCE_OPEN, "9시 이후 ", text)
    if facts.closed and not re.search(f"{words.VOLUME}|{words.TURNOVER}", text):  # 정규장이 끝난 뒤의 "NXT 얼마야?"는 그 뒤의 가격을 묻는 말이다
        text = re.sub(words.NXT, r"시간외\g<0>", text)
        if re.search(words.NOW, text) and not TIMES.search(re.sub(words.TODAY, "", text)):  # "종가보다 지금 비싸?"
            text = re.sub(_THAN_CLOSE, r"시간외 \g<0>", text)
    early = rules.now() < rules.at(facts.day, rules.CLOSING_AUCTION) and not re.search("종가|마감", text)
    traded = re.search(f"{words.VOLUME}|{words.TURNOVER}", text)  # 시가를 정할 때의 거래량은 따로 알 수 없다
    if (early or re.search(r"시가\s?동시\s?호가", text)) and not traded:  # 종가를 정하기 전의 "동시호가 결과"는 시가다
        text = re.sub(_AUCTION, "시가", text)
    return text


# ---- 어느 종목인지 -----------------------------------------------------------------


def _about(page: str, text: str, topics: set[str], stocks: list[str]) -> list[str]:
    """사실을 물은 종목들. 다른 종목의 시세나 공시를 물었으면 그 종목들이고, 두 회사의 사이를 물었으면 빈 목록이다."""
    others = [stock for stock in stocks if stock != page]
    if not others:
        return [page]
    here = page in stocks or re.search(words.THIS_STOCK, text)
    compared = re.search(words.COMPARED, text) or len(stocks) > 1 and re.search(words.AMONG, text)
    if "partners" in topics and re.search(words.SHARED, text):  # "하이닉스랑 겹치는 공급사"
        return []
    # 공시와 기사는 "한미반도체 관련 공시"처럼 물어도 그 종목의 것이다. "한미반도체랑 계약했어?"는 둘의 사이를 묻는다
    both = re.search(rf"{words.NAME}(?:이?랑|하고|[과와])", text)
    filed = re.search(r"공시|뉴스|기사", text) or topics & {"news", "filings"} and not both
    lists = topics & words.LIST_TOPICS and len(others) == 1 and not here and not re.search(words.GIVES_WHAT, text)
    if not filed and not (lists and re.search(words.LIST, text) and not re.search(r"관계|사이|연관", text)):
        lacks = re.search(words.FOREIGN, text) or any(re.search(pattern, text) for _, pattern, _ in words.MISSING)
        deal = both and re.search(r"계약", text)  # "하이닉스랑 계약 얼마짜리야?"
        between = deal or re.search(f"{words.BETWEEN}|{words.DEPENDS}", text)
        if between or not (topics & words.PRICE_TOPICS or compared or lacks):
            return []
    # 견주는 물음은 묶음 하나로 답하므로 종목을 더 많이 적을 수 있다
    many = 4 if compared or words.measured_by(text) != "change_pct" else 2
    return [page, *others[:many]] if here or compared and len(others) == 1 else others[:many]


def _pairs(page: str, text: str, said: list[str], stocks: list[str]) -> list[tuple[str, str]]:
    """사이를 물은 회사들. 지금 보는 종목 말고 둘을 말했으면 그 둘의 사이다: "테크윙이랑 한미반도체는 무슨 관계야?" """
    others = [stock for stock in stocks if stock != page]
    if len(others) > 1 and page not in stocks and not re.search(words.THIS_STOCK, text):
        page, *others = others
    leader = next((stock for stock, rest in zip(said, text.split(words.NAME)[1:]) if re.match(words.LEADS, rest)), "")
    return [(other, page) if other == leader else (page, other) for other in others[:2]]


def _group(text: str, topics: set[str], themes: list[str]) -> str:
    """관계가 있는 종목들을 견주어 달라는 물음이면 어느 쪽인지(Facts.ranked 의 side). 아니면 빈 글."""
    if re.search(words.ROSE_TOGETHER, text) and not re.search(r"때|날|면\s|뒤", text):  # "오를 때 같이 오른 종목"은 지난 기록을 묻는다
        return "all"
    kind = "partners" if "partners" in topics else "related" if "related" in topics else ""
    ordered = re.search(rf"{words.MOST}|{words.AT_PEAK}|(?:{words.words_of({kind})}){words.STATE}", text)
    if not kind or themes or not (ordered or words.measured_by(text) != "change_pct" or words.threshold_in(text)):
        return ""
    return words.side_of(text) or "partners" if kind == "partners" else "all"


# ---- 어느 때인지 -------------------------------------------------------------------


def _fitted(facts: Facts, page: str, asked: Asked) -> tuple[list[Span], list[str], bool]:
    """시세를 물은 때를 저장된 거래일에 맞춘 것, 그래서 물은 것과 달라진 점, 저장된 첫날의 전날 종가를 물었는지."""
    stock, spans, notes, unknown, eve = (asked.about or [page])[0], [], [], [], False
    if "hours" in asked.topics:  # "내일 장 열려?"의 답이 그날을 말한다
        return spans, notes, eve
    stored, shown, today = facts.stored(stock), Span.of(facts.day), Span.of(rules.now_kst().date())
    whens = _price_whens(facts, asked, facts.recent(stock))
    now, same = (all(when.span in days for when in whens) for days in ((today,), (today, shown)))
    quiet = now and asked.says(words.QUIET)  # "왜 거래가 없어?"
    if (quiet or same and len(whens) > 1) and not rules.is_trading_day(today.since):  # "오늘이랑 어제 종가"
        notes.append(f"{_no_record(today)} 아래는 {shown}의 사실이에요.")
    elif quiet and not asked.says(r"움직였|없었") and (closed := facts.session()):  # "오늘 안 움직였네"는 하루를 다 보고 한 말이다
        notes.append(f"{closed} 아래는 {shown}의 사실이에요.")
    if lost := off_calendar(asked.text, today.since):
        unknown.append(lost)
    first = stored.since if stored else facts.day  # 저장된 첫날의 장이 열리기 전에는 오늘이 첫날이다
    for when in whens if stored or facts.unopened(stock) else ():
        span = shown if re.fullmatch(words.TODAY, when.said) else when.span
        too_old = f"저장된 시세는 {Span.of(first)}부터라서 {josa(when.said, '은/는')} 알 수 없어요."
        if when.bought and first == facts.day and not ((known := facts.eve(stock)) and known[0] <= when.bought):
            unknown.append(too_old)  # 산 날의 값도, 그 뒤로 지난 날도 없다
            continue
        if not stored and span.until >= facts.day:  # 오늘은 아직 거래되지 않았다고 사실에 적는다
            continue
        inside = facts.stored(stock, span)
        gone = span.since < facts.day or span.since <= today.since and not rules.is_trading_day(span.since)
        # 그날의 기록이 없으면 그 앞의 거래일로 답한다. 쉬는 날이 가장 길게 이어진 때가 열흘이었다
        if not inside and span.one_day and gone:
            near = facts.stored(stock, Span(span.since - 2 * WEEK, span.since))
            inside = near and Span.of(near.until)
            if inside and when.exact:
                notes.append(f"{_no_record(span)} 아래는 그 앞 거래일인 {inside}의 사실이에요.")
        close = asked.of_close or re.search(rf"{re.escape(when.said)}\S?\s?(?:종가|마감\s?가)", asked.text)  # "어제 종가랑 오늘 시가"
        if not inside and close and (known := facts.eve(stock)) and span == Span.of(known[0]):
            eve = True
        elif not inside:
            closed = span.one_day and not rules.is_trading_day(span.since)
            unknown.append(_no_record(span) if closed else f"{when.said}의 시세는 아직 없어요." if span.since > facts.day else too_old)
        elif inside not in spans:
            spans.append(inside)
            if span.since < first and not asked.undated:
                notes.append(f"저장된 시세는 {Span.of(first)}부터예요. 아래는 그날부터 본 거예요.")
    return spans, notes + [f"{why} 아래는 {spans[0] if spans else shown}의 사실이에요." for why in unknown], eve


def _no_record(day: Span) -> str:
    """그날의 시세가 없다는 말. 지난해보다 앞의 쉬는 날은 달력(rules)에 없어서, 주말이 아니면 쉬는 날이라고 말하지 않는다."""
    if rules.is_trading_day(day.since):
        return f"{day}의 시세는 저장되어 있지 않아요."
    return f"{josa(str(day), '은/는')} 장이 열리지 않는 날이에요."


def _price_whens(facts: Facts, asked: Asked, recent: Span | None) -> list[When]:
    """시세를 물은 때들. "신고가야?"처럼 때를 말하지 않아도 기간을 묻는 말이면 그 기간을 넣는다. recent 는 체결까지 저장된 때다."""
    whens = [when for when in asked.whens if when.of_prices or when.of == "lists" and asked.group]
    searched = asked.says(words.LIMIT_DAYS, words.BUSY_DAYS, words.WIDEST, words.RUNS, words.PEAKS)
    if recent and (searched or asked.big_move or asked.beyond):  # 날을 찾는 물음의 "최근"은 며칠이 아니라 체결까지 저장된 때 모두다: "최근에 많이 떨어진 날"
        whens = [replace(when, span=recent) if re.fullmatch(LOOSE, when.said) else when for when in whens]
    if asked.says(r"신고가|신저가|역대|사상|갱신"):  # "오늘 신고가야?"는 오늘 하루의 고가를 물은 것이 아니다
        whens = [when for when in whens if not re.fullmatch(words.TODAY, when.said)]
    within = asked.hours or asked.says(words.BEFORE_OPEN, words.AFTER_HOURS)  # "10시 최고가", "프리마켓 최고가"
    if not whens and asked.says(words.PEAKS) and not (asked.picked or asked.group or within):  # "신고가야?"는 지난 한 해를 묻는 말이다
        return [When("52주", Span(facts.day - 52 * WEEK, facts.day), "prices")]
    if not whens and asked.says(words.USUALLY) and recent:
        return [When("보통", recent, "prices")]
    return whens


def _moment(facts: Facts, asked: Asked, hours: Hours) -> tuple[date, time, time | None] | None:
    """hours 의 가격을 찾아볼 날과 하루 가운데의 때. 장이 열린 때가 아니거나 아직 오지 않았으면 None.

    까닭을 물은 시각이면 앞뒤 10분까지, 산 시각이면 지금까지 본다.
    """
    day = asked.spans[0].until if asked.spans else facts.day
    day = next((when.bought for when in asked.whens if when.bought), day)
    if asked.older or hours.until < START or hours.since > END or rules.at(day, hours.since) > rules.now():
        return None
    since, until = hours.since, hours.until
    if asked.holds:
        return None if asked.bought_vaguely else (day, max(since, START), None)
    if since == until == START and (asked.says(words.VOLUME) or words.measured_by(asked.text) in words.WITHIN_DAY):
        return (day, START, time(10, 0)) if not asked.says("까지") else (day, START, START)  # "9시 거래량"은 그때부터 한 시간이다
    if since == until and asked.why:
        since, until = ((datetime.combine(day, since) + timedelta(minutes=n)).time() for n in (-10, 10))
    return day, max(since, START), min(until, END)


def _versus(facts: Facts, asked: Asked) -> tuple[Span, ...]:
    """한 종목의 때끼리 견주어 달라는 물음이면 그 때들. "어제보다 거래량 늘었어?"처럼 하나만 말했으면 보이는 날과 견준다."""
    over = asked.says(r"넘[었어]|넘어섰|앞섰|앞질") and not asked.says(words.BEYOND)  # "어제 거래량 넘었어?"
    apart = len(asked.about) == 1 and (over or asked.says(words.SIDE_BY_SIDE, words.THAN_USUAL))
    told = asked.moment or asked.undated or asked.than_day
    told = told or asked.says(words.OPENING_GAP, words.DAY_RANGE, words.ROSE_TO, words.FELL_TO)
    told = told or asked.says(words.PEAKS) and len(asked.spans) < 2  # "지금 최고점보다 얼마나 빠졌어?"는 고가끼리 견준 것이 아니다
    # "오늘 저가가 어제 종가보다 낮아?"
    mixed = sum(asked.says(pattern) for pattern in (words.OPENING, r"고[가점]", r"저[가점]", "종가")) > 1
    if not apart or told or mixed or asked.group:  # ask_prices 가 값으로 답하거나, 날마다의 기록을 나란히 본다
        return ()
    shown, by = Span.of(facts.day), words.price_by(asked.text)
    days = [span for span in asked.spans if span.one_day]
    each = (*asked.spans, *([shown] if asked.now else []))
    alike = len(days) + asked.now > 1 or by != "change_pct"  # 하루와 한 주의 등락률은 나란히 두지 않고 따로 적는다
    if len(each) > 1 and (alike or asked.says("중에", words.WHICH_DATE)):  # "이번 주랑 지난주 중에 언제 더 올랐어?"
        return each
    if asked.says(words.THAN_USUAL):  # 거래량은 그날의 기록이 그 앞 며칠의 평균과 견주어 답한다
        span = asked.spans[0] if asked.spans else shown
        before = by == "value" and facts.before(asked.about[0], span)
        return (before, span) if before else ()
    if by == "change_pct" or not asked.whens:  # "어제보다 올랐어?"는 전날과 견준 등락률이 그 답이다
        return ()
    if days:
        return days[0], shown
    before = Span.of(rules.prev_trading_day(shown.since))  # 쉬는 날에 "어제랑 비교"라고 하면 보이는 날과 그 앞 거래일이다
    eve = not asked.spans and any(re.fullmatch(YESTERDAY, when.said) for when in asked.whens)
    return (before, shown) if eve and facts.stored(asked.about[0], before) else ()
