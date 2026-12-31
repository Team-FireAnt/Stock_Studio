"""시세 서버: 화면에 시세를 HTTP와 WebSocket으로 준다. `python -m market_data.server`

주소와 모양은 docs/interfaces.md 3장이다. 오늘의 시세는 메모리(live_market.py)에서, 지난 시세는 ClickHouse(history.py)에서 읽는다.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import math
import os
import signal
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import uvicorn
from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException

from market_data import config as configuration
from market_data import history as past
from market_data import intervals, shapes, tick_queue
from market_data import status as day_status
from market_data.answers import Answer, Answers
from market_data.board import BY, Board, Filter
from market_data.config import LOCAL_HOSTS, Config
from market_data.history import INDEX_CODES, History
from market_data.hub import Hub
from market_data.live_market import LiveMarket, Trade
from market_data.live_tables import LiveTables
from market_data.themes import Themes
from shared import clock, market_calendar

log = logging.getLogger(__name__)

MAX_BARS = 20_000
MAX_STOCKS = 200
MAX_RANKING = 3_000
UNTIL_NIGHT = 86_400.0  # 끝난 날의 봉은 거래일이 바뀌거나 1분봉이 새로 저장될 때 비운다
REFRESH_SECONDS = 60.0  # 새로 저장된 1분봉이 있는지 보는 간격
SESSION_COOKIE = "ss_session"  # 로그인한 사람을 가르는 쿠키. Backend/app이 만든다


class Refused(Exception):
    """물음이 잘못됐다. 화면에 그대로 보여 줄 문장을 담는다."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class Service:
    """서버 하나가 갖고 있는 것 전부."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.id = uuid.uuid4().hex[:12]
        self.past_pool = ThreadPoolExecutor(config.history_threads, thread_name_prefix="history")
        self.live_pool = ThreadPoolExecutor(2, thread_name_prefix="live")
        self.answers = Answers()
        self.tasks: list[asyncio.Task[Any]] = []

    async def start(self) -> None:
        """메모리를 다 채운 뒤에 연결을 받는다. DB가 아직 안 떴으면 뜰 때까지 기다린다."""
        self.history = await self._until_ready(lambda: self.in_past(History, self.config))
        await self.in_past(self.history.refresh, market_calendar.latest_trading_day(clock.now()))
        self.market = LiveMarket(self.config, self.history, self.past_pool)
        await self.market.load()
        self.tables = LiveTables(self.config, self.live_pool)
        await self.tables.load()
        self.themes = Themes(self.config)
        self.board = Board(self.config, self.market, self.tables, self.themes, self.history, self.past_pool)
        await self.board.load()
        self.hub = Hub(self.config, self.market, self.tables, self.state)
        share_new_day = self.market.on_new_day

        def start_day() -> None:
            self.answers.clear()
            self.tasks.append(asyncio.create_task(self._until_ready(self.board.load)))
            share_new_day()

        self.market.on_new_day = start_day
        works = (self.market.run(), self.hub.run(), self.tables.run_books(), self.tables.run_indices(), self.themes.run(), self.board.run_marks(), self._refresh(), self._tell_focus(), self.hub.meter.run(lambda: len(self.hub.clients)))
        self.tasks += [asyncio.create_task(_keep_running(work), name=work.__qualname__) for work in works]

    async def _until_ready(self, make: Callable[[], Awaitable[Any]]) -> Any:
        while True:
            try:
                return await make()
            except (ClickHouseError, OSError) as error:
                log.warning("waiting for ClickHouse: %s", type(error).__name__)
                await asyncio.sleep(2)

    async def stop(self) -> None:
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.past_pool.shutdown(wait=False)
        self.live_pool.shutdown(wait=False)

    async def in_past(self, function: Callable[..., Any], *arguments: Any) -> Any:
        """지난 시세를 읽는 스레드에서 부른다. 스레드가 하나라 물음은 차례로 풀린다."""
        return await asyncio.get_running_loop().run_in_executor(self.past_pool, function, *arguments)

    async def _refresh(self) -> None:
        """저녁에 1분봉이 저장되면 기억해 둔 지난 봉을 새로 읽게 한다."""
        while True:
            await asyncio.sleep(REFRESH_SECONDS)
            with contextlib.suppress(ClickHouseError, OSError):
                if await self.in_past(self.history.refresh, self.market.day):
                    self.answers.clear()

    async def _tell_focus(self) -> None:
        """누가 보고 있는 종목을 Redis에 적어 둔다. 수집기가 그 종목의 빠진 체결부터 채운다(명세 7번)."""
        client = tick_queue.connect(self.config)
        name = f"view:{self.id}"
        try:
            while True:
                with contextlib.suppress(*tick_queue.UNAVAILABLE):
                    await client.hset(self.config.focus_key, name, json.dumps({"codes": self.hub.tick_codes, "t": int(clock.now())}))
                await asyncio.sleep(self.config.focus_seconds / 3)
        finally:
            with contextlib.suppress(*tick_queue.UNAVAILABLE):
                await client.hdel(self.config.focus_key, name)
            await client.aclose()

    def state(self) -> dict[str, Any]:
        now = clock.now()
        today, session = clock.today(), market_calendar.session_at(now)
        return shapes.market_state(
            t=now, day=self.market.day.isoformat(), is_today=self.market.day == today, session=session, holiday=market_calendar.holiday_name(today),
            next_open_t=market_calendar.next_open(now) if session == "closed" else None, last_tick_t=self.market.last_tick_t, source="sample" if self.config.is_sample else "live",
        )  # fmt: skip


async def _keep_running(work: Awaitable[None]) -> None:
    """뒤에서 도는 일이 뜻밖의 까닭으로 멈추면 조용히 넘어가지 않고 서버를 끝낸다. 다시 켜면 DB와 큐에서 되살아난다."""
    try:
        await work
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("a background task stopped. shutting down")
        os.kill(os.getpid(), signal.SIGTERM)


def create_app(config: Config) -> FastAPI:
    service = Service(config)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await service.start()
        try:
            yield
        finally:
            await service.stop()

    app = FastAPI(title="Stock Studio market data", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    _add_errors(app)
    _add_market(app, service)
    _add_stocks(app, service)
    _add_prices(app, service)
    _add_articles(app, service)
    _add_status(app, service)

    @app.websocket("/ws/market")
    async def market_socket(socket: WebSocket) -> None:
        person, limit = _person(socket, config)
        await service.hub.serve(socket, person, limit)

    return app


def _person(socket: WebSocket, config: Config) -> tuple[str, int]:
    """한 사람을 가르는 이름과 그 사람의 연결 한도. 로그인 쿠키가 있으면 그것으로, 없으면 주소로 가른다."""
    session = socket.cookies.get(SESSION_COOKIE)
    if session:
        return f"session:{session}", config.max_connections_per_person
    host = socket.client.host if socket.client else ""
    if host in LOCAL_HOSTS:  # 앞단 서버를 거쳐 왔다. 그때만 앞단이 적은 주소를 믿는다
        forwarded = socket.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if not forwarded or forwarded in LOCAL_HOSTS:
            return "local", config.max_connections
        host = forwarded
    return f"address:{host}", config.max_connections_per_person


# --- 실패 ---


def _add_errors(app: FastAPI) -> None:
    @app.exception_handler(Refused)
    async def refused(_: Request, error: Refused) -> Response:
        return JSONResponse(shapes.error(error.code, error.message), error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> Response:
        names = ", ".join(sorted({str(item["loc"][-1]) for item in error.errors()}))
        return JSONResponse(shapes.error("bad_request", f"요청이 잘못되었다: {names}"), 400)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> Response:
        messages = {404: ("not_found", "없는 주소다."), 405: ("bad_method", "이 주소에서 쓸 수 없는 방법이다.")}
        code, message = messages.get(error.status_code, ("error", str(error.detail)))
        return JSONResponse(shapes.error(code, message), error.status_code)

    @app.exception_handler(ClickHouseError)
    @app.exception_handler(OSError)
    async def unavailable(_: Request, error: Exception) -> Response:
        log.error("cannot read from ClickHouse: %s", type(error).__name__)
        return JSONResponse(shapes.error("unavailable", "지난 시세를 지금 읽을 수 없다. 잠시 뒤 다시 시도한다."), 503)


def _known_code(service: Service, code: str) -> str:
    if code not in service.market.stocks and code not in service.board.companies:
        raise Refused(404, "not_found", "없는 종목 코드다.")
    return code


def _codes(text: str) -> list[str]:
    return list(dict.fromkeys(code for code in text.split(",") if code))


def _read_day(text: str | None, otherwise: date) -> date:
    if not text:
        return otherwise
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise Refused(400, "bad_request", "날짜는 2026-12-30처럼 적는다.") from None


def _between(value: int, least: int, most: int, name: str) -> int:
    if not least <= value <= most:
        raise Refused(400, "bad_request", f"{name}는 {least}부터 {most}까지다.")
    return value


# --- 장 상태, 날짜 ---


def _add_market(app: FastAPI, service: Service) -> None:
    @app.get("/api/market/state")
    async def market_state(request: Request) -> Response:
        return await Answer(service.state()).respond(request)

    @app.get("/api/market/days")
    async def market_days(request: Request) -> Response:
        today = service.market.day
        first = _read_day(request.query_params.get("from"), date(2000, 1, 1))
        last = _read_day(request.query_params.get("to"), today)

        async def make() -> Any:
            days = await service.in_past(service.history.known_days, first, last)
            return {"days": [{"day": day.isoformat(), "ready": ready} for day, ready in days]}

        return await (await service.answers.get(("days", first, last), 10.0, make)).respond(request)

    @app.get("/api/data/days")
    async def data_days(request: Request) -> Response:
        async def make() -> Any:
            days = await service.in_past(service.history.known_days, date(2000, 1, 1), service.market.day)
            return {"days": [day.isoformat() for day, _ in reversed(days)]}

        return await (await service.answers.get(("data_days",), 10.0, make)).respond(request)


# --- 종목, 순위, 테마, 지수 ---


def _add_stocks(app: FastAPI, service: Service) -> None:
    board = lambda: service.board  # noqa: E731  서버가 켜진 뒤에 생긴다

    @app.get("/api/stocks")
    async def stocks(request: Request, codes: str = "") -> Response:
        asked = _codes(codes)
        if len(asked) > MAX_STOCKS:
            raise Refused(400, "too_many_codes", f"종목은 한 번에 {MAX_STOCKS}개까지 물을 수 있다.")
        found = [board().stock(code) for code in asked if code in service.market.stocks]
        return await Answer({"stocks": found}).respond(request)

    @app.get("/api/stocks/search")
    async def search(request: Request, q: str = "", limit: int = 20) -> Response:
        _between(limit, 1, 100, "limit")
        return await Answer({"stocks": board().search(q[:40], limit)}).respond(request)

    @app.get("/api/stocks/{code}")
    async def stock_detail(request: Request, code: str) -> Response:
        _known_code(service, code)
        themes = service.themes.of(code)
        names = None if themes is None else [{"id": theme.id, "name": theme.name} for theme in themes]
        detail = shapes.stock_detail(board().company(code), service.market.stocks.get(code), board().year_ranges.get(code), names)
        return await Answer(detail).respond(request)

    @app.get("/api/ranking")
    async def ranking(
        request: Request, by: str = "value", market: str = "", theme: str = "", codes: str = "", limit: int = 100,
        change_min: float | None = None, change_max: float | None = None, value_min: float | None = None, value_max: float | None = None,
        price_min: float | None = None, price_max: float | None = None,
    ) -> Response:  # fmt: skip
        if by not in BY:
            raise Refused(400, "bad_request", f"by는 {', '.join(BY)} 가운데 하나다.")
        if market and market not in INDEX_CODES:
            raise Refused(400, "bad_request", "market은 KOSPI나 KOSDAQ이다.")
        _between(limit, 1, MAX_RANKING, "limit")
        members = None
        if theme:
            members = board().theme_codes(theme)
            if members is None:
                raise Refused(503, "themes_unknown", "테마에 든 종목을 지금 알 수 없다. 잠시 뒤 다시 시도한다.")
        asked = _codes(codes) if by == "codes" else None
        chosen = Filter(market or None, members, change_min, change_max, value_min, value_max, price_min, price_max)

        async def make() -> Any:
            return board().ranking(by, chosen, asked, limit)

        return await (await service.answers.get(("ranking", by, chosen, tuple(asked or ()), limit), 1.0, make)).respond(request)

    @app.get("/api/themes")
    async def themes(request: Request) -> Response:
        async def make() -> Any:
            return board().theme_table()

        return await (await service.answers.get(("themes",), 1.0, make)).respond(request)

    @app.get("/api/indices")
    async def indices(request: Request) -> Response:
        async def make() -> Any:
            return board().index_table()

        return await (await service.answers.get(("indices",), 1.0, make)).respond(request)


# --- 봉, 틱, 호가, 체결 ---


def _add_prices(app: FastAPI, service: Service) -> None:
    @app.get("/api/bars")
    async def bars(request: Request, code: str, interval: str = "1m", count: int = 600, before: float | None = None, extended: int = 1) -> Response:
        if interval not in intervals.INTERVALS:
            raise Refused(400, "bad_request", f"interval은 {' '.join(intervals.INTERVALS)} 가운데 하나다.")
        if code not in INDEX_CODES:
            _known_code(service, code)
        begin, end = (_seconds(request.query_params.get(name), name) for name in ("from", "to"))
        whole = begin is not None or end is not None
        if not whole:
            _between(count, 1, MAX_BARS, "count")
        wanted = _Wanted(code, interval, extended != 0, MAX_BARS if whole else count, begin, end, None if whole else before)

        async def make() -> Any:
            rows, more, cum_volume = await _read_bars(service, wanted)
            make_answer = functools.partial(shapes.bars, code, interval, rows, more, cum_volume)
            return make_answer() if len(rows) < 2_000 else await asyncio.to_thread(make_answer)

        until = wanted.end if whole else wanted.before
        if until is not None and until <= clock.day_start(service.market.day):  # 지난 봉뿐이라 바뀌지 않는다
            return await (await service.answers.get(("bars", wanted), UNTIL_NIGHT, make)).respond(request)
        return await Answer(await make()).respond(request)

    @app.get("/api/ticks")
    async def ticks(request: Request, code: str, count: int | None = None, before_cum: int | None = None, from_cum: int | None = None, to_cum: int | None = None, day: str | None = None) -> Response:
        _known_code(service, code)
        ranged = from_cum is not None or to_cum is not None
        size = _between(count if count is not None else (MAX_BARS if ranged else 100), 1, MAX_BARS, "count")
        limits = [value for value in (to_cum, None if before_cum is None else before_cum - 1) if value is not None]
        rows, more = await _read_ticks(service, code, _read_day(day, service.market.day), from_cum or 0, min(limits, default=None), size)
        return await Answer(shapes.ticks(rows, more)).respond(request)

    @app.get("/api/orderbook")
    async def orderbook(request: Request, code: str, t: float | None = None) -> Response:
        _known_code(service, code)
        moment = t if t is not None else min(clock.now(), clock.day_start(service.market.day) + 86_399)
        book = service.tables.books.get(code) if t is None else None
        if book is None:
            book = await service.tables.read_book(code, _finite(moment, "t"))
        return await Answer(shapes.orderbook(code, book)).respond(request)

    @app.get("/api/trade-stats")
    async def trade_stats(request: Request, code: str) -> Response:
        _known_code(service, code)
        return await Answer(shapes.trade_stats(service.market.stocks.get(code), code, service.market.day.isoformat())).respond(request)

    @app.get("/api/flow")
    async def flow(request: Request, code: str, day: str | None = None) -> Response:
        _known_code(service, code)
        chosen = _read_day(day, service.market.day)
        if chosen == service.market.day:
            stock = service.market.stocks.get(code)
            return await Answer(shapes.flow(code, chosen.isoformat(), stock.by_minute if stock else {})).respond(request)

        async def make() -> Any:
            found = await service.in_past(service.history.day_ticks, [code], chosen)
            by_minute = _by_minute(found[code]) if code in found else None
            return shapes.flow(code, chosen.isoformat(), by_minute)

        return await (await service.answers.get(("flow", code, chosen), UNTIL_NIGHT, make)).respond(request)


@dataclass(frozen=True)
class _Wanted:
    """봉을 달라는 물음 하나. 답을 기억하는 열쇠로도 쓴다."""

    code: str
    interval: str
    extended: bool
    count: int
    begin: float | None
    end: float | None
    before: float | None


async def _read_bars(service: Service, wanted: _Wanted) -> tuple[np.ndarray, bool, int]:
    """오늘의 봉은 메모리에서, 그 앞은 DB에서 읽어 잇는다. 오늘 것은 스레드로 넘기기 전에 베껴 둔다."""
    if wanted.code in INDEX_CODES:
        index = service.tables.indices.get(wanted.code)
        today = past.index_minutes(index.as_rows()) if index and index.day == service.market.day else np.zeros(0, intervals.INDEX_BAR)
    else:
        stock = service.market.stocks.get(wanted.code)
        today = stock.bar_rows() if stock else np.zeros(0, intervals.STOCK_BAR)
    return await service.in_past(_join_bars, service.history, wanted, today)


def _join_bars(history: History, wanted: _Wanted, today: np.ndarray) -> tuple[np.ndarray, bool, int]:
    """(봉, 더 오래된 봉이 있는지, 오늘의 누적 거래량을 얼마까지 반영했는지)."""
    morning = clock.day_start(history.day)
    today = today[today["t"] > morning]  # 거래일이 바뀌는 사이에 베낀 어제 것은 이제 DB에서 읽는다
    if wanted.interval in intervals.PERIODS:
        rows = _join_days(history, wanted, today)
    else:
        rows = _join_minutes(history, wanted, today)
    more = len(rows) > wanted.count
    rows = rows[-wanted.count :]
    has_today = len(today) > 0 and len(rows) > 0 and rows["t"][-1] > morning
    return rows, more, int(rows["cum_volume"][-1]) if has_today else 0


def _join_days(history: History, wanted: _Wanted, today: np.ndarray) -> np.ndarray:
    days = history.index_days(wanted.code) if wanted.code in INDEX_CODES else history.days(wanted.code)
    if len(today):
        days = np.concatenate([days, intervals.daily_bar(today, days["close"][-1] if len(days) else intervals.UNKNOWN)])
    return _cut(intervals.group_days(days, wanted.interval), wanted)


def _join_minutes(history: History, wanted: _Wanted, today: np.ndarray) -> np.ndarray:
    """필요한 만큼만 한 달씩 거슬러 읽는다. 하나 더 읽어서 더 오래된 봉이 있는지 안다."""
    minutes = intervals.MINUTES[wanted.interval]
    found = [_cut(intervals.group_minutes(today, minutes, wanted.extended), wanted)]
    total = len(found[0])
    until = min(value for value in (wanted.before, wanted.end, math.inf) if value is not None)
    start = wanted.begin if wanted.begin is not None else -math.inf
    for year, month in history.months_back(min(until, clock.day_start(history.day))):
        if total > wanted.count or clock.day_start(date(year + month // 12, month % 12 + 1, 1)) < start:
            break
        rows = history.index_month(wanted.code, year, month) if wanted.code in INDEX_CODES else history.month(wanted.code, year, month)
        rows = _cut(intervals.group_minutes(rows, minutes, wanted.extended), wanted)
        found.append(rows)
        total += len(rows)
    return np.concatenate(found[::-1])


def _cut(rows: np.ndarray, wanted: _Wanted) -> np.ndarray:
    """before보다 먼저 끝났거나, from부터 to까지에 끝난 봉만."""
    if wanted.before is not None:
        rows = rows[rows["t"] < wanted.before]
    if wanted.begin is not None:
        rows = rows[rows["t"] >= wanted.begin]
    if wanted.end is not None:
        rows = rows[rows["t"] <= wanted.end]
    return rows


async def _read_ticks(service: Service, code: str, day: date, after: int, until: int | None, count: int) -> tuple[list[Trade], bool]:
    """(after, until]의 마지막 count건. DB에는 1초쯤 늦게 들어가므로 오늘 것은 메모리의 최근 체결을 덧댄다."""
    recent: list[Trade] = []
    stock = service.market.stocks.get(code)
    if stock is not None and day == service.market.day:
        recent = [trade for trade in stock.recent if trade.cum_volume > after and (until is None or trade.cum_volume <= until)]
    if len(recent) <= count:
        stored = await service.in_past(service.history.ticks, code, day, after, until, count + 1)
        merged = {trade.cum_volume: trade for trade in (*shapes.stored_trades(code, stored), *recent)}
        recent = [merged[cum] for cum in sorted(merged)]
    return recent[-count:], len(recent) > count


def _by_minute(ticks: np.ndarray) -> dict[int, list[int]]:
    minutes, position = np.unique(ticks["t"].astype("i8") // 60 * 60, return_inverse=True)
    table = np.zeros((len(minutes), 3), dtype=np.int64)
    np.add.at(table, (position, ticks["side"]), ticks["volume"].astype("i8"))
    return dict(zip(minutes.tolist(), table.tolist(), strict=True))


def _seconds(text: str | None, name: str) -> float | None:
    if text is None or text == "":
        return None
    try:
        return _finite(float(text), name)
    except ValueError:
        raise Refused(400, "bad_request", f"{name}은 Unix 초로 적는다.") from None


def _finite(value: float, name: str) -> float:
    if not 0 <= value < 4e9:
        raise Refused(400, "bad_request", f"{name}은 Unix 초로 적는다.")
    return value


# --- 뉴스, 공시 ---


def _add_articles(app: FastAPI, service: Service) -> None:
    async def read(request: Request, kind: str, code: str, before: float | None, limit: int) -> Response:
        """늦은 것부터. 지금보다 뒤의 것은 아직 모르는 것이라 주지 않는다."""
        if code:
            _known_code(service, code)
        _between(limit, 1, 100, "limit")
        first = _seconds(request.query_params.get("from"), "from") or 0.0
        last = _seconds(request.query_params.get("to"), "to")
        ends = [value for value in (last, None if before is None else math.ceil(before) - 1, clock.now()) if value is not None]
        history = service.history
        find, known, shape = (history.news, history.news_known_from, shapes.news) if kind == "news" else (history.disclosures, history.disclosures_known_from, shapes.disclosures)

        async def make() -> Any:
            known_from = await service.in_past(known)
            if known_from is None:  # 받아 둔 것이 하나도 없다. 없는 것이 아니라 모르는 것이다
                return shape(None, False, None)
            items = await service.in_past(find, code or None, first, min(ends), limit + 1)
            return shape(items[:limit], len(items) > limit, known_from)

        key = (kind, code, first, last, before, limit)
        return await (await service.answers.get(key, 5.0, make)).respond(request)

    @app.get("/api/news")
    async def news(request: Request, code: str = "", before: float | None = None, limit: int = 20) -> Response:
        return await read(request, "news", code, before, limit)

    @app.get("/api/disclosures")
    async def disclosures(request: Request, code: str = "", before: float | None = None, limit: int = 20) -> Response:
        return await read(request, "disclosures", code, before, limit)


# --- 받은 시세의 양 ---


def _add_status(app: FastAPI, service: Service) -> None:
    @app.get("/api/data/status")
    async def data_status(request: Request, day: str | None = None) -> Response:
        chosen = _read_day(day, service.market.day)
        is_current = chosen == service.market.day

        async def make() -> Any:
            stocks = service.market.stocks if is_current else None
            found = await service.in_past(day_status.read_status, service.history, chosen, service.board.companies, stocks)
            live = is_current and chosen == clock.today() and market_calendar.session_at(clock.now()) != "closed"
            return shapes.data_status(day=chosen.isoformat(), t=int(clock.now()), live=live, **found)

        return await (await service.answers.get(("status", chosen), 10.0 if is_current else 60.0, make)).respond(request)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = configuration.load()
    uvicorn.run(create_app(config), host=config.server_host, port=config.server_port, log_level="info", access_log=False, timeout_graceful_shutdown=3,
                ws_max_size=65_536, ws_per_message_deflate=bool(config.ws_compress))  # fmt: skip


if __name__ == "__main__":
    main()
