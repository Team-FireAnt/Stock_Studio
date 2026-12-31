"""/ws/market에 붙은 화면들에 시세를 나눠 보낸다(명세 3번, 9번).

- 0.2초마다 묶는다. 종목마다 글을 한 번만 만들어 보는 사람 모두에게 같은 것을 준다.
- 한 묶음이 300건을 넘으면 묶음 대신 snapshot(최근 100건)을 보낸다.
- 느린 화면에 1,000건 넘게 밀리면 밀린 것을 버리고 snapshot을 다시 보낸다. 한 사람 때문에 메모리가 차지 않게 한다.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np
from starlette.websockets import WebSocket, WebSocketDisconnect

from market_data import shapes
from market_data.config import Config
from market_data.intervals import STOCK_BAR
from market_data.live_market import LiveMarket, StockDay, Trade, as_row
from market_data.live_tables import LiveTables
from market_data.metrics import Meter
from shared import clock

log = logging.getLogger(__name__)

TOO_MANY = 4429  # 연결이 너무 많아 받지 않을 때의 닫는 번호

FinishedBar = tuple[tuple[int, ...], bool]  # 봉의 값과, 빠진 체결이 있는지


class Client:
    """화면 하나. 보낼 것을 모아 두면 `Hub._send`가 차례로 보낸다."""

    def __init__(self, socket: WebSocket, person: str) -> None:
        self.socket = socket
        self.person = person
        self.ticks: tuple[str, ...] = ()
        self.quotes: frozenset[str] = frozenset()
        self.books: tuple[str, ...] = ()
        self.wake = asyncio.Event()
        self.sending_since: float | None = None
        self.stuck = asyncio.Event()  # 오래 받지 못해 끊기로 했다
        # 보낼 것. 틱은 순서대로 모으고, 나머지는 가장 새것만 남긴다
        self.first: list[str] = []
        self.parts: list[tuple[str, str, int]] = []  # (종류, 글, 틱 수). 종류가 이어지면 메시지 하나로 합친다
        self.bars: OrderedDict[tuple[str, int], FinishedBar] = OrderedDict()
        self.changed_quotes: set[str] = set()
        self.due_books: set[str] = set()
        self.seen: dict[str, int] = {}  # 묶음 사이에 snapshot을 받은 종목과 그때의 누적 거래량
        self.latest: dict[str, str] = {}  # 종류마다 가장 새 글(indices, market, alive)
        self.oldest: float | None = None  # 보낼 틱 가운데 가장 오래된 것을 수집기가 받은 때
        self.dropped = 0

    @property
    def waiting_ticks(self) -> int:
        return sum(count for _, _, count in self.parts)


class Hub:
    def __init__(self, config: Config, market: LiveMarket, tables: LiveTables, state: Callable[[], dict[str, Any]]) -> None:
        self.config = config
        self.market = market
        self.tables = tables
        self.state = state
        self.clients: set[Client] = set()
        self.people: Counter[str] = Counter()
        self.meter = Meter()
        self._oldest: float | None = None  # 이번 묶음에서 가장 먼저 받은 체결을 수집기가 받은 때
        self._fresh: dict[str, list[Trade]] = {}
        self._late: dict[str, list[Trade]] = {}
        self._changed_bars: dict[str, set[int]] = {}
        self._changed_quotes: set[str] = set()
        self._watched: Counter[str] = Counter()  # 틱을 보는 종목과 보는 화면 수
        self._watched_books: Counter[str] = Counter()
        self._announced = self._finished_until()  # 이 시각까지 끝난 봉은 이미 보냈다
        self._quote_texts: dict[str, tuple[int, str]] = {}
        self._book_texts: dict[str, tuple[Any, str]] = {}
        self._indices_text = ""
        self._state_key: tuple[Any, ...] = ()
        market.on_trade = self.take_trade
        market.on_caught_up = self.send_snapshots
        market.on_new_day = self.start_day
        tables.watched = lambda: self._watched_books
        tables.on_books = self.send_books
        tables.on_indices = self.send_indices

    # --- 보는 종목 ---

    @property
    def tick_codes(self) -> list[str]:
        return list(self._watched)

    def watch(self, client: Client, ticks: Iterable[str], quotes: Iterable[str], books: Iterable[str]) -> None:
        """보는 종목을 통째로 바꾼다. 새로 넣은 종목은 지금 값을 바로 보낸다."""
        ticks, books, quotes = tuple(dict.fromkeys(ticks)), tuple(dict.fromkeys(books)), frozenset(quotes)
        new_ticks = [code for code in ticks if code not in client.ticks]
        gone = set(client.ticks) - set(ticks)
        self._count(self._watched, client.ticks, ticks)
        self._count(self._watched_books, client.books, books)
        if gone:  # 떠난 종목의 밀린 틱이 섞여 있을 수 있다. 남은 종목은 snapshot으로 다시 맞춘다
            waiting = bool(client.parts)
            client.parts.clear()
            for key in [key for key in client.bars if key[0] in gone]:
                del client.bars[key]
            if waiting:
                new_ticks = list(ticks)
        client.ticks, client.books = ticks, books
        for code in new_ticks:
            self._add_snapshot(client, code)
        client.changed_quotes = (client.changed_quotes & quotes) | (quotes - client.quotes)
        client.quotes = quotes
        client.due_books = {code for code in books if code in self.tables.books}
        client.wake.set()

    @staticmethod
    def _count(counter: Counter[str], before: Iterable[str], after: Iterable[str]) -> None:
        counter.subtract(before)
        counter.update(after)
        for code in [code for code, count in counter.items() if count <= 0]:
            del counter[code]

    def _add_snapshot(self, client: Client, code: str) -> None:
        stock = self.market.stocks.get(code)
        cum_volume = stock.cum_volume if stock else 0
        rows = stock.last_trades(self.config.recent_ticks) if stock else []
        client.parts.append(("snapshot", shapes.snapshot_message(code, cum_volume, rows), 0))
        client.seen[code] = cum_volume  # 아직 묶어 보내지 않은 틱이 이미 들어 있다

    # --- 새 일 받기 ---

    def take_trade(self, stock: StockDay, trade: Trade, newest: bool, changed: tuple[int, ...]) -> None:
        code = stock.code
        self._changed_quotes.add(code)
        if code not in self._watched:
            return
        if newest:
            self._fresh.setdefault(code, []).append(trade)
            self._oldest = min(self._oldest or self.market.last_received, self.market.last_received)
        else:
            self._late.setdefault(code, []).append(trade)
            before = stock.bars.before(changed[0])
            if before is not None:  # 그 봉과의 사이가 비어 있었으면 값은 그대로여도 빈 곳이 없어졌을 수 있다
                changed = (before, *changed)
        for start in changed:
            if start + 60 <= self._announced:
                self._changed_bars.setdefault(code, set()).add(start)

    def send_snapshots(self) -> None:
        """밀린 큐를 다 따라잡았다. 그동안의 틱을 보내지 않고 최근 것만 새로 보낸다."""
        self._fresh.clear()
        self._late.clear()
        for client in self.clients:
            self._skip_ahead(client)
            client.wake.set()

    def start_day(self) -> None:
        self._changed_bars.clear()
        self._quote_texts.clear()
        self._announced = self._finished_until()
        self.send_snapshots()
        for client in self.clients:
            client.bars.clear()
            client.changed_quotes = set(client.quotes)

    def send_books(self) -> None:
        for client in self.clients:
            if client.books:
                client.due_books.update(client.books)
                client.wake.set()

    def send_indices(self) -> None:
        text = shapes.indices_message(self.index_shapes())
        if text != self._indices_text:
            self._indices_text = text
            self._send_all("indices", text)

    def index_shapes(self) -> list[dict[str, Any]]:
        return [shapes.index(index.name, index.value, index.change, index.t) for index in self.tables.indices.values() if index.values]

    def _send_all(self, kind: str, text: str) -> None:
        for client in self.clients:
            client.latest[kind] = text
            client.wake.set()

    # --- 묶어 보내기 ---

    async def run(self) -> None:
        """0.2초마다 틱과 봉을, 1초마다 현재가와 alive를 나눠 준다."""
        loop = asyncio.get_running_loop()
        next_batch = next_quotes = next_alive = loop.time()
        while True:
            now = loop.time()
            if now >= next_quotes:
                self._share_quotes()
                next_quotes = max(next_quotes + self.config.quote_seconds, now)
            if now >= next_alive:
                self._send_all("alive", shapes.alive_message(clock.now()))
                self._share_state()
                self._close_stuck()
                next_alive = max(next_alive + self.config.alive_seconds, now)
            self.share_batch()
            next_batch = max(next_batch + self.config.batch_seconds, loop.time())
            await asyncio.sleep(next_batch - loop.time())

    def share_batch(self) -> None:
        """모인 틱과 끝난 봉을 화면마다 나눠 담는다."""
        fresh, self._fresh = self._fresh, {}
        late, self._late = self._late, {}
        oldest, self._oldest = self._oldest, None
        if self.market.catching_up:
            return
        limit = self.config.batch_max_ticks
        too_many = {code for code in fresh.keys() | late.keys() if len(fresh.get(code, ())) > limit or len(late.get(code, ())) > limit}
        texts = {(kind, code): (len(rows), shapes.trade_text(rows)) for kind, group in (("ticks", fresh), ("fill", late)) for code, rows in group.items() if code not in too_many}
        bars = self._finished_bars()
        if not (texts or too_many or bars or any(client.seen for client in self.clients)):
            return
        for client in self.clients:
            self._add_batch(client, fresh, texts, too_many)
            if oldest is not None and not fresh.keys().isdisjoint(client.ticks):
                client.oldest = min(client.oldest or oldest, oldest)
            for code in client.ticks:
                for bar in bars.get(code, ()):
                    client.bars[code, bar[0][0]] = bar
            if client.parts or client.bars:
                client.wake.set()

    def _add_batch(self, client: Client, fresh: dict[str, list[Trade]], texts: dict[tuple[str, str], tuple[int, str]], too_many: set[str]) -> None:
        if client.waiting_ticks > self.config.slow_max_ticks:  # 앞서 담은 묶음이 아직 이만큼 남았다
            client.dropped += client.waiting_ticks
            self._skip_ahead(client)
            client.seen.clear()  # 이번 묶음까지 든 snapshot이다
            return
        seen, client.seen = client.seen, {}
        for code in client.ticks:
            if code in too_many:
                self._add_snapshot(client, code)
                client.seen.clear()  # 묶음이 끝난 뒤의 snapshot이라 겹치는 틱이 없다
                continue
            for kind in ("ticks", "fill"):
                found = texts.get((kind, code))
                if not found:
                    continue
                count, text = found
                if kind == "ticks" and code in seen:  # 방금 snapshot으로 받은 것은 뺀다
                    rows = [trade for trade in fresh[code] if trade.cum_volume > seen[code]]
                    count, text = len(rows), shapes.trade_text(rows)
                if count:
                    client.parts.append((kind, text, count))

    def _skip_ahead(self, client: Client) -> None:
        """밀린 틱을 버리고 종목마다 snapshot으로 다시 시작한다."""
        client.parts.clear()
        for code in client.ticks:
            self._add_snapshot(client, code)

    def _finished_until(self) -> int:
        return int((clock.now() - self.config.bar_wait_seconds) // 60) * 60

    def _finished_bars(self) -> dict[str, list[FinishedBar]]:
        """방금 끝났거나 고쳐진 봉. 늦게 오는 체결이 있어 끝나고 2초 뒤에 보낸다."""
        until = self._finished_until()
        if until <= self._announced and not self._changed_bars:
            return {}
        changed, self._changed_bars = self._changed_bars, {}
        found = {}
        for code in self._watched:
            stock = self.market.stocks.get(code)
            if stock is None:
                continue
            starts = changed.get(code, set()) | {start for start in _tail(stock.bars.starts, self._announced - 60) if start + 60 <= until}
            if starts:
                found[code] = [(as_row(stock.bars.bar(start)), stock.has_gap(start)) for start in sorted(starts)]
        self._announced = max(until, self._announced)
        return found

    def _share_quotes(self) -> None:
        changed, self._changed_quotes = self._changed_quotes, set()
        if not changed:
            return
        for client in self.clients:
            mine = client.quotes & changed
            if mine:
                client.changed_quotes |= mine
                client.wake.set()

    def _share_state(self) -> None:
        state = self.state()
        key = (state["day"], state["is_today"], state["session"], state["holiday"], state["next_open_t"], state["source"])
        if self._state_key and key != self._state_key:
            self._send_all("market", shapes.state_message("market", state))
        self._state_key = key

    def _close_stuck(self) -> None:
        """오래 한 글자도 받지 못한 화면은 끊는다. 살아 있으면 다시 연결한다."""
        now = time.monotonic()
        for client in self.clients:
            if client.sending_since is not None and now - client.sending_since > self.config.slow_close_seconds:
                log.info("closing a client that has not read for %.0f seconds", now - client.sending_since)
                client.stuck.set()

    # --- 연결 하나 ---

    async def serve(self, socket: WebSocket, person: str, limit: int) -> None:
        """한 화면이 붙어 있는 동안. 자리가 없으면 이유를 알리고 닫는다. 쓰던 연결은 끊지 않는다."""
        await socket.accept()
        reason = self._refusal(person, limit)
        if reason:
            await socket.send_text(shapes.error_message(reason))
            await socket.close(TOO_MANY)
            return
        client = Client(socket, person)
        self.clients.add(client)
        self.people[person] += 1
        client.first.append(shapes.state_message("hello", self.state()))
        if self._indices_text or self.tables.indices:
            self._indices_text = self._indices_text or shapes.indices_message(self.index_shapes())
            client.latest["indices"] = self._indices_text
        client.wake.set()
        tasks = [asyncio.create_task(work) for work in (self._receive(client), client.stuck.wait(), self._send(client))]
        try:
            await asyncio.wait(tasks[:2], return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.watch(client, (), (), ())
            self.clients.discard(client)
            self.people[person] -= 1
            if self.people[person] <= 0:
                del self.people[person]

    def _refusal(self, person: str, limit: int) -> str | None:
        if len(self.clients) >= self.config.max_connections:
            return "지금 보는 사람이 많아 실시간 시세를 더 보낼 수 없어요. 자리가 나면 저절로 이어져요."
        if self.people[person] >= limit:
            return f"실시간 시세는 창 {limit}개까지 받을 수 있어요. 쓰지 않는 창을 닫으면 저절로 이어져요."
        return None

    async def _receive(self, client: Client) -> None:
        while True:
            try:
                message = await client.socket.receive_json()
            except WebSocketDisconnect:
                return
            except (ValueError, KeyError, TypeError):
                client.first.append(shapes.error_message("JSON으로 보내야 한다."))
                client.wake.set()
                continue
            problem = self._read_watch(client, message)
            if problem:
                client.first.append(shapes.error_message(problem))
                client.wake.set()

    def _read_watch(self, client: Client, message: Any) -> str | None:
        """잘못된 것이 있으면 까닭을 돌려준다. 모양이 틀리면 보던 종목을 그대로 두고, 모르는 종목은 그것만 뺀다.

        관심 종목에 상장폐지된 종목이 하나 있다고 나머지까지 멈추면 안 된다.
        """
        if not isinstance(message, dict) or message.get("type") != "watch":
            return "type이 watch인 메시지만 받는다."
        lists, unknown = [], []
        for name, limit in (("ticks", self.config.max_tick_codes), ("quotes", self.config.max_quote_codes), ("orderbook", self.config.max_book_codes)):
            codes = message.get(name, [])
            if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes):
                return f"{name}는 종목 코드의 목록이어야 한다."
            if len(set(codes)) > limit:
                return f"{name}는 {limit}개까지 볼 수 있다."
            unknown += [code for code in codes if code not in self.market.stocks]
            lists.append([code for code in codes if code in self.market.stocks])
        self.watch(client, *lists)
        return f"모르는 종목 코드라 뺐다: {', '.join(unknown[:5])[:80]}" if unknown else None

    async def _send(self, client: Client) -> None:
        try:
            while True:
                await client.wake.wait()
                client.wake.clear()
                oldest, client.oldest = client.oldest, None
                for text in self._take(client):
                    client.sending_since = time.monotonic()
                    await client.socket.send_text(text)
                    client.sending_since = None
                if oldest is not None:
                    self.meter.delays.append(clock.now() - oldest)
        except (WebSocketDisconnect, RuntimeError):  # 보내는 사이에 화면이 떠났다. 받는 쪽이 정리한다
            client.parts.clear()

    def _take(self, client: Client) -> Iterable[str]:
        """쌓인 것을 차례로 꺼낸다. 하나 보낼 때마다 다시 보므로, 늦게 보내는 것도 그때의 새 값이다."""
        while client.first:
            yield client.first.pop(0)
        for kind in ("market", "alive"):
            if kind in client.latest:
                yield client.latest.pop(kind)
        while client.parts:
            yield self._take_part(client)
        while client.bars:
            code = next(iter(client.bars))[0]
            keys = [key for key in client.bars if key[0] == code]
            bars = sorted(client.bars.pop(key) for key in keys)
            yield shapes.bars_message(code, np.array([row for row, _ in bars], dtype=STOCK_BAR), [row[0] for row, has_gap in bars if has_gap])
        if client.changed_quotes:
            codes, client.changed_quotes = client.changed_quotes, set()
            yield shapes.quotes_message(self._quote_text(code) for code in sorted(codes) if code in self.market.stocks)
        while client.due_books:
            code = client.due_books.pop()
            yield self._book_text(code)
        if "indices" in client.latest:
            yield client.latest.pop("indices")

    @staticmethod
    def _take_part(client: Client) -> str:
        """이어진 같은 종류의 묶음을 메시지 하나로 합친다."""
        kind, text, _ = client.parts[0]
        if kind == "snapshot":
            client.parts.pop(0)
            return text
        size = next((i for i, part in enumerate(client.parts) if part[0] != kind), len(client.parts))
        texts = [text for _, text, _ in client.parts[:size]]
        del client.parts[:size]
        return shapes.ticks_message(kind, texts)

    def _quote_text(self, code: str) -> str:
        stock = self.market.stocks[code]
        made = self._quote_texts.get(code)
        if made is None or made[0] != stock.version:
            made = self._quote_texts[code] = (stock.version, shapes.dump(shapes.quote_row(stock)))
        return made[1]

    def _book_text(self, code: str) -> str:
        book = self.tables.books.get(code)
        made = self._book_texts.get(code)
        if made is None or made[0] is not book:
            made = self._book_texts[code] = (book, shapes.orderbook_message(shapes.orderbook(code, book)))
        return made[1]


def _tail(starts: list[int], after: int) -> Iterable[int]:
    """after보다 큰 것을 뒤에서부터."""
    for start in reversed(starts):
        if start <= after:
            return
        yield start
