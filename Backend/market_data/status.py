"""받은 시세의 양(/api/data/status). 하루의 체결과 호가를 분마다 세고, 빠진 곳을 보여 준다."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from market_data.history import Company, History
from market_data.live_market import StockDay
from shared import clock

GAP_LIMIT = 500  # 화면에 주는 구멍의 수. 늦은 것부터


def read_status(history: History, day: date, companies: Mapping[str, Company], stocks: Mapping[str, StockDay] | None) -> dict[str, Any]:
    """stocks는 메모리에 있는 오늘. 지난 날이면 None이고 DB의 1분봉과 체결만 본다."""
    client = history.client
    begin = clock.day_start(day)
    where = "ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3)"
    range_ = {"a": begin, "b": begin + 86_400, "day": day}

    minutes: dict[int, list[int]] = {}
    for position, table in enumerate(("ticks_trade", "ticks_orderbook")):
        rows = client.query(f"SELECT intDiv(toUInt32(ts), 60) * 60 AS minute, count() FROM {table} WHERE {where} GROUP BY minute", parameters=range_).result_rows
        for minute, count in rows:
            minutes.setdefault(int(minute), [0, 0])[position] = int(count)
    stored = {
        row[0]: row[1:]
        for row in client.query(f"SELECT symbol, count(), toUInt32(min(ts)), toUInt32(max(ts)), max(cum_volume) FROM ticks_trade WHERE {where} GROUP BY symbol", parameters=range_).result_rows
    }
    saved = {
        row[0]: row[1:]
        for row in client.query(
            """SELECT code, count(), sum(volume), toUInt32(min(time)), toUInt32(max(time)) FROM candles_minute FINAL
               WHERE time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) GROUP BY code""",
            parameters=range_,
        ).result_rows
    }
    gaps = client.query(
        """SELECT symbol, toUInt32(from_ts), toUInt32(to_ts), missing_volume, state FROM tick_gaps FINAL WHERE day = {day:Date} ORDER BY to_ts DESC, gap_id""", parameters=range_
    ).result_rows

    waiting = {row[0] for row in gaps if row[4] != "filled"}
    symbols = [_symbol_row(companies.get(code) or Company(code, code, None), stored.get(code), saved.get(code), (stocks or {}).get(code), code in waiting) for code in sorted(set(companies) | set(stored))]
    stored_ticks = sum(row[0] for row in stored.values())
    is_ready = day in history.ready
    totals = {
        "ticks": sum(stock.ticks for stock in stocks.values()) if stocks is not None else stored_ticks,
        "orderbooks": sum(count for _, count in minutes.values()),
        "symbols": len(symbols),
        "active_symbols": sum(row[-1] != "quiet" for row in symbols),
        "stored_ticks": stored_ticks,
        "minute_bars": sum(row[0] for row in saved.values()) or sum(len(stock.bars) for stock in (stocks or {}).values()),
        "minute_ready": is_ready,
    }
    names = [{"code": code, "name": companies[code].name if code in companies else code, "from_t": start, "to_t": end, "missing_volume": missing, "state": state} for code, start, end, missing, state in gaps[:GAP_LIMIT]]
    return {"totals": totals, "by_minute": [[minute + 60, *counts] for minute, counts in sorted(minutes.items())], "gaps": names, "symbols": symbols}


def _symbol_row(company: Company, stored: Any, saved: Any, live: StockDay | None, has_gap: bool) -> list[Any]:
    """체결을 저장하지 않고 1분봉만 있는 날은 누적 거래량을 봉의 합으로 본다."""
    ticks, first_t, last_t, cum_volume = stored or (0, None, None, None)
    bar_volume = saved[1] if saved else None
    if live is not None and live.ticks:
        ticks, first_t, last_t, cum_volume, bar_volume = live.ticks, live.first_t, live.last_t, live.cum_volume, bar_volume or live.bars.volume
        has_gap = live.covered.missing > 0
    elif not stored and saved:
        first_t, last_t, cum_volume = saved[2], saved[3], saved[1]
    is_quiet = not ticks and not saved
    is_broken = has_gap or (bar_volume is not None and cum_volume is not None and bar_volume != cum_volume)
    return [company.code, company.name, ticks, first_t, last_t, cum_volume or 0, bar_volume or 0, "quiet" if is_quiet else "gap" if is_broken else "ok"]
