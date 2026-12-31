"""끝난 날의 1분봉을 우리 체결로 만들어 candles_minute 표에 저장한다(이슈 #120). 빠진 체결을 다 채운 뒤에 돌린다.

실행: python save_candles.py --day 2026-12-28
표에 쓸 수 있는 데이터베이스 계정이 필요하다. 시세 서버의 계정은 읽기만 해서 쓸 수 없다.
같은 날을 다시 돌리면 새 값으로 바뀐다. 다 저장하고 거래량까지 맞은 날만 candles_minute_days에 적는다.
12월 24일까지는 LS증권에서 받아 둔 ls_candles_minute이 있어서 만들지 않는다.
"""

import argparse
import sys
from datetime import date, datetime, timedelta, timezone

from candles import CANDLE_QUERY, FIRST_REALTIME_DAY, query, query_lines

FIRST_DAY = date(2026, 12, 25)
CODES_AT_ONCE = 100  # 한꺼번에 만들면 데이터베이스의 메모리를 많이 써서 수집기의 저장이 밀릴 수 있다

CREATE_TABLES = ("""
CREATE TABLE IF NOT EXISTS candles_minute (
    code LowCardinality(String), time DateTime('Asia/Seoul'), bar_close_time DateTime('Asia/Seoul'),
    session LowCardinality(String), open Int64, high Int64, low Int64, close Int64, volume Int64, traded_value Int64,
    prev_close Nullable(Int64), saved DateTime('Asia/Seoul') DEFAULT now()
) ENGINE = ReplacingMergeTree(saved) ORDER BY (code, time)
""", """
CREATE TABLE IF NOT EXISTS candles_minute_days (day Date, bars UInt64, saved DateTime('Asia/Seoul') DEFAULT now())
ENGINE = ReplacingMergeTree(saved) ORDER BY day
""")

DAY = "ts >= toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') AND ts < toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') + INTERVAL 1 DAY"
CODES_QUERY = f"SELECT DISTINCT symbol AS code FROM ticks_trade WHERE {DAY} AND cum_volume > 0 ORDER BY code FORMAT JSONEachRow"

COLUMNS = "code, time, bar_close_time, session, open, high, low, close, volume, traded_value, prev_close"
SAVE_QUERY = f"""
INSERT INTO candles_minute ({COLUMNS})
SELECT {COLUMNS.replace("bar_close_time", "parseDateTimeBestEffort(bar_close_time)").replace(" time,", " parseDateTimeBestEffort(time),")}
FROM ({CANDLE_QUERY.partition("SETTINGS join_use_nulls")[0]})
SETTINGS join_use_nulls = 1
"""

# 봉의 거래량을 모두 더하면 그날의 누적 거래량이어야 한다
CHECK_QUERY = f"""
SELECT t.symbol AS code
FROM (SELECT symbol, max(cum_volume) AS total FROM ticks_trade WHERE {DAY} GROUP BY symbol HAVING total > 0) AS t
LEFT JOIN (
    SELECT code, sum(volume) AS total FROM candles_minute FINAL
    WHERE toDate(time, 'Asia/Seoul') = toDate({{day:String}}) GROUP BY code
) AS c ON c.code = t.symbol
WHERE c.total != t.total
ORDER BY code
FORMAT JSONEachRow
"""
FINISH_QUERY = """
INSERT INTO candles_minute_days (day, bars)
SELECT toDate({day:String}), count() FROM candles_minute FINAL WHERE toDate(time, 'Asia/Seoul') = toDate({day:String})
"""


def save_day(day: date) -> int:
    """저장한 종목 수를 준다. 0이면 장이 쉰 날이다."""
    if not FIRST_DAY <= day < datetime.now(timezone(timedelta(hours=9))).date() and not _is_finished_today(day):
        raise ValueError(f"day: {FIRST_DAY}부터 끝난 날까지 저장할 수 있습니다: {day}")
    for sql in CREATE_TABLES:
        _execute(sql, [])
    named = {"param_day": day.isoformat()}
    codes = [row["code"] for row in query(CODES_QUERY, [], **named)]
    for start in range(0, len(codes), CODES_AT_ONCE):
        _execute(SAVE_QUERY, codes[start:start + CODES_AT_ONCE], param_minutes=1,
                 param_first_realtime_day=FIRST_REALTIME_DAY, **named)
    if codes:
        if wrong := [row["code"] for row in query(CHECK_QUERY, [], **named)]:
            raise RuntimeError(f"거래량이 체결과 다른 종목이 {len(wrong)}개라 끝난 날로 적지 않았습니다: {wrong[:10]}")
        _execute(FINISH_QUERY, [], **named)
    return len(codes)


def _is_finished_today(day: date) -> bool:
    now = datetime.now(timezone(timedelta(hours=9)))
    return day == now.date() and now.hour >= 20


def _execute(sql: str, codes: list[str], **parameters: str | int) -> None:
    for _ in query_lines(sql, codes, **parameters):
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="끝난 날의 1분봉을 저장한다.")
    parser.add_argument("--day", type=date.fromisoformat, required=True, help="예: 2026-12-28")
    day = parser.parse_args().day
    began = datetime.now()
    count = save_day(day)
    print(f"{day}: {count}종목을 저장했어요. {(datetime.now() - began).seconds}초 걸렸어요." if count else f"{day}: 체결이 없는 날이에요.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError) as error:
        sys.exit(f"저장하지 못했어요: {error}")
