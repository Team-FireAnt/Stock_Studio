"""sample_data 폴더의 1분봉 파일을 읽는 저장소. demo/.env 에 CLICKHOUSE_HOST 가 없을 때 쓴다.

파일에는 1분봉과 전일 종가만 있다. 체결, 호가, 지수, 뉴스, 공시는 없고, 없는 것은 지어내지 않는다. 그런 것을 물으면 빈 답을 주고,
무엇이 없는지는 `has`로 알린다. 함수의 이름과 답의 모양은 수집 DB 를 읽는 store.Store 와 같다.

봉은 끝나야 알 수 있다. 그래서 시계를 그날로 되돌려 켜면(run.sh live) 그 시각까지 끝난 봉만 보이고 1분에 하나씩 늘어난다.
종가가 늦게(15:31~15:39) 찍힌 날만은 다르다. 그 봉을 15:30 의 봉에 합쳐 두므로, 되돌려 켠 시계에서는 종가가 15:31 부터 보인다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, TypeVar

import numpy as np

from . import rules
from .store import MIN_BAR, TRADE, Has, whole_until
from .universe import Universe, load_bundled

T = TypeVar("T")
log = logging.getLogger("stock-studio")

BAR_S = 60
FILES = "*candles*.jsonl"  # 예: 20261224-candles.jsonl. 날이나 종목이 다른 파일을 더 넣으면 함께 읽는다
PRICES, AMOUNTS = ("open", "high", "low", "close", "prev_close"), ("volume", "traded_value")
TOO_MUCH = {**dict.fromkeys(PRICES, 10**8), **dict.fromkeys(AMOUNTS, 10**15)}  # 이보다 크면 잘못 적은 값이다. 더하다가 넘치기도 한다
KEYS = ("code", "time", "bar_close_time", "session", *PRICES, *AMOUNTS)
_CLOSED = rules.REGULAR_CLOSE.hour * 60 + rules.REGULAR_CLOSE.minute  # 종가 단일가의 봉이 시작하는 분
_LATE_CLOSE = range(_CLOSED + 1, _CLOSED + 10)  # 15:31~15:39. 종가 단일가에 VI 가 걸리면 종가가 여기에 찍힌다
# 파일이 없거나 틀렸을 때 할 일
FIX = f"sample_data 폴더에 1분봉 파일({FILES})을 넣거나, demo/.env 에 CLICKHOUSE_HOST 를 적어 수집기의 DB 를 읽게 해 주세요."


class Unreadable(Exception):
    """파일이 없거나 약속한 모양이 아니다. 문장을 그대로 보여 주면 된다."""


@dataclass(frozen=True, slots=True)
class CandleFile:
    name: str
    bytes: int
    bars: int


class CandleStore:
    has = Has(trades=False, book=False, index=False, news=False, filings=False)

    def __init__(self, folder: Path, universe: Universe, now: Callable[[], float] = rules.now):
        self.universe = universe
        self.folder = folder
        self.files, bars, self._prev = _read(folder)
        self._now = now
        self._bars: dict[str, np.ndarray] = {}  # 종목 → 시간 순서의 모든 1분봉
        for symbol, rows in bars.items():
            if symbol in universe:
                self._bars[symbol] = np.sort(np.array(_with_late_close(rows), MIN_BAR), order="t")
            else:  # 이름과 시장을 몰라서 보여 줄 수 없다
                log.warning("종목 마스터에 없는 종목이라 읽지 않습니다: %s", symbol)
        if not self._bars:
            raise Unreadable(f"{folder} 의 파일에 아는 종목이 하나도 없습니다. {FIX}")
        self._minutes = {s: np.array([_minute(t) for t in b["t"].tolist()]) for s, b in self._bars.items()}  # 0시부터 지난 분
        self._opened = self._first_bars()
        self._ends = {hours: self.last_arrival(2**62, all_hours=hours) / 1e6 for hours in (True, False)}  # 마지막 봉이 끝난 시각
        for day in sorted(self._prev.keys() - self._opened.keys()):
            why = "정규장(09:00~15:30) 봉이 하나도 없습니다" if rules.is_trading_day(day) else "장이 열리지 않는 날입니다"
            log.warning("%s: %s. 그날은 백테스트와 재생에 쓰지 않습니다.", day, why)

    @property
    def label(self) -> str:
        """화면에 적는 이름. 예: sample_data · 12월 24일 1분봉"""
        days = sorted({rules.day_of(int(t)) for b in self._bars.values() for t in b["t"][[0, -1]]})
        first, last = days[0], days[-1]
        until = "" if first == last else f"~{last.day}일" if first.month == last.month else f"~{last.month}월 {last.day}일"
        return f"{self.folder.name} · {first.month}월 {first.day}일{until} 1분봉"

    async def run(self, fn: Callable[..., T], *args: Any) -> T:
        return await asyncio.to_thread(fn, *args)

    def close(self) -> None: ...

    def keep_in(self, folder: Path) -> None:
        """파일은 켤 때 모두 읽어 두므로 남겨 둘 계산이 없다."""

    @property
    def symbols(self) -> list[str]:
        """봉이 있는 종목."""
        return sorted(self._bars)

    # ---- 거래일 -----------------------------------------------------------

    def days(self, refresh: bool = False) -> list[date]:
        """정규장의 봉이 하나라도 끝난 거래일, 오래된 것부터."""
        until = self._now() - BAR_S
        return [day for day, first in self._opened.items() if first <= until]

    def _first_bars(self) -> dict[date, int]:
        """정규장의 봉이 있는 거래일 → 그날의 첫 봉이 시작한 시각. 자주 묻는 것이라 한 번만 센다."""
        first: dict[int, int] = {}
        for symbol, bars in self._bars.items():
            starts = bars["t"][_is_regular(self._minutes[symbol])].astype("i8")
            days, at = np.unique(starts // 86_400, return_index=True)  # 정규장은 UTC 로도 같은 날이다
            for day, start in zip(days.tolist(), starts[at].tolist()):
                first[day] = min(first.get(day, start), start)
        found = ((rules.day_of(start), start) for _, start in sorted(first.items()))
        return {day: start for day, start in found if rules.is_trading_day(day)}

    def changes(self, day: date) -> int:
        return 0

    def recheck(self) -> None: ...

    def ended(self, now: float, *, all_hours: bool = True) -> bool:
        """파일의 봉을 모두 보여 줘서 더 올 것이 없는지. all_hours 가 아니면 정규장의 봉만 본다."""
        return now >= self._ends[all_hours]

    def last_arrival(self, now_us: int, after_us: int = 0, *, all_hours: bool = False) -> int:
        """now 까지 끝난 정규장의 봉 가운데 마지막 것이 끝난 시각(마이크로초). 하나도 없으면 0. all_hours 면 정규장 밖의 것도 센다."""
        ends = [int(b["t"][-1]) + BAR_S for s in self._bars if len(b := self._shown(s, now_us / 1e6, all_hours=all_hours))]
        return max(ends, default=0) * 1_000_000

    # ---- 봉 ---------------------------------------------------------------

    def _shown(self, symbol: str, now: float | None = None, *, all_hours: bool = False) -> np.ndarray:
        """now(비우면 지금)까지 끝난 봉. all_hours 가 아니면 정규장의 것만."""
        bars = self._bars.get(symbol)
        if bars is None:
            return np.zeros(0, MIN_BAR)
        ended = int(np.searchsorted(bars["t"], (self._now() if now is None else now) - BAR_S, side="right"))
        return bars[:ended] if all_hours else bars[:ended][_is_regular(self._minutes[symbol][:ended])]

    def minute_bars(self, symbols: Sequence[str] | None, start: int, end: int, *, frozen: bool = False,
                    all_hours: bool = False) -> np.ndarray:
        """[start, end) 에 시작해서 지금까지 끝난 1분봉. 봉은 한 번에 다 만들어져 오므로 frozen 이어도 같다."""
        found = [np.zeros(0, MIN_BAR)]
        for symbol in self.symbols if symbols is None else sorted(set(symbols)):
            bars = self._shown(symbol, all_hours=all_hours)
            a, b = np.searchsorted(bars["t"], (start, end))
            found.append(bars[a:b])
        return np.concatenate(found)

    def session_bars(self, symbols: Sequence[str] | None, day: date, *, frozen: bool = False) -> np.ndarray:
        """그날 정규장(09:00~15:30, 종가 단일가 포함)의 1분봉."""
        return self.minute_bars(symbols, rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_DATA_END))

    def _stored_minutes(self, day: date) -> set[int]:
        """파일에 봉이 있는 정규장의 분. 09:00 이 0 이다. 아직 끝나지 않은 것도 센다. 파일이 어디까지 있는지를 볼 때 쓴다."""
        opened, end = rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_DATA_END)
        parts = [b["t"][slice(*np.searchsorted(b["t"], (opened, end)))] for b in self._bars.values()]
        return set(((np.unique(np.concatenate(parts)).astype("i8") - opened) // 60).tolist())

    def whole_minutes(self, day: date) -> int:
        """09:00 부터 몇 분까지 빠짐없이 있는지. 15:30 의 종가 단일가까지 다 있으면 391 이다."""
        return whole_until(self._stored_minutes(day))

    def collected_until(self, day: date) -> int | None:
        """파일이 그날의 종가까지 있지 않으면 마지막 봉이 끝난 시각(마이크로초). 종가까지 있으면 None."""
        last = max(self._stored_minutes(day), default=390)
        return None if last == 390 else (rules.at(day, rules.REGULAR_OPEN) + (last + 1) * 60) * 1_000_000

    # ---- 전일 종가 ----------------------------------------------------------

    def prev_closes(self, day: date, need: Iterable[str] = ()) -> dict[str, int]:
        """종목코드 → 그날의 전일 종가. 파일에 적힌 값이고, 그날의 봉이 없으면 바로 앞 거래일의 종가다."""
        before = rules.prev_trading_day(day)
        closes = {}
        if self._now() >= rules.at(before, rules.REGULAR_DATA_END) and self.collected_until(before) is None:
            closes = {s: int(b["close"][-1]) for s in self._bars if len(b := self._of_day(s, before))}
        written = self._prev.get(day, {}) if day <= rules.day_of(self._now()) else {}
        return closes | {s: price for s, price in written.items() if s in self._bars and price is not None}

    def last_price_before(self, day: date, symbol: str) -> int | None:
        bars = self._shown(symbol)
        n = int(np.searchsorted(bars["t"], rules.day_start(day)))
        return int(bars["close"][n - 1]) if n else None

    def price_limits(self, day: date, symbol: str) -> tuple[int, int] | None:
        """그날의 (하한가, 상한가). 기준가를 모르거나 봉이 이 폭을 벗어났으면 None."""
        stock, bars = self.universe.get(symbol), self._of_day(symbol, day)
        low, high = (int(bars["low"].min()), int(bars["high"].max())) if len(bars) else (None, None)
        return rules.limits_of_day(self.prev_closes(day).get(symbol), low, high,
                                   listing_day=stock is not None and stock.listed == day)

    def _of_day(self, symbol: str, day: date) -> np.ndarray:
        bars = self._shown(symbol)
        a, b = np.searchsorted(bars["t"], (rules.day_start(day), rules.day_start(day) + 86_400))
        return bars[a:b]

    def traded(self, symbol: str, days: Sequence[date]) -> bool:
        return any(len(self._of_day(symbol, d)) for d in days)

    # ---- 파일에 없는 것 --------------------------------------------------------

    def older_days(self, symbol: str, until: date) -> np.ndarray:
        return np.zeros(0, MIN_BAR)

    def trades(self, symbols: Iterable[str], start: int, end: int, **which: Any) -> np.ndarray:
        return np.zeros(0, TRADE)

    def last_prices(self, symbols: Iterable[str], start: int, end: int, *, recv_until: int | None = None) -> dict[str, int]:
        return {}

    def book_asof(self, symbol: str, recv_until: int, max_age_s: int = 600) -> None:
        return None

    def books_latest(self, symbols: Iterable[str], since: int) -> list[dict[str, Any]]:
        return []

    def has_mentions(self, until: int, since: int = 0) -> bool:
        return False

    def news(self, until: int, **which: Any) -> list[dict[str, Any]]:
        return []

    def disclosures(self, symbols: Sequence[str] | None, until: int, **which: Any) -> list[dict[str, Any]]:
        return []

    def dart_details(self, symbol: str, api: str, limit: int = 200) -> list[dict[str, Any]]:
        return []

    # ---- 데이터 화면 ----------------------------------------------------------

    def coverage(self, day: date) -> list[dict[str, Any]]:
        """그날 종목마다 지금까지 끝난 봉의 수와 비어 있는 시간. types.ts 의 Coverage 목록."""
        start = rules.day_start(day)
        out = []
        for symbol in self.symbols:
            bars = self._shown(symbol, all_hours=True)
            a, b = np.searchsorted(bars["t"], (start, start + 86_400))
            minutes = self._minutes[symbol][a:b]
            if not len(minutes):
                continue
            regular = _is_regular(minutes)
            after = np.flatnonzero(np.diff(minutes) > 1)
            out.append({
                "symbol": symbol, "name": self.universe.name(symbol), "pre": int((minutes < _OPENS).sum()),
                "regular": int(regular.sum()), "after": int((minutes > _CLOSED).sum()),
                "first": start + int(minutes[0]) * 60, "last": start + int(minutes[-1]) * 60,
                "gaps": [[start + int(minutes[i] + 1) * 60, start + int(minutes[i + 1]) * 60] for i in after],
                "volume": int(bars["volume"][a:b].sum()), "value": int(bars["value"][a:b].sum()),
            })
        return out


_OPENS = rules.REGULAR_OPEN.hour * 60


def _is_regular(minutes: np.ndarray) -> np.ndarray:
    return (minutes >= _OPENS) & (minutes <= _CLOSED)


def _minute(t: int) -> int:
    """한국 시간으로 그날 0시부터 지난 분."""
    return (t + 9 * 3_600) % 86_400 // 60


# ---- 파일 읽기 -----------------------------------------------------------------


def folder_problem(folder: Path) -> str | None:
    """서버를 켜기 전에 한 번 읽어 본다. 문제가 있으면 어느 파일의 몇 번째 줄을 고쳐야 하는지 알려 준다."""
    try:
        CandleStore(folder, load_bundled())
    except Unreadable as e:
        return f"시세 파일을 읽지 못했습니다. {e}"
    return None


def _read(folder: Path) -> tuple[list[CandleFile], dict[str, list[tuple]], dict[date, dict[str, int | None]]]:
    """(읽은 파일, 종목마다의 봉, 날마다 종목의 전일 종가). 전일 종가를 모르는 날은 None 이다."""
    paths = sorted(folder.glob(FILES)) if folder.is_dir() else []
    if not paths:
        raise Unreadable(f"{folder} 에 1분봉 파일({FILES})이 없습니다. {FIX}")
    if others := sorted(p.name for p in folder.iterdir() if p.is_file() and p not in paths and not re.match(r"\.|.*\.md$", p.name)):
        log.warning("이름이 %s 꼴이 아니라서 읽지 않은 파일: %s", FILES, ", ".join(others))
    files, bars, prev, seen = [], {}, {}, {}
    odd: dict[tuple[str, date], str] = {}  # 읽기는 하지만 틀린 것 같은 값
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()  # 메모장은 파일 앞에 BOM 을 붙인다
        except UnicodeDecodeError as e:
            raise Unreadable(f"{path} 의 글자가 UTF-8 이 아닙니다. UTF-8 로 저장해 주세요.") from e
        except OSError as e:
            raise Unreadable(f"{path} 을 읽지 못했습니다: {e}") from e
        count = 0
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            where = f"{path.name} {number}번째 줄"
            symbol, bar, base = _bar(line, where)
            day = rules.day_of(bar[1])
            if first := seen.get((symbol, bar[1])):
                raise Unreadable(f"{where}: {first}과 같은 봉이 또 있습니다({symbol} {rules.kst(bar[1]):%Y-%m-%d %H:%M}). 하나를 지워 주세요.")
            if prev.setdefault(day, {}).setdefault(symbol, base) != base:
                raise Unreadable(f"{where}: 같은 날 같은 종목인데 전일 종가(prev_close)가 앞의 줄과 다릅니다.")
            seen[symbol, bar[1]] = where
            if doubt := _doubt(bar, base):
                odd.setdefault((symbol, day), f"{where}: {symbol} 의 {doubt}")
            bars.setdefault(symbol, []).append(bar)
            count += 1
        files.append(CandleFile(path.name, path.stat().st_size, count))
    for said in odd.values():  # 종목과 날마다 하나만 알린다
        log.warning("%s", said)
    return files, bars, prev


def _doubt(bar: tuple, base: int | None) -> str:
    """읽을 수는 있지만 틀린 것 같은 값. 상장일의 가격이나 늦게 도착한 체결처럼 맞을 때도 있어서 막지는 않는다."""
    _, _, _, high, low, _, volume, value, *_ = bar
    if base and not (limits := rules.price_limits(base))[0] <= low <= high <= limits[1]:
        return f"가격이 전일 종가(prev_close) {base:,}원의 가격제한폭을 벗어났습니다. prev_close 가 맞는지 확인해 주세요."
    if not low * volume <= value <= high * volume:
        return f"거래대금(traded_value) {value:,}원이 가격과 거래량({volume:,}주)에 맞지 않습니다."
    return ""


def _with_late_close(rows: list[tuple]) -> list[tuple]:
    """늦게 찍힌 종가를 15:30 봉에 합친다. 하루의 끝을 어디서나 그 봉으로 찾는다."""
    kept = {r[1]: r for r in rows}
    for late in sorted(t for t in kept if _minute(t) in _LATE_CLOSE):
        code, _, o, h, l, c, volume, value, *sides = kept.pop(late)
        close = late - (_minute(late) - _CLOSED) * BAR_S
        if was := kept.get(close):
            o, h, l, volume, value = was[2], max(h, was[3]), min(l, was[4]), volume + was[6], value + was[7]
        kept[close] = (code, close, o, h, l, c, volume, value, *sides)
    return list(kept.values())


def _bar(line: str, where: str) -> tuple[str, tuple, int | None]:
    """한 줄을 (종목코드, MIN_BAR 한 줄, 전일 종가)로. 틀린 값이 섞이면 차트와 백테스트가 조용히 틀리므로 모두 확인한다."""
    try:
        row = json.loads(line)
    except ValueError as e:
        raise Unreadable(f"{where}: JSON 이 아닙니다. 줄이 잘렸거나 따옴표, 쉼표가 빠졌는지 확인해 주세요.") from e
    if not isinstance(row, dict) or (missing := [k for k in KEYS if k not in row]):
        raise Unreadable(f"{where}: 없는 항목이 있습니다: {', '.join(missing) if isinstance(row, dict) else '전부'}")
    code = row["code"]
    if not isinstance(code, str) or len(code) != 6 or not code.isascii():
        raise Unreadable(f"{where}: 종목코드(code)는 여섯 글자여야 합니다: {code}")
    numbers = {k: row[k] for k in (*PRICES, *AMOUNTS) if k != "prev_close" or row[k] is not None}
    if wrong := [k for k, v in numbers.items() if type(v) is not int or v < (1 if k in PRICES else 0)]:
        raise Unreadable(f"{where}: {', '.join(wrong)} 값은 정수여야 하고 가격은 1원 이상이어야 합니다.")
    if wrong := [k for k, v in numbers.items() if v >= TOO_MUCH[k]]:
        raise Unreadable(f"{where}: {', '.join(wrong)} 값이 너무 큽니다.")
    start, end = (_time(row[k], where, k) for k in ("time", "bar_close_time"))
    if start % BAR_S or end - start != BAR_S:
        raise Unreadable(f"{where}: 1분봉이 아닙니다. 시작(time)은 0초에, 끝(bar_close_time)은 1분 뒤여야 합니다.")
    o, h, l, c = (numbers[k] for k in ("open", "high", "low", "close"))
    if not l <= min(o, c) <= max(o, c) <= h:
        raise Unreadable(f"{where}: 고가와 저가가 시가, 종가와 맞지 않습니다(시 {o} 고 {h} 저 {l} 종 {c}).")
    part = "regular" if _minute(start) in _LATE_CLOSE else rules.part_of_day(start)
    if row["session"] != part:
        raise Unreadable(f"{where}: session 이 {row['session']} 인데 시각으로는 {part} 입니다.")
    return code, (code, start, o, h, l, c, numbers["volume"], numbers["traded_value"], 0, 0), numbers.get("prev_close")


def _time(text: Any, where: str, key: str) -> int:
    try:
        found = datetime.fromisoformat(text)
    except (TypeError, ValueError) as e:
        raise Unreadable(f"{where}: {key} 를 읽을 수 없습니다: {text}") from e
    if found.tzinfo is None:
        raise Unreadable(f"{where}: {key} 에 시간대가 없습니다: {text}. 2026-12-24T09:00:00+09:00 처럼 적어 주세요.")
    return int(found.timestamp())
