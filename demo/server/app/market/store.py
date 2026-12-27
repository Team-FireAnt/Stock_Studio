"""수집 테이블을 읽는 SQL 을 모두 여기에 모은다. 다른 파일에는 SQL 을 쓰지 않는다.

모든 함수가 지키는 규칙
- 시각은 epoch 초(int), 수신 시각은 epoch 마이크로초(int)다.
- 구간은 [start, end) 이다.
- 중복: (거래소, 체결 시각, 누적 거래량, 가격, 수량, 방향)이 같으면 같은 체결이다. 체결마다 누적 거래량이 늘어나므로 서로 다른
  체결은 이 값이 같을 수 없다. 누적 거래량이 없는(0) 행만 수신 시각까지 본다.
- 순서: 거래소 시각이 초 단위라서 (체결 시각, 누적 거래량, 수신 시각) 순으로 본다. 누적 거래량은 두 거래소를 합친 값이라 KRX 와
  NXT 의 체결이 섞여 있어도 순서가 맞는다.
- 시세는 KRX 와 NXT 의 정규장 체결을 합친 것이다(rules.py). 정규장 밖의 체결은 따로 요청할 때만 준다.
"""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence, TypeVar

import numpy as np

from ..db import Database, patient
from . import rules
from .files import DayFiles
from .memo import Memo
from .universe import Stock, Universe

T = TypeVar("T")

# 1분봉 한 줄. t 는 봉이 시작한 시각이다.
MIN_BAR = np.dtype([
    ("symbol", "S6"), ("t", "<u4"), ("open", "<u4"), ("high", "<u4"), ("low", "<u4"), ("close", "<u4"),
    ("volume", "<u8"), ("value", "<u8"), ("buy", "<u8"), ("sell", "<u8"),  # 매수·매도 체결 수량. 방향을 모르는 체결은 빠진다
])
# 체결 한 건. side 는 0 모름, 1 매수, 2 매도.
TRADE = np.dtype([
    ("symbol", "S6"), ("ts", "<u4"), ("recv", "<i8"), ("nxt", "u1"), ("price", "<u4"), ("volume", "<u4"),
    ("side", "u1"), ("cum", "<u8"),
])

GRACE_S = 2  # 봉이 끝나고 이만큼 더 기다린다. 전략이 보는 봉에는 이때까지 받은 체결만 들어간다

SETTLE_S = 300  # 장이 끝나고 이만큼 더 기다리면 늦게 저장된 체결까지 들어와 있다고 본다
UNSETTLED_S = 60  # 아직 바뀔 수 있는 기준가(장이 열리기 전에 읽은 것, 모른다는 답)는 이만큼만 기억한다
RECHECK_DAYS = 10  # 끝난 날 가운데 최근 며칠을 다시 세어 볼지. 나중에 다시 넣는 시세는 며칠 안의 것이다
LATE_S = 300  # 이보다 늦게 온 체결은 찾지 않는다
HOLE_MIN = 5  # 시장 전체에서 이만큼 이어서 체결이 없으면 수집이 끊긴 것으로 본다(분)

_CLOCK = "toHour(ts) * 60 + toMinute(ts)"  # 그날 0시부터 지난 분
# 정규장의 체결. KRX 는 15:30 의 종가 단일가까지, NXT 는 15:20 앞까지다. 그 뒤의 NXT 체결이 들어가면 종가가 바뀐다
_REGULAR = f"({_CLOCK} BETWEEN 540 AND if(venue = 'KRX', 930, 919))"
# 한 날의 정규장(종가 단일가 포함). 매개변수는 _session(day) 로 준다
_WITHIN = "ts >= fromUnixTimestamp({open:UInt32}) AND ts < fromUnixTimestamp({end:UInt32})"
_SESSION = f"{_WITHIN} AND {_REGULAR}"
_OFFICIAL = f"{_WITHIN} AND venue = 'KRX'"  # 거래소의 공식 가격(기준가, 종가)을 찾을 때
_MINUTE = "toUInt32(toStartOfMinute(ts))"
# 하루 전체를 볼 때의 분. 정규장 밖의 체결이 정규장의 봉에 섞이지 않게, 정규장이 끝난 직후의 것은 15:40 봉에, 20:00 에 찍힌
# 마지막 것은 19:59 봉에 넣는다
_MINUTE_ALL = f"""toUInt32(toUInt32(toStartOfDay(ts)) + 60 * multiIf({_REGULAR}, {_CLOCK}, {_CLOCK} BETWEEN 920 AND 939, 940,
    {_CLOCK} >= 1200, 1199, {_CLOCK}))"""
_ORDER = "(ts, cum_volume, r)"
_AGG = f"""toUInt32(argMin(price, {_ORDER})), toUInt32(max(price)), toUInt32(min(price)), toUInt32(argMax(price, {_ORDER})),
    toUInt64(sum(volume)), toUInt64(sum(toUInt64(price) * volume)),
    toUInt64(sumIf(volume, side = 'buy')), toUInt64(sumIf(volume, side = 'sell'))"""
_KEY = "symbol, venue, ts, cum_volume, price, volume, side, if(cum_volume = 0, recv_ts, toDateTime64(0, 6, 'Asia/Seoul')) AS r"
_TRADE_COLS = """toFixedString(symbol, 6), toUInt32(toUnixTimestamp(ts)), toInt64(toUnixTimestamp64Micro(recv_ts)),
    toUInt8(venue = 'NXT'), price, volume, toUInt8(side), cum_volume"""


@dataclass(frozen=True, slots=True)
class Has:
    """이 저장소에 어떤 자료가 있는지. 없는 것은 화면이 "없음"이라고 말하고, 그것이 있어야 하는 계산은 하지 않는다."""

    trades: bool = True  # 체결 한 건 한 건. 없으면 1분봉으로 계산한다
    book: bool = True  # 호가
    index: bool = True  # 시장 등락률을 셈할 만큼 많은 종목
    news: bool = True
    filings: bool = True  # 공시와 기업 정보


def _session(day: date) -> dict[str, int]:
    return {"open": rules.at(day, rules.REGULAR_OPEN), "end": rules.at(day, rules.REGULAR_DATA_END)}


@dataclass(frozen=True, slots=True)
class _Bases:
    """한 날의 기준 가격들."""

    closes: dict[str, int]
    official: frozenset[str]  # 거래소가 정한 값을 이미 찾아본 종목. 다시 묻지 않는다
    collected: frozenset[str]  # 앞서 저장된 거래일에 체결이 있던 종목
    state: tuple  # 이것이 달라지면 다시 계산한다
    settled: bool  # 더 바뀌지 않는 값인지. 아니면 잠깐만 기억한다
    made: float


def whole_until(minutes: set[int]) -> int:
    """시세가 있는 정규장의 분(09:00 이 0)에서, 처음부터 몇 분까지 빠짐없이 있는지. 15:30 의 종가 단일가까지 있으면 391 이다."""
    quiet = 0
    for minute in range(380):
        quiet = 0 if minute in minutes else quiet + 1
        if quiet == HOLE_MIN:
            return minute - HOLE_MIN + 1
    return 391 if 390 in minutes else 390


def sym(raw: bytes) -> str:
    """numpy 의 S6 값을 종목코드 글자로."""
    return raw.decode("ascii")


class Store:
    """수집기의 ClickHouse. 파일의 1분봉만 읽는 CandleStore 와 같은 함수를 갖는다."""

    has = Has()
    label = "수집 데이터"
    symbols: Sequence[str] = ()  # 저장된 날을 보지 않고도 아는, 시세가 있는 종목. 수집 DB 는 날마다 다르다

    def __init__(self, db: Database, universe: Universe):
        self.db = db
        self.universe = universe
        self._days: list[date] = []
        self._bases: dict[date, _Bases] = {}
        self._base_locks: dict[date, threading.Lock] = {}
        self._files = DayFiles(None)
        self._whole = Memo(64, seconds=600)
        self._prints: dict[date, tuple[int, int]] = {}
        self._counts: dict[date, int] = {}  # 지난번에 확인한 날마다의 체결 수
        self._changes: Counter[date] = Counter()
        self._ranges = Memo(5_000, seconds=30)  # 오늘은 가격 범위가 계속 넓어지므로 오래 기억하지 않는다
        self._older_table = Memo(1, seconds=600)

    async def run(self, fn: Callable[..., T], *args: Any) -> T:
        """DB 를 읽는 함수를 이벤트 루프 밖에서 돌린다."""
        return await self.db.run(fn, *args)

    def close(self) -> None:
        self.db.close()

    def keep_in(self, folder: Path) -> None:
        """끝난 날의 기준가를 파일로 남겨 둘 폴더. 정하지 않으면 메모리에만 둔다."""
        self._files = DayFiles(folder)

    # ---- 거래일 -----------------------------------------------------------

    def days(self, refresh: bool = False) -> list[date]:
        """정규장 체결이 저장된 거래일, 오래된 것부터. 휴일이나 장이 끝난 뒤의 체결만 있는 날은 볼 것이 없어서 뺀다."""
        if self._days and not refresh:
            return self._days
        # 정렬 키가 종목코드로 시작하므로 매일 거래되는 큰 종목 몇 개만 보면 빠르다.
        sql = f"""SELECT DISTINCT toDate(ts) AS d FROM ticks_trade
                  WHERE {_REGULAR} {{where}} ORDER BY d"""
        big = [s.symbol for s in self._biggest(8)]
        rows = self.db.rows(sql.format(where="AND symbol IN {s:Array(String)}"), {"s": big})
        if not rows:
            rows = self.db.rows(sql.format(where=""))
        self._days = [r["d"] for r in rows if rules.is_trading_day(r["d"])]
        return self._days

    def previous_day(self, day: date) -> date | None:
        earlier = [d for d in self.days() if d < day]
        return earlier[-1] if earlier else None

    # ---- 끝난 날이 나중에 바뀌었는지 ------------------------------------------

    def fingerprint(self, day: date) -> tuple[int, int]:
        """그날 정규장 체결의 (수, 마지막 수신 시각). 이 날로 계산해 둔 파일을 그대로 써도 되는지 볼 때 견준다."""
        if day not in self._prints:
            row = self.db.rows(
                f"""SELECT count() AS n, toUnixTimestamp64Micro(max(recv_ts)) AS last FROM ticks_trade
                    WHERE {_SESSION}""", _session(day))[0]
            self._prints[day] = int(row["n"]), int(row["last"])
        return self._prints[day]

    def made_from(self, day: date) -> list[Any]:
        """그날의 기준가와 지수가 무엇으로 계산되는지. 하나라도 달라지면 파일로 남긴 값을 버린다.

        기준가와 지수에 셀 종목이 앞 거래일에서도 나오므로 앞 거래일까지 본다.
        """
        before = self.previous_day(day)
        return [self.db.name, self.universe.as_of == day, self.fingerprint(day),
                before and [str(before), self.fingerprint(before)]]

    def changes(self, day: date) -> int:
        """서버를 켠 뒤로 이 끝난 날의 체결이 몇 번 바뀌었는지. 기억해 둔 계산을 버릴 때를 이것으로 안다."""
        return self._changes[day]

    def recheck(self) -> None:
        """최근에 끝난 날들의 체결 수를 다시 센다. 수집기가 저장하지 못한 시세를 며칠 뒤에 다시 넣는 일(replay-spool)이 있다."""
        now = rules.now_kst().timestamp()
        ended = [d for d in self.days(refresh=True) if now >= rules.at(d, rules.REGULAR_DATA_END) + SETTLE_S]
        ended = ended[-RECHECK_DAYS:]
        if not ended:
            return
        rows = self.db.rows(
            f"""SELECT toDate(ts) AS d, count() AS n FROM ticks_trade
                WHERE ts >= fromUnixTimestamp({{a:UInt32}}) AND ts < fromUnixTimestamp({{b:UInt32}}) AND {_REGULAR}
                GROUP BY d""", {"a": rules.day_start(ended[0]), "b": rules.day_start(ended[-1]) + 86_400})
        for day, n in ((r["d"], int(r["n"])) for r in rows):
            if self._counts.get(day, n) != n:
                self._changes[day] += 1
            if day in self._prints and self._prints[day][0] != n:
                self._prints.pop(day)
            self._counts[day] = n

    # ---- 봉 ---------------------------------------------------------------

    def minute_bars(self, symbols: Sequence[str] | None, start: int, end: int, *, frozen: bool = False,
                    all_hours: bool = False) -> np.ndarray:
        """정규장의 1분봉. symbols 가 None 이면 전 종목. (symbol, t) 순으로 정렬해 준다. 체결이 없던 분은 행이 없다.

        frozen=True 면 봉이 끝나고 2초 안에 도착한 체결만 넣는다. 전략이 그 순간에 볼 수 있었던 봉이다.
        all_hours=True 면 정규장 밖의 봉도 준다. 정규장의 봉은 이때도 똑같다. 몇 종목을 볼 때만 쓴다.
        """
        where = "ts >= fromUnixTimestamp({a:UInt32}) AND ts < fromUnixTimestamp({b:UInt32})"
        params: dict[str, Any] = {"a": start, "b": end}
        if not all_hours:
            where += f" AND {_REGULAR}"
        if symbols is None:
            where += " AND length(symbol) = 6"  # 주식이 아닌 것의 긴 코드가 하나만 섞여 있어도 S6 으로 바꾸다 조회 전체가 실패한다
        else:
            if not symbols:
                return np.zeros(0, MIN_BAR)
            where += " AND symbol IN {s:Array(String)}"
            params["s"] = list(symbols)
        if frozen:
            where += f" AND recv_ts < toStartOfMinute(ts) + toIntervalSecond({60 + GRACE_S})"
        if all_hours or (symbols is not None and len(symbols) <= 60) or end - start <= 1_200:
            out = self._exact_bars(where, params, _MINUTE_ALL if all_hours else _MINUTE)
        else:
            with patient():  # 전 종목이 모인 날은 하루가 1,600만 건이라 7~11초가 걸린다. 8초에서 끊으면 몇 번을 다시 물어도 읽지 못한다
                out = self._wide_bars(where, params)
        # np.sort(order=…) 는 정렬하는 내내 다른 스레드를 멈춘다. 전 종목 하루 치면 1초가 넘어 화면이 함께 멈춘다
        return out[np.lexsort((out["t"], out["symbol"]))]

    def _exact_bars(self, where: str, params: dict[str, Any], minute: str = _MINUTE) -> np.ndarray:
        return self.db.array(
            f"""SELECT toFixedString(symbol, 6), {minute} AS m, {_AGG}
                FROM (SELECT DISTINCT {_KEY} FROM ticks_trade WHERE {where}) GROUP BY symbol, m""", MIN_BAR, params)

    def _wide_bars(self, where: str, params: dict[str, Any]) -> np.ndarray:
        """전 종목 하루 치. 전부 중복을 없애면 3배 느리므로, 중복이 의심되는 (종목, 분)만 다시 정확히 계산한다.

        uniq 는 65,536건 안쪽이면 정확하고, 해시가 겹치더라도 작게만 나온다. 그래서 1분 안에 중복이 있으면 n > u 가 된다.
        """
        dtype = np.dtype(MIN_BAR.descr + [("n", "<u4"), ("u", "<u4")])
        rows = self.db.array(
            f"""SELECT toFixedString(symbol, 6), {_MINUTE} AS m, {_AGG.replace(', r)', ', recv_ts)')},
                       toUInt32(count()), toUInt32(uniq(cum_volume))
                FROM ticks_trade WHERE {where} GROUP BY symbol, m""", dtype, params)
        plain = np.zeros(len(rows), MIN_BAR)
        for name in MIN_BAR.names:
            plain[name] = rows[name]
        doubtful = rows["n"] != rows["u"]
        if not doubtful.any():
            return plain
        bad = rows[doubtful]
        fixed = self._exact_bars(
            f"{where} AND symbol IN {{xs:Array(String)}} AND {_MINUTE} IN {{xt:Array(UInt32)}}",
            params | {"xs": [sym(s) for s in np.unique(bad["symbol"])], "xt": np.unique(bad["t"]).tolist()})
        # 정확한 값은 의심한 것보다 많이 온다(종목 × 분). 겹치는 것만 바꿔 넣는다.
        return np.concatenate([plain[~doubtful], fixed[np.isin(_pair(fixed), _pair(bad))]])

    def session_bars(self, symbols: Sequence[str] | None, day: date, *, frozen: bool = False) -> np.ndarray:
        """그날 정규장(09:00~15:30, 종가 단일가 포함)의 1분봉."""
        return self.minute_bars(symbols, rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_DATA_END),
                                frozen=frozen)

    def whole_minutes(self, day: date) -> int:
        """09:00 부터 몇 분까지 시세를 빠짐없이 모았는지. 다 모은 날은 391(15:30 의 종가 단일가까지)이다.

        시장 전체에서 5분 넘게 체결이 하나도 없으면 그때부터 수집이 끊긴 것으로 본다. 15:20~15:29 는 원래 체결이 없다.
        """
        return self._whole.get((day, self.changes(day)), lambda: self._count_whole(day))

    def _count_whole(self, day: date) -> int:
        rows = self.db.rows(
            f"""SELECT DISTINCT intDiv(toUnixTimestamp(ts) - {{open:UInt32}}, 60) AS m FROM ticks_trade
                WHERE {_SESSION}""", _session(day))
        return whole_until({r["m"] for r in rows})

    def collected_until(self, day: date) -> int | None:
        """그날 모으다 만 시세의 마지막 체결이 도착한 시각(마이크로초). 종가 단일가까지 모은 날이면 None.

        거래가 끊이지 않는 큰 종목만 본다. 전 종목의 하루를 훑으면 느리다.
        """
        row = self.db.rows(
            f"""SELECT toUnixTimestamp(max(ts)) AS last, argMax(toUnixTimestamp64Micro(recv_ts), (ts, recv_ts)) AS recv
                FROM ticks_trade WHERE {_SESSION} AND symbol IN {{s:Array(String)}}""",
            _session(day) | {"s": [s.symbol for s in self._biggest(20)]})[0]
        return int(row["recv"]) if 0 < row["last"] < rules.at(day, rules.REGULAR_CLOSE) else None

    # ---- 전일 종가 ----------------------------------------------------------

    def prev_closes(self, day: date, need: Iterable[str] = ()) -> dict[str, int]:
        """종목코드 → 그날 등락률을 재는 기준 가격(전일 종가). 모르는 종목은 빠져 있다.

        1) 종목 마스터가 그날 것이면 거기 적힌 기준가
        2) 그날 첫 체결의 원본 메시지에 적힌 전일 대비로 거꾸로 계산한 값. 이것도 거래소의 기준가다
        3) 바로 앞 거래일의 마지막 KRX 체결가. 그날을 종가 단일가까지 모았을 때만 쓴다

        3 은 앞 거래일을 모으다 말았거나, 분할처럼 기준가가 바뀐 날에는 틀린다. 2 는 그날 체결이 있어야 알 수 있으므로, 장중에
        처음 체결된 종목은 need 에 넣으면 그때 찾는다.
        """
        return self._bases_of(day, need).closes

    def collected_before(self, day: date) -> frozenset[str]:
        """앞서 저장된 거래일에 체결이 있던 종목. 그날 아직 체결이 없어도 모으고 있는 종목으로 본다."""
        return self._bases_of(day).collected

    def _bases_of(self, day: date, need: Iterable[str] = ()) -> _Bases:
        with self._base_locks.setdefault(day, threading.Lock()):  # 여러 곳에서 같은 날을 물어도 한 번만 계산한다
            opened = rules.now_kst().timestamp() >= rules.at(day, rules.REGULAR_OPEN)
            before = self.previous_day(day)
            state = opened, before, self.changes(day), before and self.changes(before)
            kept = self._bases.get(day)
            if kept is None or kept.state != state or (not kept.settled and time.monotonic() - kept.made > UNSETTLED_S):
                kept = self._read_bases(day, before, opened, state)
            elif opened and (missing := [s for s in need if s not in kept.official]):
                found, asked = self._closes_from_raw(day, "symbol IN {s:Array(String)}", missing)
                kept = replace(kept, closes=kept.closes | found, official=kept.official | asked)
            self._bases[day] = kept  # 다른 스레드가 읽고 있을 수 있어서 고치지 않고 새로 만들어 바꾼다
            return kept

    def _read_bases(self, day: date, before: date | None, opened: bool, state: tuple) -> _Bases:
        finished = day < rules.now_kst().date()
        made_from = self.made_from(day) if finished else []
        if finished and (saved := self._files.read("base", day, made_from)):
            return _Bases(saved["closes"], frozenset(saved["official"]), frozenset(saved["collected"]), state, True,
                          time.monotonic())
        master, checked = self._master_prices(day) if self.universe.as_of == day else ({}, True)
        found, asked = {}, set()
        if opened:
            found, asked = self._closes_from_raw(day, "symbol NOT IN {s:Array(String)}", list(master))
        last, complete = self.last_closes(before) if before else ({}, False)
        usable = last if complete and before == rules.prev_trading_day(day) else {}
        closes = usable | master | found
        made = _Bases(closes, frozenset(master) | asked, frozenset(last), state, opened and checked and bool(closes),
                      time.monotonic())
        if finished and made.closes:
            self._files.write("base", day, made_from, {
                "closes": made.closes, "official": sorted(made.official), "collected": sorted(made.collected)})
        return made

    def _master_prices(self, day: date) -> tuple[dict[str, int], bool]:
        """그날 것이라고 적힌 종목 마스터의 기준가와, 맞는지 확인했는지. 아침 일찍 받은 파일에는 어제 기준가가 들어 있을 수 있다.

        큰 종목 몇 개를 그날 체결의 원본과 견줘서 하나라도 다르면 쓰지 않는다. 전 종목의 원본을 읽으면 몇 초가 걸린다.
        """
        big = [s.symbol for s in self._biggest(20)]
        found, _ = self._closes_from_raw(day, "symbol IN {s:Array(String)}", big)
        if any(self.universe.by_symbol[s].base_price != price for s, price in found.items()):
            return {}, True
        return {s.symbol: s.base_price for s in self.universe.by_symbol.values() if s.base_price}, bool(found)

    def ended(self, now: float, *, all_hours: bool = True) -> bool:
        """더 올 시세가 없는지. 수집기는 거래일마다 새로 모으므로 언제나 더 있다."""
        return False

    def last_arrival(self, now_us: int, after_us: int = 0) -> int:
        """저장된 정규장 체결이 마지막으로 도착한 시각(마이크로초). after 뒤로 온 것이 없으면 0. 거래가 끊이지 않는 큰 종목만 본다."""
        now = now_us // 1_000_000
        rows = self.trades([s.symbol for s in self._biggest(20)], now - LATE_S, now + 2, recv_after=after_us, recv_until=now_us,
                           regular=True, newest_first=True, limit=1)
        return int(rows["recv"][0]) if len(rows) else 0

    def _biggest(self, n: int) -> list[Stock]:
        return sorted(self.universe.by_symbol.values(), key=lambda s: -s.market_cap)[:n]

    def last_closes(self, day: date) -> tuple[dict[str, int], bool]:
        """저장된 그날의 공식 종가(마지막 정규장 KRX 체결가)와, 종가 단일가까지 모은 날인지."""
        rows = self.db.rows(
            f"""SELECT symbol, argMax(price, (ts, cum_volume, recv_ts)) AS p, toUnixTimestamp(max(ts)) AS last
                FROM ticks_trade WHERE {_OFFICIAL} GROUP BY symbol""", _session(day))
        return ({r["symbol"]: int(r["p"]) for r in rows},
                max((r["last"] for r in rows), default=0) >= rules.at(day, rules.REGULAR_CLOSE))

    def last_price_before(self, day: date, symbol: str) -> int | None:
        """day 앞에 저장된 마지막 정규장 체결가. 며칠 전의 것일 수 있어서 전일 종가로는 쓸 수 없다.

        마지막 시각을 먼저 찾으면 정렬 키를 따라 끝에서부터 읽는다. 한 번에 정렬하면 그 종목의 체결을 모두 읽는다.
        """
        mine = f"symbol = {{s:String}} AND ts < fromUnixTimestamp({{end:UInt32}}) AND {_REGULAR}"
        rows = self.db.rows(
            f"""SELECT price FROM ticks_trade
                WHERE {mine} AND ts = (SELECT ts FROM ticks_trade WHERE {mine} ORDER BY ts DESC LIMIT 1)
                ORDER BY cum_volume DESC, recv_ts DESC LIMIT 1""", {"s": symbol, "end": rules.day_start(day)})
        return int(rows[0]["price"]) if rows else None

    def _closes_from_raw(self, day: date, which: str, symbols: list[str]) -> tuple[dict[str, int], set[str]]:
        """원본 메시지의 전일 대비(change)와 부호(sign)로 계산한 기준가, 그리고 그날 체결이 있던 종목.

        체결은 있는데 값을 못 얻은 종목은 원본이 비어 있는 것이라 다시 물어도 같다. 원본은 한 줄이 수백 바이트라서, 종목마다
        첫 체결의 시각을 먼저 찾고 그 줄만 읽는다.
        """
        mine = f"{_OFFICIAL} AND {which}"
        rows = self.db.rows(
            f"""SELECT symbol, argMax((price, JSONExtractString(raw, 'body', 'sign'),
                                       JSONExtractString(raw, 'body', 'change')), raw != '') AS first
                FROM ticks_trade
                WHERE {mine} AND (symbol, ts) IN (SELECT symbol, min(ts) FROM ticks_trade WHERE {mine} GROUP BY symbol)
                GROUP BY symbol""", {"s": symbols} | _session(day))
        out = {}
        for r in rows:
            price, sign, change = r["first"]
            if change.isdigit() and sign:
                rose = sign in ("1", "2")  # 1 상한가, 2 오름, 3 그대로, 4 하한가, 5 내림
                out[r["symbol"]] = int(price) + (-int(change) if rose else int(change))
        return out, {r["symbol"] for r in rows}

    def price_limits(self, day: date, symbol: str) -> tuple[int, int] | None:
        """그날의 (하한가, 상한가). 기준가를 모르거나, 그날 저장된 체결이 이 폭을 벗어나 폭이 틀린 것이 분명하면 None."""
        base = self.prev_closes(day, need=[symbol]).get(symbol)
        if not base:
            return None
        stock = self.universe.get(symbol)
        low, high = self._ranges.get((day, symbol), lambda: self._price_range(day, symbol))
        return rules.limits_of_day(base, low, high, listing_day=stock is not None and stock.listed == day)

    def _price_range(self, day: date, symbol: str) -> tuple[int, int]:
        """그날 정규장 체결의 가장 낮은 가격과 가장 높은 가격. 체결이 없으면 (0, 0)."""
        row = self.db.rows(
            f"""SELECT min(price) AS low, max(price) AS high FROM ticks_trade
                WHERE symbol = {{s:String}} AND {_SESSION}""", {"s": symbol} | _session(day))[0]
        return int(row["low"]), int(row["high"])

    # ---- 오래된 일봉 ----------------------------------------------------------

    def older_days(self, symbol: str, until: date) -> np.ndarray:
        """체결을 모으기 전의 일봉(daily_bars 표), 오래된 날부터. until 앞의 날만 준다. t 는 그날 09:00 이다.

        수집기에는 아직 없는 표다. 없으면 빈 배열을 주고, 차트는 체결이 저장된 날부터 시작한다.
        """
        if not self._older_table.get("daily_bars", self._has_older_table):
            return np.zeros(0, MIN_BAR)
        return self.db.array(
            """SELECT toFixedString(symbol, 6), toUInt32(toUnixTimestamp(toDateTime(day, 'Asia/Seoul')) + 9 * 3600),
                      open, high, low, close, volume, value, toUInt64(0), toUInt64(0)
               FROM daily_bars WHERE symbol = {s:String} AND day < toDate({d:String})
               ORDER BY day LIMIT 1 BY day""", MIN_BAR, {"s": symbol, "d": until.isoformat()})

    def _has_older_table(self) -> bool:
        return bool(self.db.rows("SELECT 1 FROM system.columns WHERE database = {d:String} AND table = 'daily_bars' LIMIT 1",
                                 {"d": self.db.name}))

    # ---- 체결 ---------------------------------------------------------------

    def traded(self, symbol: str, days: Sequence[date]) -> bool:
        """이 날들 가운데 하루라도 정규장 체결이 저장되어 있는지."""
        if not days:
            return False
        return bool(self.db.rows(
            f"""SELECT 1 FROM ticks_trade
                WHERE symbol = {{s:String}} AND toDate(ts) IN {{d:Array(Date)}}
                  AND ts >= fromUnixTimestamp({{a:UInt32}}) AND ts < fromUnixTimestamp({{b:UInt32}})
                  AND {_REGULAR} LIMIT 1""",
            {"s": symbol, "d": list(days), "a": rules.day_start(min(days)), "b": rules.day_start(max(days)) + 86_400}))

    def trades(self, symbols: Iterable[str], start: int, end: int, *, recv_after: int = 0, recv_until: int | None = None,
               regular: bool = False, limit: int = 0, newest_first: bool = False) -> np.ndarray:
        """체결 목록. 중복을 없애고 도착한 순서로 준다. recv_after < recv <= recv_until (마이크로초). regular 면 정규장 것만."""
        where = ["symbol IN {s:Array(String)}", "ts >= fromUnixTimestamp({a:UInt32})", "ts < fromUnixTimestamp({b:UInt32})"]
        params: dict[str, Any] = {"s": list(symbols), "a": start, "b": end}
        if not params["s"]:
            return np.zeros(0, TRADE)
        if regular:
            where.append(_REGULAR)
        if recv_after:
            where.append("recv_ts > fromUnixTimestamp64Micro({ra:Int64}, 'Asia/Seoul')")
            params["ra"] = recv_after
        if recv_until is not None:
            where.append("recv_ts <= fromUnixTimestamp64Micro({ru:Int64}, 'Asia/Seoul')")
            params["ru"] = recv_until
        way = "DESC" if newest_first else "ASC"
        tail = f" LIMIT {int(limit)}" if limit else ""
        # LIMIT 1 BY 는 같은 체결 가운데 먼저 도착한 한 건만 남긴다.
        return self.db.array(
            f"""SELECT {_TRADE_COLS} FROM (
                    SELECT * EXCEPT raw FROM ticks_trade WHERE {' AND '.join(where)} ORDER BY recv_ts
                    LIMIT 1 BY symbol, venue, ts, cum_volume, price, volume, side, if(cum_volume = 0, recv_ts, toDateTime64(0, 6, 'Asia/Seoul'))
                ) ORDER BY recv_ts {way}, cum_volume {way}{tail}""", TRADE, params)

    def last_prices(self, symbols: Iterable[str], start: int, end: int, *, recv_until: int | None = None) -> dict[str, int]:
        """종목마다 [start, end) 의 마지막 체결가. 정규장 밖의 것도 센다. recv_until(마이크로초)을 주면 그때까지 도착한 것만 센다."""
        params = {"s": list(symbols), "a": start, "b": end, "ru": recv_until}
        if not params["s"]:
            return {}
        known = "" if recv_until is None else "AND recv_ts <= fromUnixTimestamp64Micro({ru:Int64}, 'Asia/Seoul')"
        rows = self.db.rows(
            f"""SELECT symbol, argMax(price, (ts, cum_volume, recv_ts)) AS last FROM ticks_trade
                WHERE symbol IN {{s:Array(String)}} AND ts >= fromUnixTimestamp({{a:UInt32}}) AND ts < fromUnixTimestamp({{b:UInt32}})
                {known} GROUP BY symbol""", {k: v for k, v in params.items() if v is not None})
        return {r["symbol"]: int(r["last"]) for r in rows}

    # ---- 호가 ---------------------------------------------------------------

    _BOOK = """symbol, toUnixTimestamp(ts) AS at, toUnixTimestamp64Micro(recv_ts) AS recv, venue,
               ask_prices, ask_volumes, bid_prices, bid_volumes, total_ask_volume, total_bid_volume"""

    def book_asof(self, symbol: str, recv_until: int, max_age_s: int = 600) -> dict[str, Any] | None:
        """그 순간(수신 시각 기준)에 알고 있던 마지막 호가. 늦게 도착한 옛 호가는 마지막으로 보지 않는다. 0원인 칸은 뺀다."""
        rows = self.db.rows(
            f"""SELECT {self._BOOK} FROM ticks_orderbook
                WHERE symbol = {{s:String}} AND ts >= fromUnixTimestamp({{a:UInt32}}) AND ts <= fromUnixTimestamp({{b:UInt32}})
                  AND recv_ts <= fromUnixTimestamp64Micro({{ru:Int64}}, 'Asia/Seoul')
                ORDER BY ticks_orderbook.ts DESC, recv_ts DESC LIMIT 1""",
            {"s": symbol, "a": recv_until // 1_000_000 - max_age_s, "b": recv_until // 1_000_000 + 2, "ru": recv_until})
        return _book(rows[0]) if rows else None

    def books_latest(self, symbols: Iterable[str], since: int) -> list[dict[str, Any]]:
        """종목마다 since(초) 뒤의 마지막 호가."""
        rows = self.db.rows(
            f"""SELECT {self._BOOK} FROM ticks_orderbook
                WHERE symbol IN {{s:Array(String)}} AND ts >= fromUnixTimestamp({{a:UInt32}})
                ORDER BY symbol, ticks_orderbook.ts DESC, recv_ts DESC LIMIT 1 BY symbol""", {"s": list(symbols), "a": since})
        return [_book(r) for r in rows]

    # ---- 뉴스와 공시 ---------------------------------------------------------

    def has_mentions(self, until: int, since: int = 0) -> bool:
        """수집기가 이 기간의 기사를 종목과 이어 두었는지. NEWS_LINK_STOCKS=1 일 때만 잇고, 기본은 꺼져 있다."""
        return bool(self.db.rows(
            """SELECT 1 FROM news_mentions
               WHERE pub_ts <= fromUnixTimestamp({b:UInt32}) AND pub_ts >= fromUnixTimestamp({a:UInt32}) LIMIT 1""",
            {"b": until, "a": since}))

    def news(self, until: int, *, symbols: Sequence[str] | None = None, words: Sequence[str] | None = None,
             since: int = 0, seen_by: int | None = None, limit: int = 30) -> list[dict[str, Any]]:
        """기사 제목과 링크, 최신부터. 본문 요약은 일부러 읽지 않는다.

        symbols 를 주면 수집기가 제목에서 그 종목을 찾아 이어 둔 기사만 주고, 이어진 종목도 symbols 에 담는다. words 를 주면 제목에
        그 글자가 든 기사만 준다. seen_by 를 주면 그때까지 받은 기사만 센다.
        """
        params: dict[str, Any] = {"b": until, "a": since, "n": limit}
        column = join = pick = ""
        if symbols is not None:
            params["s"], column = list(symbols), ", symbols"
            join = """INNER JOIN (SELECT link, groupUniqArray(symbol) AS symbols FROM news_mentions
                                  WHERE symbol IN {s:Array(String)} AND in_title = 1
                                    AND pub_ts <= fromUnixTimestamp({b:UInt32})
                                    AND pub_ts >= fromUnixTimestamp({a:UInt32})
                                  GROUP BY link) AS linked USING link"""
        if words is not None:
            params["w"] = list(words)
            pick += " AND arrayExists(w -> position(title, w) > 0, {w:Array(String)})"
        if seen_by is not None:
            params["seen"] = seen_by
            pick += " AND recv_ts <= fromUnixTimestamp({seen:UInt32})"
        return self.db.rows(
            f"""SELECT toUnixTimestamp(pub_ts) AS t, link, originallink AS origin, title, source,
                       toUnixTimestamp(recv_ts) AS seen{column}
                FROM news_articles FINAL {join}
                WHERE pub_ts <= fromUnixTimestamp({{b:UInt32}}) AND pub_ts >= fromUnixTimestamp({{a:UInt32}}) {pick}
                ORDER BY pub_ts DESC, link LIMIT {{n:UInt32}}""", params)

    def disclosures(self, symbols: Sequence[str] | None, until: int, *, since: int = 0, seen_by: int | None = None,
                    limit: int = 30) -> list[dict[str, Any]]:
        """공시 목록, 최신부터. t 는 우리가 받은 시각이다. DART 목록에는 접수 시각이 없고 날짜만 있다.

        나중에 채워 넣은 공시(live 가 0)는 until 뒤에 받았어도 준다. 빼려면 seen_by 를 준다. 그때까지 받은 것만 센다.
        """
        params: dict[str, Any] = {"b": until, "a": since, "n": limit}
        pick = ""
        if symbols is not None:
            pick, params["s"] = "AND stock_code IN {s:Array(String)}", list(symbols)
        if seen_by is not None:
            pick, params["seen"] = pick + " AND recv_ts <= fromUnixTimestamp({seen:UInt32})", seen_by
        rows = self.db.rows(
            f"""SELECT toUnixTimestamp(recv_ts) AS t, toString(rcept_dt) AS day, rcept_no, stock_code AS symbol, corp_name, report_nm AS title,
                       flr_nm AS filer, live
                FROM dart_disclosures FINAL
                WHERE rcept_dt <= toDate(fromUnixTimestamp({{b:UInt32}}), 'Asia/Seoul') AND rcept_dt >= toDate(fromUnixTimestamp({{a:UInt32}}), 'Asia/Seoul')
                  AND (live = 0 OR recv_ts <= fromUnixTimestamp({{b:UInt32}})) {pick}
                ORDER BY rcept_dt DESC, seq DESC LIMIT {{n:UInt32}}""", params)
        for r in rows:
            r["title"] = r["title"].strip()
            r["link"] = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={r['rcept_no']}"
        return rows

    def corp_code(self, symbol: str) -> str | None:
        rows = self.db.rows("SELECT corp_code FROM dart_corps FINAL WHERE stock_code = {s:String} LIMIT 1", {"s": symbol})
        return rows[0]["corp_code"] if rows else None

    def dart_details(self, symbol: str, api: str, limit: int = 200) -> list[dict[str, Any]]:
        """공시 상세 자료. API 응답 항목을 그대로 담은 JSON 을 풀어서 준다. 최신 접수분부터."""
        corp = self.corp_code(symbol)
        if not corp:
            return []
        rows = self.db.rows(
            """SELECT rcept_no, bsns_year, reprt_code, part, data FROM dart_details FINAL
               WHERE api = {api:String} AND corp_code = {c:String}
               ORDER BY bsns_year DESC, reprt_code DESC, rcept_no DESC LIMIT {n:UInt32}""", {"api": api, "c": corp, "n": limit})
        return [{k: r[k] for k in ("rcept_no", "bsns_year", "reprt_code", "part")} | {"data": json.loads(r["data"])} for r in rows]

    # ---- 수집 품질 ------------------------------------------------------------

    def quality_by_minute(self, day: date) -> list[dict[str, Any]]:
        """분마다 체결 건수, 최대 초당 건수, 수신 지연(초). ts 가 초에서 잘리므로 지연에는 0~1초가 더 들어 있다."""
        return self.db.rows(
            """WITH quantilesExact(0.5, 0.99)(
                        (toUnixTimestamp64Micro(recv_ts) - toUnixTimestamp64Milli(ts) * 1000) / 1e6) AS delays
               SELECT toUnixTimestamp(toStartOfMinute(ts)) AS t, count() AS trades,
                      arrayMax(sumMap([toSecond(ts)], [toUInt32(1)]).2) AS peak_per_s,
                      round(delays[1], 3) AS delay_p50, round(delays[2], 3) AS delay_p99
               FROM ticks_trade
               WHERE ts >= fromUnixTimestamp({a:UInt32}) AND ts < fromUnixTimestamp({b:UInt32})
               GROUP BY t ORDER BY t""", {"a": rules.day_start(day), "b": rules.day_start(day) + 86_400})

    def quality_by_symbol(self, day: date, limit: int = 30) -> dict[str, Any]:
        """받은 체결 수량의 합과 거래소가 알려 준 누적 거래량을 비교한다. 차이가 놓친 수량이다."""
        rows = self.db.rows(
            """SELECT symbol, sum(n) AS trades, sum(n) - count() AS duplicates, sum(volume) AS got,
                      max(cum_volume) - argMin(cum_volume - volume, cum_volume) AS expected
               FROM (SELECT symbol, venue, ts, cum_volume, price, volume, side, count() AS n FROM ticks_trade
                     WHERE ts >= fromUnixTimestamp({a:UInt32}) AND ts < fromUnixTimestamp({b:UInt32}) AND cum_volume > 0
                     GROUP BY symbol, venue, ts, cum_volume, price, volume, side)
               GROUP BY symbol""", {"a": rules.day_start(day), "b": rules.day_start(day) + 86_400})
        for r in rows:
            r["missing"] = max(int(r["expected"]) - int(r["got"]), 0)
            r["missing_pct"] = round(100 * r["missing"] / r["expected"], 4) if r["expected"] else 0.0
        rows.sort(key=lambda r: (-r["missing_pct"], -r["trades"]))
        total = {k: sum(int(r[k]) for r in rows) for k in ("trades", "duplicates", "got", "expected", "missing")}
        total["symbols"] = len(rows)
        total["missing_pct"] = round(100 * total["missing"] / total["expected"], 4) if total["expected"] else 0.0
        return {"total": total, "worst": rows[:limit]}

    def table_sizes(self) -> list[dict[str, Any]]:
        """테이블마다 행 수와 디스크 크기. system.parts 를 볼 권한이 없으면 행 수만."""
        try:
            return self.db.rows(
                """SELECT table, sum(rows) AS rows, sum(bytes_on_disk) AS bytes FROM system.parts
                   WHERE active AND database = {d:String} GROUP BY table ORDER BY rows DESC""", {"d": self.db.name})
        except Exception:
            names = ("ticks_trade", "ticks_orderbook", "news_articles", "dart_disclosures")
            return [{"table": t, "rows": int(self.db.client.command(f"SELECT count() FROM {t}")), "bytes": None} for t in names]


def _pair(bars: np.ndarray) -> np.ndarray:
    """(종목, 분)을 한 값으로 묶어 비교한다."""
    packed = np.zeros(len(bars), np.dtype([("symbol", "S6"), ("t", "<u4")]))
    packed["symbol"], packed["t"] = bars["symbol"], bars["t"]
    return packed


def _book(row: dict[str, Any]) -> dict[str, Any]:
    asks = [[int(p), int(v)] for p, v in zip(row["ask_prices"], row["ask_volumes"]) if p]
    bids = [[int(p), int(v)] for p, v in zip(row["bid_prices"], row["bid_volumes"]) if p]
    return {"symbol": row["symbol"], "t": int(row["at"]), "recv": int(row["recv"]), "venue": row["venue"], "asks": asks, "bids": bids,
            "total_ask": int(row["total_ask_volume"]), "total_bid": int(row["total_bid_volume"])}
