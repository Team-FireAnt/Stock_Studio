"""LS증권을 흉내 내는 시험 서버: `python -m market_data.fake_ls`. 지어낸 시세를 준다(sample_market.py).

지금-규칙 1번, 4번에 적힌 동작만 흉내 낸다. 거기에 없어 짐작한 것에는 "확인 필요"라고 적었다. 진짜 LS도 이렇다고 믿지 않는다.

하루의 체결이 정해져 있어서 켜는 순간 "지금"부터 보낸다. 일부러 빠뜨린 체결도 t8454로 물으면 그대로 나온다.
시험할 때는 /control로 체결을 빠뜨리거나, 늦추거나, 한꺼번에 몰거나, 연결을 끊는다:

    curl -X POST localhost:18090/control -d '{"drop_next": {"code": "990010", "count": 5}}'
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import heapq
import json
import logging
import time
from collections import Counter, deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import parse_qs

import numpy as np
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from market_data.sample_market import BUY, SELL, DayTicks, SampleMarket, price_limits
from shared import clock, market_calendar

log = logging.getLogger(__name__)

INDEX_CODES = {"001": "KOSPI", "301": "KOSDAQ"}
PAGE = 20  # t8454가 한 번에 주는 건수
HALT_PAGE = 100  # t1405가 한 번에 주는 종목 수
VISIBLE_IN_MINUTE = 4_000  # 조회를 시작한 분에서 보이는 건수
MAX_SKIP = 9_999
BOOK_BLOCK = 10.0  # 호가를 이만큼(초)씩 미리 만든다


@dataclass
class Settings:
    """흉내의 숫자."""

    pump_seconds: float = 0.2  # LS가 체결을 묶어 보내는 간격
    delay_seconds: float = 0.4  # 체결된 때부터 보낼 때까지
    index_seconds: float = 10.0
    sessions_per_key: int = 3
    registrations_per_session: int = 200
    queries_per_second: float = 1.0  # 키 하나의 조회 한도
    token_seconds: float = 0.0  # 0이면 진짜처럼 다음 07:00에 끝난다


@dataclass
class Control:
    """/control로 바꾸는 스위치."""

    drop_rate: float = 0.0  # 체결을 이 비율로 빠뜨린다
    drop_next: Counter[str] = field(default_factory=Counter)  # 종목마다 다음 몇 건을 빠뜨린다
    delay_next: dict[str, tuple[int, float]] = field(default_factory=dict)  # 종목마다 (다음 몇 건, 몇 초) 늦게 보낸다
    hold_until: float = 0.0  # 이때까지 모아 두었다가 한꺼번에 보낸다
    reject: Counter[str] = field(default_factory=Counter)  # tr_key마다 등록을 몇 번 거절할지
    max_sessions: int | None = None  # 키 하나의 연결 수. 넘으면 [10011]
    refuse_until: float = 0.0  # 이때까지 연결을 받지 않는다
    reject_queries: int = 0  # t8454를 몇 번 거절할지
    query_seconds: float = 0.0  # t8454의 답을 이만큼 늦춘다
    halted: list[str] = field(default_factory=list)  # t1405로 물으면 나오는 거래 정지 종목


class Session:
    """실시간 연결 하나."""

    def __init__(self, socket: WebSocket) -> None:
        self.socket = socket
        self.key = ""
        self.trades: set[str] = set()
        self.books: set[str] = set()
        self.others: set[tuple[str, str]] = set()
        self.outbox: deque[str] = deque()
        self.wake = asyncio.Event()
        self.closing = asyncio.Event()

    @property
    def registrations(self) -> int:
        return len(self.trades) + len(self.books) + len(self.others)

    def put(self, text: str) -> None:
        self.outbox.append(text)
        self.wake.set()


class Tape:
    """한 종목의 오늘 체결과, 어디까지 보냈는지."""

    def __init__(self, ticks: DayTicks) -> None:
        self.ticks = ticks
        self.sent = 0
        self.high = np.maximum.accumulate(ticks.price) if len(ticks) else ticks.price
        self.low = np.minimum.accumulate(ticks.price) if len(ticks) else ticks.price
        self.krx = _one_exchange(ticks, ~ticks.nxt)
        self.nxt = _one_exchange(ticks, ticks.nxt)

    def skip_to(self, moment: float) -> None:
        self.sent = int(np.searchsorted(self.ticks.time, moment, side="right"))


@dataclass(frozen=True)
class Exchange:
    """거래소 하나의 체결과 그 거래소만의 누적 값."""

    time: np.ndarray
    price: np.ndarray
    volume: np.ndarray
    side: np.ndarray
    cum: np.ndarray
    sell_n: np.ndarray
    buy_n: np.ndarray
    sell_vol: np.ndarray
    buy_vol: np.ndarray


def _one_exchange(ticks: DayTicks, chosen: np.ndarray) -> Exchange:
    volume, side, counted = ticks.volume[chosen], ticks.side[chosen], ticks.counted[chosen]
    sells, buys = (side == SELL) & counted, (side == BUY) & counted
    return Exchange(ticks.time[chosen], ticks.price[chosen], volume, side, np.cumsum(volume), np.cumsum(sells), np.cumsum(buys), np.cumsum(volume * sells), np.cumsum(volume * buys))


class FakeLS:
    def __init__(self, market: SampleMarket, settings: Settings | None = None) -> None:
        self.market = market
        self.settings = settings or Settings()
        self.control = Control()
        self.sessions: set[Session] = set()
        self.tapes: dict[str, Tape] = {}
        self.day: date | None = None
        self.tokens: dict[str, tuple[str, float]] = {}  # 토큰 → (키, 끝나는 때)
        self.stats: Counter[str] = Counter()
        self.dropped: deque[tuple[str, int]] = deque(maxlen=100_000)
        self.sent_at: dict[str, deque[tuple[int, float]]] = {}  # 종목마다 (누적 거래량, 보낸 때)
        self.registered_at: deque[float] = deque(maxlen=100_000)
        self._late: list[tuple[float, int, str, str]] = []  # (보낼 때, 순서, 종목, 글)
        self._last_query: dict[str, float] = {}
        self._books: dict[str, tuple[np.ndarray, int]] = {}
        self._next_index = 0.0
        self._events: list[tuple[float, str, str, dict[str, str]]] = []
        self._random = np.random.default_rng(1)

    # --- 하루 ---

    def start_day(self, day: date, moment: float) -> None:
        """그날의 체결을 모두 만들고 moment까지는 이미 지나간 것으로 친다."""
        self.day = day
        self.tapes, self._books, self._events = {}, {}, []
        if not self.market.has_day(day):
            return
        for code in self.market.codes:
            tape = self.tapes[code] = Tape(self.market.ticks(code, day))
            tape.skip_to(moment)
        self._events = [event for event in self._day_events(day) if event[0] > moment]
        log.info("%s: %d trades to send", day, sum(len(tape.ticks) - tape.sent for tape in self.tapes.values()))

    def _day_events(self, day: date) -> list[tuple[float, str, str, dict[str, str]]]:
        """장 상태(JIF)와 VI(UVI). VI는 진짜처럼 KRX와 NXT의 칸이 함께 있고, 여기서는 KRX만 걸린다."""
        events = []
        for hour, minute, status in ((9, 0, "21"), (15, 20, "31"), (15, 30, "41")):
            for market in ("1", "2"):
                events.append((float(clock.at(day, hour, minute)), "JIF", "0", {"jangubun": market, "jstatus": status}))
        for code, minute, price in self.market.halts(day):
            for state, at in (("1", minute), ("0", minute + 2)):
                moment = float(clock.at(day, 8) + at * 60)
                events.append((moment, "UVI", "0000000000", _halt_body(code, state, price, _hms(moment))))
        return sorted(events, key=lambda event: event[0])

    def add_burst(self, code: str, second: int, count: int) -> None:
        """second초(그날 0시부터)에 count건을 몰아넣는다. 아직 오지 않은 때여야 이미 보낸 체결이 바뀌지 않는다."""
        assert self.day is not None
        old = self.tapes[code]
        self.market.bursts.setdefault((code, self.day), []).append((second, count))
        tape = Tape(self.market.ticks(code, self.day))
        tape.sent = old.sent
        self.tapes[code] = tape
        self._books.pop(code, None)

    # --- 보내기 ---

    async def pump(self) -> None:
        while True:
            started = time.monotonic()
            now = clock.now()
            day = clock.to_kst(now).date()
            if day != self.day:
                self.start_day(day, clock.day_start(day) if self.day else now - self.settings.delay_seconds)
            if self.tapes and now >= self.control.hold_until:
                self._send_until(now - self.settings.delay_seconds, now)
            await asyncio.sleep(max(0.001, self.settings.pump_seconds - (time.monotonic() - started)))

    def _send_until(self, moment: float, now: float) -> None:
        for code, tape in self.tapes.items():
            last = int(np.searchsorted(tape.ticks.time, moment, side="right"))
            if last > tape.sent:
                self._send_trades(code, tape, range(tape.sent, last), now)
                tape.sent = last
        while self._late and self._late[0][0] <= now:
            _, _, code, text = heapq.heappop(self._late)
            self._deliver_trade(code, text)
        self._send_books(moment)
        if moment >= self._next_index:
            self._send_indices(moment)
            self._next_index = moment - moment % self.settings.index_seconds + self.settings.index_seconds
        while self._events and self._events[0][0] <= moment:
            _, tr_code, tr_key, body = self._events.pop(0)
            self._deliver(tr_code, tr_key, body)

    def _send_trades(self, code: str, tape: Tape, indices: range, now: float) -> None:
        receivers = [session for session in self.sessions if code in session.trades]
        if not receivers:
            return
        chances = self._random.random(len(indices)) if self.control.drop_rate else None
        sent = self.sent_at.setdefault(code, deque(maxlen=20_000))
        for order, i in enumerate(indices):
            cum = int(tape.ticks.cum_volume[i])
            if self.control.drop_next[code] > 0 or (chances is not None and chances[order] < self.control.drop_rate):
                self.control.drop_next[code] = max(0, self.control.drop_next[code] - 1)
                self.dropped.append((code, cum))
                self.stats["dropped"] += 1
                continue
            text = _message("US3", f"U{code}   ", self._trade_body(tape, i))
            count, seconds = self.control.delay_next.get(code, (0, 0.0))
            if count:
                self.control.delay_next[code] = (count - 1, seconds)
                heapq.heappush(self._late, (now + seconds, cum, code, text))
                self.stats["delayed"] += 1
                continue
            for session in receivers:
                session.put(text)
            sent.append((cum, time.time()))
            self.stats["trades"] += 1

    def _deliver_trade(self, code: str, text: str) -> None:
        for session in self.sessions:
            if code in session.trades:
                session.put(text)

    def _trade_body(self, tape: Tape, i: int) -> dict[str, str]:
        """US3의 값 28개. 모두 글자로 온다."""
        ticks = tape.ticks
        price, change = int(ticks.price[i]), int(ticks.price[i]) - ticks.prev_close
        cum = int(ticks.cum_volume[i])
        sell_volume, buy_volume = int(ticks.sell_vol[i]), int(ticks.buy_vol[i])
        bid = int(ticks.bid[i])
        return {
            "shcode": ticks.code, "chetime": _hms(float(ticks.ts[i])), "exchname": "NXT" if ticks.nxt[i] else "KRX", "price": str(price), "cvolume": str(int(ticks.volume[i])),
            "cgubun": {BUY: "+", SELL: "-"}.get(int(ticks.side[i]), ""), "volume": str(cum), "mdchecnt": str(int(ticks.sell_n[i])), "mschecnt": str(int(ticks.buy_n[i])),
            "mdvolume": str(sell_volume), "msvolume": str(buy_volume), "change": str(abs(change)), "sign": _sign(price, ticks.prev_close), "value": str(int(ticks.amount[i]) // 1_000_000),
            "open": str(int(ticks.price[0])), "high": str(int(tape.high[i])), "low": str(int(tape.low[i])), "opentime": _hms(float(ticks.ts[0])), "hightime": "", "lowtime": "",
            "drate": f"{change / ticks.prev_close * 100:.2f}", "cpower": f"{buy_volume / sell_volume * 100:.2f}" if sell_volume else "0.00", "w_avrg": str(int(ticks.amount[i]) // cum),
            "jnilvolume": "0", "bidho": str(bid), "offerho": str(max(bid, price)), "ex_shcode": f"{'N' if ticks.nxt[i] else 'K'}{ticks.code}", "status": "00",
        }  # fmt: skip

    def _send_books(self, moment: float) -> None:
        """많이 거래되는 종목은 0.2초마다, 드문 종목은 1초마다 호가가 바뀐다."""
        if market_calendar.session_at(moment) == "closed" or clock.at(self.day, 8, 50) <= moment < clock.at(self.day, 9):  # type: ignore[arg-type]
            return
        wanted = {code for session in self.sessions for code in session.books}
        for code in wanted & self.tapes.keys():
            books, position = self._books.get(code, (np.zeros(0), 0))
            if position >= len(books) or books["time"][position] < moment - BOOK_BLOCK:
                step = {8: 0.2, 9: 0.2, 10: 0.2, 7: 0.5, 6: 0.5}.get(self.market.companies[self.market.position[code]].activity, 1.0)
                start = np.ceil(moment / step) * step
                books, position = self.market.books(self.tapes[code].ticks, start + np.arange(int(BOOK_BLOCK / step)) * step), 0
            last = position + int(np.searchsorted(books["time"][position:], moment, side="right"))
            self._books[code] = (books, last)
            if last > position:
                text = _message("UH1", f"U{code}   ", _book_body(code, books[last - 1]))
                self.stats["books"] += 1
                for session in self.sessions:
                    if code in session.books:
                        session.put(text)

    def _send_indices(self, moment: float) -> None:
        """지수. 칸 이름은 확인 필요."""
        assert self.day is not None
        start, end = clock.at(self.day, 9), clock.at(self.day, 15, 30)
        if not start <= moment <= end + self.settings.index_seconds:
            return
        moment = min(moment, end)
        for tr_key, name in INDEX_CODES.items():
            times = np.arange(start, moment + 1, 60.0)
            values = self.market.index_values(name, self.day, np.append(times, moment))
            value, previous = float(values[-1]), self.market.index_prev_close(name, self.day)
            body = {
                "time": _hms(moment), "jisu": f"{value:.2f}", "sign": "2" if value > previous else "5" if value < previous else "3", "change": f"{abs(value - previous):.2f}",
                "drate": f"{(value / previous - 1) * 100:.2f}", "volume": "0", "value": "0", "openjisu": f"{values[0]:.2f}", "highjisu": f"{values.max():.2f}", "lowjisu": f"{values.min():.2f}", "upcode": tr_key,
            }  # fmt: skip
            self._deliver("IJ_", tr_key, body)

    def _deliver(self, tr_code: str, tr_key: str, body: dict[str, str]) -> None:
        text = _message(tr_code, tr_key, body)
        for session in self.sessions:
            if (tr_code, tr_key) in session.others:
                session.put(text)

    # --- 연결 하나 ---

    async def serve(self, socket: WebSocket) -> None:
        if clock.now() < self.control.refuse_until:
            await socket.close(1013)
            return
        await socket.accept()
        session = Session(socket)
        self.sessions.add(session)
        self.stats["connections"] += 1
        tasks = [asyncio.create_task(work) for work in (self._receive(session), session.closing.wait(), self._send(session))]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.sessions.discard(session)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _receive(self, session: Session) -> None:
        while True:
            try:
                message = json.loads(await session.socket.receive_text())
            except WebSocketDisconnect:
                return
            self._register(session, message["header"], message["body"])

    def _register(self, session: Session, header: dict[str, str], body: dict[str, str]) -> None:
        tr_code, tr_key = body["tr_cd"], body["tr_key"]
        self.registered_at.append(time.monotonic())
        problem = self._registration_problem(session, header, tr_code, tr_key)
        if problem is None:
            code = tr_key[1:7]
            if tr_code == "US3":
                session.trades.add(code)
            elif tr_code == "UH1":
                session.books.add(code)
            else:
                session.others.add((tr_code, tr_key))
        self.stats["registered" if problem is None else "rejected"] += 1
        code, text = problem or ("00000", "정상처리")
        session.put(json.dumps({"header": {"tr_cd": tr_code, "tr_key": tr_key, "tr_type": header.get("tr_type"), "rsp_cd": code, "rsp_msg": text}, "body": None}, ensure_ascii=False))

    def _registration_problem(self, session: Session, header: dict[str, str], tr_code: str, tr_key: str) -> tuple[str, str] | None:
        """거절의 코드와 글. [10011] 말고는 확인 필요."""
        key, expires = self.tokens.get(header.get("token", ""), ("", 0.0))
        if not key or clock.now() >= expires:
            return "00121", "유효하지 않은 토큰"
        session.key = key
        limit = self.control.max_sessions if self.control.max_sessions is not None else self.settings.sessions_per_key
        if sum(other.key == key for other in self.sessions) > limit:
            return "10011", "[10011] 연결 수 초과"
        if session.registrations >= self.settings.registrations_per_session:
            return "10012", "등록 수 초과"
        if self.control.reject[tr_key] > 0:
            self.control.reject[tr_key] -= 1
            return "10001", "등록 거절"
        if tr_code in ("US3", "UH1") and tr_key[1:7] not in self.market.position:
            return "10002", "없는 종목"
        return None

    async def _send(self, session: Session) -> None:
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            while True:
                await session.wake.wait()
                session.wake.clear()
                while session.outbox:
                    await session.socket.send_text(session.outbox.popleft())

    # --- HTTP ---

    async def token(self, request: Request) -> Response:
        form = {name: values[0] for name, values in parse_qs((await request.body()).decode()).items()}
        if form.get("grant_type") != "client_credentials" or not form.get("appkey") or not form.get("appsecretkey"):
            return JSONResponse({"error_code": "IGW00105", "error_description": "잘못된 요청"}, 400)
        expires = clock.now() + self.settings.token_seconds if self.settings.token_seconds else _next_seven()
        token = _jwt({"sub": form["appkey"], "exp": int(expires), "jti": self.stats["tokens"]})
        self.stats["tokens"] += 1
        self.tokens[token] = (form["appkey"], expires)
        return JSONResponse({"access_token": token, "token_type": "Bearer", "expires_in": int(expires - clock.now()), "scope": "oob"})

    def _key_of(self, request: Request) -> str | None:
        key, expires = self.tokens.get(request.headers.get("authorization", "").removeprefix("Bearer "), ("", 0.0))
        return key if key and clock.now() < expires else None

    async def query(self, request: Request) -> Response:
        """t8454: 당일 체결을 최신부터 20건씩. 키마다 1초에 1건이다."""
        key = self._key_of(request)
        if key is not None and request.headers.get("tr_cd") == "t1405":
            return self._halted((await request.json())["t1405InBlock"])
        if key is None or request.headers.get("tr_cd") != "t8454":
            return JSONResponse({"rsp_cd": "IGW00121", "rsp_msg": "유효하지 않은 토큰이나 TR"}, 401)
        now = time.monotonic()
        too_fast = now - self._last_query.get(key, -10.0) < 1 / self.settings.queries_per_second - 0.02
        self._last_query[key] = now
        self.stats["queries"] += 1
        if self.control.query_seconds:
            await asyncio.sleep(self.control.query_seconds)
        if too_fast or self.control.reject_queries > 0:
            self.control.reject_queries = max(0, self.control.reject_queries - 1)
            self.stats["rejected_queries"] += 1
            return JSONResponse({"rsp_cd": "IGW00201", "rsp_msg": "초당 전송 건수를 초과"}, 500)  # 코드와 상태는 확인 필요
        block = (await request.json())["t8454InBlock"]
        rows, following = self._page(block)
        return JSONResponse({"rsp_cd": "00000", "rsp_msg": "조회 완료", "t8454OutBlock": {"cts_time": following}, "t8454OutBlock1": rows})

    def _halted(self, block: dict[str, Any]) -> Response:
        """t1405: 거래 정지 종목을 100개씩. cts_shcode는 앞쪽의 마지막 종목이고, 끝이면 빈다."""
        codes = [code for code in sorted(self.control.halted) if code > block["cts_shcode"].strip()]
        following = codes[HALT_PAGE - 1] if len(codes) > HALT_PAGE else ""
        rows = [{"shcode": code, "hname": code} for code in codes[:HALT_PAGE]]
        return JSONResponse({"rsp_cd": "00000", "rsp_msg": "조회 완료", "t1405OutBlock": {"cts_shcode": following}, "t1405OutBlock1": rows})

    def _page(self, block: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
        """cts_time은 거꾸로 읽기 시작하는 시각 6자리와 건너뛸 수 4자리다. 비우면 endtime의 마지막 초에서 시작한다."""
        tape = self.tapes.get(block["shcode"])
        if tape is None or self.day is None or block["exchgubun"] not in ("K", "N"):  # 통합(U) 조회는 구멍이 그대로라 쓰지 않는다
            return [], ""
        rows = tape.krx if block["exchgubun"] == "K" else tape.nxt
        position = block["cts_time"] or f"{block['endtime']}590000"
        begin, skip = _at_text(self.day, position[:6]), int(position[6:])
        now = min(clock.now() - self.settings.delay_seconds, begin + 1 - 1e-6)
        end = int(np.searchsorted(rows.time, now, side="right"))
        minute = int(np.searchsorted(rows.time, begin - begin % 60))
        end = min(end, minute + VISIBLE_IN_MINUTE)
        first = int(np.searchsorted(rows.time, _at_text(self.day, block["starttime"] + "00")))
        last = end - skip
        if last <= first or skip > MAX_SKIP:
            return [], ""
        page = [_query_row(rows, i, tape.ticks.prev_close) for i in range(last - 1, max(first, last - PAGE) - 1, -1)]
        following = skip + PAGE
        return page, f"{position[:6]}{following:04d}" if last - PAGE > first and following <= MAX_SKIP else ""

    async def stocks(self, request: Request) -> Response:
        """종목 목록. t8436의 모양을 따랐지만 확인 필요."""
        if self._key_of(request) is None:
            return JSONResponse({"rsp_cd": "IGW00121", "rsp_msg": "유효하지 않은 토큰"}, 401)
        day = clock.today() if self.market.has_day(clock.today()) else self.market.live_day
        rows = []
        for company in self.market.companies:
            previous = self.market.prev_close(company.code, day)
            upper, lower = (int(value) for value in price_limits(previous))
            rows.append({"hname": company.name, "shcode": company.code, "expcode": f"KR7{company.code}000", "etfgubun": "0", "uplmtprice": str(upper), "dnlmtprice": str(lower), "jnilclose": str(previous), "gubun": "1" if company.market == "KOSPI" else "2"})
        return JSONResponse({"rsp_cd": "00000", "rsp_msg": "조회 완료", "t8436OutBlock": rows})

    async def read_control(self, _: Request) -> Response:
        recent = [moment for moment in self.registered_at if moment > time.monotonic() - 60]
        busiest = max((sum(start <= moment < start + 1 for moment in recent) for start in recent), default=0) if len(recent) < 3_000 else -1
        return JSONResponse({
            "now": clock.now(), "stats": dict(self.stats), "registrations_in_a_second": busiest,
            "sessions": [{"trades": len(session.trades), "books": len(session.books), "others": sorted(name for name, _ in session.others)} for session in self.sessions],
            "dropped": list(self.dropped)[-1_000:],
        })  # fmt: skip

    async def sent(self, request: Request) -> Response:
        """늦어진 시간을 잴 때 쓴다. 한 종목의 [누적 거래량, 보낸 실제 시각] 목록."""
        return JSONResponse({"sent": list(self.sent_at.get(request.query_params.get("code", ""), ()))})

    async def change_control(self, request: Request) -> Response:
        """바꿀 것만 JSON으로 보낸다. 모르는 이름이 있으면 하나도 바꾸지 않는다."""
        asked: dict[str, Any] = json.loads(await request.body() or b"{}")
        actions: dict[str, Callable[[Any], None]] = {
            "drop_rate": lambda value: setattr(self.control, "drop_rate", float(value)),
            "drop_next": lambda value: self.control.drop_next.update({value["code"]: int(value["count"])}),
            "delay_next": lambda value: self.control.delay_next.update({value["code"]: (int(value["count"]), float(value["seconds"]))}),
            "hold": lambda value: setattr(self.control, "hold_until", clock.now() + float(value)),
            "burst": lambda value: self.add_burst(value["code"], int(clock.now() - clock.day_start(clock.today())) + int(value.get("after", 2)), int(value["count"])),
            "reject": lambda value: self.control.reject.update({value["tr_key"]: int(value.get("times", 1))}),
            "max_sessions": lambda value: setattr(self.control, "max_sessions", value),
            "refuse": lambda value: setattr(self.control, "refuse_until", clock.now() + float(value)),
            "reject_queries": lambda value: setattr(self.control, "reject_queries", int(value)),
            "query_seconds": lambda value: setattr(self.control, "query_seconds", float(value)),
            "halted": lambda value: setattr(self.control, "halted", list(value)),
            "cut": lambda value: self._cut(int(value)),
        }
        unknown = asked.keys() - actions.keys()
        if unknown:
            return JSONResponse({"error": f"unknown: {sorted(unknown)}", "known": sorted(actions)}, 400)
        for name, value in asked.items():
            actions[name](value)
        return JSONResponse({"changed": sorted(asked)})

    def _cut(self, count: int) -> None:
        """연결을 count개 끊는다. 0이면 모두."""
        for session in list(self.sessions)[: count or None]:
            session.closing.set()


# --- LS가 쓰는 글자 모양 ---


def _message(tr_code: str, tr_key: str, body: dict[str, str]) -> str:
    return json.dumps({"header": {"tr_cd": tr_code, "tr_key": tr_key}, "body": body}, ensure_ascii=False)


def _halt_body(code: str, state: str, price: int, at: str) -> dict[str, str]:
    krx = {"krx_vi_gubun": state, "krx_time": at, "krx_vi_trgprice": str(price), "krx_svi_recprice": "0", "krx_dvi_recprice": "0"}
    nxt = {"nxt_vi_gubun": "", "nxt_time": "", "nxt_vi_trgprice": "0", "nxt_svi_recprice": "0", "nxt_dvi_recprice": "0"}
    return {"shcode": "000000000", "ref_shcode": code, "ex_shcode": f"U{code}", "exchname": "1X", **krx, **nxt}


def _book_body(code: str, book: np.void) -> dict[str, str]:
    body = {"hotime": _hms(float(book["time"])), "shcode": code}
    for i in range(10):
        body[f"offerho{i + 1}"], body[f"bidho{i + 1}"] = str(int(book["ask_prices"][i])), str(int(book["bid_prices"][i]))
        body[f"unt_offerrem{i + 1}"], body[f"unt_bidrem{i + 1}"] = str(int(book["ask_volumes"][i])), str(int(book["bid_volumes"][i]))
    body["unt_totofferrem"], body["unt_totbidrem"] = str(int(book["ask_volumes"].sum())), str(int(book["bid_volumes"].sum()))
    return body


def _query_row(rows: Exchange, i: int, prev_close: int) -> dict[str, str]:
    """t8454의 체결 한 줄. volume은 그 거래소만의 누적이다."""
    price = int(rows.price[i])
    return {
        "chetime": _hms(float(rows.time[i])), "price": str(price), "sign": _sign(price, prev_close), "change": str(abs(price - prev_close)), "cvolume": str(int(rows.volume[i])), "volume": str(int(rows.cum[i])),
        "mdvolume": str(int(rows.sell_vol[i])), "mdchecnt": str(int(rows.sell_n[i])), "msvolume": str(int(rows.buy_vol[i])), "mschecnt": str(int(rows.buy_n[i])),
    }  # fmt: skip


def _sign(price: int, prev_close: int) -> str:
    """1 상한, 2 오름, 3 그대로, 4 하한, 5 내림."""
    upper, lower = (int(value) for value in price_limits(prev_close))
    if price == upper:
        return "1"
    if price == lower:
        return "4"
    return "2" if price > prev_close else "5" if price < prev_close else "3"


def _hms(moment: float) -> str:
    seconds = (int(moment) + 9 * 3600) % 86_400
    return f"{seconds // 3600:02d}{seconds // 60 % 60:02d}{seconds % 60:02d}"


def _at_text(day: date, text: str) -> int:
    return clock.at(day, int(text[:2]), int(text[2:4]), int(text[4:6]))


def _next_seven() -> float:
    """토큰은 받은 지 24시간이 아니라 날마다 07:00에 끝난다."""
    seven = clock.at(clock.today(), 7)
    return float(seven if clock.now() < seven else seven + 86_400)


def _jwt(payload: dict[str, Any]) -> str:
    parts = [base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=") for part in ({"alg": "none"}, payload)]
    return ".".join([*parts, "fake"])


def create_app(fake: FakeLS) -> Starlette:
    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        task = asyncio.create_task(fake.pump())
        yield
        task.cancel()

    routes = [
        Route("/oauth2/token", fake.token, methods=["POST"]), Route("/stock/market-data", fake.query, methods=["POST"]), Route("/stock/etc", fake.stocks, methods=["POST"]),
        Route("/control", fake.read_control, methods=["GET"]), Route("/control", fake.change_control, methods=["POST"]), Route("/control/sent", fake.sent, methods=["GET"]),
        WebSocketRoute("/websocket", fake.serve),
    ]  # fmt: skip
    return Starlette(routes=routes, lifespan=lifespan)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m market_data.fake_ls", description="LS증권을 흉내 내는 시험 서버. 지어낸 시세다")
    parser.add_argument("--port", type=int, default=18_090)
    parser.add_argument("--drop-rate", type=float, default=0.0, help="체결을 이 비율로 빠뜨린다. 0.003이면 1,000건에 3건")
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    fake = FakeLS(SampleMarket())
    fake.control.drop_rate = options.drop_rate
    uvicorn.run(create_app(fake), host="127.0.0.1", port=options.port, log_level="info", access_log=False, timeout_graceful_shutdown=1, ws_per_message_deflate=False)


if __name__ == "__main__":
    main()
