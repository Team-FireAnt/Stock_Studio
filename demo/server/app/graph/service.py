"""지식 그래프 화면에 보내는 두 가지.

- graph: 한 종목을 둘러싼 그림. 납품 관계, 테마, 시장, 그날의 공시와 뉴스
- history: 앞 종목이 크게 오른 날마다 뒤 종목이 이어서 올랐는지 센 기록

둘 다 있었던 일만 모은다. 누가 누구를 움직였다고 말하지 않는다.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date
from functools import cache, partial
from statistics import median
from typing import Any, Protocol

import numpy as np

from ..db import patient, side_by_side
from ..market import rules
from ..market.matrix import closing_change
from ..market.memo import Memo
from ..market.news import NewsFinder
from ..market.quotes import MARKET_NAMES, pct
from ..market.reasons import theme_summary
from ..market.search import StockNames
from ..market.store import Store
from .relations import RelationBook, Supply, ThemeDef, ThemeMember

# 한 그림에 그리는 개수. 여기에 시장 하나를 더해도 24개를 넘지 않는다. 더 많으면 이름이 겹쳐 읽기 어렵다.
# 자리가 없어서 뺀 납품사는 folded 에 적어 보내고, 화면은 목록에서 모두 보여 준다
STOCKS = 14  # 가운데 종목까지 모두
PARTNERS = 9  # 그 가운데 납품하거나 납품받는 회사
PEERS = 4  # 테마 하나에서 더 보여 주는 종목
THEMES = 3
EVENTS = 6

MAX_PCT = 30.0  # 하루 가격제한폭. 기록을 셀 때 이보다 크게 오른 날은 묻지 않는다
ROUNDING = 1e-9  # 나눗셈 오차 때문에 딱 3% 오른 것을 놓치지 않게 한다

# 사건은 있었지만 세지 않은 까닭. 뒤에 "사건 2번"이 붙는다
TOO_LATE = "장 마감이 가까워 끝까지 지켜볼 수 없던"
CUT_SHORT = "그 뒤 기록이 모자란"
NO_TRADES = "뒤 종목이 거래되지 않은"


class Market(Protocol):
    """시세 쪽(MarketService)에서 빌려 쓰는 것. at 을 주면 그때까지 도착한 값이고, 비우면 지금 값이다."""

    @property
    def day(self) -> date:
        """지금 시세를 보여 주는 날."""

    def day_at(self, at: float) -> date | None:
        """at 에 보여 줬을 날. 저장된 첫날보다 앞이면 None."""

    def changes(self, symbols: list[str], at: float | None = None) -> Mapping[str, float]:
        """종목마다 전일 대비 등락률(%). 모르는 종목은 빠져 있다."""

    def index_pct(self, at: float | None = None) -> Mapping[str, float | None]:
        """시장마다 등락률(%). at 을 주면 이미 끝난 봉까지의 값이다."""

    def status(self) -> Mapping[str, Any]:
        """types.ts 의 Status."""


@dataclass(frozen=True, slots=True)
class Rule:
    """앞 종목이 전일보다 leader_pct % 오른 뒤 within_min 분 안에 뒤 종목이 follow_pct % 더 오르면 따라 오른 것으로 센다."""

    leader_pct: float
    follow_pct: float
    within_min: int


@dataclass(frozen=True, slots=True)
class Event:
    """앞 종목이 크게 오른 날 하루. types.ts 의 EdgeHistory.rows 한 줄."""

    day: str
    t: int
    leader_pct: float
    followed: bool
    delay_s: int | None
    best_pct: float
    leader_close_pct: float | None
    follower_close_pct: float | None
    market_pct: float | None


@dataclass(frozen=True, slots=True)
class DayRecord:
    """하루를 살펴본 결과. 사건이 없던 날은 둘 다 비어 있다."""

    event: Event | None = None
    left_out: str = ""  # 사건이 있었지만 세지 않은 까닭


class GraphService:
    def __init__(self, store: Store, market: Market, book: RelationBook):
        self._store, self._market, self._book = store, market, book
        self._news = NewsFinder(store, StockNames(store.universe))
        # 끝난 날의 답은 기억해 두고, 그날의 체결이 나중에 바뀌었을 때만 다시 구한다
        self._past = Memo(20_000)  # (앞 종목, 뒤 종목, 규칙, 날, 바뀐 횟수) → 살펴본 결과
        self._closing = Memo(1_000)  # (날, 바뀐 횟수) → 종가의 시장별 등락률

    # ---- 그림 -----------------------------------------------------------------

    def graph(self, symbol: str, at: int | None = None) -> dict[str, Any]:
        """types.ts 의 Graph. at 까지 알려진 관계, 가격, 사건만 넣는다. at 을 비우면 지금이다."""
        now = int(rules.now_kst().timestamp())
        if at is not None and at >= now:
            at = None  # 아직 오지 않은 시각은 지금으로 본다
        until = now if at is None else at
        today = rules.day_of(until)

        supplies = [s for s in (*self._book.supplies_to(symbol), *self._book.supplied_by(symbol)) if s.since <= today]
        partners = {s.supplier if s.customer == symbol else s.customer for s in supplies}
        themes = self._themes(symbol, today)
        moves = self._market.changes(sorted({symbol, *partners, *(m.symbol for t in themes for m in t.members)}), at)

        def liveliest(symbols: Iterable[str]) -> list[str]:
            """많이 움직인 종목부터. 시세를 모르는 종목은 뒤로 보낸다."""
            return sorted(symbols, key=lambda s: (s not in moves, -abs(moves.get(s, 0)), s))

        # 확인한 관계부터, 그 가운데 테마도 같은 곳부터 그린다. 오늘 움직인 폭만 보면 급등하기 전에는 없던 종목이 급등한 뒤에야 나타난다
        verified = {company for s in supplies if s.verified for company in (s.supplier, s.customer)}
        alike = Counter(m.symbol for t in themes for m in t.members)
        ranked = sorted(liveliest(partners), key=lambda p: (p not in verified, -alike[p]))
        shown = [symbol, *ranked[:PARTNERS]]
        for theme in themes:
            others = liveliest(m.symbol for m in theme.members if m.symbol not in shown)
            shown += others[: min(PEERS, STOCKS - len(shown))]
        folded = [p for p in ranked if p not in shown]
        known = [*shown, *folded]
        day = self._market.day if at is None else self._market.day_at(at)
        events = self._events(symbol, shown[1:], rules.day_start(day or today), until)

        stocks = self._store.universe.by_symbol
        market = stocks[symbol].market
        nodes = [_node(s, "stock", stocks[s].name, symbol=s, change_pct=moves.get(s)) for s in known]
        nodes += [_node(f"theme:{t.name}", "theme", t.name, change_pct=theme_summary(t, moves)["change_pct"]) for t in themes]
        nodes.append(_node(f"market:{market}", "market", MARKET_NAMES[market], change_pct=self._market.index_pct(at)[market]))
        edges = [_edge("supplies", s.supplier, s.customer, s.item, **_proof(s))
                 for s in supplies if s.supplier in known and s.customer in known]
        edges += [_edge("theme", m.symbol, f"theme:{t.name}", m.why, **_proof(m)) for t in themes for m in t.members if m.symbol in known]
        edges.append(_edge("market", symbol, f"market:{market}", "상장"))
        for node, edge in events[:EVENTS]:
            nodes.append(node)
            edges.append(edge)
        return {"center": symbol, "at": until, "nodes": nodes, "edges": edges, "folded": folded,
                "note": self._graph_note(len(partners), len(events))}

    def _themes(self, symbol: str, today: date) -> list[ThemeDef]:
        """이 종목이 든 테마. 구성 종목은 그날까지 알려진 것만 남긴다."""
        known = [replace(t, members=tuple(m for m in t.members if m.since <= today)) for t in self._book.themes_of(symbol)]
        return [t for t in known if any(m.symbol == symbol for m in t.members)][:THEMES]

    def _events(self, symbol: str, others: list[str], since: int, until: int) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """since 부터 until 까지 받은 공시와 뉴스를 (점, 선)으로. 앞에서부터 보여 준다."""
        company = self._store.universe.company
        drawn = {company(s): s for s in (*others, symbol)}  # 우선주의 공시는 보통주 코드로 저장되어 있다
        filings = self._store.disclosures(sorted(drawn), until, since=since, seen_by=until, limit=100)
        own = [_filing(symbol, d) for d in filings if d["symbol"] == company(symbol)]
        theirs = [_filing(drawn[d["symbol"]], d) for d in filings if d["symbol"] != company(symbol)]
        titles: dict[str, dict[str, Any]] = {}
        for n in self._news.of([symbol], until, since=since, seen_by=until, each=100).get(symbol, []):
            titles.setdefault(n["title"], n)  # 여러 곳에서 같은 제목으로 낸 기사는 하나만 보여 준다
        news = [_article(symbol, n) for n in titles.values()]
        # 한 종류가 자리를 다 차지하지 않게 두 개씩 먼저 고른다
        return [*own[:2], *news[:2], *theirs[:2], *own[2:], *news[2:], *theirs[2:]]

    def _graph_note(self, partners: int, events: int) -> str:
        notes = []
        if not partners:
            notes.append("이때까지 확인한 납품 관계가 없는 종목이에요.")
        if events > EVENTS:
            notes.append(f"공시와 뉴스는 {events}건 가운데 {EVENTS}건만 보여 줘요.")
        if not (self._store.has.news or self._store.has.filings):
            notes.append("지금 읽는 파일에는 공시와 뉴스가 없어서 관계와 등락률만 보여 줘요.")
        return " ".join(notes)

    # ---- 함께 움직인 기록 ---------------------------------------------------------

    def history(self, leader: str, follower: str, leader_pct: float = 3.0, follow_pct: float = 1.0,
                within_min: int = 30) -> dict[str, Any]:
        """types.ts 의 EdgeHistory. 저장된 날을 모두 살펴보고 최근 날부터 준다."""
        return self.histories(leader, [follower], Rule(leader_pct, follow_pct, within_min))[0]

    def histories(self, leader: str, followers: Sequence[str], rule: Rule = Rule(3.0, 1.0, 30)) -> list[dict[str, Any]]:
        """뒤 종목마다의 EdgeHistory. 하루의 봉을 한꺼번에 읽어서 한 쌍씩 묻는 것보다 빠르다."""
        today = rules.now_kst().date()

        def examine(day: date) -> list[DayRecord | None]:
            read = cache(lambda: self._store.session_bars([leader, *followers], day))  # 기억해 둔 답이 없을 때만 읽는다

            def look(follower: str) -> DayRecord | None:
                return self._examine(leader, follower, rule, day, read())

            if day >= today:
                return [look(f) for f in followers]
            changes = self._store.changes(day)
            return [self._past.get((leader, f, rule, day, changes), partial(look, f)) for f in followers]

        with patient():
            days = side_by_side(examine, self._store.days(), workers=4)
        return [self._counted(leader, follower, rule, [day[i] for day in days]) for i, follower in enumerate(followers)]

    def _counted(self, leader: str, follower: str, rule: Rule, days: list[DayRecord | None]) -> dict[str, Any]:
        seen = [r for r in days if r is not None]
        events = [r.event for r in reversed(seen) if r.event]
        delays = [e.delay_s for e in events if e.delay_s is not None]
        skipped = Counter(r.left_out for r in seen if r.left_out)
        left_out = f"{', '.join(f'{why} 사건 {n}번' for why, n in skipped.items())}은 세지 않았어요." if skipped else ""
        return {
            "from": self._ref(leader), "to": self._ref(follower), "rule": asdict(rule),
            "days": len(seen), "events": len(events), "followed": len(delays),
            "median_delay_s": median(delays) if delays else None,
            "rows": [asdict(e) for e in events],
            "left_out": left_out, "note": self._history_note(follower, len(seen), left_out),
        }

    def _examine(self, leader: str, follower: str, rule: Rule, day: date, bars: np.ndarray) -> DayRecord | None:
        """하루의 1분봉을 살펴본다. 앞 종목의 시세나 전일 종가가 없어서 볼 수 없는 날은 None.

        1분봉의 고가로 본다. 그 분 안에 한 번이라도 닿았으면 오른 것이다. 같은 분 안에서는 어느 쪽이 먼저인지 알 수 없으므로
        뒤 종목은 그 분의 마지막 가격을 기준으로 삼고 다음 분부터 본다.
        """
        prev = self._store.prev_closes(day)
        ahead, behind = (bars[bars["symbol"] == s.encode()] for s in (leader, follower))
        if leader not in prev or not len(ahead):
            return None
        rise = _rise(ahead["high"], prev[leader])
        hits = np.flatnonzero(rise >= rule.leader_pct - ROUNDING)
        if not len(hits):
            return DayRecord()

        start = int(ahead["t"][hits[0]])
        end = start + rule.within_min * 60  # 지켜보는 마지막 봉이 시작하는 시각
        last = max(int(b["t"][-1]) for b in (ahead, behind) if len(b))
        if end >= rules.at(day, rules.CLOSING_AUCTION):  # 동시호가 때는 가격이 움직이지 않아 온전히 지켜본 것이 아니다
            return DayRecord(left_out=TOO_LATE)
        if last <= end:
            return DayRecord(left_out=CUT_SHORT)
        before = behind[behind["t"] <= start]
        window = behind[(behind["t"] > start) & (behind["t"] <= end)]
        if not len(before) and not len(window):
            return DayRecord(left_out=NO_TRADES)

        base = before["close"][-1] if len(before) else window["open"][0]  # 그때까지 체결이 없었으면 그 뒤 첫 가격
        gain = _rise(window["high"], base)
        reached = window["t"][gain >= rule.follow_pct - ROUNDING]
        closed = last >= rules.at(day, rules.REGULAR_CLOSE)  # 종가까지 저장된 날
        return DayRecord(Event(
            day=day.isoformat(), t=start, leader_pct=round(float(rise[hits[0]]), 6),
            followed=len(reached) > 0, delay_s=int(reached[0]) - start if len(reached) else None,
            best_pct=round(float(gain.max()), 6) if len(gain) else 0.0,
            leader_close_pct=_close_pct(ahead, prev[leader]) if closed else None,
            follower_close_pct=_close_pct(behind, prev.get(follower)) if closed else None,
            market_pct=self._market_close_pct(day, self._store.universe.by_symbol[follower].market) if closed else None))

    def _market_close_pct(self, day: date, market: str) -> float | None:
        """그날 종가의 시장 등락률(%). 화면의 지수와 같은 규칙으로 센다. 지수를 모르면 None."""
        if not self._store.has.index:
            return None
        if day == self._market.day:
            return self._market.index_pct()[market]
        changes = self._closing.get((day, self._store.changes(day)), lambda: closing_change(self._store, day))
        return round(changes[market] * 100, 4)

    def _history_note(self, follower: str, days: int, left_out: str) -> str:
        notes = ["과거에 함께 움직인 기록이에요. 한쪽이 다른 쪽을 움직였다는 뜻은 아니에요."]
        if not days:
            notes.append("앞 종목의 시세가 저장된 날이 없어서 셀 수 없었어요.")
        if left_out:
            notes.append(left_out)
        market = MARKET_NAMES[self._store.universe.by_symbol[follower].market]
        notes.append(f"시장 등락률은 뒤 종목이 상장된 {market} 기준이에요." if self._store.has.index
                     else "지금 읽는 파일에는 지수가 없어서 시장 등락률은 비워 뒀어요.")
        return " ".join(notes)

    def _ref(self, symbol: str) -> dict[str, str]:
        """types.ts 의 StockRef."""
        stock = self._store.universe.by_symbol[symbol]
        return {"symbol": symbol, "name": stock.name, "market": stock.market}


# ---- 점과 선 ------------------------------------------------------------------


def _node(id: str, kind: str, name: str, *, symbol: str | None = None, change_pct: float | None = None, t: int | None = None,
          link: str = "") -> dict[str, Any]:
    return {"id": id, "kind": kind, "name": name, "symbol": symbol, "change_pct": change_pct, "t": t, "link": link}


def _edge(kind: str, start: str, end: str, label: str, *, source: str = "", link: str = "", checked: str = "", since: str = "",
          verified: bool = True) -> dict[str, Any]:
    return {"id": f"{start}>{end}:{label}", "from": start, "to": end, "kind": kind, "label": label, "source": source,
            "link": link, "checked": checked, "since": since, "verified": verified}


def _proof(r: Supply | ThemeMember) -> dict[str, Any]:
    return {"source": r.source, "link": r.link, "checked": r.checked.isoformat(), "since": r.since.isoformat(), "verified": r.verified}


def _filing(symbol: str, d: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    id = f"filing:{d['rcept_no']}"
    received = d["t"] if d["live"] else None  # 나중에 채워 넣은 공시는 언제 나왔는지 모른다
    return (_node(id, "event", d["title"], symbol=symbol, t=received, link=d["link"]),
            _edge("event", id, symbol, "공시", source="DART", link=d["link"], since=d["day"]))


def _article(symbol: str, n: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """기사는 제목에 종목 이름이 나온 것을 프로그램이 이은 것이라, 사람이 확인한 관계가 아니다."""
    id, link = f"news:{n['link']}", n["origin"] or n["link"]
    return (_node(id, "event", n["title"], symbol=symbol, t=n["t"], link=link),
            _edge("event", id, symbol, "뉴스", source="제목에 종목 이름이 나온 기사", link=link,
                  since=rules.day_of(n["t"]).isoformat(), verified=False))


# ---- 계산 --------------------------------------------------------------------


def _rise(prices: np.ndarray, base: int) -> np.ndarray:
    """base 에서 얼마나 올랐는지(%)."""
    return (prices.astype("f8") / float(base) - 1) * 100


def _close_pct(bars: np.ndarray, prev: int | None) -> float | None:
    """그날 마지막 가격의 전일 대비 등락률(%)."""
    return pct(float(bars["close"][-1]), prev) if len(bars) else None
