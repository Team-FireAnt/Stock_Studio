"""주가가 움직인 날에 함께 있던 일을 모은다.

아는 것은 "그날 공시가 있었다", "같은 테마의 몇 종목이 함께 올랐다"까지다. 사실만 적고 원인이라고 말하지 않는다.
"""
from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..graph.relations import RelationBook, ThemeDef
from . import rules
from .news import NewsFinder
from .quotes import PCT_DIGITS
from .store import Store

MOVED_PCT = 2.0  # 순위 표에서는 이만큼 움직인 종목에만 적는다
MEMBERS_MIN, TOGETHER_MIN, TOGETHER_PCT = 4, 0.6, 1.0  # 테마의 4종목 이상을 알고, 그 60% 이상이 같은 쪽으로 1% 이상 움직였을 때
EACH_MAX = 3  # 한 종목에 적는 공시와 기사의 수

# 공시는 회사가 낸 것이고, 테마가 함께 움직인 것은 산업의 일이다. 기사는 제목만 보고 어느 쪽 이야기인지 알 수 없어서 나누지 않는다
LABELS = {"company": "회사 이슈", "industry": "산업 이슈", "news": "뉴스"}

Row = dict[str, Any]


def _reason(kind: str, text: str, source: str, t: int | None = None, link: str = "") -> Row:
    """types.ts 의 Reason."""
    return {"kind": kind, "label": LABELS[kind], "text": text, "source": source, "t": t, "link": link}


def theme_summary(theme: ThemeDef, moves: Mapping[str, float]) -> Row:
    """테마의 평균 등락률과 오른 종목 수. moves(종목코드 → 등락률%)에 있는 종목만 센다."""
    mine = [moves[m.symbol] for m in theme.members if m.symbol in moves]
    return {"name": theme.name, "change_pct": round(sum(mine) / len(mine), PCT_DIGITS) if mine else None,
            "up": sum(c > 0 for c in mine), "total": len(mine)}


def theme_reasons(symbol: str, book: RelationBook, moves: Mapping[str, float]) -> list[Row]:
    """이 종목이 든 테마가 이 종목과 같은 쪽으로 함께 움직였으면 적는다. 많이 함께한 테마부터."""
    move = moves.get(symbol)
    if not move:  # 오늘 체결이 없거나 전일과 같으면 함께 움직였다고 할 수 없다
        return []
    sign = 1 if move > 0 else -1
    found = []
    for theme in book.themes_of(symbol):
        mine = [moves[m.symbol] * sign for m in theme.members if m.symbol in moves]
        together = sum(c >= TOGETHER_PCT for c in mine)
        if len(mine) >= MEMBERS_MIN and together / len(mine) >= TOGETHER_MIN:
            # 그냥 오른 종목의 수(theme_summary)와 다를 수 있어서 얼마나 오른 것을 셌는지 적는다
            text = f"{theme.name} 테마 {len(mine)}종목 중 {together}종목이 함께 {TOGETHER_PCT:g}% 이상 {'올랐어요' if sign > 0 else '내렸어요'}"
            found.append((-together / len(mine), -len(mine), text))
    return [_reason("industry", text, "theme") for *_, text in sorted(found)]


@dataclass(slots=True)
class _Facts:
    """한 종목의 그날 공시와 기사."""

    disclosures: list[Row] = field(default_factory=list)
    news: list[Row] = field(default_factory=list)


class ReasonFinder:
    FRESH_S = 20  # 순위 표를 몇 초마다 다시 그려도 그 사이에는 같은 종목을 다시 찾지 않는다

    def __init__(self, store: Store, book: RelationBook, news: NewsFinder):
        self._store = store
        self._book = book
        self._news = news
        self._kept: dict[str, tuple[date, float, _Facts]] = {}  # 종목 → (날, 읽은 때, 내용)

    def find(self, symbols: Collection[str], day: date, moves: Mapping[str, float],
             at: int | None = None) -> dict[str, list[Row]]:
        """종목마다 그날 있던 일: 공시, 테마, 기사 순서. 종목이 몇 개든 DB 조회는 두어 번이다.

        at 을 주면 그때까지 알 수 있던 것만 적는다. moves 는 테마 종목들의 등락률(%)이다.
        """
        facts = self._read(symbols, day, at) if at is not None else self._recent(symbols, day)
        out = {}
        for s in symbols:
            news = [_reason("news", n["title"], "news", n["t"], n["origin"] or n["link"]) for n in facts[s].news]
            out[s] = facts[s].disclosures + theme_reasons(s, self._book, moves) + news
        return out

    def _recent(self, symbols: Collection[str], day: date) -> dict[str, _Facts]:
        now = time.monotonic()
        kept = {s: self._kept.get(s) for s in symbols}
        old = [s for s, k in kept.items() if not k or k[0] != day or now - k[1] > self.FRESH_S]
        if old:
            fresh = self._read(old, day, None)
            self._kept |= {s: (day, now, fresh[s]) for s in old}
        return {s: self._kept[s][2] for s in symbols}

    def _read(self, symbols: Collection[str], day: date, at: int | None) -> dict[str, _Facts]:
        since = rules.day_start(day)
        until = min(int(rules.now_kst().timestamp()) if at is None else at, since + 86_399)
        facts = {s: _Facts() for s in symbols}
        company = {s: self._store.universe.company(s) for s in symbols}  # 우선주의 공시는 보통주 코드로 저장되어 있다
        filings: dict[str, list[Row]] = defaultdict(list)
        for r in self._store.disclosures(sorted(set(company.values())), until, since=since, limit=2_000):
            if at is not None and not r["live"]:  # 나중에 채워 넣은 공시는 나온 시각을 모른다
                continue
            text = f"{r['title']} · {rules.kst(r['t']):%H:%M} 공시" if r["live"] else r["title"]
            known_at = r["t"] if r["live"] else None
            filings[r["symbol"]].append(_reason("company", text, "disclosure", known_at, r["link"]))
        for s in symbols:
            facts[s].disclosures = filings[company[s]][:EACH_MAX]
        for s, rows in self._news.of(symbols, until, since=since, seen_by=at, each=EACH_MAX).items():
            facts[s].news = rows
        return facts
