"""수집기의 ClickHouse 를 흉내 낸 DB 에 지어낸 체결을 넣는다. 테스트만 쓴다.

행을 고정 길이 바이너리(RowBinary)로 보내고 종목코드·거래소 이름·원본 메시지는 ClickHouse 안에서 채운다.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

import clickhouse_connect
import numpy as np

from app.market import rules
from app.market.universe import Stock

SCHEMA = Path(__file__).with_name("schema.sql")
HOST, PORT, USER, PASSWORD = "127.0.0.1", 18124, "demo", "demo"  # tests/docker-compose.yml 의 컨테이너


def connect(name: str):
    """쓰기용 접속. DB 가 없으면 만든다. 다른 DB 를 건드리지 않게 이름을 확인한다."""
    if not name.startswith("stock_test_"):
        raise ValueError(f"테스트는 stock_test_ 로 시작하는 DB 에만 쓴다: {name}")
    client = clickhouse_connect.get_client(host=HOST, port=PORT, username=USER, password=PASSWORD, autogenerate_session_id=False)
    client.command(f"CREATE DATABASE IF NOT EXISTS {name}")
    client.database = name
    return client


def prepare(client) -> None:
    """있던 것을 버리고 빈 표로 시작한다."""
    client.command(f"DROP DATABASE {client.database} SYNC", use_database=False)
    client.command(f"CREATE DATABASE {client.database}", use_database=False)
    apply_schema(client)


def apply_schema(client) -> None:
    """수집기의 schema.sql 을 그대로 적용한다."""
    sql = SCHEMA.read_text(encoding="utf-8").replace("{db}", client.database)
    body = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    for statement in body.split(";"):
        if statement.strip():
            client.command(statement)


_INPUT = "sid UInt16, t Int64, r Int64, v UInt8, p UInt32, q UInt32, s UInt8, c UInt64, base UInt32, flag UInt8"
_DELTA = "toInt64(p) - toInt64(base)"
# 수집기가 저장하는 원본(LS US3 메시지)과 같은 모양. 값은 모두 글자로 온다.
_RAW = f"""if(flag = 1, concat(
    '{{"header":{{"tr_cd":"US3","tr_key":"U', sym, '   "}},"body":{{"chetime":"', formatDateTime(ts2, '%H%i%S'),
    '","sign":"', multiIf(p > base, '2', p < base, '5', '3'), '","change":"', toString(abs({_DELTA})),
    '","drate":"', toString(round(({_DELTA}) * 100 / base, 2)), '","price":"', toString(p),
    '","cgubun":"', if(s = 1, '+', '-'), '","cvolume":"', toString(q), '","volume":"', toString(c),
    '","shcode":"', sym, '","exchname":"', if(v = 0, 'KRX', 'NXT'), '"}}}}'), '')"""


def insert_ticks(client, stocks: list[Stock], rows: np.ndarray) -> None:
    if not len(rows):
        return
    symbols = "[" + ",".join(f"'{s.symbol}'" for s in stocks) + "]"
    client.command(
        f"""INSERT INTO {client.database}.ticks_trade
            (symbol, ts, recv_ts, source, key_id, venue, price, volume, side, cum_volume, raw)
        WITH {symbols}[sid + 1] AS sym, fromUnixTimestamp64Milli(t * 1000, 'Asia/Seoul') AS ts2
        SELECT sym, ts2, fromUnixTimestamp64Micro(r, 'Asia/Seoul'), 'TEST', 'test', if(v = 0, 'KRX', 'NXT'),
               p, q, s, c, {_RAW}
        FROM input('{_INPUT}') FORMAT RowBinary""",
        data=rows.tobytes(),
    )


_TICK = "multiIf({0} < 2000, 1, {0} < 5000, 5, {0} < 20000, 10, {0} < 50000, 50, {0} < 200000, 100, {0} < 500000, 500, 1000)"


def insert_books(client, usual: Mapping[str, float], start: int, end: int, bucket: int) -> None:
    """[start, end) 의 체결에서 호가 스냅샷을 만든다. bucket 초마다 마지막 체결 기준으로 한 장. 두 거래소를 합친 호가다.

    잔량은 종목의 평소 체결 크기(usual)와 그 가격에서 정해지고 몇십 초 동안 조금씩만 달라진다. 그래서 가격이 한 칸 움직이면 남은
    줄의 잔량은 그대로 따라 움직인다.
    """
    up = _TICK.format("acc[-1]")
    down = _TICK.format("(acc[-1] - 1)")
    unit = f"9 * transform(symbol, {list(usual)}, {[float(n) for n in usual.values()]}, 1.)"
    at = "toUnixTimestamp(ts)"
    kept = f"(cityHash64(symbol, q, intDiv({at} + cityHash64(symbol, q) % 40, 40)) % 1000 / 1000)"
    now = f"(cityHash64(q, symbol, {at}) % 1000 / 1000)"
    size = f"toUInt32(greatest(1, unit * (0.25 + 1.75 * {kept}) * (0.94 + 0.12 * {now}) * {{}}))"
    client.command(
        f"""INSERT INTO {client.database}.ticks_orderbook
            (symbol, ts, recv_ts, source, key_id, venue, ask_prices, ask_volumes, bid_prices, bid_volumes,
             total_ask_volume, total_bid_volume, raw)
        SELECT symbol, ts, r + toIntervalMillisecond(30), 'TEST', 'test', 'UN',
               arrayFold((acc, i) -> arrayPushBack(acc, toUInt32(acc[-1] + {up})), range(9), [ask1]) AS asks,
               arrayMap(q -> {size.format("ask_w")}, asks) AS ask_q,
               arrayFold((acc, i) -> arrayPushBack(acc, toUInt32(acc[-1] - {down})), range(9), [bid1]) AS bids,
               arrayMap(q -> {size.format("(2 - ask_w)")}, bids) AS bid_q,
               toUInt64(arraySum(ask_q) * 1.6), toUInt64(arraySum(bid_q) * 1.6), ''
        FROM (
            SELECT symbol, max(ticks.ts) AS ts, max(recv_ts) AS r, argMax(price, (ticks.ts, cum_volume)) AS p,
                   argMax(side, (ticks.ts, cum_volume)) AS s, {unit} AS unit,
                   toUInt32(if(s = 'sell', p + {_TICK.format("p")}, p)) AS ask1,
                   toUInt32(if(s = 'sell', p, p - {_TICK.format("(p - 1)")})) AS bid1,
                   -- 몇 분에 걸쳐 천천히 바뀌는 매도·매수 잔량의 치우침
                   0.45 + 1.1 * (0.5 + 0.5 * sin(toUnixTimestamp(max(ticks.ts)) / 240 + cityHash64(symbol) % 7)) AS ask_w
            FROM {client.database}.ticks_trade AS ticks
            WHERE ticks.ts >= fromUnixTimestamp({start}) AND ticks.ts < fromUnixTimestamp({end})
            GROUP BY symbol, intDiv(toUnixTimestamp(ticks.ts), {bucket})
        )""",
        settings={"max_memory_usage": 6_000_000_000},
    )


def day_range(day: date) -> tuple[int, int]:
    start = rules.day_start(day)
    return start, start + 86_400
