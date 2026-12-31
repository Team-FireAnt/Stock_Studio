"""지어낸 시세를 ClickHouse의 줄로 바꾼다. 시험 자료 넣기만 쓴다.

구조체 배열의 메모리 모양이 RowBinary와 같게 칸을 적는다. 글자는 앞에 길이 한 바이트가 붙는다.
"""

from __future__ import annotations

from datetime import date

import numpy as np

from market_data.sample_market import BOOK, DayTicks, SampleMarket
from shared import clock

LATENCY = 0.4  # 체결된 때부터 받을 때까지(초). 지어낸 값이다
KEY = "sample"
INDEX_CODES = {"KOSPI": "001", "KOSDAQ": "301"}

TICK_COLUMNS = ("symbol", "ts", "recv_ts", "source", "key_id", "venue", "price", "volume", "side", "cum_volume", "raw",
                "sell_n", "buy_n", "sell_vol", "buy_vol", "value", "change", "order_estimated")  # fmt: skip
_TICK = np.dtype([
    ("n1", "u1"), ("symbol", "S6"), ("ts", "<i8"), ("recv_ts", "<i8"), ("n2", "u1"), ("source", "S2"), ("n3", "u1"), ("key_id", "S6"),
    ("n4", "u1"), ("venue", "S3"), ("price", "<u4"), ("volume", "<u4"), ("side", "i1"), ("cum_volume", "<u8"), ("raw", "u1"),
    ("z1", "u1"), ("sell_n", "<u4"), ("z2", "u1"), ("buy_n", "<u4"), ("z3", "u1"), ("sell_vol", "<u8"), ("z4", "u1"), ("buy_vol", "<u8"),
    ("z5", "u1"), ("value", "<u8"), ("z6", "u1"), ("change", "<i4"), ("order_estimated", "u1"),
])  # fmt: skip

BOOK_COLUMNS = ("symbol", "ts", "recv_ts", "source", "key_id", "venue", "ask_prices", "ask_volumes", "bid_prices", "bid_volumes",
                "total_ask_volume", "total_bid_volume", "raw")  # fmt: skip
_BOOK_ROW = np.dtype([
    ("n1", "u1"), ("symbol", "S6"), ("ts", "<i8"), ("recv_ts", "<i8"), ("n2", "u1"), ("source", "S2"), ("n3", "u1"), ("key_id", "S6"),
    ("n4", "u1"), ("venue", "S2"), ("a1", "u1"), ("ask_prices", "<u4", (10,)), ("a2", "u1"), ("ask_volumes", "<u4", (10,)),
    ("a3", "u1"), ("bid_prices", "<u4", (10,)), ("a4", "u1"), ("bid_volumes", "<u4", (10,)), ("total_ask", "<u8"), ("total_bid", "<u8"), ("raw", "u1"),
])  # fmt: skip

INDEX_COLUMNS = ("code", "ts", "recv_ts", "source", "key_id", "kind", "name", "tr", "price", "change", "change_rate", "open", "high", "low",
                 "volume", "value", "raw")  # fmt: skip


def tick_rows(ticks: DayTicks, until: float | None = None) -> np.ndarray:
    """until을 주면 그때까지 받은 체결만."""
    count = len(ticks) if until is None else int(np.searchsorted(ticks.time, until - LATENCY))
    rows = np.zeros(count, _TICK)
    rows["n1"], rows["n2"], rows["n3"], rows["n4"] = 6, 2, 6, 3
    rows["symbol"], rows["source"], rows["key_id"] = ticks.code.encode(), b"LS", KEY.encode()
    rows["ts"] = ticks.ts[:count] * 1_000
    rows["recv_ts"] = ((ticks.time[:count] + LATENCY) * 1_000_000).astype(np.int64)
    rows["venue"] = np.where(ticks.nxt[:count], b"NXT", b"KRX")
    rows["price"], rows["volume"], rows["side"] = ticks.price[:count], ticks.volume[:count], ticks.side[:count]
    for name in ("cum_volume", "sell_n", "buy_n", "sell_vol", "buy_vol"):
        rows[name] = getattr(ticks, name)[:count]
    rows["value"] = ticks.amount[:count] // 1_000_000
    rows["change"] = ticks.price[:count] - ticks.prev_close
    return rows


def book_rows(code: str, books: np.ndarray) -> np.ndarray:
    assert books.dtype == BOOK
    rows = np.zeros(len(books), _BOOK_ROW)
    rows["n1"], rows["n2"], rows["n3"], rows["n4"] = 6, 2, 6, 2
    rows["symbol"], rows["source"], rows["key_id"], rows["venue"] = code.encode(), b"LS", KEY.encode(), b"UN"
    rows["ts"] = np.floor(books["time"]).astype(np.int64) * 1_000
    rows["recv_ts"] = ((books["time"] + LATENCY) * 1_000_000).astype(np.int64)
    for i, name in enumerate(("ask_prices", "ask_volumes", "bid_prices", "bid_volumes"), start=1):
        rows[f"a{i}"] = 10
        rows[name] = books[name]
    rows["total_ask"], rows["total_bid"] = books["ask_volumes"].sum(axis=1), books["bid_volumes"].sum(axis=1)
    return rows


def index_rows(name: str, ts: np.ndarray, price: np.ndarray, previous: np.ndarray | float, opened: np.ndarray | float, high: np.ndarray,
               low: np.ndarray, volume: np.ndarray, value: np.ndarray, tr: str = "IJ_") -> np.ndarray:  # fmt: skip
    shape = np.dtype([
        ("n1", "u1"), ("code", "S3"), ("ts", "<i8"), ("recv_ts", "<i8"), ("n2", "u1"), ("source", "S2"), ("n3", "u1"), ("key_id", "S6"),
        ("n4", "u1"), ("kind", "S8"), ("n5", "u1"), ("name", f"S{len(name)}"), ("n6", "u1"), ("tr", f"S{len(tr)}"), ("price", "<f8"), ("change", "<f8"),
        ("change_rate", "<f8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"), ("volume", "<u8"), ("value", "<u8"), ("raw", "u1"),
    ])  # fmt: skip
    rows = np.zeros(len(ts), shape)
    rows["n1"], rows["n2"], rows["n3"], rows["n4"], rows["n5"], rows["n6"] = 3, 2, 6, 8, len(name), len(tr)
    rows["code"], rows["source"], rows["key_id"], rows["kind"] = INDEX_CODES[name].encode(), b"LS", KEY.encode(), b"kr_index"
    rows["name"], rows["tr"] = name.encode(), tr.encode()
    rows["ts"] = np.floor(ts).astype(np.int64) * 1_000
    rows["recv_ts"] = ((np.asarray(ts, dtype=float) + LATENCY) * 1_000_000).astype(np.int64)
    rows["price"], rows["open"], rows["high"], rows["low"] = price, opened, high, low
    rows["change"] = np.round(price - previous, 2)
    rows["change_rate"] = np.round((price / previous - 1) * 100, 2)
    rows["volume"], rows["value"] = volume, value
    return rows


def index_day_rows(market: SampleMarket, name: str, day: date, times: np.ndarray, volume: np.ndarray, value: np.ndarray) -> np.ndarray:
    """하루 안의 지수. 고가와 저가는 그때까지의 값이다."""
    price = market.index_values(name, day, times)
    return index_rows(name, times, price, market.index_prev_close(name, day), price[0] if len(price) else 0.0,
                      np.maximum.accumulate(price), np.minimum.accumulate(price), volume, value)  # fmt: skip


def day_times(day: date, step: int = 60) -> np.ndarray:
    """거래가 있는 때를 step초마다. 08:50~09:00과 15:20~15:30, 15:31~15:40은 뺀다."""
    seconds = np.arange(0, 12 * 3600, step)
    minute = seconds / 60
    is_open = (minute < 50) | ((minute >= 60) & (minute < 440)) | ((minute >= 450) & (minute < 451)) | (minute >= 460)
    return clock.at(day, 8) + seconds[is_open]
