"""시세 서버에서 끝난 1분봉을 받아 오늘 것을 들고 있는다(interfaces 3장 `/ws/market`).

봉은 보겠다고 한 종목의 것만 온다. 한 연결에 20종목까지라서 모자라면 연결을 더 연다.
새로 보는 종목과 끊겼다 다시 이은 종목은 오늘의 봉을 한 번 물어 빠진 것을 채운다.
빠진 체결이 있는 봉은 채워지기를 잠깐 기다렸다가 준다. 끝내 채워지지 않으면 있는 대로 준다(틱큐 명세 7).
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from app import config
from app.clients.market import MarketClient, MarketUnavailable, read_bars
from app.vm_rows import NO_BARS, Bars, from_market
from market_data import intervals
from shared import clock

log = logging.getLogger(__name__)

_CODES_PER_LINE = 20
_SILENT_SECONDS = 4  # 1초마다 오는 alive가 이만큼 없으면 끊긴 것이다
_SETTLE_SECONDS = 3  # 늦은 체결까지 든 봉은 분이 끝나고 2초 뒤에 정해진다(틱큐 명세 3)
_GATHER_SECONDS = 0.3  # 같은 분의 봉이 종목마다 따로 온다. 모아서 한 번만 알린다
_RETRY_SECONDS = 1.0
_LONGEST_WAIT = 10.0
_ASKS_AT_ONCE = 8

Listener = Callable[[], None]


@dataclass(eq=False)
class _Line:
    """시세 서버와 이은 연결 하나."""

    codes: list[str] = field(default_factory=list)
    heard: float = 0.0  # 마지막으로 무엇이든 받은 때
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None


@dataclass(eq=False)
class _Stock:
    bars: Bars = field(default_factory=lambda: NO_BARS)
    gaps: dict[int, float] = field(default_factory=dict)  # 빠진 체결이 있는 봉 → 언제까지 기다릴지(이벤트 루프의 시각)
    listeners: set[Listener] = field(default_factory=set)
    is_ready: asyncio.Event = field(default_factory=asyncio.Event)


class BarFeed:
    def __init__(self, market: MarketClient, url: str, group: asyncio.TaskGroup) -> None:
        self._market = market
        self._url = url
        self._group = group
        self._stocks: dict[str, _Stock] = {}
        self._lines: list[_Line] = []
        self._fresh: set[str] = set()  # 새 봉이 왔는데 아직 알리지 않은 종목
        self._asking = asyncio.Semaphore(_ASKS_AT_ONCE)

    # --- 전략 쪽 ---

    async def follow(self, codes: Iterable[str], listener: Listener) -> None:
        """이 종목들을 보기 시작하고, 오늘 지금까지의 봉이 모일 때까지 기다린다. 새 봉이 오면 listener를 부른다."""
        stocks = [self._stocks.setdefault(code, _Stock()) for code in codes]
        for stock in stocks:
            stock.listeners.add(listener)
        self._arrange()
        for stock in stocks:
            await stock.is_ready.wait()

    def leave(self, listener: Listener) -> None:
        for code, stock in list(self._stocks.items()):
            stock.listeners.discard(listener)
            if not stock.listeners:
                del self._stocks[code]
        self._arrange()

    def today(self, code: str) -> Bars:
        """오늘 끝난 봉. 오늘의 첫 봉부터 있고, 기다리는 봉부터는 없다."""
        bars = self._stocks[code].bars
        return bars[(bars["t"] > clock.day_start(clock.today())) & (bars["t"] < self.held_from(code))]

    def held_from(self, code: str) -> float:
        """빠진 체결이 채워지기를 기다리는 첫 봉. 없으면 무한대다."""
        now = asyncio.get_running_loop().time()
        return min((t for t, until in self._stocks[code].gaps.items() if now < until), default=math.inf)

    def has_gap(self, code: str, t: int) -> bool:
        stock = self._stocks.get(code)
        return stock is not None and t in stock.gaps

    def heard_at(self, codes: Iterable[str]) -> float:
        """이 종목들의 연결에서 마지막으로 무엇이든 받은 때. 여러 연결에 나뉘었으면 가장 오래된 것이다."""
        wanted = set(codes)
        return min((line.heard for line in self._lines if wanted & set(line.codes)), default=0.0)

    # --- 연결 나누기 ---

    def _arrange(self) -> None:
        """종목을 연결에 나눈다. 보던 종목은 자리를 옮기지 않는다."""
        for line in self._lines:
            kept = [code for code in line.codes if code in self._stocks]
            if len(kept) < len(line.codes):
                line.codes = kept
                line.changed.set()
        placed = {code for line in self._lines for code in line.codes}
        for code in self._stocks:
            if code in placed:
                continue
            line = next((line for line in self._lines if len(line.codes) < _CODES_PER_LINE), None)
            if line is None:
                line = _Line()
                self._lines.append(line)
                line.task = self._group.create_task(self._keep_line(line))
            line.codes.append(code)
            line.changed.set()
        for line in [line for line in self._lines if not line.codes]:
            self._lines.remove(line)
            assert line.task is not None
            line.task.cancel()

    async def _keep_line(self, line: _Line) -> None:
        wait = _RETRY_SECONDS
        while True:
            try:
                # 시세 서버는 같은 서버나 사설망에 있다. 압축하거나 프록시를 거칠 까닭이 없다
                async with connect(self._url, max_size=None, compression=None, proxy=None) as socket:
                    wait = _RETRY_SECONDS
                    await self._receive(line, socket)
            except (OSError, WebSocketException) as error:
                log.warning("market connection lost: %s", type(error).__name__)
            except Exception:  # 뜻밖의 글 하나 때문에 켜 둔 전략이 모두 멈추지 않게 한다
                log.exception("cannot read the market connection")
            await asyncio.sleep(wait)
            wait = min(wait * 2, _LONGEST_WAIT)

    async def _receive(self, line: _Line, socket: ClientConnection) -> None:
        telling = asyncio.create_task(self._tell_codes(line, socket))
        try:
            while True:
                async with asyncio.timeout(_SILENT_SECONDS):
                    text = await socket.recv()
                line.heard = clock.now()
                if telling.done():
                    telling.result()
                kind = text[:40]
                if '"bars"' in kind:
                    message = json.loads(text)
                    self._take(message["code"], from_market(read_bars(message)), set(message["gaps"]))
                elif '"error"' in kind:
                    log.error("market server refused: %s", text[:300])
        finally:
            telling.cancel()
            await asyncio.gather(telling, return_exceptions=True)

    async def _tell_codes(self, line: _Line, socket: ClientConnection) -> None:
        """볼 종목이 바뀔 때마다 통째로 다시 보낸다. 새로 넣은 종목은 빠진 봉을 채운다."""
        told: set[_Stock] = set()
        line.changed.set()
        while True:
            await line.changed.wait()
            line.changed.clear()
            codes = list(line.codes)
            known = await self._find_known(codes)
            await socket.send(json.dumps({"type": "watch", "ticks": known, "quotes": [], "orderbook": []}))
            now = {self._stocks[code]: code for code in codes if code in self._stocks}
            for stock, code in now.items():
                if code not in known:
                    stock.is_ready.set()
                elif stock not in told:
                    self._group.create_task(self._fill(code))
            told = set(now)

    async def _find_known(self, codes: list[str]) -> list[str]:
        """모르는 종목이 하나라도 있으면 시세 서버가 모두 거절한다. 상장 폐지된 종목 때문에 다른 전략이 멈추지 않게 뺀다."""
        while True:
            try:
                known = await self._market.quotes(codes)
                return [code for code in codes if code in known]
            except MarketUnavailable:
                await asyncio.sleep(_RETRY_SECONDS)

    # --- 봉 모으기 ---

    async def _fill(self, code: str) -> None:
        """오늘의 봉을 모두 묻는다. 방금 끝난 분은 늦은 체결이 다 든 뒤에 묻는다."""
        while code in self._stocks:
            now = clock.now()
            until = int(now // 60) * 60
            await asyncio.sleep(max(0.0, until + _SETTLE_SECONDS - now))
            try:
                async with self._asking:
                    bars = await self._market.bars(code, "1m", clock.day_start(clock.today()) + 1, until)
                self._store(code, from_market(bars))
            except Exception as error:  # 한 종목의 답이 이상해도 다른 종목의 봉은 이어서 받는다
                if not isinstance(error, MarketUnavailable):
                    log.exception("cannot read bars of %s", code)
                await asyncio.sleep(_RETRY_SECONDS)
                continue
            if code in self._stocks:
                self._stocks[code].is_ready.set()
            return

    def _take(self, code: str, bars: Bars, gaps: set[int]) -> None:
        """실시간으로 온 봉. 처음 온 봉에 빈 곳이 있을 때만 기다린다. 다시 온 봉은 이미 판단에 썼을 수 있다."""
        stock = self._stocks.get(code)
        if stock is None:
            return
        known, loop = set(stock.bars["t"].tolist()), asyncio.get_running_loop()
        for t in bars["t"].tolist():
            if t not in gaps:
                stock.gaps.pop(t, None)
            elif t not in known:
                stock.gaps[t] = loop.time() + config.GAP_WAIT_SECONDS
                loop.call_later(config.GAP_WAIT_SECONDS, self._announce, code)
            else:
                stock.gaps.setdefault(t, 0.0)
        self._store(code, bars)

    def _store(self, code: str, bars: Bars) -> None:
        stock = self._stocks.get(code)
        if stock is None or not len(bars):
            return
        kept = stock.bars[~np.isin(stock.bars["t"], bars["t"])]  # 고쳐진 봉은 나중 것을 쓴다
        merged = np.concatenate([kept, bars])
        merged.sort(order="t")
        days = intervals.day_start(merged["t"] - 1)
        stock.bars = merged[days == days[-1]]
        stock.gaps = {t: until for t, until in stock.gaps.items() if t >= stock.bars["t"][0]}
        self._announce(code)

    def _announce(self, code: str) -> None:
        if not self._fresh:
            asyncio.get_running_loop().call_later(_GATHER_SECONDS, self._tell_listeners)
        self._fresh.add(code)

    def _tell_listeners(self) -> None:
        listeners = {listener for code in self._fresh if code in self._stocks for listener in self._stocks[code].listeners}
        self._fresh.clear()
        for listener in listeners:
            listener()
