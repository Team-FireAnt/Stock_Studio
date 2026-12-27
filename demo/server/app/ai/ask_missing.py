"""물은 것 가운데 없는 것(gaps)과, 물은 것과 다르게 답하는 점(differences).

다른 것의 답이 물음의 답처럼 보이면 안 된다. 그래서 답하지 못한 것은 답보다 먼저 말한다.
"""
from __future__ import annotations

import re

from ..alchemy.korean import josa
from . import ask_words as words
from .ask_hours import AROUND_CLOSE, END, LENGTH, START, vague_in, without_times
from .ask_names import NOT_NAMES, lost_stock
from .ask_nouns import item_in, unread
from .ask_papers import KIND_OF
from .ask_question import Asked
from .ask_times import BOUGHT, MOVING
from .facts import Facts
from .facts_base import Span
from .facts_words import SAME, spoken
from .names import Names

# ---- 저장되어 있지 않은 것 ------------------------------------------------------------


def gaps(facts: Facts, names: Names, page: str, asked: Asked, lost_theme: str) -> list[str]:
    """물은 것 가운데 이 답에 쓰는 자료에 없는 것. lost_theme 는 저장된 테마에 없는 이름이다."""
    text, stock = asked.text, (asked.about or [page])[0]
    name = names.name(stock)
    here = f"아래는 {name}의 사실이에요."
    if asked.pairs:
        here = "아래는 두 회사 사이에 저장된 자료예요."
    elif asked.says(words.INDEX) and not asked.spans:
        here = f"아래는 {josa(name, '과/와')} 지수의 등락률이에요."
    lines = _not_kept(facts, asked, text, stock, "" if stock == page else f"{name}의 ", here)
    if asked.older and asked.says(words.WHY) and not asked.says(words.INDEX_WHY):
        since = Span.of(facts.recent(stock).since)
        lines.append(f"공시와 기사는 {since}부터 저장되어 있어서 그 전에 무슨 일이 있었는지는 알 수 없어요. 아래는 그때의 시세예요.")
    if day := re.search(MOVING, text):
        instead = "아래는 오늘의 것이에요." if "hours" in asked.topics else here
        lines.append(f"{josa(f'‘{day[0]}’', '이/가')} 언제인지는 알지 못해요. 날짜로 물어봐 주세요. {instead}")
    named = words.NAME in text or asked.themes or asked.stands or asked.topics & {"partners", "related", "companions"}
    ours = asked.says(rf"거래\s?대금.*(?:{words.RANK})") and not asked.says(words.WHICH_FIRST)  # "거래대금 몇 위야?"
    if asked.says(words.CAP_RANK) and not (asked.themes or asked.stands or asked.group or asked.compares):
        lines.append(f"시가총액의 순위는 이 답에 쓰는 자료에 없어요. {here}")
    elif asked.says(words.WHOLE_MARKET) and not (named or ours or asked.picked):
        lines.append(f"시장 전체의 순위는 이 답에 쓰는 자료에 없어요. 홈의 순위 표를 봐 주세요. {here}")
    if "우선주" in text:  # 있으면 ask_names.with_preferred 가 그 종목으로 읽었다
        lines.append(f"{name}의 우선주는 종목 목록에 없어요. {here}")
    elif lost_theme:
        known = josa(", ".join(names.themes), "이에요/예요")
        lines.append(f"‘{lost_theme}’ 테마는 저장된 자료에 없어요. 저장된 테마는 {known}.")
    elif company := re.search(words.FOREIGN, text):
        lines.append(f"{company[0]} 자료는 저장되어 있지 않아요. 우리나라 종목만 모으고 있어요.")
    elif not asked.themes and (lost := lost_stock(names, text)):  # "조선"은 테마이지만, 그 말로 시작하는 종목도 있다
        lines.append(f"{josa(f'‘{lost}’', '이라는/라는')} 종목은 찾지 못했어요.{_meant(names, lost)} {here}")
    elif not (lines or asked.picked or asked.themes or "predict" in asked.topics):
        unknown = unread(without_times(re.sub(rf"(?:{words.BEFORE_OPEN}|{words.AFTER_HOURS})\S*", "오늘", re.sub(words.MY_PROFIT, " ", text))))
        lines += [f"{unknown} {here}"] if unknown else []
    return lines


# 읽는 시세에 그 자료(Has)가 없으면 그 탭에도 없는 것
_EMPTY = {"호가는": "book", "체결 하나하나는": "trades", "공시와 기사의 내용은": "filings"}


def _not_kept(facts: Facts, asked: Asked, text: str, stock: str, whose: str, here: str) -> list[str]:
    """저장하지 않는 것(words.MISSING)을 물었으면 하나씩 없다고 한다. 다른 탭에 있으면 거기를 알려 준다."""
    # "배당 공시"는 공시의 제목에서 찾으므로 없는 것이 아니다
    left = re.sub(KIND_OF.format("공시|뉴스|기사"), lambda m: m[0] if re.search(NOT_NAMES, m[1]) else "공시", text)
    # 콕 집어 답하는 것도 없는 것이 아니다
    for answered in (words.MY_PROFIT, words.PAID, f"{words.PICKED}|{words.OPENS_WHEN}"):
        left = re.sub(answered, " ", left)
    left = re.sub(r"몇\s?시", " ", left) if asked.passed else left
    lines = []
    for what, pattern, place in words.MISSING:
        if re.search(pattern, left):
            tab = place if place not in words.PROFILE else "종목 정보" if facts.has_profile(stock, place) else ""
            tab = "" if what in _EMPTY and not getattr(facts.has, _EMPTY[what]) else tab
            there = f"{tab}을 봐 주세요." if tab.endswith("화면") else f"{whose}{tab} 탭을 봐 주세요."
            lines.append(f"{what} 이 답에 쓰는 자료에 없어요. {there if tab else here}")
            left = re.sub(pattern, " ", left)
    return lines


def _meant(names: Names, lost: str) -> str:
    """찾지 못한 이름과 비슷한 종목이 있으면 덧붙일 말."""
    similar = names.similar(lost)
    if len(similar) > 1 and similar[1].startswith(lost):  # "삼성". 어느 것인지 고를 수 없다
        return " 그 말로 시작하는 종목이 여럿이니 이름을 끝까지 적어 주세요."
    return f" {josa(similar[0], '을/를')} 찾는다면 그 이름으로 다시 물어봐 주세요." if similar else ""


# ---- 물은 것과 다르게 답하는 점 -------------------------------------------------------


def differences(facts: Facts, names: Names, asked: Asked) -> list[str]:
    """날짜 말고, 물은 것과 다르게 답하는 점."""
    venues = asked.says(words.VENUES) and "hours" not in asked.topics
    merged = ["시세는 KRX와 NXT의 체결을 합친 것이라서 따로 나누어 보지는 못해요."] if venues else []
    return [*merged, *_other_way(facts, names, asked), *_other_hours(facts, asked), *_left_out(names, asked),
            *_past_values(facts, asked), *_within_day(asked), *_not_sorted(names, asked), *_not_judged(facts, asked)]


def _other_way(facts: Facts, names: Names, asked: Asked) -> list[str]:
    """까닭을 물었는데 반대로 움직였으면 그렇다고 말한다. "왜 떨어졌어?"라고 물었지만 그날 오른 것이다."""
    rose, fell = asked.says(words.SAID_UP), asked.says(words.SAID_DOWN)
    others = asked.says(words.VOLUME, words.INDEX_WHY, words.BEFORE_OPEN, words.AFTER_HOURS)  # 그날의 등락을 물은 것이 아니다
    asks = asked.says(words.WHY, words.BECAUSE) and rose != fell and not others
    if not asks or asked.group or asked.moment or asked.themes or asked.picked or "predict" in asked.topics:
        return []
    out = []
    for stock in asked.about:
        for span in asked.spans or (Span.of(facts.day),):
            change = facts.change(stock, span)
            if change is not None and change * (1 if rose else -1) < SAME:
                other = "떨어지지 않고 올랐어요" if fell else "오르지 않고 내렸어요"
                moved = "거의 움직이지 않았어요" if abs(change) < SAME else other
                out.append(f"{span} {josa(names.name(stock), '은/는')} {moved}.")
    return out


def _other_hours(facts: Facts, asked: Asked) -> list[str]:
    """하루 가운데의 때를 말했는데 그때의 일만 골라서 답하지 못하면 그렇다고 말한다."""
    hours, papers = asked.hours, asked.topics & {"news", "filings"}
    said = hours.said if hours else vague_in(asked.text)
    if papers and not said and (around := re.search(AROUND_CLOSE, asked.text)):
        said = f"{around[0].strip()}에"
    span = asked.spans[0] if asked.spans else Span.of(facts.day)
    day = f"{span}{' 하루' if span.one_day else ''}의 사실이에요."
    if asked.older and asked.about and (hours or asked.within_day):
        return [f"시각마다의 시세는 {Span.of(facts.recent(asked.about[0]).since)}부터 저장되어 있어요. 아래는 {day}"]
    if asked.about and not hours and asked.says(LENGTH) and ("today" in asked.topics or asked.big_move):
        shown = "하루의 등락으로 고른 날이에요." if asked.big_move else day
        return [f"몇 분이나 몇 시간 동안 움직인 것만 따로 보지는 못해요. 아래는 {shown}"]
    if not said or asked.says(words.FILED_WHEN):
        return []
    apart = f"{said} {'나온 것' if papers else '있던 일'}만 따로 고르지는 못해요. 아래는"
    if papers:
        return [f"{apart} 최근 것부터예요."]
    if "today" not in asked.topics or asked.bought_vaguely:  # _not_judged 가 산 때를 더 적어 달라고 한다
        return []
    notes = []
    if not hours or asked.moment and asked.why:
        notes.append(f"{apart} {'그때의 가격과 ' if hours else ''}{day}")
    early = any(moment and each.since < START for each, moment in zip(hours.each if hours else (), asked.moments))
    if early and asked.about and not facts.unopened(asked.about[0]):
        notes.append(f"정규장이 열린 {spoken(START)}부터 봤어요.")
    untold = [each for each, moment in zip(hours.each if hours else (), asked.moments) if not moment]
    outside = [each for each in untold if each.until < START or each.since > END]
    if outside:
        whole = f"정규장은 {spoken(START)}부터 {spoken(END)}까지라서"
        notes.append(f"{whole} {', '.join(each.said for each in outside)} 얼마였는지는 답하지 못해요.")
    if coming := [spoken(each.since) for each in untold if each not in outside]:
        notes.append(f"{josa(', '.join(coming), '은/는')} 아직 오지 않았어요.")
    if untold and not asked.moment:
        notes[-1] += f" 아래는 {day}"
    return notes


def _left_out(names: Names, asked: Asked) -> list[str]:
    """답에 넣지 않은 종목, 그리고 관계와 지난 기록에서 가리지 못하는 것."""
    notes = []
    told = {*asked.about, *(stock for pair in asked.pairs for stock in pair)}
    if left := [names.name(stock) for stock in asked.named if stock not in told]:
        notes.append(f"{josa(', '.join(left), '은/는')} 넣지 않았어요. 종목을 나누어서 물어봐 주세요.")
    counts = (asked.pairs or "companions" in asked.topics) and not asked.group
    if counts and asked.says(words.FALLS) and not asked.says(words.RISES):
        notes.append("내린 날은 세지 않아요. 아래는 오른 날을 센 기록이에요.")
    lists = asked.topics & words.LIST_TOPICS and not asked.group
    if lists and any(when.of == "lists" and not re.fullmatch(words.TODAY, when.said) for when in asked.whens):
        notes.append("때를 골라서 답하지는 못해요. 아래는 저장된 자료 전체로 답한 거예요.")
    theirs = rf"(?:{words.words_of({'partners', 'related'})})\S?\s?(?:{words.BIG_MOVE})"  # "공급사가 5% 오른 날"
    if asked.big_move and asked.about and asked.says(theirs):
        notes.append(f"날은 {names.name(asked.about[0])}의 것만 골랐어요. 다른 회사는 이름을 적어서 물어봐 주세요.")
    others = [part for part in re.findall(r"[^?!.]+\W*", asked.text) if not re.search(words.OPENS_WHEN, part)]  # "장 해?"는 물음표까지 본다
    if "hours" in asked.topics and any(words.topics(part) & words.PRICE_TOPICS for part in others):  # "장 끝났어? 종가 얼마야?"
        notes.append("장이 열리는 시간만 적었어요. 시세는 따로 물어봐 주세요.")
    return notes


def _past_values(facts: Facts, asked: Asked) -> list[str]:
    """그때의 것은 알 수 없는 값. 지난 날의 시가총액이나 아직 정해지지 않은 종가다."""
    notes = []
    past = asked.spans or asked.says(words.BEYOND) and asked.says(words.WHICH_DAY)  # "시총 100조 넘은 날 있어?"
    for pattern, name, _ in words.VALUES if past and not asked.picked else ():
        if name and asked.says(pattern):
            instead = f" 아래는 {Span.of(facts.day)}의 값이에요." if asked.undated else ""
            notes.append(f"지난 날의 {josa(name, '은/는')} 알 수 없어요.{instead}")
    if asked.says(words.INDEX) and any(not span.one_day for span in asked.spans):
        notes.append("코스피와 코스닥은 하루의 등락만 알 수 있어서 넣지 않았어요.")
    elif asked.says(words.INDEX) and asked.older:
        notes.append(f"코스피와 코스닥의 등락은 {Span.of(facts.recent(asked.about[0]).since)}부터 알 수 있어서 넣지 않았어요.")
    past = past or asked.eve or asked.picked or asked.pairs or asked.says(rf"종가{BOUGHT}")  # "어제 종가에 샀으면 얼마 벌었어?"
    traded = not asked.about or any(map(facts.recent, asked.about))  # 저장된 첫날의 장이 열리기 전에는 지금까지의 값도 없다
    if asked.says(r"종가|마감\s?가|(?:얼마|몇\s?원)\S{0,2}\s?(?:끝났|마감)") and traded and not (past or facts.closed):
        notes.append("아직 장이 끝나지 않아서 종가는 정해지지 않았어요. 아래는 지금까지의 값이에요.")
    return notes


def _within_day(asked: Asked) -> list[str]:
    """하루 가운데의 때를 물었지만 물은 그대로는 답하지 못하는 것."""
    notes = []
    in_day = asked.moment and asked.moment[2] or any(asked.says(pattern) for pattern, _ in words.WHEN_IN_DAY) and not asked.older
    if in_day and asked.spans and not asked.spans[0].one_day:
        notes.append(f"하루 가운데의 때는 하루씩만 볼 수 있어요. 아래는 {Span.of(asked.spans[0].until)}의 사실이에요.")
    if asked.says(r"(?:몇\s?시|언제)\s?부터|시작") and asked.says(words.WHEN_IN_DAY[-1][0]) and not asked.passed:
        notes.append("언제부터라고 정해서 말하지는 못해요. 아래는 한 시간마다의 가격이에요.")
    return notes


def _not_sorted(names: Names, asked: Asked) -> list[str]:
    """종목을 갈래로 나누거나 골라 달라고 했지만 가릴 자료가 없는 것."""
    notes, lists = [], asked.topics & {"partners", "related", "companions"}
    if lists and asked.says(r"(?:코스피|코스닥)\s?(?:종목|상장|에)"):
        notes.append("코스피와 코스닥을 나누어 고르지는 못해요. 아래에는 함께 적었어요.")
    if "partners" in asked.topics and asked.about and asked.says(words.SORTS) and not item_in(asked.text):
        notes.append("장비나 소재처럼 갈래로 나누어 고르지는 못해요. 아래에는 함께 적었어요.")
    if asked.topics & {"partners", "related", "themes"} and asked.says(r"원\s?대(?![가-힣])"):
        notes.append("가격대로 나누어 고르지는 못해요. 아래에는 함께 적었어요.")
    if asked.says(words.AT_PEAK) and (asked.group or asked.themes):
        first = "내린" if asked.falling else "오른"
        notes.append(f"상한가나 신고가에 닿은 종목을 골라내지는 못해요. 아래는 많이 {first} 것부터예요.")
    if asked.says(words.ALONE) and asked.about and not (asked.stands or asked.group or asked.compares):
        who = josa(names.name(asked.about[0]), "은/는")
        notes.append(f"{who} 저장된 테마에 들어 있지 않아서 다른 종목과 견주지는 못해요.")
    return notes


def _not_judged(facts: Facts, asked: Asked) -> list[str]:
    """무엇을 더 적으면 답할 수 있는지와, 좋고 나쁨을 가리지 않는다는 말."""
    notes, kept = [], facts.recent(asked.about[0]) if asked.about else None
    if asked.says(words.WHY) and asked.seeks_days and kept and not (asked.why or asked.older):
        dated = f"날짜를 적어서 물어봐 주세요. 공시와 기사는 {Span.of(kept.since)}부터 저장되어 있어요."
        notes.append(f"그날들에 무슨 일이 있었는지는 {dated if facts.has.filings else '알 수 없어요. 지금 읽는 파일에는 공시와 뉴스가 없어요.'}")
    bought = asked.bought or asked.says(rf"(?:{words.BUYS}).*(?:벌|수익|손해|손익|이득|이익|잃|몇\s?(?:%|프로|퍼))")
    known = asked.whens or asked.hours or asked.reckons
    known = known or asked.says(words.AGAINST, words.BEFORE_OPEN, words.AFTER_HOURS, *(pattern for _, pattern in words.BOUGHT_AT))
    if bought and (asked.bought_vaguely or not known):
        when = "시각" if asked.hours or asked.says(words.TODAY, rf"(?<!\d){facts.day.day}일") else "날"
        notes.append(f"산 {when}이나 산 가격을 함께 적으면 그때부터 얼마나 달라졌는지 셈해 드려요.")
    traded = asked.says(words.VOLUME, words.TURNOVER, words.USUALLY) and not asked.says(words.SWINGS)
    alone = not (asked.picked or asked.hours or asked.whens or asked.themes or asked.says(words.BEFORE_OPEN, words.AFTER_HOURS))
    usual = asked.says(words.THAN_USUAL, words.USUALLY) or alone and asked.says(words.SURGED)
    if traded and usual and asked.about:
        if facts.only_day(asked.about[0]):
            notes.append(f"저장된 시세가 {Span.of(facts.day)} 하루뿐이라 평소와 견주지는 못해요.")
        elif facts.unopened(asked.about[0]):
            notes.append("끝난 거래일의 시세가 아직 저장되어 있지 않아서 평소와 견주지는 못해요.")
    if asked.says(words.JUDGED):
        notes.append("좋은 소식인지 나쁜 소식인지, 얼마나 중요한지는 가리지 않아요. 아래는 최근 것부터예요.")
    return notes
