"""종목 화면에 쓰는 자료: 상세, 봉, 체결, 호가, 거래 현황, 뉴스, 공시, 기업 정보."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import numpy as np

from . import profile, rules
from .candles import (MINUTES_OF, TICK, BarTuple, PastBars, day_bar, last, off_hours, page, period_start, periods, regular,
                      resample, tick_page, tuples)
from .flow import daily_rows, day_flow
from .live import LiveDay
from .memo import Memo
from .quotes import CLOCK_SLACK_S, in_order, pct, shown_books, ticks
from .reasons import theme_summary
from .store import Store

if TYPE_CHECKING:
    from .service import MarketService

RECENT_S = 600
SNAPSHOT_TRADES = 30


class StockPages:
    """종목코드가 종목 마스터에 있는 것은 부르는 쪽(api/market.py)이 확인한다. 시세가 없는 종목은 빈 값으로 답한다."""

    def __init__(self, market: MarketService, store: Store, today: LiveDay, past: PastBars):
        self._market = market
        self._store = store
        self._today = today
        self._past = past
        self._older = Memo(200, seconds=600)

    # ---- 시세 ----

    def detail(self, symbol: str) -> dict[str, Any]:
        """types.ts 의 StockDetail."""
        board, stock = self._today.board, self._store.universe.by_symbol[symbol]
        quote = self._market.quote(symbol)
        daily = self.daily(symbol)
        period = {"low": min(d["low"] for d in daily), "high": max(d["high"] for d in daily),
                  "days": len(daily)} if daily else None
        return quote | {
            "value_rank": board.value_rank(symbol), "shares": stock.shares,
            "shares_day": self._store.universe.as_of.isoformat(), "period": period, "off_hours": self._off_hours(symbol),
            "themes": [theme_summary(t, board.moves) for t in self._market.book.themes_of(symbol)],
            "reasons": self._market.reasons(symbol), "volume_ratio": self._market.volume_ratio(symbol),
            "has_data": self._market.has_data(symbol), "watched": symbol in self._market.watchlist.symbols(),
        }

    def _off_hours(self, symbol: str) -> dict[str, Any] | None:
        """보여 주는 날의 정규장이 끝난 뒤로 마지막으로 체결된 가격. 다음 날 장이 열리기 전까지의 것도 센다.

        등락률은 체결된 날의 전일 종가와 견준다.
        """
        # 저장된 거래일이 아직 없으면 보여 주는 날은 오늘이고, 정규장은 열리기 전이다
        start = rules.at(self._today.board.day, rules.REGULAR_DATA_END if self._store.days() else rules.NXT_OPEN)
        end = self._now() + CLOCK_SLACK_S
        if start >= end:
            return None
        if self._store.has.trades:
            rows = in_order(self._store.trades([symbol], start, end, newest_first=True, limit=20))[["ts", "price"]]
        else:
            rows = self._store.minute_bars([symbol], start, end, all_hours=True)[["t", "close"]]
        if not len(rows):
            return None
        t, price = (int(n) for n in rows[-1])
        return {"price": price, "change_pct": pct(price, self.prev_close(symbol, rules.day_of(t))), "t": t}

    def candles(self, symbol: str, tf: str, count: int, before: float | None, *, all_hours: bool = False) -> dict[str, Any]:
        """types.ts 의 Candles. all_hours 면 분봉에 정규장 밖의 봉도 넣는다. 틱에는 언제나 들어 있다."""
        days, base = self._store.days(), None
        if tf == TICK:
            until = self._now() + CLOCK_SLACK_S
            bars, more = tick_page(self._with_today(days), lambda a, b: in_order(self._store.trades([symbol], a, b)), until, count,
                                   before)
        elif tf in MINUTES_OF:
            def read(some: Sequence[date]) -> list[np.ndarray]:
                return [resample(b, d, MINUTES_OF[tf]) for d, b in zip(some, self._bars(symbol, some, all_hours))]

            some, opens = (self._with_today(days), rules.NXT_OPEN) if all_hours else (days, rules.REGULAR_OPEN)
            bars, more = page(some, read, opens, 390 // MINUTES_OF[tf], count, before)
        elif tf == "1d":
            bars, more = page(days, lambda some: self._day_bars(symbol, some), rules.REGULAR_OPEN, 1, count, before)
            if not more:  # 체결이 저장된 날이 모자라면 그 앞은 오래된 일봉으로 잇는다
                bars, more = last(tuples(self._older_days(symbol)) + bars, count, before)
        else:
            rows = np.concatenate([self._older_days(symbol), *self._day_bars(symbol, days)])
            bars, more = last(tuples(periods(rows, tf)), count, before)
            base = self._without_today(rows, tf)
        shown = rules.day_of(bars[-1][0]) if bars else self._today.board.day
        prev = None if tf in ("1w", "1mo", "1y") else self.prev_close(symbol, shown)  # 긴 봉의 앞 종가는 바로 앞의 봉에 있다
        return {"symbol": symbol, "tf": tf, "prev_close": prev, "bars": bars, "more": more, "base": base}

    def _with_today(self, days: Sequence[date]) -> Sequence[date]:
        """정규장이 열리기 전에도 오늘 체결은 있을 수 있다."""
        now = rules.now_kst()
        early = now.date() not in days and rules.is_trading_day(now.date()) and now.time() >= rules.NXT_OPEN
        return [*days, now.date()] if early else days

    def _older_days(self, symbol: str) -> np.ndarray:
        days = self._store.days()
        first = days[0] if days else rules.now_kst().date()
        return self._older.get((symbol, first), lambda: self._store.older_days(symbol, first))

    def _without_today(self, days: np.ndarray, tf: str) -> BarTuple | None:
        """지금 주·월·년 봉에서 보여 주는 날을 뺀 것. 화면이 여기에 실시간 일봉을 더해 지금 봉을 만든다."""
        today = self._today.board.day
        start = rules.at(period_start(today, tf), rules.REGULAR_OPEN)
        mine = days[(days["t"] >= start) & (days["t"] < rules.at(today, rules.REGULAR_OPEN))]
        return tuples(periods(mine, tf))[0] if len(mine) else None

    def _bars(self, symbol: str, days: Sequence[date], all_hours: bool = False) -> list[np.ndarray]:
        """날마다의 1분봉. 보여 주는 날의 정규장은 화면의 다른 숫자와 같도록 메모리에 있는 것을 쓴다."""
        live = {d: b for d in days if (b := self._today.bars(symbol, d)) is not None}
        if all_hours:
            for d, b in live.items():
                early, late = off_hours(self._store, symbol, d, self._now() + CLOCK_SLACK_S)
                live[d] = np.concatenate([early, b, late])
        rest = [d for d in days if d not in live]
        past = dict(zip(rest, self._past.read(symbol, rest, rules.now_kst().date())))
        return [live[d] if d in live else past[d] if all_hours else regular(past[d], d) for d in days]

    def _day_bars(self, symbol: str, days: Sequence[date]) -> list[np.ndarray]:
        return [day_bar(b, d) for d, b in zip(days, self._bars(symbol, days))]

    def daily(self, symbol: str) -> list[dict[str, Any]]:
        """저장된 모든 날의 하루 기록(types.ts 의 DailyRow), 최신부터."""
        days = self._store.days()
        return daily_rows(days, self._bars(symbol, days), lambda day: self.prev_close(symbol, day))

    def trades(self, symbol: str, limit: int, at: int | None = None) -> list[dict[str, Any]]:
        """최근 체결, 최신부터. 정규장 밖의 것도 준다."""
        day = self._today.board.day if at is None else self._market.day_at(at)
        if day is None:
            return []
        until = self._now() if at is None else at
        rows = None
        for start in (until - RECENT_S, rules.at(day, rules.NXT_OPEN)):  # 최근 10분에 모자라면 그날 처음부터 찾는다
            rows = self._store.trades([symbol], start, until + CLOCK_SLACK_S, limit=limit, newest_first=True,
                                      recv_until=None if at is None else at * 1_000_000)
            if len(rows) == limit:
                break
        return ticks(in_order(rows)[::-1], lambda d: self.prev_close(symbol, d))

    def orderbook(self, symbol: str, at: int | None = None) -> dict[str, Any] | None:
        """마지막 호가. 최근 10분에 없으면 그날 처음부터 찾는다."""
        day = self._today.board.day if at is None else self._market.day_at(at)
        if day is None:
            return None
        until, opened = self._now() if at is None else at, rules.at(day, rules.NXT_OPEN)
        known = None if at is None else at * 1_000_000
        for start in (until - RECENT_S, opened):
            if known is None:
                found = next(iter(self._store.books_latest([symbol], start)), None)
            else:
                found = self._store.book_asof(symbol, known, max_age_s=until - start)
            if found:
                return shown_books(self._store, [found], until + CLOCK_SLACK_S, recv_until=known)[0]
        return None

    def snapshot(self, symbol: str, at: int | None = None) -> dict[str, Any]:
        """types.ts 의 Snapshot."""
        return {"at": self._now() if at is None else at, "quote": self._market.quote(symbol, at),
                "book": self.orderbook(symbol, at), "trades": self.trades(symbol, SNAPSHOT_TRADES, at),
                "volume_ratio": self._market.volume_ratio(symbol, at)}

    def flow(self, symbol: str, day: date | None = None) -> dict[str, Any]:
        """types.ts 의 Flow. 투자자별 매매는 수집하지 않아 넣지 않는다."""
        day = day or self._today.board.day
        trades = self._store.trades([symbol], rules.at(day, rules.NXT_OPEN), rules.at(day, rules.ALL_DATA_END))
        return day_flow(day, trades, self.prev_close(symbol, day), self.daily(symbol))

    # ---- 글로 된 자료 ----

    def news(self, symbol: str) -> list[dict[str, Any]]:
        """제목에 종목 이름이 나온 기사(types.ts 의 NewsItem), 최신부터."""
        return [{"t": r["t"], "title": r["title"], "link": r["origin"] or r["link"], "source": _press(r)}
                for r in self._market.news.of([symbol], self._now()).get(symbol, [])]

    def disclosures(self, symbol: str) -> list[dict[str, Any]]:
        """types.ts 의 Disclosure, 최신부터. 우선주면 같은 회사 보통주의 공시다."""
        keys = ("t", "day", "rcept_no", "symbol", "title", "filer", "link")
        return [{k: r[k] for k in keys} | {"name": r["corp_name"]}
                for r in self._store.disclosures([self._store.universe.company(symbol)], self._now(), limit=30)]

    def profile(self, symbol: str) -> dict[str, Any]:
        """types.ts 의 Profile."""
        owner = self._store.universe.company(symbol)
        parts = (self._store.dart_details(owner, api) for api in ("company", "fnlttSinglAcnt", "alotMatter"))
        stock = self._store.universe.by_symbol[owner]
        of = None if owner == symbol else {"symbol": owner, "name": stock.name, "market": stock.market}
        return profile.build(symbol, *parts, of=of, collects=self._store.has.filings)

    # ---- 도우미 ----

    def prev_close(self, symbol: str, day: date) -> int | None:
        """그날의 등락률을 세는 전날 종가."""
        return self._store.prev_closes(day).get(symbol)

    def _now(self) -> int:
        return int(rules.now_kst().timestamp())


def _press(article: dict[str, Any]) -> str:
    """기사를 낸 곳. 언론사 이름은 수집하지 않으므로 원문 주소의 도메인을 쓴다."""
    try:
        return urlsplit(article["origin"] or article["link"]).netloc.removeprefix("www.")
    except ValueError:  # 주소가 깨진 기사 하나 때문에 목록 전체가 안 나오지 않게 한다
        return "출처 모름"
