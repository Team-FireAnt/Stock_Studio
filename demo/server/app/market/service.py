"""시장 서비스. 지금과 과거의 시세를 다른 부분(전략, 그래프, AI, 화면)에 알려 준다.

`at`(epoch 초)을 받는 함수는 그때까지 **도착한** 자료만 쓴다. `at` 이 없으면 메모리에 있는 지금 값을 바로 준다.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence, Set
from dataclasses import asdict
from datetime import date
from typing import Any

import numpy as np

from ..config import Settings
from ..contracts import MICRO
from ..db import patient
from ..graph.relations import RelationBook, ThemeDef
from ..hub import Hub
from ..saved import Saved
from . import rules
from .candles import PastBars, regular
from .live import LiveDay, LiveFeed
from .matrix import MARKETS, MINUTES, DayMatrix, IndexHistory
from .memo import Memo
from .news import NewsFinder
from .quotes import Board, bars_at, make_quote, pct, prices_at, quote_at, session_trades
from .ranking import Filters, UsualVolume, rank, sparks
from .reasons import MOVED_PCT, ReasonFinder, theme_summary
from .search import StockNames
from .stock_pages import StockPages
from .store import GRACE_S, Store
from .watchlist import Watchlist

log = logging.getLogger("stock-studio.market")

USUAL_DAYS = 5  # 거래량은 최근 5거래일 평균과 견준다
STATUS_PERIOD_S = 5
RECHECK_PERIOD_S = 600


class MarketService:
    """만들 때 오늘(시세가 저장된 마지막 날)을 읽어 두므로, start 를 부르기 전에도 값을 물어볼 수 있다."""

    def __init__(self, settings: Settings, store: Store, saved: Saved, hub: Hub, book: RelationBook, index: IndexHistory):
        store.keep_in(settings.data_dir / "cache")
        self.book = book
        self.watchlist = Watchlist(saved, store.symbols)
        self._settings = settings
        self._store = store
        self._hub = hub
        self._today = LiveDay(store)
        self._feed = LiveFeed(store, hub, self._today)
        self._matrices = Memo(8)
        self._past = PastBars(store)
        self._usual: UsualVolume | None = None  # 켠 뒤에 천천히 계산한다. 그전까지 거래량 배수는 모르는 값이다
        self._names = StockNames(store.universe)
        self.news = NewsFinder(store, self._names)
        self._reasons = ReasonFinder(store, book, self.news)
        self._index = index
        self._quality = Memo(8, seconds=20)
        self._tasks: list[asyncio.Task[None]] = []
        self.pages = StockPages(self, store, self._today, self._past)

    async def start(self) -> None:
        jobs = self._feed.run(), self._keep_usual(), self._send_status(), self._recheck()
        self._tasks = [asyncio.create_task(job) for job in jobs]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _keep_usual(self) -> None:
        """보여 주는 날이 바뀔 때마다 평소 거래량을 다시 계산한다."""
        while True:
            if self._usual is None or self._usual.made_from != self._usual_from(self.day):
                try:
                    self._usual = await self._store.run(self._usual_for, self.day)
                except Exception as e:
                    log.warning("평소 거래량을 계산하지 못해 잠시 뒤 다시 합니다: %.200r", e)
            await asyncio.sleep(STATUS_PERIOD_S)

    def _usual_from(self, day: date) -> tuple:
        return day, *((d, self._store.changes(d)) for d in self._days_before(day))

    def _usual_for(self, day: date) -> UsualVolume:
        with patient():
            made_from, past = self._usual_from(day), self._days_before(day)[::-1]
            return UsualVolume(day, made_from, [(self.matrix(d), self._store.whole_minutes(d)) for d in past])

    async def _recheck(self) -> None:
        """끝난 날의 체결이 나중에 바뀌었는지 가끔 본다. 바뀌었으면 기억해 둔 계산이 저절로 버려진다."""
        while True:
            try:
                await self._store.run(self._store.recheck)
            except Exception as e:
                log.warning("지난 날의 시세가 바뀌었는지 보지 못했습니다. 나중에 다시 봅니다: %.200r", e)
            await asyncio.sleep(RECHECK_PERIOD_S)

    async def _send_status(self) -> None:
        while True:
            try:
                self._hub.publish("status", self.status())
            except Exception as e:  # 저장된 날이 아직 하나도 없으면 상태를 만들 때도 DB 를 읽는다
                log.warning("상태를 보내지 못해 잠시 뒤 다시 보냅니다: %.200r", e)
            await asyncio.sleep(STATUS_PERIOD_S)

    # ---- 날짜 ----

    @property
    def day(self) -> date:
        """시세를 보여 주는 날. 새 거래일의 첫 정규장 체결이 저장되면 저절로 넘어간다."""
        return self._today.board.day

    def day_at(self, at: float) -> date | None:
        """at 에 보여 줬을 날. 저장된 첫날보다 앞이면 None."""
        days = [d for d in self._store.days() if rules.at(d, rules.REGULAR_OPEN) <= at]
        return days[-1] if days else None

    def _days_before(self, day: date) -> list[date]:
        return [d for d in self._store.days() if d < day][-USUAL_DAYS:]

    def matrix(self, day: date) -> DayMatrix:
        """그날의 [종목 × 분] 배열. 최근에 쓴 8일은 기억해 둔다. 받은 배열은 고치지 않는다."""
        if day == self.day:
            return self._today.matrix()
        return self._matrices.get((day, self._store.changes(day)), lambda: DayMatrix(self._store, day).load())

    # ---- 종목 하나 ----

    def quote(self, symbol: str, at: float | None = None) -> dict[str, Any] | None:
        """types.ts 의 Quote. 종목 마스터에 없는 종목이면 None."""
        stock = self._store.universe.get(symbol)
        if at is None or not stock:
            return self._today.board.quote(symbol)
        day = self.day_at(at)
        return quote_at(self._store, stock, day, int(at)) if day else make_quote(stock, None, None)

    def last_price(self, symbol: str) -> int | None:
        """지금 가격. 오늘 체결이 없으면 전일 종가다."""
        quote = self._today.board.quote(symbol)
        return quote["price"] if quote else None

    def has_data(self, symbol: str, days: Sequence[date] | None = None) -> bool:
        """시세를 모으고 있는 종목인지. 보여 주는 날이나 그 앞 5거래일에 체결이 있었으면 그렇게 본다.

        지난 기간을 다시 볼 때는 days 를 준다. 지금은 거래가 멈춘 종목이어도 그때 체결이 있었으면 볼 수 있다.
        """
        if days is not None:
            return self._store.traded(symbol, days)
        return symbol in self._stored()

    def _stored(self) -> Set[str]:
        """지금 쓸 수 있는 시세가 있는 종목."""
        return self._today.board.index.keys() | (self._usual.symbols if self._usual else set()) | set(self._store.symbols)

    def change_pct(self, symbol: str, at: float | None = None) -> float | None:
        return self.changes([symbol], at).get(symbol)

    def changes(self, symbols: list[str], at: float | None = None) -> dict[str, float]:
        """종목코드 → 전일 대비 등락률(%). 그때까지 체결이 없었거나 전일 종가를 모르는 종목은 빠져 있다."""
        if at is None:
            moves = self._today.board.moves
            return {s: moves[s] for s in symbols if s in moves}
        day = self.day_at(at)
        prev = self._store.prev_closes(day) if day else {}
        known = [s for s in symbols if s in prev]
        prices = prices_at(self._store, known, day, int(at)) if known else {}
        return {s: pct(price, prev[s]) for s, price in prices.items()}

    def volume_ratio(self, symbol: str, at: float | None = None) -> float | None:
        """끝난 분까지의 거래량이 최근 5거래일 같은 시각 평균의 몇 배인지. 계산 중이거나 견줄 날이 없으면 None."""
        if at is None:
            board = self._today.board
            i = board.index.get(symbol)
            return None if i is None else _known(self._ratios(board)[i])
        day = self.day_at(at)
        if not day:
            return None
        ended = min((int(at) - rules.at(day, rules.REGULAR_OPEN)) // 60, MINUTES) * 60
        past = self._days_before(day)
        bars = (regular(b, d) for d, b in zip(past, self._past.read(symbol, past, rules.now_kst().date())))
        usual = [int(b["volume"][b["t"] < rules.at(d, rules.REGULAR_OPEN) + ended].sum())
                 for d, b in zip(past, bars) if len(b) and self._store.whole_minutes(d) * 60 >= ended]
        if self._store.has.trades:
            trades = session_trades(self._store, symbol, day, int(at))
            volume = int(trades["volume"][trades["ts"] < rules.at(day, rules.REGULAR_OPEN) + ended].sum())
        else:
            volume = int(bars_at(self._store, [symbol], day, int(at))["volume"].sum())
        return round(volume * len(usual) / sum(usual), 2) if sum(usual) else None

    def _ratios(self, board: Board) -> np.ndarray:
        usual = self._usual
        return usual.ratio(board) if usual and usual.day == board.day else np.full(len(board.symbols), np.nan)

    def reasons(self, symbol: str, at: float | None = None) -> list[dict[str, Any]]:
        """그날 함께 있던 일(types.ts 의 Reason). 뉴스(source 가 news)는 약관 때문에 AI 에 넘기면 안 된다."""
        at = None if at is None else int(at)
        day = self.day if at is None else self.day_at(at)
        if not day:
            return []
        mates = {symbol, *(m.symbol for t in self.book.themes_of(symbol) for m in t.members)}
        return self._reasons.find([symbol], day, self.changes(sorted(mates), at), at)[symbol]

    # ---- 시장 전체 ----

    def index_pct(self, at: float | None = None) -> dict[str, float | None]:
        """시장별 등락률(%), 모르면 None. at 을 주면 전략이 그때 보는 값이다. 끝나고 2초가 지난 봉까지만 들어가므로 종가는 15:31:02 부터
        들어간다."""
        unknown: dict[str, float | None] = dict.fromkeys(MARKETS)
        if at is None:
            return unknown | {card["market"]: card["change_pct"] for card in self._today.board.indices["items"]}
        day = self.day_at(at)
        minute = min((int(at) - GRACE_S - rules.at(day, rules.REGULAR_OPEN)) // 60, MINUTES) - 1 if day else -1
        if minute < 0:
            return unknown
        return {m: None if micro is None else micro / (MICRO // 100) for m, micro in self._index.at(day, minute).items()}

    def indices(self) -> dict[str, Any]:
        """types.ts 의 Indices."""
        return self._today.board.indices

    def ranking(self, sort: str = "value", filters: Filters = Filters(), limit: int = 100) -> dict[str, Any]:
        """types.ts 의 Ranking."""
        board = self._today.board
        ratios, watched = self._ratios(board), self.watchlist.symbols()
        symbols = [s for s in rank(board, ratios, sort, filters, watched) if s in self._store.universe][:limit]
        quotes = [board.quote(s) for s in symbols]
        moved = [q["symbol"] for q in quotes if abs(q["change_pct"] or 0) >= MOVED_PCT]
        reasons = self._reasons.find(moved, board.day, board.moves)
        prev = np.array([q["prev_close"] or np.nan for q in quotes])
        rows = []
        for n, (quote, spark) in enumerate(zip(quotes, sparks(self._today.closes(symbols, board.minute), prev)), 1):
            s = quote["symbol"]
            i = board.index.get(s)
            rows.append(quote | {
                "rank": n, "spark": spark, "reason": next(iter(reasons.get(s, ())), None),
                "surge_pct": None if i is None else _known(board.surge_pct[i]),
                "volume_ratio": None if i is None else _known(ratios[i]),
                "themes": [t.name for t in self.book.themes_of(s)], "watched": s in watched})
        total = int((board.market != "").sum())
        return {"day": board.day.isoformat(), "at": board.at, "sort": sort, "total": total, "rows": rows}

    def themes(self) -> list[dict[str, Any]]:
        """types.ts 의 Theme 목록. 많이 오른 테마부터, 등락률을 모르는 테마는 끝에 둔다."""
        found = [self._theme(t) for t in self.book.themes]
        return sorted(found, key=lambda t: (t["change_pct"] is None, -(t["change_pct"] or 0)))

    def theme(self, theme: ThemeDef) -> dict[str, Any]:
        """types.ts 의 Theme. 종목은 많이 오른 것부터."""
        moves = self._today.board.moves
        stocks = [self._store.universe.by_symbol[m.symbol] for m in theme.members]
        members = [{"symbol": s.symbol, "name": s.name, "market": s.market, "change_pct": moves.get(s.symbol)}
                   for s in stocks]
        members.sort(key=lambda m: (m["change_pct"] is None, -(m["change_pct"] or 0)))
        return self._theme(theme) | {"members": members}

    def _theme(self, theme: ThemeDef) -> dict[str, Any]:
        return theme_summary(theme, self._today.board.moves) | {"note": theme.note, "members": []}

    def search(self, text: str) -> list[dict[str, Any]]:
        """types.ts 의 SearchItem 목록. 시세가 없는 종목도 나온다."""
        keys = ("symbol", "name", "market", "price", "change_pct")
        found = [self._today.board.quote(s.symbol) for s in self._names.find(text)]
        return [{k: q[k] for k in keys} | {"has_data": self.has_data(q["symbol"])} for q in found]

    def watched_quotes(self) -> list[dict[str, Any]]:
        """관심 종목의 Quote, 담은 순서대로."""
        return [q for s in self.watchlist.symbols() if (q := self._today.board.quote(s))]

    # ---- 상태 ----

    def status(self) -> dict[str, Any]:
        """types.ts 의 Status."""
        now, board = rules.now_kst(), self._today.board
        return {
            "mode": self._settings.mode, "label": self._store.label, "has": asdict(self._store.has), "now": int(now.timestamp()),
            "day": board.day.isoformat(), "days": [d.isoformat() for d in self._store.days()],
            "phase": rules.phase(now), "phase_label": rules.phase_label(now), "feed": self._feed.state(now),
            "symbols": len(self._stored()), "ai": "claude" if self._settings.anthropic_api_key else "rules",
            "slack": bool(self._settings.slack_webhook_url),
        }

    def pipeline(self, day: date | None = None) -> dict[str, Any]:
        """types.ts 의 Pipeline. 체결을 모으는 저장소에서는 하루치를 다 훑는 조회라 결과를 잠시 기억해 둔다."""
        day = day or self.day
        found = self._quality.get(day, lambda: self._read_quality(day)) if self._store.has.trades else self._read_quality(day)
        return {"day": day.isoformat(), "days": [d.isoformat() for d in self._store.days()], **found,
                "poll": self._feed.poll_stats(), "clients": self._hub.clients}

    def _read_quality(self, day: date) -> dict[str, Any]:
        """체결을 모으는 저장소면 분마다 얼마나 모았는지, 파일이면 어떤 봉이 들어 있는지."""
        if not self._store.has.trades:
            return {"total": None, "minutes": [], "worst": [], "tables": [],
                    "files": [asdict(f) for f in self._store.files], "bars": self._store.coverage(day)}
        with patient():
            found, minutes, tables = (self._store.quality_by_symbol(day), self._store.quality_by_minute(day),
                                      self._store.table_sizes())
        keys = ("symbol", "trades", "duplicates", "missing", "missing_pct")
        worst = [{k: r[k] for k in keys} | {"name": self._store.universe.name(r["symbol"])} for r in found["worst"]]
        return {"total": found["total"], "minutes": minutes, "worst": worst, "tables": tables, "files": [], "bars": []}


def _known(value: float) -> float | None:
    """nan 은 JSON 에 넣을 수 없으므로 모르는 값(null)으로 바꾼다."""
    return None if np.isnan(value) else float(value)
