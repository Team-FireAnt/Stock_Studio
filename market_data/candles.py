"""서버에 쌓인 체결 기록으로 분봉을 만든다. 데이터베이스는 읽기만 한다.

실행: python candles.py --day 2026-12-24 --minutes 1 --codes 000660 042700
한 줄에 분봉 하나씩 JSON으로 나온다. 모양은 samples/20261224-candles.jsonl과 같다.
--format tsv를 붙이면 Alchemy VM이 읽는 TSV로 나온다. 모양은 samples/20261224-000660.tsv와 같다.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from http.client import HTTPResponse

ALLOWED_MINUTES = (1, 5, 15, 30, 60)
TSV_COLUMNS = ("bar_open_time", "bar_close_time", "open", "high", "low", "close", "volume",
               "traded_value", "prev_day_close", "stock.ticker")

# 실시간으로 체결을 모으기 시작한 날. 그 전날까지의 체결은 LS에서 나중에 받아 ticks_trade_history에 따로 있다.
FIRST_REALTIME_DAY = "2026-12-24"

# {day} 앞의 전일 종가. CANDLE_QUERY와 history.py의 종목 정보가 함께 쓴다. 앞에 day_start가 있어야 한다.
# 그 전에 저장된 마지막 날의 KRX 정규장 종가다.
# 15:30 종가 거래는 몇 초 늦게 찍힐 수 있어 15:40 전까지 본다.
# 저장된 날이 없으면 LS가 체결마다 주는 전일 대비(change)로 거꾸로 구한다. 그것도 없으면 null이다.
# 이때 읽는 원본(raw)은 커서 오래 걸리므로 저장된 날이 없는 종목만 읽는다.
PREV_CLOSES = """    regular_closes AS (
        SELECT
            symbol,
            toDate(ts, 'Asia/Seoul') AS trade_day,
            argMax(price, cum_volume) AS regular_close
        FROM ticks_trade
        WHERE symbol IN {codes:Array(String)}
          AND ts >= day_start - INTERVAL 14 DAY AND ts < day_start
          AND toDate(ts, 'Asia/Seoul') >= toDate({first_realtime_day:String})
          AND venue = 'KRX' AND cum_volume > 0
          AND formatDateTime(ts, '%H:%i', 'Asia/Seoul') >= '09:00'
          AND formatDateTime(ts, '%H:%i', 'Asia/Seoul') < '15:40'
        GROUP BY symbol, trade_day
        UNION ALL
        SELECT symbol, day AS trade_day, argMax(price, seq) AS regular_close
        FROM ticks_trade_history
        WHERE symbol IN {codes:Array(String)}
          AND day >= toDate({day:String}) - 14 AND day < toDate({day:String})
          AND day < toDate({first_realtime_day:String})
          AND venue = 'KRX'
          AND formatDateTime(ts, '%H:%i', 'Asia/Seoul') >= '09:00'
          AND formatDateTime(ts, '%H:%i', 'Asia/Seoul') < '15:40'
        GROUP BY symbol, trade_day
    ),
    prev_closes AS (
        SELECT symbol, argMax(regular_close, trade_day) AS last_close
        FROM regular_closes
        GROUP BY symbol
    ),
    prev_closes_from_change AS (
        SELECT symbol, topK(1)(toInt64(price) - direction * abs(assumeNotNull(change)))[1] AS last_close
        FROM (
            SELECT
                symbol,
                price,
                toInt64OrNull(JSONExtractString(raw, 'body', 'change')) AS change,
                transform(JSONExtractString(raw, 'body', 'sign'),
                          ['1', '2', '3', '4', '5'], [1, 1, 0, -1, -1], 9) AS direction
            FROM ticks_trade
            WHERE symbol IN {codes:Array(String)}
              AND symbol NOT IN (SELECT symbol FROM prev_closes)
              AND ts >= day_start AND ts < day_start + INTERVAL 1 DAY
        )
        WHERE change IS NOT NULL AND direction != 9
        GROUP BY symbol
    )
"""

# KRX와 NXT의 체결을 합쳐 봉 하나로 만든다.
# - 순서는 cum_volume(그날 누적 거래량)으로 정한다. ts는 초까지만 있어 같은 초의 앞뒤를 모른다.
# - 거래량도 cum_volume의 차이로 구한다. 실시간으로 못 받은 체결까지 들어 있기 때문이다.
# - 거래대금은 체결가 x 체결 수량의 합이다. 못 받은 체결이 있으면 그 수량은 봉의 평균 체결가로 계산한다.
# - 과거 체결(ticks_trade_history)에는 누적 거래량이 없어 체결 수량을 차례로 더해서 만든다.
#   거래소 안의 순서(seq)는 정확하지만, 같은 초에 KRX와 NXT 중 어느 쪽이 먼저인지는 기록이 없다.
#   그래서 각 거래소의 체결이 그 1초 안에 고르게 퍼져 있다고 보고 섞는다.
#   시가와 종가만 이 추정의 영향을 받을 수 있고, 고가, 저가, 거래량, 거래대금은 순서와 상관없다.
# - 끝나지 않은 봉은 뺀다. 체결이 1~2초 늦게 들어오므로 끝나고 5초를 더 기다린다.
CANDLE_QUERY = """
WITH
    toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') AS day_start,
    toDate({day:String}) < toDate({first_realtime_day:String}) AS is_history,
    trades AS (
        SELECT symbol, ts, price, volume, cum_volume
        FROM ticks_trade
        WHERE symbol IN {codes:Array(String)}
          AND ts >= day_start AND ts < day_start + INTERVAL 1 DAY
          AND cum_volume > 0 AND NOT is_history
        UNION ALL
        SELECT
            symbol, ts, price, volume,
            sum(volume) OVER (
                PARTITION BY symbol ORDER BY ts, place_in_second, venue, seq
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS cum_volume
        FROM (
            SELECT
                symbol, venue, seq, ts, price, volume,
                (row_number() OVER (PARTITION BY symbol, venue, ts ORDER BY seq) - 0.5)
                    / count() OVER (PARTITION BY symbol, venue, ts) AS place_in_second
            FROM ticks_trade_history
            WHERE symbol IN {codes:Array(String)} AND day = toDate({day:String}) AND is_history
        )
    ),
    bars AS (
        SELECT
            symbol,
            toStartOfInterval(ts, toIntervalMinute({minutes:UInt32}), 'Asia/Seoul') AS bar_open,
            argMin(price, cum_volume) AS open,
            max(price) AS high,
            min(price) AS low,
            argMax(price, cum_volume) AS close,
            sum(volume) AS received_volume,
            sum(toUInt64(price) * volume) AS received_value,
            max(cum_volume) AS bar_cum_volume
        FROM trades
        GROUP BY symbol, bar_open
    ),
    bars_with_volume AS (
        SELECT
            *,
            max(bar_cum_volume) OVER (
                PARTITION BY symbol ORDER BY bar_open
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS total_now,
            max(bar_cum_volume) OVER (
                PARTITION BY symbol ORDER BY bar_open
                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
            ) AS total_before
        FROM bars
    ),
""" + PREV_CLOSES + """SELECT
    b.symbol AS code,
    formatDateTime(b.bar_open, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time,
    formatDateTime(b.bar_open + toIntervalMinute({minutes:UInt32}), '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS bar_close_time,
    multiIf(
        formatDateTime(b.bar_open, '%H:%i', 'Asia/Seoul') < '09:00', 'pre',
        formatDateTime(b.bar_open, '%H:%i', 'Asia/Seoul') < '15:40', 'regular',
        'after'
    ) AS session,
    b.open AS open,
    b.high AS high,
    b.low AS low,
    b.close AS close,
    b.total_now - b.total_before AS volume,
    if(b.received_volume = 0 OR b.received_volume = b.total_now - b.total_before, toInt64(b.received_value),
       toInt64(intDiv(toInt128(b.received_value) * (b.total_now - b.total_before), b.received_volume))) AS traded_value,
    coalesce(p.last_close, c.last_close) AS prev_close
FROM bars_with_volume AS b
LEFT JOIN prev_closes AS p ON p.symbol = b.symbol
LEFT JOIN prev_closes_from_change AS c ON c.symbol = b.symbol
WHERE b.bar_open + toIntervalMinute({minutes:UInt32}) + INTERVAL 5 SECOND <= now()
ORDER BY b.bar_open, b.symbol
SETTINGS join_use_nulls = 1, output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""

# 방금 만들어진 1분봉. 자주 읽어도 가볍게, since부터 until 앞까지의 체결만 읽고 전날 종가는 주지 않는다.
# 못 받은 체결까지 세려고 거래량은 여기서도 cum_volume의 차이로 구한다.
# total_before는 since 앞까지의 누적 거래량이다. 이것을 빼야 봉 사이에 못 받은 체결까지 들어가 CANDLE_QUERY와 값이 같다.
# 누적 거래량은 total_from부터 찾는다. 찾지 못하면(0) 봉 안의 체결만으로 구한다.
RECENT_QUERY = """
WITH totals AS (
    SELECT symbol, max(cum_volume) AS total_before
    FROM ticks_trade
    WHERE symbol IN {codes:Array(String)}
      AND ts >= toDateTime({total_from:Int64}) AND ts < toDateTime({since:Int64})
    GROUP BY symbol
)
SELECT
    symbol AS code,
    formatDateTime(bar_open, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time,
    formatDateTime(bar_open + INTERVAL 1 MINUTE, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS bar_close_time,
    multiIf(
        formatDateTime(bar_open, '%H:%i', 'Asia/Seoul') < '09:00', 'pre',
        formatDateTime(bar_open, '%H:%i', 'Asia/Seoul') < '15:40', 'regular',
        'after'
    ) AS session,
    open, high, low, close, volume,
    if(received_volume = 0 OR received_volume = volume, toInt64(received_value),
       toInt64(intDiv(toInt128(received_value) * volume, received_volume))) AS traded_value
FROM (
    SELECT
        symbol,
        toStartOfInterval(ts, INTERVAL 1 MINUTE, 'Asia/Seoul') AS bar_open,
        argMin(price, cum_volume) AS open,
        max(price) AS high,
        min(price) AS low,
        argMax(price, cum_volume) AS close,
        if(any(total_before) = 0,
           max(cum_volume) - min(cum_volume) + argMin(ticks_trade.volume, cum_volume),
           greatest(max(cum_volume), any(total_before)) - any(total_before)) AS volume,
        sum(ticks_trade.volume) AS received_volume,
        sum(toUInt64(price) * ticks_trade.volume) AS received_value
    FROM ticks_trade
    LEFT JOIN totals USING (symbol)
    WHERE symbol IN {codes:Array(String)}
      AND ts >= toDateTime({since:Int64}) AND ts < toDateTime({until:Int64}) AND cum_volume > 0
    GROUP BY symbol, bar_open
)
ORDER BY bar_open, symbol
SETTINGS output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""


def read_candles(day: date, minutes: int, codes: list[str]) -> Iterator[dict]:
    """시간순, 같은 시각이면 종목코드순으로 준다. 거래가 없던 시간은 봉이 없다."""
    if minutes not in ALLOWED_MINUTES:
        raise ValueError(f"minutes: expected one of {ALLOWED_MINUTES} but got {minutes}")
    return query(CANDLE_QUERY, codes, param_day=day.isoformat(), param_first_realtime_day=FIRST_REALTIME_DAY,
                 param_minutes=minutes)


def read_forming_candles(since: datetime, codes: list[str]) -> Iterator[dict]:
    """since부터 지금까지 온 체결로 만든 1분봉. 아직 끝나지 않은 봉도 준다."""
    return read_recent_candles(since, since + timedelta(days=1), since, codes)


def read_finished_candles(opened: datetime, codes: list[str]) -> Iterator[dict]:
    """opened에 시작해 막 끝난 1분봉 하나씩. 그날 첫 봉이 아니면 전날 종가만 빼고 read_candles와 값이 같다."""
    midnight = opened.replace(hour=0, minute=0, second=0, microsecond=0)
    return read_recent_candles(opened, opened + timedelta(minutes=1), midnight, codes)


def read_recent_candles(since: datetime, until: datetime, total_from: datetime, codes: list[str]) -> Iterator[dict]:
    return query(RECENT_QUERY, codes, param_since=int(since.timestamp()), param_until=int(until.timestamp()),
                 param_total_from=int(total_from.timestamp()))


def query(sql: str, codes: list[str], **parameters: str | int) -> Iterator[dict]:
    return map(json.loads, query_lines(sql, codes, **parameters))


def query_lines(sql: str, codes: list[str], **parameters: str | int) -> Iterator[bytes]:
    with _open_query(sql, codes, parameters) as response:
        yield from response


def query_text(sql: str, codes: list[str], **parameters: str | int) -> str:
    """결과를 한 번에 읽는다. 줄이 수십만 개면 한 줄씩 읽는 것보다 훨씬 빠르다."""
    with _open_query(sql, codes, parameters) as response:
        return response.read().decode()


@contextmanager
def _open_query(sql: str, codes: list[str], parameters: dict[str, str | int]) -> Iterator[HTTPResponse]:
    for code in codes:
        if not re.fullmatch(r"[0-9A-Z]{6}", code):
            raise ValueError(f"code: expected 6 characters but got {code!r}")

    query_string = urllib.parse.urlencode({
        "database": "stock",
        "param_codes": "[" + ",".join(f"'{code}'" for code in codes) + "]",
        "wait_end_of_query": 1,  # 중간에 실패하면 반쪽 결과 대신 오류를 받는다
    } | parameters)
    request = urllib.request.Request(
        f"{os.environ.get('CLICKHOUSE_URL', 'http://clickhouse:8123')}/?{query_string}",
        data=sql.encode("utf-8"),
        headers={
            "X-ClickHouse-User": os.environ["CLICKHOUSE_USER"],
            "X-ClickHouse-Key": os.environ["CLICKHOUSE_PASSWORD"],
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            yield response
    except urllib.error.HTTPError as error:  # ClickHouse는 실패한 이유를 응답 본문에 적어 준다
        raise RuntimeError(f"ClickHouse 조회 실패: {error.read().decode('utf-8', 'replace').strip()}") from error


def to_tsv_row(candle: dict) -> str:
    """시각은 Unix 초로 바꾼다. 전날 종가를 모르면 빈 칸이고, VM은 빈 칸을 값없음으로 읽는다."""
    opened, closed = (int(datetime.fromisoformat(candle[key]).timestamp()) for key in ("time", "bar_close_time"))
    values = [opened, closed, candle["open"], candle["high"], candle["low"], candle["close"], candle["volume"],
              candle["traded_value"], candle["prev_close"], candle["code"]]
    return "\t".join("" if value is None else str(value) for value in values)


def main() -> None:
    parser = argparse.ArgumentParser(description="체결 기록으로 분봉을 만든다.")
    parser.add_argument("--day", type=date.fromisoformat, required=True, help="예: 2026-12-24")
    parser.add_argument("--minutes", type=int, choices=ALLOWED_MINUTES, default=1)
    parser.add_argument("--codes", nargs="+", required=True, help="예: 000660 042700")
    parser.add_argument("--format", choices=("json", "tsv"), default="json", help="화면은 json, Alchemy VM은 tsv")
    arguments = parser.parse_args()
    is_tsv = arguments.format == "tsv"
    if is_tsv and len(arguments.codes) != 1:
        parser.error("tsv는 파일 하나에 종목 하나만 넣을 수 있어요.")

    count = 0
    if is_tsv:
        print("\t".join(TSV_COLUMNS))
    for candle in read_candles(arguments.day, arguments.minutes, arguments.codes):
        print(to_tsv_row(candle) if is_tsv else json.dumps(candle, ensure_ascii=False))
        count += 1
    print(f"분봉 {count}개를 만들었어요.", file=sys.stderr)


if __name__ == "__main__":
    main()
