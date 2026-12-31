"""바깥 서버의 대역. 진짜와 같은 주소와 모양으로 답해서, 부르는 코드(clients/)까지 함께 시험한다."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Self

import anthropic
import httpx
import httpx2
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from shared import clock, market_calendar

CHIP, SHIP, SHOP = "990010", "990020", "990040"
BAR_COLUMNS = ["t", "open", "high", "low", "close", "volume", "value", "session", "prev_close"]


@dataclass
class Stock:
    code: str
    name: str
    price: int | None = 70_000
    prev_close: int | None = 70_000
    market: str = "KOSPI"
    volume: int = 1_000
    asks: list[list[int]] | None = None
    bids: list[list[int]] | None = None
    book_t: int | None = None  # 비우면 지금


@dataclass
class MarketServer:
    """시세 서버의 대역. `is_down`이면 답하지 않는다."""

    now: Any
    stocks: dict[str, Stock] = field(default_factory=dict)
    bars: dict[str, list[list[Any]]] = field(default_factory=dict)
    details: dict[str, dict[str, Any]] = field(default_factory=dict)  # 종목 상세에 더할 칸
    news: list[dict[str, Any]] | None = None  # None이면 받는 곳이 없는 것이다
    disclosures: list[dict[str, Any]] | None = None
    last_tick_t: int | None = None  # 비우면 지금
    is_down: bool = False

    def add(self, code: str, name: str, **values: Any) -> Stock:
        self.stocks[code] = Stock(code, name, **values)
        return self.stocks[code]

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if self.is_down:
            raise httpx.ConnectError("market server is down", request=request)
        path, params = request.url.path, request.url.params
        if path == "/api/stocks":
            found = [self.stocks[code] for code in params["codes"].split(",") if code in self.stocks]
            return httpx.Response(200, json={"stocks": [self._stock(stock) for stock in found]})
        if path == "/api/stocks/search":
            return httpx.Response(200, json={"stocks": [self._stock(stock) for stock in self.stocks.values() if params["q"] in stock.name]})
        if path.startswith("/api/stocks/"):
            stock = self.stocks.get(path.rsplit("/", 1)[1])
            if stock is None:
                return httpx.Response(404, json={"error": {"code": "not_found", "message": "없어요"}})
            limit = {} if stock.prev_close is None else {"upper_limit": int(stock.prev_close * 1.3), "lower_limit": int(stock.prev_close * 0.7)}
            return httpx.Response(200, json=self._stock(stock) | limit | self.details.get(stock.code, {}))
        if path == "/api/orderbook":
            stock = self.stocks.get(params["code"])
            if stock is None:
                return httpx.Response(404, json={"error": {"code": "not_found", "message": "없어요"}})
            known = stock.asks is not None
            return httpx.Response(200, json={
                "code": stock.code, "t": (stock.book_t or int(self.now())) if known else None, "asks": stock.asks, "bids": stock.bids,
            })
        if path == "/api/bars":
            return httpx.Response(200, json=self._bars(params))
        if path == "/api/market/state":
            return httpx.Response(200, json=self._state())
        if path in ("/api/news", "/api/disclosures"):
            items = self.news if path == "/api/news" else self.disclosures
            found = None if items is None else [item for item in items if int(params["from"]) <= item["t"] <= int(params["to"])]
            return httpx.Response(200, json={"items": found, "more": False, "known_from": None if items is None else 0})
        return httpx.Response(404, json={"error": {"code": "not_found", "message": path}})

    def _stock(self, stock: Stock) -> dict[str, Any]:
        change = None
        if stock.price is not None and stock.prev_close:
            change = (stock.price / stock.prev_close - 1) * 100
        return {
            "code": stock.code, "name": stock.name, "market": stock.market, "price": stock.price, "prev_close": stock.prev_close,
            "change_pct": change, "volume": stock.volume, "value": 0, "t": int(self.now()),
        }

    def _state(self) -> dict[str, Any]:
        now = self.now()
        day, session = market_calendar.latest_trading_day(now), market_calendar.session_at(now)
        return {
            "t": int(now), "day": day.isoformat(), "is_today": day == clock.to_kst(now).date(), "session": session, "holiday": None,
            "next_open_t": None, "last_tick_t": self.last_tick_t or int(now), "source": "sample",
        }  # fmt: skip

    def _bars(self, params: httpx.QueryParams) -> dict[str, Any]:
        rows = self.bars.get(params["code"], [])
        if "from" in params:
            rows = [row for row in rows if int(params["from"]) <= row[0] <= int(params["to"])]
        else:
            rows = [row for row in rows if row[0] < int(params["before"])][-int(params["count"]) :]
        return {"code": params["code"], "interval": params["interval"], "columns": BAR_COLUMNS, "rows": rows, "more": False}


class MarketSocket:
    """`/ws/market`의 대역. 보겠다고 한 종목의 끝난 봉만 보내고, 모르는 종목이 섞이면 거절한다."""

    def __init__(self, server: MarketServer) -> None:
        self._server = server
        self._watched: dict[ServerConnection, list[str]] = {}
        self.url = ""

    async def __aenter__(self) -> Self:
        self._serving = await serve(self._talk, "127.0.0.1", 0)
        self.url = f"ws://127.0.0.1:{self._serving.sockets[0].getsockname()[1]}/ws/market"
        return self

    async def __aexit__(self, *_: object) -> None:
        self._serving.close()
        await self._serving.wait_closed()

    @property
    def watched(self) -> list[list[str]]:
        """연결마다 보고 있는 종목."""
        return list(self._watched.values())

    async def send_bars(self, code: str, rows: Sequence[Sequence[Any]], *, has_gap: bool = False) -> None:
        """has_gap이면 이 봉들에 빠진 체결이 있다고 알린다."""
        gaps = [row[0] for row in rows] if has_gap else []
        message = {"type": "bars", "code": code, "interval": "1m", "columns": BAR_COLUMNS, "rows": rows, "gaps": gaps, "cum_volume": 1}
        for socket, codes in list(self._watched.items()):
            if code in codes:
                await socket.send(json.dumps(message))

    async def drop(self) -> None:
        """모든 연결을 끊는다."""
        for socket in list(self._watched):
            await socket.close()

    async def _talk(self, socket: ServerConnection) -> None:
        await socket.send(json.dumps({"type": "hello"}))
        beating = asyncio.create_task(self._beat(socket))
        try:
            with contextlib.suppress(ConnectionClosed):
                async for text in socket:
                    codes = json.loads(text)["ticks"]
                    if any(code not in self._server.stocks for code in codes):
                        await socket.send(json.dumps({"type": "error", "code": "not_found", "message": "모르는 종목이에요"}))
                    else:
                        self._watched[socket] = codes
        finally:
            beating.cancel()
            self._watched.pop(socket, None)

    async def _beat(self, socket: ServerConnection) -> None:
        with contextlib.suppress(Exception):
            while True:
                await asyncio.sleep(1)
                await socket.send(json.dumps({"type": "alive", "t": int(self._server.now())}))


@dataclass
class GraphServer:
    """관계 API의 대역"""

    relations: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    now: dict[str, dict[str, Any]] = field(default_factory=dict)  # 종목마다 지금의 관계
    graphs: dict[str, dict[str, Any]] = field(default_factory=dict)  # 주소마다 줄 답(관계 명세 10절)
    asked: list[dict[str, str]] = field(default_factory=list)
    is_down: bool = False
    live_url: str = ""  # GraphNews를 켰으면 그 주소

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if self.is_down:
            raise httpx.ConnectError("graph server is down", request=request)
        self.asked.append(dict(request.url.params))
        code = request.url.params.get("code", "")
        if request.url.path == "/relations/history":
            return httpx.Response(200, json={"code": code, "relations": self.relations.get(code, [])})
        if request.url.path == "/relations":
            empty = {"center": code, "nodes": [], "edges": [], "contracts": [], "keywords": [], "co_movement": None}
            return httpx.Response(200, json=empty | self.now.get(code, {}))
        if request.url.path in self.graphs:
            return httpx.Response(200, json=self.graphs[request.url.path])
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "없어요"}})


class GraphNews:
    """관계 API의 `/graph/live` 대역. 바뀐 것의 id를 알린다(관계 명세 10.4)."""

    def __init__(self) -> None:
        self._sockets: set[ServerConnection] = set()
        self.url = ""

    async def __aenter__(self) -> Self:
        self._serving = await serve(self._keep, "127.0.0.1", 0)
        self.url = f"ws://127.0.0.1:{self._serving.sockets[0].getsockname()[1]}/graph/live"
        return self

    async def __aexit__(self, *_: object) -> None:
        self._serving.close()
        await self._serving.wait_closed()

    async def tell(self, changed: list[str] | None) -> None:
        for socket in list(self._sockets):
            await socket.send(json.dumps({"changed": changed, "no": 1}))

    async def drop(self) -> None:
        for socket in list(self._sockets):
            await socket.close()

    async def is_heard(self) -> None:
        """누가 붙을 때까지 기다린다."""
        async with asyncio.timeout(5):
            while not self._sockets:
                await asyncio.sleep(0.01)

    async def _keep(self, socket: ServerConnection) -> None:
        self._sockets.add(socket)
        try:
            await socket.wait_closed()
        finally:
            self._sockets.discard(socket)


class FakeAlchemy:
    """컴파일러의 대역. `틀린`이 들어 있으면 틀린 코드, buy나 sell이 있으면 매매 전략이다."""

    def __init__(self) -> None:
        self.checked: list[str] = []
        self.answers: dict[str, dict[str, Any]] = {}

    async def check(self, source: str) -> dict[str, Any]:
        self.checked.append(source)
        ok = "틀린" not in source
        result = {
            "ok": ok, "interval": "1m", "kind": "trade" if "buy(" in source or "sell(" in source else "chart",
            "required_fields": ["close"], "requirements": {"leader": False, "relations": False, "ticks": False, "fills": False},
            "leader": None, "warmup_bars": 0, "warmup_capped": False, "warmup_from_day_start": False, "cards": [], "unsupported_modes": [],
            "errors": [] if ok else [{"line": 1, "column": 1, "end_line": 1, "end_column": 2, "type": "syntax", "message": "틀렸어요"}],
        }
        return json.loads(json.dumps(result | self.answers.get(source, {})))


class FakeClaude:
    """Claude API의 대역. 준비한 답을 차례로 주고 받은 요청을 모아 둔다. 진짜 API는 시험에서 부르지 않는다."""

    def __init__(self) -> None:
        self.answers: list[dict[str, Any] | httpx2.Response | Exception] = []
        self.asked: list[dict[str, Any]] = []

    def client(self) -> anthropic.DefaultAsyncHttpxClient:
        return anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(self._answer))

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(json.loads(request.content))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx2.Response):
            return answer
        return httpx2.Response(200, json=claude_message(json.dumps(answer, ensure_ascii=False)))


def claude_message(text: str, *, stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-test", "stop_reason": stop_reason, "stop_sequence": None,
        "content": [{"type": "thinking", "thinking": "", "signature": "signed"}, {"type": "text", "text": text}],
        "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    }
