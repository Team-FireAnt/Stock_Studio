"""프로그램이 함께 쓰는 것을 한데 묶는다. 시험에서는 바깥 서버를 부르는 것만 대역으로 바꿔 만든다."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app import assistant, brokers, config, db, mailer, throttle
from app.assistant import Assistant
from app.backtest.store import ResultStore
from app.brokers import Broker
from app.brokers.keys import KeyBox
from app.clients.alchemy import AlchemyClient
from app.clients.graph import GraphClient
from app.clients.market import MarketClient
from app.members import Members
from shared import settings


@dataclass
class Services:
    db: db.Database
    market: MarketClient
    graph: GraphClient
    alchemy: AlchemyClient
    mailer: mailer.Mailer
    members: Members
    brokers: Mapping[str, Broker]
    keys: KeyBox
    results: ResultStore
    assistant: Assistant
    public_url: str
    writes: throttle.Throttle
    ai_uses: throttle.Throttle

    async def close(self) -> None:
        await self.mailer.flush()
        await self.assistant.close()
        await self.market.close()
        await self.graph.close()
        await self.db.close()


async def from_settings(*, pool_size: int) -> Services:
    """환경 변수로 만든다. 시험 자료를 쓰는 환경에서는 SQL 파일도 적용한다."""
    url = settings.required("APP_DATABASE_URL")
    if settings.optional("MARKET_SOURCE") == "sample":
        await db.apply_sql(url)
    database = db.Database(url, size=pool_size)
    await database.open()
    public_url = settings.optional("PUBLIC_URL", "http://localhost:5273")
    sender = mailer.from_settings()
    alchemy = AlchemyClient()
    market = MarketClient(settings.required("MARKET_SERVER_URL"))
    graph_url = settings.required("GRAPH_SERVER_URL")
    graph = GraphClient(graph_url, live_url=f"{graph_url.replace('http', 'ws', 1)}/graph/live")
    return Services(
        db=database,
        market=market,
        graph=graph,
        alchemy=alchemy,
        mailer=sender,
        members=Members(database, sender, secret=settings.required("SESSION_SECRET"), public_url=public_url),
        brokers=brokers.available_brokers(),
        keys=KeyBox(settings.required("BROKER_KEY_SECRET")),
        results=ResultStore(settings.VAR / "results"),
        assistant=assistant.from_key(alchemy, market, graph, settings.optional("ANTHROPIC_API_KEY")),
        public_url=public_url,
        writes=throttle.Throttle(config.WRITES_PER_MINUTE, 60, "짧은 시간에 너무 많이 써서 잠시 막았으니 1분 뒤에 다시 해 주세요."),
        ai_uses=throttle.Throttle(config.AI_PER_HOUR, 3_600, f"한 시간에 {config.AI_PER_HOUR}번까지 물어볼 수 있으니 잠시 뒤에 다시 보내 주세요."),
    )
