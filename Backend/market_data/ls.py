"""LS증권에 붙는 일. LS에만 있는 이름, 모양, 한도는 모두 이 파일에 둔다. 다른 증권사로 바꾸면 이 파일만 고친다.

근거는 `인프라 명세/지금-규칙.md` 1번과 4번이다. 거기에 없어서 짐작한 것에는 "확인 필요"라고 적었다.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import html
import json
import logging
import os
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from market_data.config import LOCAL_HOSTS, Config
from market_data.tick import Tick
from shared import clock

log = logging.getLogger(__name__)

SOURCE = "LS"
TRADE, BOOK, HALT, MARKET, INDEX, NEWS = "US3", "UH1", "UVI", "JIF", "IJ_", "NWS"
INDEX_NAMES = {"001": "KOSPI", "301": "KOSDAQ"}
OTHERS = ((HALT, "0000000000"), (MARKET, "0"), (INDEX, "001"), (INDEX, "301"))  # 지수를 맨 뒤에 둔다. 이것 때문에 끊긴 적이 있다
NEWS_KEY = "NWS001"
RISKY = (INDEX, NEWS)  # 등록하자마자 거듭 끊기면 빼고 종목만 받는 것

ACCEPTED = "00000"
TOO_MANY = "10011"  # 연결 수 초과
RISKY_DROP_SECONDS = 5.0  # 지수나 뉴스를 등록하고 이 안에 끊기면 그것 때문으로 본다
RETRY_SECONDS = 20.0  # 거절된 등록을 다시 보내기까지
RETRY_LIMIT = 3
TOKEN_SPARE_SECONDS = 5.0  # 만료 조금 뒤에 새 토큰을 받는다. 앞서 받으면 지금 것과 같은 때에 끝난다
TOKEN_REST_SECONDS = 600.0  # 만료 전에 버린 토큰을 다시 받기까지. 같은 키를 쓰는 다른 프로그램과 서로의 토큰을 끝없이 끊지 않게 한다
NOTHING_ACCEPTED = 50  # 새 연결에서 처음부터 이만큼 모두 거절당하면 종목이 아니라 토큰이 문제라고 본다

PAGE = 20  # 조회 한 번에 오는 체결 수
HALTED = "2"  # t1405의 jongchk. 1은 투자경고, 2는 매매정지, 3은 정리매매
MAX_HALT_PAGES = 30  # 한 쪽에 100종목이다
MAX_SKIP = 9_999  # 한 시각에서 거꾸로 건너뛸 수 있는 체결 수


class LsError(Exception):
    """LS가 받아 주지 않았다."""


class Rejected(LsError):
    """조회를 거절했다. 잠시 쉬어야 한다."""


class TokenExpired(Exception):
    """토큰이 끝났다. 새 토큰으로 다시 연결한다. 잘못된 것이 아니라 기다리지 않는다."""


# --- 받은 메시지 읽기 ---


class Row(NamedTuple):
    """큐를 거치지 않고 ClickHouse에 넣는 한 줄. 칸의 순서는 tables.py의 표와 같다."""

    table: str
    values: tuple[Any, ...]


class Answer(NamedTuple):
    """등록의 결과. 시세가 아니다."""

    tr_code: str
    tr_key: str
    code: str
    message: str


def read_message(text: str | bytes, received: float, key_id: str) -> Tick | Row | list[Row] | Answer | None:
    """LS가 보낸 것 하나를 우리 모양으로 바꾼다. 모르는 종류면 None. VI 하나에는 KRX와 NXT의 것이 함께 와서 여러 줄이 된다."""
    try:
        message = json.loads(text)
    except ValueError:  # 뉴스 제목에는 깨진 글자나 줄바꿈이 그대로 올 수 있다
        message = json.loads(text.decode("utf-8", "replace") if isinstance(text, bytes) else text, strict=False)
    header, body = message["header"], message.get("body")
    if header.get("rsp_cd") is not None:
        return Answer(header.get("tr_cd") or "", header.get("tr_key") or "", header["rsp_cd"], header.get("rsp_msg") or "")
    if not body:
        return None
    reader = _READERS.get(header["tr_cd"])
    return reader(body, received, key_id, header.get("tr_key") or "") if reader else None


def _read_trade(body: dict[str, str], received: float, key_id: str, _: str) -> Tick:
    return Tick(
        symbol=body["shcode"],
        ts=_moment(body["chetime"], received),
        recv_ts=int(received * 1_000_000),
        venue=body.get("exchname") or "KRX",
        price=_number(body["price"]),
        volume=_number(body["cvolume"]),
        side={"+": "buy", "-": "sell"}.get(body.get("cgubun") or "", "unknown"),
        cum_volume=_number(body["volume"]),
        sell_n=_number(body.get("mdchecnt")),
        buy_n=_number(body.get("mschecnt")),
        sell_vol=_number(body.get("mdvolume")),
        buy_vol=_number(body.get("msvolume")),
        value=_number(body.get("value")),
        change=_signed(body),
        key_id=key_id,
    )


_STEPS = [(f"offerho{i}", f"unt_offerrem{i}", f"bidho{i}", f"unt_bidrem{i}") for i in range(1, 11)]


def _read_book(body: dict[str, str], received: float, key_id: str, tr_key: str) -> Row:
    steps = [[_number(body.get(name)) for name in names] for names in _STEPS]
    symbol = body.get("shcode") or tr_key[1:7]
    totals = _number(body.get("unt_totofferrem")), _number(body.get("unt_totbidrem"))
    return Row("ticks_orderbook", (symbol, _moment(body["hotime"], received) * 1_000, int(received * 1_000_000), SOURCE, key_id, "UN", *(list(side) for side in zip(*steps, strict=True)), *totals, ""))


_HALT_STATES = {"0": "off", "1": "static", "2": "dynamic", "3": "both"}


def _read_halt(body: dict[str, str], received: float, key_id: str, _: str) -> list[Row]:
    """VI의 발동과 해제. 거래소마다 한 줄이다. 구분이 비어 있으면 그 거래소에는 해당하지 않는 메시지다."""
    symbol = str(body.get("ref_shcode") or "").strip() or str(body.get("ex_shcode") or "").strip().removeprefix("U")  # shcode는 000000000으로 온다
    raw = json.dumps(body, ensure_ascii=False)
    rows = []
    for venue, prefix in (("KRX", "krx"), ("NXT", "nxt")):
        kind = str(body.get(f"{prefix}_vi_gubun") or "").strip()
        if not kind:
            continue
        time_text = str(body.get(f"{prefix}_time") or "").strip()
        moment = _moment(time_text, received) if time_text else int(received)
        rows.append(Row("market_events", (symbol, moment * 1_000, int(received * 1_000_000), SOURCE, key_id, venue, "vi", _HALT_STATES.get(kind, kind), _number(body.get(f"{prefix}_vi_trgprice")), raw)))
    if not rows:  # 칸 이름이 바뀌면 조용히 잃지 않게 알린다
        log.warning("a VI message has no state for KRX or NXT: %.300s", raw)
    return rows


_MARKETS = {"1": "KOSPI", "2": "KOSDAQ", "6": "NXT"}


def _read_market(body: dict[str, str], received: float, key_id: str, _: str) -> Row:
    """장 상태. 거래소 시각이 없어 받은 시각을 쓴다. jstatus는 LS의 코드 그대로 둔다."""
    venue = _MARKETS.get(body.get("jangubun") or "", body.get("jangubun") or "")
    return Row("market_events", ("", int(received * 1_000), int(received * 1_000_000), SOURCE, key_id, venue, "market", body.get("jstatus") or "", 0, json.dumps(body, ensure_ascii=False)))


def _read_index(body: dict[str, str], received: float, key_id: str, tr_key: str) -> Row | None:
    """지수. 칸 이름은 확인 필요. 등락률은 LS가 준 값 대신 지수와 전일 대비로 계산한다."""
    code = (body.get("upcode") or tr_key).strip()
    price = float(body.get("jisu") or 0)
    if code not in INDEX_NAMES or price <= 0:
        return None
    change = abs(float(body.get("change") or 0)) * _direction(body)
    previous = price - change
    rate = round(change / previous * 100, 2) if previous else 0.0
    others = [float(body.get(name) or 0) for name in ("openjisu", "highjisu", "lowjisu")]
    amounts = [_number(body.get(name)) for name in ("volume", "value")]
    return Row("market_index", (code, _moment(body["time"], received) * 1_000, int(received * 1_000_000), SOURCE, key_id, "kr_index", INDEX_NAMES[code], INDEX, price, change, rate, *others, *amounts, json.dumps(body, ensure_ascii=False)))


def _read_news(body: dict[str, str], received: float, key_id: str, _: str) -> Row | None:
    """뉴스 제목. 본문은 오지 않는다. categoryid와 codeaccu는 LS 문서에 없는데 실제로 오는 칸이라 뜻을 모른 채 그대로 둔다."""
    texts = {name: str(value or "").replace("\x00", " ").strip() for name, value in body.items()}
    title = html.unescape(texts.get("title", ""))
    if not title:
        return None
    moment = received
    with contextlib.suppress(ValueError):
        given = datetime.strptime(texts.get("date", "") + texts.get("time", "")[:6], "%Y%m%d%H%M%S").replace(tzinfo=clock.KST).timestamp()
        moment = given if abs(given - received) < 30 * 86_400 else received  # 터무니없는 날짜는 쓰지 않는다
    others = [texts.get(name, "") for name in ("code", "categoryid", "codeaccu")]
    return Row("ls_news", (texts.get("realkey", ""), int(moment * 1_000), int(received * 1_000_000), SOURCE, key_id, texts.get("id", ""), title, *others, json.dumps(body, ensure_ascii=False)))


_READERS: dict[str, Callable[[dict[str, str], float, str, str], Tick | Row | list[Row] | None]] = {TRADE: _read_trade, BOOK: _read_book, HALT: _read_halt, MARKET: _read_market, INDEX: _read_index, NEWS: _read_news}


def _number(text: str | None) -> int:
    """LS는 모든 값을 글자로 준다. 빈 글자는 0이다."""
    return int(text) if text else 0


def _direction(body: dict[str, str]) -> int:
    """sign이 1, 2면 오름, 3이면 그대로, 4, 5면 내림."""
    return {"1": 1, "2": 1, "4": -1, "5": -1}.get(body.get("sign") or "", 0)


def _signed(body: dict[str, str]) -> int:
    return abs(_number(body.get("change"))) * _direction(body)


def _moment(text: str, received: float) -> int:
    """HHMMSS에 받은 날짜(한국 시각)를 붙인다."""
    begin = (int(received) + 32_400) // 86_400 * 86_400 - 32_400
    return begin + int(text[:2]) * 3600 + int(text[2:4]) * 60 + int(text[4:6])


# --- 키, 토큰, 조회 ---


@dataclass(frozen=True)
class Key:
    name: str
    app_key: str = field(repr=False)
    app_secret: str = field(repr=False)


def read_keys(config: Config) -> list[Key]:
    """시험에서는 진짜 키를 읽지 않는다. 가짜 LS는 이름만 있으면 토큰을 준다."""
    names = [name.strip() for name in config.ls_keys.split(",") if name.strip()]
    if not names:
        raise SystemExit("LS_KEYS is not set")
    if config.is_sample:
        for url in (config.ls_rest_url, config.ls_ws_url):
            if urlsplit(url).hostname not in LOCAL_HOSTS:
                raise SystemExit("refused: MARKET_SOURCE=sample but the LS address is not on this computer")
        return [Key(name, name, name) for name in names]
    keys = [Key(name, os.environ.get(f"{name}_LS_app_key", ""), os.environ.get(f"{name}_LS_app_secret", "")) for name in names]
    missing = [key.name for key in keys if not key.app_key or not key.app_secret]
    if missing:
        raise SystemExit(f"LS keys without a value: {', '.join(missing)}")
    return keys


class Execution(NamedTuple):
    """조회(t8454)로 받은 체결 하나. 누적 값은 그 거래소만의 것이다."""

    ts: int
    price: int
    volume: int
    cum_volume: int
    sell_n: int
    buy_n: int
    sell_vol: int
    buy_vol: int
    change: int

    @property
    def before(self) -> int:
        return self.cum_volume - self.volume


@dataclass(frozen=True)
class Stock:
    code: str
    name: str
    market: str


class Api:
    """키 하나의 토큰과 조회. 실시간 연결과 조회가 같은 토큰을 쓴다. 새 토큰을 받으면 실시간 연결이 끊길 수 있어서다."""

    def __init__(self, config: Config, key: Key) -> None:
        self.config = config
        self.key = key
        self.client = httpx.AsyncClient(base_url=config.ls_rest_url, timeout=10)
        self._token = ""
        self.expires = 0.0
        self._dropped_at = -TOKEN_REST_SECONDS
        self._lock = asyncio.Lock()
        self._next_query = 0.0

    async def close(self) -> None:
        await self.client.aclose()

    async def token(self) -> str:
        async with self._lock:
            if clock.now() >= self.expires:
                form = {"grant_type": "client_credentials", "appkey": self.key.app_key, "appsecretkey": self.key.app_secret, "scope": "oob"}
                answer = await self.client.post("/oauth2/token", data=form)
                if answer.status_code != 200:
                    raise LsError(f"token was refused with HTTP {answer.status_code}")
                self._token = answer.json()["access_token"]
                self.expires = _expiry(self._token) + TOKEN_SPARE_SECONDS
                log.info("%s: new token until %s", self.key.name, clock.to_kst(self.expires).strftime("%m-%d %H:%M"))
            return self._token

    def drop_token(self, token: str | None = None) -> None:
        """만료 전인데 LS가 받아 주지 않는 토큰을 버린다. 다음에 쓸 때 새로 받는다. 이미 새것으로 바뀌었으면 그대로 둔다.

        이때 LS가 무엇이라고 답하는지는 모른다(확인 필요). 그래서 답의 코드가 아니라 모두 거절당한 것을 보고 부른다.
        """
        if token not in (None, self._token) or time.monotonic() - self._dropped_at < TOKEN_REST_SECONDS:
            return
        self._dropped_at = time.monotonic()
        self.expires = 0.0
        log.error("ALERT %s: LS accepts nothing with this token. asking for a new one", self.key.name)

    @property
    def seconds_to_next_query(self) -> float:
        return max(0.0, self._next_query - time.monotonic())

    async def _post(self, path: str, tr_code: str, block: dict[str, Any], following: bool = False) -> dict[str, Any]:
        """키 하나는 1초에 한 번만 물을 수 있어서 조금 더 벌려 부른다."""
        self._next_query = time.monotonic() + self.seconds_to_next_query + self.config.query_seconds
        await asyncio.sleep(self._next_query - self.config.query_seconds - time.monotonic())
        token = await self.token()
        headers = {"authorization": f"Bearer {token}", "tr_cd": tr_code, "tr_cont": "Y" if following else "N", "tr_cont_key": "0" if following else "", "mac_address": ""}
        answer = await self.client.post(path, headers=headers, json={f"{tr_code}InBlock": block})
        if answer.status_code == 401:  # HTTP에서 "누구인지 모르겠다"는 뜻이다. LS가 이 상태로 답하는지는 확인 필요
            self.drop_token(token)
        if answer.status_code != 200:
            raise Rejected(f"{tr_code} was refused with HTTP {answer.status_code}")
        return answer.json()

    async def executions(self, symbol: str, exchange: str, end: int, position: str) -> tuple[list[Execution], str]:
        """end가 든 분부터 거꾸로 20건(최신부터)과 다음 쪽의 자리. exchange는 K 아니면 N이다. 당일 것만 나온다."""
        block = {"shcode": symbol, "cvolume": 0, "starttime": "0800", "endtime": _hhmm(end), "cts_time": position, "exchgubun": exchange}
        body = await self._post("/stock/market-data", "t8454", block)
        if "t8454OutBlock" not in body:
            raise Rejected(f"t8454 was refused with {body.get('rsp_cd')}")
        rows = body.get("t8454OutBlock1") or []
        return [_read_execution(row, end) for row in rows], (body["t8454OutBlock"].get("cts_time") or "").strip()

    async def halted(self) -> dict[str, dict[str, Any]]:
        """지금 거래가 정지된 종목 전부와 LS가 준 줄. 끝까지 받지 못하면 예외다. 일부만 돌려주면 나머지가 풀린 것으로 보인다."""
        found: dict[str, dict[str, Any]] = {}
        position, seen = "", set[str]()
        for _ in range(MAX_HALT_PAGES):
            block = {"gubun": "0", "jongchk": HALTED, "cts_shcode": position or " "}
            body = await self._post("/stock/market-data", "t1405", block, following=bool(position))
            if "t1405OutBlock" not in body:
                raise Rejected(f"t1405 was refused with {body.get('rsp_cd')}")
            found |= {code: row for row in body.get("t1405OutBlock1") or [] if (code := str(row.get("shcode") or "").strip())}
            position = str(body["t1405OutBlock"].get("cts_shcode") or "").strip("\x00 ")
            if not position:
                return found
            if position in seen:
                raise LsError(f"t1405 gave the same page again: {position}")
            seen.add(position)
        raise LsError(f"t1405 did not end after {MAX_HALT_PAGES} pages")

    async def stocks(self) -> list[Stock]:
        """전 종목의 목록. 주소와 칸 이름(t8436)은 확인 필요. 운영에서는 배정 파일을 쓴다."""
        body = await self._post("/stock/etc", "t8436", {"gubun": "0"})
        return [Stock(row["shcode"], row["hname"].strip(), {"1": "KOSPI", "2": "KOSDAQ"}.get(row["gubun"], "")) for row in body.get("t8436OutBlock") or []]


def _read_execution(row: dict[str, Any], day: float) -> Execution:
    """volume은 확인된 이름이고, 나머지 칸 이름은 실시간 체결과 같다고 보았다(확인 필요)."""
    return Execution(
        _moment(row["chetime"], day), _number(row["price"]), _number(row["cvolume"]), _number(row["volume"]), _number(row.get("mdchecnt")), _number(row.get("mschecnt")),
        _number(row.get("mdvolume")), _number(row.get("msvolume")), _signed(row),
    )  # fmt: skip


def position_at(minute_start: int, skip: int) -> str:
    """minute_start(어느 분의 정각)에서 거꾸로 skip건 건너뛴 자리. 시각 6자리와 건너뛸 수 4자리다."""
    return f"{_hhmm(minute_start)}00{skip:04d}"


def _hhmm(moment: int) -> str:
    return clock.to_kst(moment).strftime("%H%M")


def _expiry(token: str) -> float:
    """토큰(JWT) 안의 exp. 받은 지 24시간이 아니라 날마다 07:00에 끝난다."""
    try:
        payload = token.split(".")[1]
        return float(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"])
    except (IndexError, KeyError, ValueError):
        raise LsError("cannot read the expiry of the token") from None


# --- 등록할 것 나누기 ---


class Registration(NamedTuple):
    tr_code: str
    tr_key: str


def allocate(codes: Sequence[str], names: Sequence[str], config: Config) -> dict[str, list[list[Registration]]]:
    """키마다 연결별로 등록할 것. 종목을 한 바퀴씩 돌아가며 나눠, 거래가 많은 종목이 한 키에 몰리지 않게 한다."""
    by_key = {name: list(codes[i :: len(names)]) for i, name in enumerate(names)}
    return {name: _split(name, mine, config) for name, mine in by_key.items()}


def _split(name: str, codes: list[str], config: Config) -> list[list[Registration]]:
    room = config.registrations_per_session // 2  # 종목 하나가 체결과 호가로 두 자리를 쓴다
    count = max(1, -(-len(codes) // room))
    if count > config.sessions_per_key:
        raise SystemExit(f"{name}: {len(codes)} stocks need {count} sessions but a key has {config.sessions_per_key}")
    sessions = []
    for i in range(count):
        keys = [f"U{code}   " for code in codes[i::count]]
        sessions.append([Registration(TRADE, key) for key in keys] + [Registration(BOOK, key) for key in keys])
    return sessions


def add_others(plan: dict[str, list[list[Registration]]], config: Config) -> bool:
    """VI, 장 상태, 지수를 자리가 남은 연결 하나의 맨 뒤에 넣고, 뉴스는 되도록 다른 연결에 넣는다. 자리가 없으면 거짓."""
    sessions = [session for each in plan.values() for session in each]
    chosen = next((session for session in sessions if len(session) + len(OTHERS) <= config.registrations_per_session), None)
    if chosen is not None:
        chosen += [Registration(*other) for other in OTHERS]
    roomy = [session for session in sessions if len(session) < config.registrations_per_session]
    if roomy:
        next((session for session in roomy if session is not chosen), roomy[0]).append(Registration(NEWS, NEWS_KEY))
    return chosen is not None and bool(roomy)


# --- 실시간 연결 ---


class Pace:
    """모든 키를 합쳐 1초에 몇 건까지만 등록한다. 한도가 IP마다라서 함께 쓴다."""

    def __init__(self, per_second: float) -> None:
        self.interval = 1 / per_second
        self._next = 0.0

    async def wait(self) -> None:
        now = time.monotonic()
        self._next = max(self._next + self.interval, now)
        await asyncio.sleep(self._next - now)


class Session:
    """실시간 연결 하나. 끊기면 늘려 가며 기다렸다가 다시 붙는다."""

    def __init__(self, config: Config, api: Api, name: str, wanted: list[Registration], pace: Pace, take: Callable[[Tick | Row], None]) -> None:
        self.config = config
        self.api = api
        self.name = name
        self.wanted = wanted
        self.pace = pace
        self.take = take
        self.connected = False
        self.accepted = 0
        self.refused = 0
        self.received = 0
        self._risky_drops = 0
        self._risky_at: float | None = None  # 이번 연결에서 지수나 뉴스를 등록한 때
        self._retries: dict[Registration, int] = {}  # 이번 연결에서 거절당한 횟수

    async def run(self) -> None:
        failures = 0
        while True:
            started = time.monotonic()
            try:
                await self._stay()
            except TokenExpired:
                log.info("%s: token expired. connecting again", self.name)
                continue
            except (OSError, TimeoutError, WebSocketException, httpx.HTTPError, LsError) as error:
                reason = f"{type(error).__name__}: {error}"
            finally:
                self.connected = False
            self._leave_risky_out_if_it_drops()
            failures = 0 if time.monotonic() - started > self.config.reconnect_stable_seconds else failures
            delay = min(2.0**failures, self.config.reconnect_max_seconds) + random.random()
            failures = min(failures + 1, 30)
            log.warning("%s: disconnected (%s). connecting again in %.1f seconds", self.name, reason[:200], delay)
            await asyncio.sleep(delay)

    async def _stay(self) -> None:
        token = await self.api.token()
        self.accepted, self.refused, self._risky_at = 0, 0, None
        self._retries.clear()
        async with connect(self.config.ls_ws_url, ping_interval=self.config.ping_seconds, ping_timeout=self.config.ping_seconds, compression=None, max_size=2**20, open_timeout=10, close_timeout=1) as socket:
            self.connected = True
            log.info("%s: connected. registering %d", self.name, len(self.wanted))
            registering = asyncio.create_task(self._register(socket, token, self.wanted))
            try:
                async with asyncio.timeout(self.api.expires - clock.now()) as limit:
                    while True:
                        self._read(await socket.recv(decode=False), socket, token)
            except TimeoutError:
                if limit.expired():
                    raise TokenExpired from None
                raise
            finally:
                registering.cancel()

    async def _register(self, socket: Any, token: str, wanted: Sequence[Registration], delay: float = 0.0) -> None:
        """체결을 먼저 모두 등록하고 호가를 등록한다. 순서는 wanted에 이미 맞춰져 있다."""
        await asyncio.sleep(delay)
        for each in wanted:
            await self.pace.wait()
            if each.tr_code in RISKY:
                self._risky_at = time.monotonic()
            await socket.send(json.dumps({"header": {"token": token, "tr_type": "3"}, "body": {"tr_cd": each.tr_code, "tr_key": each.tr_key}}))

    def _read(self, text: str | bytes, socket: Any, token: str) -> None:
        try:
            found = read_message(text, clock.now(), self.api.key.name)
        except (ValueError, KeyError, TypeError, AttributeError) as error:  # 하나가 이상해도 나머지는 받는다
            log.error("%s: cannot read a message: %s", self.name, error)
            return
        if isinstance(found, Answer):
            self._read_answer(found, socket, token)
        elif found is not None:
            self.received += 1
            for each in found if isinstance(found, list) else (found,):
                self.take(each)

    def _read_answer(self, answer: Answer, socket: Any, token: str) -> None:
        if answer.code == ACCEPTED:
            self.accepted += 1
            return
        if TOO_MANY in answer.code or TOO_MANY in answer.message:  # 자리가 없는 연결을 붙들고 있으면 시세가 오지 않는다
            raise LsError("too many connections [10011]")
        self.refused += 1
        if self.accepted == 0 and self.refused >= min(NOTHING_ACCEPTED, len(self.wanted)):
            self.api.drop_token(token)
            raise LsError(f"nothing is accepted. the last answer was {answer.code}")
        each = Registration(answer.tr_code, answer.tr_key)
        tries = self._retries[each] = self._retries.get(each, 0) + 1
        if tries > RETRY_LIMIT:
            log.error("ALERT %s: %s %s is not received. LS keeps refusing it with %s", self.name, each.tr_code, each.tr_key.strip(), answer.code)
            return
        log.warning("%s: registration of %s %s was refused with %s", self.name, each.tr_code, each.tr_key.strip(), answer.code)
        if each in self.wanted:
            task = asyncio.create_task(self._register(socket, token, [each], RETRY_SECONDS))
            task.add_done_callback(lambda done: done.cancelled() or done.exception())  # 그사이 끊겼으면 다시 붙을 때 모두 등록한다

    def _leave_risky_out_if_it_drops(self) -> None:
        """지수나 뉴스를 등록하자마자 두 번 끊기면 그것을 빼고 나머지만 받는다."""
        if self._risky_at is None:
            return
        self._risky_drops = self._risky_drops + 1 if time.monotonic() - self._risky_at < RISKY_DROP_SECONDS else 0
        if self._risky_drops >= 2:
            self.wanted = [each for each in self.wanted if each.tr_code not in RISKY]
            log.error("%s: dropped twice right after registering the index or news. leaving them out", self.name)
