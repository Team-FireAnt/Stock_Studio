"""서버에 쌓인 체결 기록으로 분봉을 만든다. 데이터베이스는 읽기만 한다.

실행: python candles.py --day 2026-12-24 --minutes 1 --codes 000660 042700
한 줄에 분봉 하나씩 JSON으로 나온다. 모양은 samples/fake-candles.jsonl과 같다.
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import date

ALLOWED_MINUTES = (1, 5, 15, 30)

# KRX와 NXT의 체결을 합쳐 봉 하나로 만든다.
# - 순서는 cum_volume(그날 누적 거래량)으로 정한다. ts는 초까지만 있어 같은 초의 앞뒤를 모른다.
# - 거래량도 cum_volume의 차이로 구한다. 실시간으로 못 받은 체결까지 들어 있기 때문이다.
# - prev_close는 그 전에 저장된 마지막 날의 KRX 정규장 종가다. 저장된 날이 없으면 null이다.
#   15:30 종가 거래는 몇 초 늦게 찍힐 수 있어 15:40 전까지 본다.
# - 끝나지 않은 봉은 뺀다. 체결이 1~2초 늦게 들어오므로 끝나고 5초를 더 기다린다.
CANDLE_QUERY = """
WITH
    toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') AS day_start,
    bars AS (
        SELECT
            symbol,
            toStartOfInterval(ts, toIntervalMinute({minutes:UInt32}), 'Asia/Seoul') AS bar_open,
            argMin(price, cum_volume) AS open,
            max(price) AS high,
            min(price) AS low,
            argMax(price, cum_volume) AS close,
            max(cum_volume) AS bar_cum_volume
        FROM ticks_trade
        WHERE symbol IN {codes:Array(String)}
          AND ts >= day_start AND ts < day_start + INTERVAL 1 DAY
          AND cum_volume > 0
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
    regular_closes AS (
        SELECT
            symbol,
            toDate(ts, 'Asia/Seoul') AS trade_day,
            argMax(price, cum_volume) AS regular_close
        FROM ticks_trade
        WHERE symbol IN {codes:Array(String)}
          AND ts >= day_start - INTERVAL 14 DAY AND ts < day_start
          AND venue = 'KRX' AND cum_volume > 0
          AND formatDateTime(ts, '%H:%i', 'Asia/Seoul') >= '09:00'
          AND formatDateTime(ts, '%H:%i', 'Asia/Seoul') < '15:40'
        GROUP BY symbol, trade_day
    ),
    prev_closes AS (
        SELECT symbol, argMax(regular_close, trade_day) AS last_close
        FROM regular_closes
        GROUP BY symbol
    )
SELECT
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
    p.last_close AS prev_close
FROM bars_with_volume AS b
LEFT JOIN prev_closes AS p ON p.symbol = b.symbol
WHERE b.bar_open + toIntervalMinute({minutes:UInt32}) + INTERVAL 5 SECOND <= now()
ORDER BY b.bar_open, b.symbol
SETTINGS join_use_nulls = 1, output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""


def read_candles(day: date, minutes: int, codes: list[str]) -> Iterator[dict]:
    """시간순, 같은 시각이면 종목코드순으로 준다. 거래가 없던 시간은 봉이 없다."""
    if minutes not in ALLOWED_MINUTES:
        raise ValueError(f"minutes: expected one of {ALLOWED_MINUTES} but got {minutes}")
    for code in codes:
        if not re.fullmatch(r"[0-9A-Z]{6}", code):
            raise ValueError(f"code: expected 6 characters but got {code!r}")

    parameters = urllib.parse.urlencode({
        "database": "stock",
        "param_day": day.isoformat(),
        "param_minutes": minutes,
        "param_codes": "[" + ",".join(f"'{code}'" for code in codes) + "]",
        "wait_end_of_query": 1,  # 중간에 실패하면 반쪽 결과 대신 오류를 받는다
    })
    request = urllib.request.Request(
        f"{os.environ.get('CLICKHOUSE_URL', 'http://clickhouse:8123')}/?{parameters}",
        data=CANDLE_QUERY.encode("utf-8"),
        headers={
            "X-ClickHouse-User": os.environ["CLICKHOUSE_USER"],
            "X-ClickHouse-Key": os.environ["CLICKHOUSE_PASSWORD"],
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        for line in response:
            yield json.loads(line)


def main() -> None:
    parser = argparse.ArgumentParser(description="체결 기록으로 분봉을 만든다.")
    parser.add_argument("--day", type=date.fromisoformat, required=True, help="예: 2026-12-24")
    parser.add_argument("--minutes", type=int, choices=ALLOWED_MINUTES, default=1)
    parser.add_argument("--codes", nargs="+", required=True, help="예: 000660 042700")
    arguments = parser.parse_args()

    count = 0
    for candle in read_candles(arguments.day, arguments.minutes, arguments.codes):
        print(json.dumps(candle, ensure_ascii=False))
        count += 1
    print(f"분봉 {count}개를 만들었어요.", file=sys.stderr)


if __name__ == "__main__":
    main()
