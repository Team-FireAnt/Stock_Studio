"""전략 실행 프로그램. 켜 둔 매매 전략을 돌리고, 기다리는 모의 주문을 시장 체결로 채운다.

    python -m app.trader

큐의 체결을 읽는 곳은 이 프로그램뿐이다(틱큐 명세 5). 둘을 켜도 하나만 일하고, 다른 하나는 기다리다가 앞의 것이 꺼지면 이어받는다.
모든 상태는 DB에 있다. 그래서 DB가 끊기면 하던 일을 모두 버리고, 이어지면 DB에 남은 데서 다시 시작한다.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import signal
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app import db, events, orders
from app.clients.market import MarketUnavailable
from app.live import market_queue, watch
from app.live.bar_feed import BarFeed
from app.live.leader import LeaderRelations
from app.live.market_queue import MarketQueue, RecentTrades
from app.live.paper_fills import PaperFills
from app.live.runner import Runner, Tools
from app.matching import MarketTrade
from app.services import Services, from_settings
from market_data import tick_queue
from market_data.config import Config
from market_data.metrics import REPORT_SECONDS, Usage
from shared import clock, settings

log = logging.getLogger(__name__)

_RESTART_SECONDS = 2
_LOCK_SECONDS = 5  # 혼자 일할 권리를 아직 가졌는지 보는 간격
_LONGEST_WAIT = 10
_PREPARED_AT_ONCE = 4
_LATE_SECONDS = 30  # 다음 봉까지 60초다. 판단이 이보다 늦으면 전략을 다른 서버로 나눌 때가 가깝다(틱큐 명세 9)
_FOCUS_FIELD = "strategy:trader"  # 수집기는 "strategy:"로 시작하는 칸의 종목을 가장 먼저 채운다. 일하는 것은 늘 하나라 이름도 하나다


class Trader:
    def __init__(self, services: Services, queue: Redis, *, config: Config, bars_url: str, folder: Path = settings.VAR / "work") -> None:
        self._services = services
        self._db = services.db
        self._redis = queue
        self._config = config
        self._bars_url = bars_url
        self._folder = folder
        self.runners: dict[str, Runner] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self.is_ready = asyncio.Event()
        self._usage = Usage()

    async def run(self) -> None:
        """취소될 때까지 돈다."""
        while True:
            try:
                async with self._alone() as conn:
                    await self._work(conn)
            except* db.UNAVAILABLE as error:
                log.warning("database is unavailable, starting over: %s", type(error.exceptions[0]).__name__)
            await asyncio.sleep(_RESTART_SECONDS)

    @contextlib.asynccontextmanager
    async def _alone(self) -> AsyncIterator[db.Connection]:
        async with await self._db.listen_connection() as conn:
            while not await db.value(conn, "SELECT pg_try_advisory_lock(%s, hashtext(current_schema()))", (db.TRADER_LOCK,)):
                await asyncio.sleep(_RESTART_SECONDS)
            yield conn

    async def _work(self, lock: db.Connection) -> None:
        services = self._services
        self.runners, self._tasks = {}, {}
        self.is_ready.clear()
        self._queue = MarketQueue(self._redis, self._config.trade_stream)
        self._recent = RecentTrades()
        async with asyncio.TaskGroup() as group:
            self._group = group
            self._fills = PaperFills(self._db, services.market, self._recent, group)
            self._tools = Tools(
                db=self._db, market=services.market, vm=services.alchemy.vm, feed=BarFeed(services.market, self._bars_url, group),
                recent=self._recent, relations=LeaderRelations(services.graph), folder=self._folder, preparing=asyncio.Semaphore(_PREPARED_AT_ONCE),
            )
            self._queue.start(await self._load_state("queue"))
            group.create_task(self._keep_lock(lock))
            group.create_task(self._listen())
            group.create_task(self._read_queue())
            group.create_task(self._tell_focus())
            for seconds, work in (
                (1, self._save_state),
                (1, lambda: orders.expire_old(self._db)),
                (3, lambda: watch.stop_after_loss(self._db, services.market)),
                (5, self._check_silence),
                (10, lambda: watch.save_profits(self._db, services.market)),
                (REPORT_SECONDS, self._report_load),
            ):
                group.create_task(self._every(seconds, work))

    async def _keep_lock(self, conn: db.Connection) -> None:
        while True:
            await conn.execute("SELECT 1")
            await asyncio.sleep(_LOCK_SECONDS)

    async def _every(self, seconds: float, work: Callable[[], Awaitable[None]]) -> None:
        while True:
            try:
                await work()
            except db.UNAVAILABLE:
                raise
            except MarketUnavailable:
                log.warning("market server is unavailable")
            except Exception:
                log.exception("a regular job failed")
            await asyncio.sleep(seconds)

    # --- 시장 체결 ---

    async def _read_queue(self) -> None:
        await self.is_ready.wait()  # 기다리는 주문을 알기 전에 읽으면, 꺼져 있던 동안의 체결을 그냥 흘려보낸다
        wait = 1
        while True:
            try:
                trades = await self._queue.read()
                wait = 1
            except market_queue.UNAVAILABLE as error:
                log.warning("queue is unavailable: %s", type(error).__name__)
                await asyncio.sleep(wait)
                wait = min(wait * 2, _LONGEST_WAIT)
                continue
            for trade in trades:
                self._take(trade)
            await asyncio.sleep(0)

    def _take(self, trade: MarketTrade) -> None:
        self._recent.add(trade)
        self._fills.take(trade)
        for runner in self.runners.values():
            if trade.code in runner.held:
                runner.take_trade(trade)

    async def _tell_focus(self) -> None:
        """켜 둔 전략이 보는 종목을 Redis에 적어 둔다. 수집기가 그 종목의 빠진 체결부터 채운다(틱큐 명세 7).

        채우는 순서만 정하는 일이라, 적지 못해도 전략은 멈추지 않는다.
        """
        await self.is_ready.wait()
        try:
            while True:
                codes = sorted({code for runner in self.runners.values() for code in runner.focus})
                with contextlib.suppress(RedisError, OSError):
                    await self._redis.hset(self._config.focus_key, _FOCUS_FIELD, json.dumps({"codes": codes, "t": int(clock.now())}))
                await asyncio.sleep(self._config.focus_seconds / 3)
        finally:
            with contextlib.suppress(RedisError, OSError):
                await self._redis.hdel(self._config.focus_key, _FOCUS_FIELD)

    # --- 다른 프로그램의 소식 ---

    async def _listen(self) -> None:
        async for event in events.listen(self._db):
            try:
                await self._on_event(event)
            except db.UNAVAILABLE:
                raise
            except Exception:
                log.exception("cannot handle a %s event", event["type"])

    async def _on_event(self, event: dict) -> None:
        match event["type"]:
            case "ready" | "resync":
                await self._fills.load()
                await self._load_runners()
                self.is_ready.set()
                log.info("working with %d strategies", len(self.runners))
            case "order":
                await self._fills.refresh(event["id"], event["code"])
                if runner := self.runners.get(event["live"]):
                    runner.take_order(event["id"])
            case "live":
                await self._refresh_runner(event["id"])
            case "strategy_position":
                for runner in self.runners.values():
                    if runner.strategy_id == event["strategy"]:
                        runner.match_account()

    # --- 켜 둔 전략 ---

    async def _load_runners(self) -> None:
        async with self._db.begin() as conn:
            rows = await db.many(conn, "SELECT id FROM live_runs WHERE state = 'on' ORDER BY started_t")
        for live_id in {row["id"] for row in rows} | set(self.runners):
            await self._refresh_runner(live_id)
        for runner in self.runners.values():
            runner.match_account()

    async def _refresh_runner(self, live_id: str) -> None:
        """켜졌으면 돌리고, 꺼졌으면 멈춘다. 계좌가 바뀌었으면(epoch) 새 계좌로 다시 시작한다."""
        async with self._db.begin() as conn:
            row = await db.one(conn, "SELECT * FROM live_runs WHERE id = %s", (live_id,))
        is_on = row is not None and row["state"] == "on"
        runner = self.runners.get(live_id)
        if runner is not None and not (is_on and row["epoch"] == runner.epoch):
            del self.runners[live_id]
            task = self._tasks.pop(live_id)
            task.cancel()
            await asyncio.wait([task])
            runner = None
        if is_on and runner is None:
            self.runners[live_id] = runner = Runner(self._tools, row)
            self._tasks[live_id] = self._group.create_task(runner.run())

    async def _check_silence(self) -> None:
        for runner in list(self.runners.values()):
            await runner.check_silence()

    async def _report_load(self) -> None:
        """얼마나 바쁜지 1분마다 로그에 남긴다. VM이 쓰는 CPU는 들어 있지 않다."""
        delays = sorted(self._tools.delays)
        self._tools.delays.clear()
        cpu, memory = self._usage.read()
        if delays:
            log.log(
                logging.WARNING if delays[-1] > _LATE_SECONDS else logging.INFO,
                "last minute: %d strategies, judged %.1fs after the bar (slowest %.1fs), cpu %.0f%%, memory %.0fMB",
                len(self.runners), delays[len(delays) // 2], delays[-1], cpu, memory,
            )  # fmt: skip

    # --- 어디까지 했는지 ---

    async def _load_state(self, name: str) -> str | None:
        async with self._db.begin() as conn:
            return await db.value(conn, "SELECT value FROM trader_state WHERE name = %s", (name,))

    async def _save_state(self) -> None:
        """읽은 큐의 자리와, 살아 있다는 표시."""
        async with self._db.begin() as conn:
            await conn.execute(
                "INSERT INTO trader_state (name, value, t) VALUES ('queue', %s, %s)"
                " ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value, t = EXCLUDED.t",
                (self._queue.position, clock.now()),
            )


def _bars_url() -> str:
    parts = urlsplit(settings.required("MARKET_SERVER_URL"))
    return urlunsplit(parts._replace(scheme="wss" if parts.scheme == "https" else "ws", path="/ws/market"))


async def _main() -> None:
    services = await from_settings(pool_size=6)
    config = Config(redis_url=settings.required("REDIS_URL"))
    queue = tick_queue.connect(config)
    work = asyncio.create_task(Trader(services, queue, config=config, bars_url=_bars_url()).run())
    for name in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(name, work.cancel)
    try:
        await work
    except asyncio.CancelledError:
        log.info("trader stopped")
    finally:
        await queue.aclose()
        await services.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_main())


if __name__ == "__main__":
    main()
