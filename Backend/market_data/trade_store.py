"""체결을 ticks_trade에 넣는다(명세 2번). 같은 종목의 같은 누적 거래량은 한 번만 넣는다.

DB 저장 프로그램이 쓴다. 설정(MARKET_TRADE_STORE=collector)을 바꾸면 큐를 거치지 않고 수집기가 바로 쓴다.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from clickhouse_connect.driver.client import Client

from market_data import db
from market_data.config import Config
from market_data.coverage import Coverage
from market_data.ls import SOURCE
from market_data.tick import SIDE_NUMBERS, SIDES, Tick
from market_data.tick_queue import Fill
from shared import clock

log = logging.getLogger(__name__)

BACKFILL = "LS_BACKFILL"
CHUNK = 100  # 하루치를 훑을 때 한 번에 보는 종목 수
KEEP_DAYS = 2  # 누적 거래량을 기억하는 날 수

_COLUMNS = {
    "symbol": "LowCardinality(String)", "ts": "DateTime64(3, 'Asia/Seoul')", "recv_ts": "DateTime64(6, 'Asia/Seoul')", "venue": "LowCardinality(String)", "price": "UInt32", "volume": "UInt32",
    "side": "Enum8('unknown' = 0, 'buy' = 1, 'sell' = 2)", "cum_volume": "UInt64", "sell_n": "Nullable(UInt32)", "buy_n": "Nullable(UInt32)", "sell_vol": "Nullable(UInt64)", "buy_vol": "Nullable(UInt64)",
    "value": "Nullable(UInt64)", "change": "Nullable(Int32)", "key_id": "LowCardinality(String)", "source": "LowCardinality(String)", "raw": "String", "order_estimated": "Bool",
}  # fmt: skip
_GAP_COLUMNS = {
    "day": "Date", "gap_id": "String", "symbol": "LowCardinality(String)", "from_ts": "DateTime('Asia/Seoul')", "to_ts": "DateTime('Asia/Seoul')", "from_cum": "UInt64", "to_cum": "UInt64",
    "missing_volume": "UInt64", "state": "LowCardinality(String)", "updated": "DateTime64(6, 'Asia/Seoul')",
}  # fmt: skip


class TradeStore:
    def __init__(self, config: Config, client: Client | None = None) -> None:
        self.client = client or db.connect(config)
        self.stored = 0
        self._covered: dict[date, dict[str, Coverage]] = {}
        self._gaps: dict[str, tuple[Any, ...]] = {}

    def store(self, ticks: Sequence[Tick], fills: Sequence[Fill]) -> int:
        """실패하면 예외를 낸다. 같은 것을 다시 넘기면 이어서 넣고, 이미 들어간 것은 거른다."""
        rows = [_row(tick, SOURCE, False) for tick in ticks if self._is_new(tick)]
        rows += [_row(fill.tick, BACKFILL, fill.estimated) for fill in fills if fill.tick and self._is_new(fill.tick)]
        self._insert(rows)
        self._store_gaps(fills)
        self.stored += len(rows)
        return len(rows)

    def _is_new(self, tick: Tick) -> bool:
        if not tick.has_place:
            return False
        day = clock.to_kst(tick.ts).date()
        covered = self._covered.get(day)
        if covered is None:
            covered = self._remember(day)
        stock = covered.get(tick.symbol)
        if stock is None:
            stock = covered[tick.symbol] = Coverage()
        return stock.add(tick.cum_volume, tick.volume)

    def _remember(self, day: date) -> dict[str, Coverage]:
        """그날 이미 저장된 것을 DB에서 읽는다. 켠 직후와 날이 바뀔 때 한 번이다."""
        covered = self._covered[day] = read_coverage(self.client, day)
        for old in sorted(self._covered)[:-KEEP_DAYS]:
            del self._covered[old]
        return covered

    def _insert(self, rows: list[tuple[Any, ...]]) -> None:
        """넣다가 실패하면 들어갔는지 모른다. 기억한 것을 버리고 다음에 DB에서 다시 읽어 거른다."""
        if not rows:
            return
        try:
            self.client.insert("ticks_trade", rows, column_names=list(_COLUMNS), column_type_names=list(_COLUMNS.values()))
        except Exception:
            self._covered.clear()
            raise

    def _store_gaps(self, fills: Iterable[Fill]) -> None:
        rows = []
        for fill in fills:
            if fill.kind == "gap":
                values = fill.values
                from_ts, to_ts = int(values["from_ts"]), int(values["to_ts"])
                self._gaps[fill.gap_id] = (clock.to_kst(to_ts).date(), fill.gap_id, values["symbol"], from_ts, to_ts, int(values["from_cum"]), int(values["to_cum"]), int(values["missing_volume"]))
                rows.append((*self._gaps[fill.gap_id], "open", int(clock.now() * 1_000_000)))
            elif fill.kind == "done":
                gap = self._gaps.pop(fill.gap_id, None) or self._find_gap(fill.gap_id)
                if gap:
                    rows.append((*gap, fill.values.get("state", "later"), int(clock.now() * 1_000_000) + 1))
        if rows:
            self.client.insert("tick_gaps", rows, column_names=list(_GAP_COLUMNS), column_type_names=list(_GAP_COLUMNS.values()))

    def _find_gap(self, gap_id: str) -> tuple[Any, ...] | None:
        """다시 켠 뒤에 끝난 구멍은 앞의 기록을 DB에서 찾는다."""
        found = self.client.query(
            "SELECT day, gap_id, symbol, toUInt32(from_ts), toUInt32(to_ts), from_cum, to_cum, missing_volume FROM tick_gaps FINAL WHERE gap_id = {gap:String} ORDER BY day DESC LIMIT 1", parameters={"gap": gap_id}
        ).result_rows
        return tuple(found[0]) if found else None


def _row(tick: Tick, source: str, estimated: bool) -> tuple[Any, ...]:
    symbol, ts, *rest = tick
    return (symbol, ts * 1_000, *rest, source, "", estimated)


# --- 저장된 하루를 훑기 ---

_TICK = ("symbol", "toUInt32(ts)", "toUnixTimestamp64Micro(recv_ts)", "toString(venue)", "price", "volume", "toInt8(side)", "cum_volume", "sell_n", "buy_n", "sell_vol", "buy_vol", "value", "change", "toString(key_id)")
_DAY = "ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND cum_volume > 0"


def _day_parameters(day: date) -> dict[str, Any]:
    begin = clock.day_start(day)
    return {"a": begin, "b": begin + 86_400}


def _to_tick(values: Sequence[Any]) -> Tick:
    symbol, ts, recv_ts, venue, price, volume, side, *rest = values
    return Tick(symbol, ts, recv_ts, venue, price, volume, SIDES[side], *rest)


def day_symbols(client: Client, day: date) -> list[str]:
    return [row[0] for row in client.query(f"SELECT DISTINCT symbol FROM ticks_trade WHERE {_DAY} ORDER BY symbol", parameters=_day_parameters(day)).result_rows]


def last_ticks(client: Client, day: date) -> dict[str, Tick]:
    """종목마다 그날 저장된 마지막 체결."""
    columns = ", ".join(f"tupleElement(argMax(tuple({column}), cum_volume), 1)" for column in _TICK[1:])
    rows = client.query(f"SELECT symbol, {columns} FROM ticks_trade WHERE {_DAY} GROUP BY symbol", parameters=_day_parameters(day)).result_rows
    return {row[0]: _to_tick(row) for row in rows}


def read_holes(client: Client, day: date, symbols: Sequence[str]) -> list[tuple[Tick | None, Tick]]:
    """누적 거래량이 이어지지 않는 곳의 (앞 체결, 뒤 체결). 앞이 None이면 그날 처음부터 빠졌다."""
    own = ", ".join(f"{column} AS c{i}" for i, column in enumerate(_TICK))
    previous = ", ".join(f"lagInFrame(tuple({column})) OVER w AS p{i}" for i, column in enumerate(_TICK))
    names = ", ".join([f"c{i}" for i in range(len(_TICK))] + [f"tupleElement(p{i}, 1)" for i in range(len(_TICK))])
    sql = f"""
        SELECT {names} FROM (
            SELECT {own}, {previous}, cum_volume - volume AS start, lagInFrame(cum_volume) OVER w AS last
            FROM ticks_trade WHERE {_DAY} AND symbol IN {{symbols:Array(String)}}
            WINDOW w AS (PARTITION BY symbol ORDER BY cum_volume ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)
        ) WHERE start > last ORDER BY c0, c7"""
    rows = client.query(sql, parameters={**_day_parameters(day), "symbols": list(symbols)}).result_rows
    size = len(_TICK)
    return [(_to_tick(row[size:]) if row[size + 7] else None, _to_tick(row[:size])) for row in rows]


def read_coverage(client: Client, day: date) -> dict[str, Coverage]:
    """종목마다 저장된 누적 거래량의 구간."""
    covered: dict[str, Coverage] = {}
    ends = client.query(f"SELECT symbol, max(cum_volume) FROM ticks_trade WHERE {_DAY} GROUP BY symbol ORDER BY symbol", parameters=_day_parameters(day)).result_rows
    symbols = [row[0] for row in ends]
    for i in range(0, len(symbols), CHUNK):
        for symbol, end in ends[i : i + CHUNK]:
            stock = covered[symbol] = Coverage()
            stock.starts, stock.ends = [0], [end]
        for before, after in read_holes(client, day, symbols[i : i + CHUNK]):
            stock = covered[after.symbol]
            end = stock.ends.pop()
            if before is None:
                stock.starts = [after.before]
            else:
                stock.ends.append(before.cum_volume)
                stock.starts.append(after.before)
            stock.ends.append(end)
    return covered


assert list(SIDE_NUMBERS.values()) == list(range(len(SIDES)))
