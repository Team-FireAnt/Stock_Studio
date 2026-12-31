"""1분마다 서버와 시세가 살아 있는지 보고, 멈추면 운영하는 사람에게 알린다(명세 6번): `python -m market_data.watcher`

서버가 둘이면 서로를 보게 한다. 꺼진 서버는 스스로 알릴 수 없기 때문이다. 무엇을 볼지는 MARKET_WATCH로 고른다.
세 번 이어서 잘못됐을 때 한 번, 돌아왔을 때 한 번 보낸다. 메일에는 서버 주소와 키를 넣지 않는다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
from collections.abc import Awaitable, Callable, Mapping
from datetime import date
from pathlib import Path
from typing import NamedTuple

import httpx
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data import config as configuration
from market_data import db, operator_mail, tick_queue
from market_data.collector import moment_of
from market_data.config import Config
from market_data.db_writer import GROUP
from market_data.minute_store import MinuteStore
from shared import clock, market_calendar, settings

log = logging.getLogger(__name__)

MISSES = 3
CHECK_SECONDS = 10.0  # 이만큼 답이 없으면 멈춘 것으로 본다
LATE_BARS_SECONDS = 1_800  # 저녁 채우기를 기다리는 시간이 끝나고 이만큼 지나도 1분봉이 없으면 늦은 것이다
BUSY = (((8, 0), (8, 50)), ((9, 0), (15, 20)), ((15, 40), (20, 0)))
"""체결이 끊임없이 오는 시간. 그 사이(장전과 마감 동시호가)에는 원래 조용해서 "시세가 없다"고 알리지 않는다."""

NAMES = {
    "queue": "시세 큐(Redis)",
    "storage": "시세 저장소(ClickHouse)",
    "trades": "새 체결",
    "storing": "체결 저장",
    "minute_bars": "1분봉 저장",
    "market_server": "시세 서버",
    "app_server": "서비스 서버",
    "trader": "전략 실행",
    "backtest_worker": "백테스트 실행",
    "graph_server": "지식 그래프 서버",
}


class Result(NamedTuple):
    is_well: bool | None  # None이면 지금은 알 수 없다. 멈춘 것으로도 돌아온 것으로도 세지 않는다
    detail: str = ""


UNKNOWN = Result(None)


def busy_since(now: float) -> int | None:
    """체결이 끊임없이 와야 하는 시간이면 그 시간이 시작한 때. 아니면 None."""
    day = clock.to_kst(now).date()
    if market_calendar.is_trading_day(day):
        for begin, end in BUSY:
            if clock.at(day, *begin) <= now < clock.at(day, *end):
                return clock.at(day, *begin)
    return None


class Checks:
    """하나씩 물어본다. 다른 것이 멈춰서 알 수 없으면 UNKNOWN이다. 한 가지 일로 메일이 여러 번 가지 않게 한다."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._queue = tick_queue.connect(config)
        self._http = httpx.AsyncClient(timeout=CHECK_SECONDS)
        self._store: MinuteStore | None = None
        kinds: dict[str, Callable[[], Awaitable[dict[str, Result]]]] = {
            "queue": self._check_queue, "storage": self._check_storage, "trades": self._check_trades, "storing": self._check_storing, "minute_bars": self._check_minute_bars,
            "market_server": self._check_market_server, "app_server": self._check_app_server, "graph_server": self._check_graph_server,
        }  # fmt: skip
        wanted = [name.strip() for name in config.watch.split(",") if name.strip()]
        if unknown := [name for name in wanted if name not in kinds]:
            raise SystemExit(f"expected MARKET_WATCH to list some of {', '.join(kinds)} but got {', '.join(unknown)}")
        self._checks = [kinds[name] for name in wanted]
        self._urls = {name: settings.required(f"{name.upper()}_URL") for name in wanted if name.endswith("_server")}

    async def run(self) -> dict[str, Result]:
        found: dict[str, Result] = {}
        for results in await asyncio.gather(*(check() for check in self._checks)):
            found |= results
        return found

    async def close(self) -> None:
        await self._http.aclose()
        await self._queue.aclose()

    # --- 큐와 저장 ---

    async def _check_queue(self) -> dict[str, Result]:
        try:
            await self._queue.ping()
        except tick_queue.UNAVAILABLE:
            return {"queue": Result(False, "답하지 않는다. 화면의 시세가 멈추고, 체결은 수집기가 갖고 있다가 다시 켜지면 넣는다.")}
        return {"queue": Result(True)}

    async def _check_storage(self) -> dict[str, Result]:
        try:
            async with asyncio.timeout(CHECK_SECONDS):
                await asyncio.to_thread(lambda: db.connect(self.config).close())  # 붙을 때 서버의 판을 묻는다
        except (ClickHouseError, OSError):
            return {"storage": Result(False, "답하지 않는다. 체결은 큐에 2시간까지 쌓이고, 그보다 길어지면 잃는다.")}
        return {"storage": Result(True)}

    async def _check_trades(self) -> dict[str, Result]:
        now = clock.now()
        since = busy_since(now)
        if since is None:
            return {"trades": UNKNOWN}
        try:
            last = await tick_queue.last_id(self._queue, self.config.trade_stream)
        except tick_queue.UNAVAILABLE:
            return {"trades": UNKNOWN}
        heard = tick_queue.seconds_of(last) if last else None
        when = f"마지막 체결은 {clock.to_kst(heard):%m월 %d일 %H:%M:%S}에 왔다" if heard else "큐에 체결이 하나도 없다"
        return {"trades": Result(now - max(since, heard or 0) <= self.config.silence_seconds, f"들어오지 않는다. {when}. 수집기와 증권사 연결을 본다.")}

    async def _check_storing(self) -> dict[str, Result]:
        if self.config.trade_store != "queue":  # 수집기가 바로 저장한다
            return {"storing": UNKNOWN}
        try:
            waiting = [await tick_queue.oldest_unread(self._queue, stream, GROUP) for stream in (self.config.trade_stream, self.config.fill_stream)]
        except tick_queue.UNAVAILABLE:
            return {"storing": UNKNOWN}
        behind = clock.now() - min((t for t in waiting if t is not None), default=clock.now())
        return {"storing": Result(behind <= self.config.store_alert_seconds, f"{behind / 60:.0f}분 밀렸다. {self.config.queue_keep_seconds / 3600:.0f}시간을 넘기면 큐에서 지워져 잃는다.")}

    async def _check_minute_bars(self) -> dict[str, Result]:
        """장중에는 저장하지 않으므로 보지 않는다."""
        if market_calendar.session_at(clock.now()) != "closed":
            return {"minute_bars": UNKNOWN}
        try:
            async with asyncio.timeout(CHECK_SECONDS):
                late = await asyncio.to_thread(self._late_days)
        except (ClickHouseError, OSError):
            return {"minute_bars": UNKNOWN}
        days = ", ".join(map(str, late))
        return {"minute_bars": Result(not late, f"끝나지 않았다: {days}. 이날은 백테스트에서 빠진다.")}

    def _late_days(self) -> list[date]:
        self._store = self._store or MinuteStore(self.config)
        now = clock.now()
        return [day for day in self._store.due_days() if now >= moment_of(day, self.config.evening_until) + LATE_BARS_SECONDS]

    # --- 답하는 서버 ---

    async def _check_market_server(self) -> dict[str, Result]:
        answer = await self._ask("market_server", "/api/market/state")
        return {"market_server": Result(answer is not None, "답하지 않는다. 화면의 시세가 멈추고 켜 둔 전략도 판단하지 못한다.")}

    async def _check_app_server(self) -> dict[str, Result]:
        """전략과 백테스트를 돌리는 프로그램은 주소가 없어서, 살아 있다고 적어 둔 것을 서비스 서버가 대신 답한다."""
        answer = await self._ask("app_server", "/api/health")
        if answer is None:
            return {"app_server": Result(False, "답하지 않거나 DB에 붙지 못한다. 로그인과 주문이 되지 않는다.")}
        return {
            "app_server": Result(True),
            "trader": Result(answer.get("trader") is True, "멈춰 있다. 켜 둔 전략이 주문을 내지 않고, 기다리는 주문도 체결되지 않는다."),
            "backtest_worker": Result(answer.get("backtest_worker") is True, "멈춰 있다. 백테스트가 줄에서 기다린다."),
        }

    async def _check_graph_server(self) -> dict[str, Result]:
        answer = await self._ask("graph_server", "/health")
        if answer is None:
            return {"graph_server": Result(False, "답하지 않는다. 관계 화면과 관계를 쓰는 전략이 멈춘다.")}
        return {"graph_server": Result(answer.get("ok") is True, "DB와 끊겼다. 앞서 읽은 관계만 답하고 새 관계는 받지 못한다.")}

    async def _ask(self, name: str, path: str) -> dict[str, object] | None:
        try:
            answer = await self._http.get(self._urls[name] + path)
            found = answer.raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            return None
        return found if isinstance(found, dict) else None


class Watch:
    """이어서 몇 번 잘못됐는지 세고 알린다. 알린 것은 파일에 적어, 다시 켜도 같은 것을 또 알리지 않는다."""

    def __init__(self, path: Path, send: operator_mail.Send) -> None:
        self._path, self._send = path, send
        self._misses: dict[str, tuple[int, float]] = {}  # 이어서 잘못된 횟수와 처음 잘못된 때
        self.down: dict[str, float] = _read(path)  # 알린 것과 처음 잘못된 때

    def judge(self, results: Mapping[str, Result]) -> None:
        now = clock.now()
        for name, result in results.items():
            if result.is_well is False:
                count, since = self._misses.get(name, (0, now))
                self._misses[name] = count + 1, since
                log.warning("%s: %d in a row", name, count + 1)
            else:
                self._misses.pop(name, None)
        stopped = {name: since for name, (count, since) in self._misses.items() if count >= MISSES and name not in self.down}
        back = {name: since for name, since in self.down.items() if name in results and results[name].is_well}
        if not stopped and not back:
            return
        try:
            self._send(*write_mail(now, {name: (since, results[name].detail) for name, since in stopped.items()}, back))
        except Exception as error:  # 보내는 쪽의 오류는 종류가 많다. 무엇이든 다음 번에 다시 보낸다
            log.error("ALERT cannot tell that %s stopped and %s came back: %s", sorted(stopped) or "nothing", sorted(back) or "nothing", type(error).__name__)
            return
        log.warning("told that %s stopped and %s came back", sorted(stopped) or "nothing", sorted(back) or "nothing")
        self.down = {name: since for name, since in self.down.items() if name not in back} | stopped
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self.down), encoding="utf-8")


def write_mail(now: float, stopped: Mapping[str, tuple[float, str]], back: Mapping[str, float]) -> tuple[str, str]:
    """제목과 본문."""
    heads, parts = [], [f"{clock.to_kst(now):%m월 %d일 %H:%M}에 확인했다."]
    if stopped:
        heads.append("멈춤: " + ", ".join(NAMES[name] for name in stopped))
        parts.append("\n".join(["멈춘 것", *(f"- {clock.to_kst(since):%m월 %d일 %H:%M}부터 {NAMES[name]}: {detail}" for name, (since, detail) in stopped.items())]))
    if back:
        heads.append("돌아옴: " + ", ".join(NAMES[name] for name in back))
        parts.append("\n".join(["돌아온 것", *(f"- {NAMES[name]}: {clock.to_kst(since):%m월 %d일 %H:%M}부터 멈춰 있었다." for name, since in back.items())]))
    parts.append('다시 켜는 법과 그동안 일어나는 일은 Backend/market_data/README.md의 "멈추면"에 있다.')
    return f"[Stock Studio] {' / '.join(heads)}", "\n\n".join(parts)


def _read(path: Path) -> dict[str, float]:
    try:
        return {name: float(since) for name, since in json.loads(path.read_text(encoding="utf-8")).items() if name in NAMES}
    except (FileNotFoundError, ValueError, AttributeError):
        return {}


async def run(config: Config, stop: asyncio.Event) -> None:
    watch = Watch(config.var / "watch.json", operator_mail.from_settings(config.var))
    checks = Checks(config)
    log.info("watching %s every %.0f seconds", config.watch, config.watch_seconds)
    try:
        while not stop.is_set():
            results = await checks.run()
            await asyncio.to_thread(watch.judge, results)
            try:
                await asyncio.wait_for(stop.wait(), config.watch_seconds)
            except TimeoutError:
                pass
    finally:
        await checks.close()


async def _main() -> None:
    stop = asyncio.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    await run(configuration.load(), stop)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_main())
