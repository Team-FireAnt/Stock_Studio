"""액면분할처럼 주식 수가 바뀐 종목과 날짜의 목록(명세 2번). 백테스트는 이 목록만 보고, 그날이 든 기간을 돌리지 않는다.

1분봉은 그때 거래된 가격이라 그날의 앞과 뒤를 견줄 수 없다. 일봉은 지금 주식 수에 맞춘 가격이다(지금-규칙 3번).
찾는 법은 둘이고, 어느 쪽이든 5%보다 크게 다를 때만 적는다.

- 체결로 만든 날: 그날의 기준 가격(가격 - 전일 대비)을 바로 앞에 거래된 날의 종가와 견준다.
- LS가 준 옛 봉: 같은 날의 1분봉 마지막 종가 / 일봉 종가가 바뀌는 날이다. 봉을 읽는 일은 old_bars.py가 한다.

사람이 넣거나 고친 줄(source가 hand)은 프로그램이 바꾸지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from math import log as ln
from statistics import median
from typing import NamedTuple

from clickhouse_connect.driver.client import Client

from market_data.history import History
from shared import clock, market_calendar

log = logging.getLogger(__name__)

GAP = 0.05
STEADY_DAYS = 3  # 하루만 튄 값은 버린다. 그날부터 사흘의 가운데 값도 달라야 바뀐 것이다
LOOK_BACK_DAYS = 400  # 주식을 나누거나 합치는 동안 거래가 멈춘다. 멈추기 전의 종가를 이만큼 앞까지 찾는다


@dataclass(frozen=True)
class Change:
    code: str
    day: date  # 새 주식 수로 거래된 첫날
    ratio: float  # 앞의 가격 / 새 가격. 1주를 5주로 나누면 5


class Listed(NamedTuple):
    """목록에 적힌 값과, 그 전에 적혀 있었거나 이번에 찾은 값. 일봉이 어느 값에 맞춰져 있는지 가릴 때 쓴다."""

    code: str
    day: date
    ratio: float
    others: frozenset[float]


def read(client: Client) -> dict[str, list[date]]:
    """지금 맞다고 보는 목록. 바뀐 적이 없는 종목은 없다."""
    found: dict[str, list[date]] = {}
    for code, day in client.query("SELECT code, day FROM share_changes FINAL WHERE ratio != 1 ORDER BY code, day").result_rows:
        found.setdefault(code, []).append(day)
    return found


def update_day(history: History, day: date) -> None:
    """체결로 만든 날 하나를 보고 목록에 적는다. 바뀐 종목의 앞날 일봉은 새 주식 수에 맞춘다. 다시 불러도 같다."""
    for listed in save(history.client, find_in_ticks(history, day), day, day, "ticks"):
        _match_days(history.client, listed)


def save(client: Client, found: Iterable[Change], first: date, last: date, source: str) -> list[Listed]:
    """first부터 last까지의 목록을 found로 맞춘다. 전에 적었는데 이번에 못 찾은 날은 지우지 않고 ratio를 1로 적는다."""
    fresh = {(change.code, change.day): change.ratio for change in found}
    sql = "SELECT code, day, ratio, source FROM share_changes FINAL WHERE day >= {a:Date} AND day <= {b:Date}"
    old = {(code, day): (ratio, writer) for code, day, ratio, writer in client.query(sql, parameters={"a": first, "b": last}).result_rows}
    result, rows = [], []
    for key in sorted(fresh.keys() | old.keys()):
        before, writer = old.get(key, (1.0, ""))
        now = before if writer == "hand" else fresh.get(key, 1.0)
        result.append(Listed(*key, now, frozenset({1.0, before, fresh.get(key, 1.0)}) - {now}))
        if not is_same(now, before):
            rows.append((*key, now, source))
            log.info("%s: share count changed on %s, old price / new price = %.4g (%s)", *key, now, source)
    if rows:
        client.insert("share_changes", rows, column_names=["code", "day", "ratio", "source"], column_type_names=["LowCardinality(String)", "Date", "Float64", "LowCardinality(String)"])
    return result


# --- 찾기 ---


def find_in_ticks(history: History, day: date) -> list[Change]:
    """그날의 기준 가격이 바로 앞에 거래된 날의 종가와 다른 종목.

    앞날의 기록이 덜 됐으면 종가가 아닌 것과 견주게 된다. 그래서 절반이 넘는 종목에서 기준 가격이 앞날 종가와 똑같을 때만 믿는다.
    거래가 멈췄던 종목은 그사이의 거래일이 모두 저장되어 있을 때만 본다. 저장이 빠진 날에 오르내린 것일 수 있어서다.
    """
    before = market_calendar.previous_trading_day(day)
    bases = {code: base for code, base in history.base_prices(day).items() if base}
    closes = {code: (before, close) for code, close in history.krx_closes(before).items() if code in bases}
    closes |= _last_closes(history.client, day, [code for code in bases if code not in closes])
    yesterday = [code for code, (last, _) in closes.items() if last == before]
    if 2 * sum(bases[code] == closes[code][1] for code in yesterday) <= len(yesterday):
        log.warning("%s: base prices do not match the closes of %s. share changes were not looked for", day, before)
        return []
    unsaved = _last_unsaved_day(history.client, day)
    return [
        Change(code, day, close / bases[code])
        for code, (last, close) in closes.items()
        if not is_same(close, bases[code]) and (last == before or unsaved is None or last > unsaved)
    ]


def find_in_ratios(code: str, days: Sequence[date], ratios: Sequence[float]) -> list[Change]:
    """날마다의 1분봉 종가 / 일봉 종가에서 높이가 바뀐 날."""
    found = []
    level = ratios[0] if ratios else 1.0
    for i, ratio in enumerate(ratios):
        if is_same(ratio, level):
            continue
        after = median(ratios[i : i + STEADY_DAYS])
        if not is_same(after, level):
            found.append(Change(code, days[i], level / after))
            level = after
    return found


def is_same(one: float, other: float) -> bool:
    return abs(one / other - 1) <= GAP


# --- 일봉 ---


def divide_days(client: Client, code: str, last: date, ratio: float) -> None:
    """last까지의 일봉 가격을 ratio로 나누고 거래량에 곱한다. 거래대금은 그대로다."""
    prices = ", ".join(f"toInt64(round({name} / {{ratio:Float64}}))" for name in ("open", "high", "low", "close"))
    sql = f"""INSERT INTO candles_day (code, day, open, high, low, close, volume, traded_value, prev_close)
              SELECT code, day, {prices}, toInt64(round(volume * {{ratio:Float64}})), traded_value, toInt64(round(prev_close / {{ratio:Float64}}))
              FROM candles_day FINAL WHERE code = {{code:String}} AND day <= {{last:Date}}"""
    client.command(sql, parameters={"code": code, "last": last, "ratio": ratio})
    log.info("%s: daily prices until %s divided by %.4g", code, last, ratio)


def _match_days(client: Client, listed: Listed) -> None:
    """그날 앞의 일봉을 목록의 비율에 맞춘다.

    1분봉은 고치지 않으므로, 앞날의 1분봉 종가 / 일봉 종가를 보면 일봉이 지금 어느 비율에 맞춰져 있는지 안다.
    """
    sql = "SELECT day, close FROM candles_day FINAL WHERE code = {code:String} AND day < {day:Date} ORDER BY day DESC LIMIT 1"
    rows = client.query(sql, parameters={"code": listed.code, "day": listed.day}).result_rows
    minute = _last_price(client, listed.code, rows[0][0]) if rows else None
    if minute is None:
        return
    last, daily = rows[0]
    applied = min((listed.ratio, *sorted(listed.others)), key=lambda ratio: abs(ln(minute / daily) - ln(ratio)))
    if not is_same(applied, listed.ratio):
        divide_days(client, listed.code, last, listed.ratio / applied)


# --- 도우미 ---


def _last_closes(client: Client, day: date, codes: Sequence[str]) -> dict[str, tuple[date, int]]:
    """day 앞에서 마지막으로 거래된 날과 그날의 종가. 09:00~15:30에 시작한 마지막 1분봉의 종가다(지금-규칙 3번)."""
    if not codes:
        return {}
    sql = """SELECT code, toDate(max(time)), argMax(close, (time, saved)) FROM candles_minute
             WHERE code IN {codes:Array(String)} AND time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) AND toHour(time) * 60 + toMinute(time) BETWEEN 540 AND 930
             GROUP BY code"""
    parameters = {"codes": list(codes), "a": clock.day_start(day - timedelta(days=LOOK_BACK_DAYS)), "b": clock.day_start(day)}
    return {code: (last, int(close)) for code, last, close in client.query(sql, parameters=parameters).result_rows}


def _last_price(client: Client, code: str, day: date) -> int | None:
    begin = clock.day_start(day)
    sql = "SELECT argMax(close, (time, saved)) FROM candles_minute WHERE code = {code:String} AND time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) HAVING count() > 0"
    rows = client.query(sql, parameters={"code": code, "a": begin, "b": begin + 86_400}).result_rows
    return int(rows[0][0]) if rows else None


def _last_unsaved_day(client: Client, day: date) -> date | None:
    """day 앞에서 1분봉 저장이 끝나지 않은 마지막 거래일."""
    first = day - timedelta(days=LOOK_BACK_DAYS)
    saved = {row[0] for row in client.query("SELECT day FROM candles_minute_days FINAL WHERE day >= {a:Date} AND day < {b:Date}", parameters={"a": first, "b": day}).result_rows}
    return max((each for each in market_calendar.trading_days(first, day - timedelta(days=1)) if each not in saved), default=None)
