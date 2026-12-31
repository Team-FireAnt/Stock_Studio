"""1분봉과 일봉을 ClickHouse에 한꺼번에 넣는다. 구조체 배열의 메모리 모양이 RowBinary와 같게 칸을 적는다(db.py)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

import numpy as np
from clickhouse_connect.driver.client import Client

from market_data import db

_PRICES = [(name, "<i8") for name in ("open", "high", "low", "close", "volume", "traded_value", "prev_close")]
_PRICE_SHAPE = ", ".join(f"{name} Int64" for name, _ in _PRICES)
_PRICE_NAMES = tuple(name for name, _ in _PRICES)
_PRICE_SELECT = "open, high, low, close, volume, traded_value, nullIf(prev_close, -1)"

_MINUTE = np.dtype([("code", "S6"), ("time", "<u4"), ("bar_close_time", "<u4"), ("session", "u1"), *_PRICES])
DAILY = np.dtype([("code", "S6"), ("day", "<u2"), *_PRICES])  # day는 db.day_number, prev_close를 모르면 -1


def insert_minutes(client: Client, bars: Mapping[str, Sequence[np.ndarray]]) -> None:
    """종목마다 bar_files.MINUTE_BAR 모양의 배열들."""
    parts = []
    for code, arrays in bars.items():
        for array in arrays:
            rows = np.zeros(len(array), _MINUTE)
            rows["code"] = code.encode()
            for name in ("time", "bar_close_time", "session", *_PRICE_NAMES):
                rows[name] = array[name]
            parts.append(rows)
    if parts:
        select = f"code, time, close_time, ['pre', 'regular', 'after'][session + 1], {_PRICE_SELECT}"
        shape = f"code FixedString(6), time UInt32, close_time UInt32, session UInt8, {_PRICE_SHAPE}"
        db.insert_select(client, "candles_minute", ("code", "time", "bar_close_time", "session", *_PRICE_NAMES), select, shape, np.concatenate(parts))


def insert_days(client: Client, rows: np.ndarray) -> None:
    """DAILY 모양의 일봉."""
    db.insert_select(client, "candles_day", ("code", "day", *_PRICE_NAMES), f"code, day, {_PRICE_SELECT}", f"code FixedString(6), day UInt16, {_PRICE_SHAPE}", rows)


def daily_row(code: str, day: date, bars: np.ndarray) -> np.ndarray:
    """1분봉을 하루로 합친다. 종가는 저녁 8시까지의 마지막 체결가다. prev_close는 앞 일봉을 아는 쪽이 채운다."""
    row = np.zeros(1, DAILY)
    row["code"], row["day"], row["prev_close"] = code.encode(), db.day_number(day), -1
    row["open"], row["close"] = bars["open"][0], bars["close"][-1]
    row["high"], row["low"] = bars["high"].max(), bars["low"].min()
    row["volume"], row["traded_value"] = bars["volume"].sum(), bars["traded_value"].sum()
    return row
