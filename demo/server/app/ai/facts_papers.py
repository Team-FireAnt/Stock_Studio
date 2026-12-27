"""저장된 공시와 기사. 기사 제목은 화면에만 보여 준다. 뉴스 API 약관이 AI 에 넣는 것을 막기 때문이다."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date

from ..alchemy.korean import josa
from ..market import rules
from .facts_base import Block, Line, Span
from .facts_hours import Hours
from .facts_words import SHOWN, Row, clock_of, day_name, moved

LATEST = 30  # 종목마다 읽는 공시와 기사의 수(StockPages). 이만큼 있으면 더 오래된 것이 있을 수 있다


@dataclass(frozen=True, slots=True)
class Kind:
    """공시나 기사의 한 종류. name 은 문장에 쓰는 이름이고, words 는 제목에서 찾는 정규식이다."""

    name: str
    words: str


class Papers(Hours):

    # ---- 공시 -------------------------------------------------------------------

    def filings(self, symbol: str, limit: int = SHOWN) -> Block:
        rows = self._market.pages.disclosures(symbol)
        lines = (*_filing_lines(rows, limit=limit), *_rest("공시", len(rows), limit))
        return Block("최근 공시", lines or (self._none_filed(symbol),))

    def filed(self, symbol: str, kind: Kind | None, span: Span | None, limit: int = SHOWN) -> Block:
        """종류나 기간을 정해서 물은 공시와 그 수. 없으면 없다고 말하고 최근 공시를 보여 준다."""
        rows = self._market.pages.disclosures(symbol)
        if not rows:
            return Block("물어본 공시", (self._none_filed(symbol),))
        found = [d for d in rows if _fits(d["title"], date.fromisoformat(d["day"]), kind, span)]
        head = Line(_count("공시", len(found), len(rows), kind, span, self._kept_since(symbol, rows), limit=limit))
        return Block("물어본 공시", (head, *_filing_lines(found or rows, limit=limit)))

    def last_filed(self, symbol: str, kind: Kind) -> Line | None:
        """그 종류의 마지막 공시가 언제 나왔는지. 없으면 None."""
        last = next((d for d in self._market.pages.disclosures(symbol) if re.search(kind.words, d["title"])), None)
        return last and Line(f"마지막으로 저장된 {kind.name} 공시: {day_name(last['day'])} {last['title']}", last["link"])

    def filed_at(self, symbol: str, span: Span | None = None, kind: Kind | None = None) -> Block:
        """가장 최근 공시가 나온 시각과, 그 뒤로 얼마나 움직였는지. span 과 kind 를 주면 그 안에서 찾는다."""
        filed, title = self._market.pages.disclosures(symbol), "공시가 나온 때"
        rows = [d for d in filed if _fits(d["title"], date.fromisoformat(d["day"]), kind, span)]
        if not filed:
            return Block(title, (self._none_filed(symbol),))
        if not rows:  # "오늘 공시 몇 시에 나왔어?"라고 물었지만 오늘 것은 없다
            what = f"{kind.name} 공시" if kind else "공시"
            none = Line(_too_early("공시", self._kept_since(symbol, filed), span)
                        or f"{_came(span)}{what}는 저장된 자료에 없어요. 아래는 마지막 공시예요.")
            return Block(title, (none, *self.filed_at(symbol).lines))
        day = date.fromisoformat(rows[0]["day"])
        titles = {d["title"] for d in rows if d["day"] == rows[0]["day"]} if kind else {""}
        known = [r for r in self._market.reasons(symbol, None if day == self.day else self._end_of(day))
                 if r["source"] == "disclosure" and r["t"] and any(name in r["text"] for name in titles)]
        if not known:
            unknown = Line("공시가 나온 시각은 저장되어 있지 않아요. 아래는 그날의 공시예요.")
            return Block(title, (unknown, *self._filed_in(symbol, Span.of(day))))
        lines = [Line(f"{day_name(day)} {r['text']}.", r["link"]) for r in known]
        came = clock_of(known[0]["t"])
        if came >= rules.REGULAR_CLOSE:
            lines.insert(1, Line("정규장이 끝난 뒤에 나왔어요."))
        elif self.stored(symbol, Span.of(day)):
            lines.insert(1, self.stretch(symbol, day, came, rules.REGULAR_CLOSE))
        return Block(title, tuple(lines))

    def filed_days(self, symbol: str, span: Span | None = None, kind: Kind | None = None) -> Block:
        """공시가 나온 날마다 종가가 전날보다 얼마나 움직였는지. 공시 때문에 움직였다는 말이 아니다."""
        what, titles = f"{kind.name} 공시" if kind else "공시", {}
        filed = self._market.pages.disclosures(symbol)
        if not self.has.filings:
            return Block("공시가 나온 날", (self._none_filed(symbol),))
        if filed and (early := _too_early("공시", self._kept_since(symbol, filed), span)):
            return Block("공시가 나온 날", (Line(early),))
        moves = {r["day"]: r["change_pct"] for r in self._changes(symbol, self.recent(symbol))}
        for d in filed:
            if d["day"] in moves and _fits(d["title"], date.fromisoformat(d["day"]), kind, span):
                titles.setdefault(d["day"], []).append(d["title"])
        head = f"시세가 저장된 {len(moves)}일 가운데 {_came(span)}{what}가 나온 날은"
        if not titles:
            return Block("공시가 나온 날", (Line(f"{head} 없어요."),))
        up, only = sum(moves[day] > 0 for day in titles), f" 최근 {SHOWN}일만 적었어요." if len(titles) > SHOWN else ""
        rose = (f"종가가 전날보다 오른 날은 {f'{up}일이에요' if up else '없어요'}. 공시가 나온 시각은 따지지 않았어요."
                f"{self._so_far([{'day': day} for day in titles])}")
        each = [Line(f"{day_name(day)}: {moved(moves[day])}. {', '.join(dict.fromkeys(titles[day]))}") for day in titles]
        return Block("공시가 나온 날", (Line(f"{head} {len(titles)}일이에요. {rose}{only}"), *each[:SHOWN]))

    def _filed_in(self, symbol: str, span: Span) -> list[Line]:
        """그 기간에 나온 공시. 없으면 없다는 한 줄. 모으기 시작한 날보다 앞에서 시작한 기간이면 언제부터의 것인지도 적는다."""
        rows = self._market.pages.disclosures(symbol)
        found, since = [d for d in rows if date.fromisoformat(d["day"]) in span], self._kept_since(symbol, rows)
        lines = _filing_lines(found, " 공시") or [
            Line(f"{_came(span)}공시는 저장된 자료에 없어요.") if self.has.filings else self._none_filed(symbol)]
        return [*lines, *([Line(f"공시는 {day_name(since)}부터 저장되어 있어요.")] if since and span.since < since else [])]

    def _kept_since(self, symbol: str, papers: Sequence[Row]) -> date | None:
        """공시나 기사(papers)를 모으기 시작한 날. 체결과 함께 모으기 시작했다. 그보다 오래된 것이 있으면 그날이다."""
        recent = self.recent(symbol)
        days = [rules.day_of(p["t"]) if "t" in p else date.fromisoformat(p["day"]) for p in papers[-1:]]
        return min([*days, *([recent.since] if recent else [])], default=None)

    def _none_filed(self, symbol: str) -> Line:
        return Line(f"{self._name(symbol)}의 공시는 저장된 자료에 없어요." if self.has.filings else "지금 읽는 파일에는 공시가 없어요.")

    # ---- 기사 -------------------------------------------------------------------

    def articles(self, symbol: str, limit: int = SHOWN) -> Block:
        """제목에 이 종목이 나온 기사."""
        rows = self._market.pages.news(symbol)
        none = Line(f"{josa(self._name(symbol), '이/가')} 제목에 나온 기사는 저장된 자료에 없어요." if self.has.news
                    else "지금 읽는 파일에는 뉴스가 없어요.")
        return Block("제목에 이 종목이 나온 기사", (*_news_lines(rows, limit), *_rest("기사", len(rows), limit)) or (none,))

    def reported(self, symbol: str, kind: Kind | None, span: Span | None, instead: bool = True,
                 limit: int = SHOWN) -> Block:
        """종류나 때를 정해서 물은 기사와 그 수. 없을 때 instead 면 최근 기사를 대신 보여 준다."""
        block, rows = self.articles(symbol), self._market.pages.news(symbol)
        if not rows:
            return block
        found = [n for n in rows if _fits(n["title"], rules.day_of(n["t"]), kind, span)]
        if found and not instead:  # 까닭을 물었을 때는 몇 건인지 물은 것이 아니다
            return replace(block, lines=(*_news_lines(found, limit), *_rest("기사", len(found), limit)))
        head = Line(_count("기사", len(found), len(rows), kind, span, self._kept_since(symbol, rows), instead, limit))
        return replace(block, lines=(head, *_news_lines(found or (rows if instead else []), limit)))

    # ---- 종목 정보 ----------------------------------------------------------------

    def has_profile(self, symbol: str, part: str) -> bool:
        """종목 정보 탭에 그 자료가 있는지. part 는 company, financials, dividends 가운데 하나다."""
        return bool(self._market.pages.profile(symbol)[part])


def _fits(title: str, day: date, kind: Kind | None, span: Span | None) -> bool:
    return (kind is None or re.search(kind.words, title) is not None) and (span is None or day in span)


def _came(span: Span | None) -> str:
    """ "12월 23일에 나온 "이나 "12월 1일부터 12월 25일까지 나온 ". 기간이 없으면 빈 글."""
    return "" if span is None else f"{span}{'에' if span.one_day else ''} 나온 "


def _too_early(noun: str, since: date | None, span: Span | None) -> str:
    """공시나 기사(noun)를 모으기 시작한 날(since)보다 앞의 것을 물었으면 알 수 없다는 말. 아니면 빈 글."""
    if not since or not span or span.until >= since:
        return ""
    return f"{josa(noun, '은/는')} {day_name(since)}부터 저장되어 있어서 {span}{'' if span.one_day else '의 것'}은 알 수 없어요."


def _count(noun: str, found: int, read: int, kind: Kind | None, span: Span | None, since: date | None,
           instead: bool = True, limit: int = SHOWN) -> str:
    """찾은 공시나 기사가 몇 건인지. noun 은 "공시"나 "기사"이고, since 는 모으기 시작한 날이다."""
    what = f"저장된 {noun} 가운데 {_came(span)}{f'{kind.name} ' if kind else ''}{noun}" if kind or span else f"저장된 {noun}"
    more = f" 최근 {LATEST}건까지만 읽어서 더 있을 수 있어요." if read >= LATEST else ""
    early = since and (span.since < since if span else not found)
    more += f" {josa(noun, '은/는')} {day_name(since)}부터 저장되어 있어요." if early else ""
    if not found:
        none = _too_early(noun, since, span) or f"{josa(what, '은/는')} 없어요.{more}"
        return none + (f" 아래는 최근 {josa(noun, '이에요/예요')}." if instead else "")
    return f"{josa(what, '은/는')} {found}건이에요.{more}" + (f" 최근 {limit}건만 적었어요." if found > limit else "")


def _rest(noun: str, count: int, limit: int) -> list[Line]:
    """모두 적지 못했으면 그렇다는 한 줄."""
    many = f"저장된 {noun} {count}건 가운데 " if count < LATEST else ""
    return [Line(f"{many}최근 {limit}건만 적었어요. 나머지는 뉴스·공시 탭에서 볼 수 있어요.")] if count > limit else []


def _news_lines(rows: Sequence[Row], limit: int) -> list[Line]:
    return [Line(f"{day_name(rules.day_of(n['t']))} {rules.kst(n['t']):%H:%M} {n['title']} ({n['source']})", n["link"])
            for n in rows[:limit]]


def _filing_lines(rows: Sequence[Row], called: str = "", limit: int = SHOWN) -> list[Line]:
    """공시마다 한 줄. 같은 날 같은 제목으로 여러 건 나왔으면 한 줄로 합치고 몇 건인지 적는다."""
    same = Counter((d["day"], d["title"]) for d in rows)
    links = {(d["day"], d["title"]): d["link"] for d in reversed(rows)}
    lines = [Line(f"{day_name(day)}{called}: {title}" + (f" ({n}건)" if n > 1 else ""), links[day, title])
             for (day, title), n in same.items()]
    return lines[:limit]
