"""서버가 켜질 때 한 번 만드는 것들. 모든 API 는 `svc: Services = Depends(services)` 로 받아 쓴다."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import date
from functools import partial

from fastapi import Request

from .ai.service import AiService
from .community import Community
from .config import Settings
from .contracts import CompileEnv
from .db import Database, patient
from .engine.service import TradingService
from .graph.relations import RelationBook
from .graph.service import GraphService
from .hub import Hub
from .market import rules, universe
from .market.candle_store import CandleStore
from .market.matrix import IndexHistory
from .market.service import MarketService
from .market.store import Store
from .saved import Saved
from .strategies import CHECK_SYMBOL, StrategyBook

log = logging.getLogger("stock-studio")


class Services:
    def __init__(self, settings: Settings, stocks: universe.Universe):
        self.settings = settings
        self.universe = stocks
        self.store = CandleStore(settings.sample_dir, stocks) if settings.is_sample else Store(Database(settings), stocks)
        self.saved = Saved(settings.data_dir / "studio.db")
        self.strategies = StrategyBook(self.saved)
        self.hub = Hub()
        self.community = Community(self.saved, self.hub)
        self.book = RelationBook.load(stocks)
        self.index = IndexHistory(self.store, settings.data_dir / "cache")
        self.market = MarketService(settings, self.store, self.saved, self.hub, self.book, self.index)
        self.graph = GraphService(self.store, self.market, self.book)
        self.trading = TradingService(self)
        self.ai = AiService(self)

    @classmethod
    async def open(cls, settings: Settings) -> Services:
        stocks = universe.load_bundled()
        if not settings.is_sample:  # 파일의 시세는 지난 것이라 오늘 자 종목 마스터가 필요 없다. 인터넷 없이도 켜진다
            today = rules.now_kst().date()
            try:
                stocks = await universe.download(today)
            except Exception as e:  # 받지 못해도 이름표는 있으므로 켠다
                log.warning("오늘 자 종목 마스터를 받지 못해 %s 자를 씁니다: %s", stocks.as_of, e)
        with patient():
            svc = await asyncio.to_thread(cls, settings, stocks)
        if rules.CLOCK_SHIFT_S:  # 시계를 되돌려 켰다. 지난번에 쓴 글이 앞날의 글로 보이지 않게 한다
            svc.community.not_after(int(rules.now()))
        svc.hub.attach()
        await svc.market.start()
        await svc.trading.start()
        return svc

    async def close(self) -> None:
        await self.trading.stop()
        await self.market.stop()
        self.saved.close()
        self.store.close()

    @property
    def check_symbol(self) -> str:
        """종목을 정하지 않은 전략을 검사할 때 대신 넣어 보는 종목. 시세가 있으면 어느 것이든 된다."""
        return next(iter(self.store.symbols), CHECK_SYMBOL)

    def compile_env(self, symbol: str | None = None, days: Sequence[date] | None = None) -> CompileEnv:
        """지금의 거래 헌법과 관계 표로 컴파일할 준비. 지난 날들에 돌릴 코드면 days 를 준다. 그러면 지금은 거래가 멈춘 종목도
        그때 체결이 있었으면 쓸 수 있다."""
        has_data = self.market.has_data if days is None else partial(self.market.has_data, days=days)
        return CompileEnv(universe=self.universe, relations=self.book, limits=self.trading.limits(), symbol=symbol,
                          price_of=self.market.last_price, has_data=has_data, has_index=self.store.has.index)


def services(request: Request) -> Services:
    return request.app.state.svc
