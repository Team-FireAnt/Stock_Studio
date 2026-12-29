"""LS증권에서 받아 둔 1분봉(ls_candles_minute)을 백테스트에 쓸 TSV로 읽는다. 데이터베이스는 읽기만 한다.

1년치를 모두 들고 있으면 메모리가 모자라므로, 한 달씩 읽어 넘긴다.
체결로 만든 봉과 조금 다르다: 정각에 온 체결이 앞 봉에 들어가고, 거래대금은 백만 원 단위까지만 정확하다.
"""

from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from itertools import chain, groupby

from candles import TSV_COLUMNS, query, query_text, to_tsv_row

SEOUL = timezone(timedelta(hours=9))
FIRST_STORED_DAY = date(2026, 1, 2)
LAST_STORED_DAY = date(2026, 12, 24)
DAYS_AT_ONCE = 31
LEADER_COLUMNS = ("leader.ticker", "leader.close", "leader.prev_day_close")

# LS는 봉이 끝난 시각을 적으므로 1분을 빼서 시작한 시각으로 바꾼다. 15:30에 적힌 봉만은 15:30 종가 거래라서 그대로 둔다.
# 거래대금은 LS가 백만 원 단위로 줄 때가 있어, 가격 x 거래량보다 훨씬 작으면 원으로 바꾼다.
LS_MINUTES = """
        SELECT
            symbol,
            if(formatDateTime(ts, '%H:%i', 'Asia/Seoul') = '15:30', ts, ts - INTERVAL 1 MINUTE) AS opened,
            toDate(ts, 'Asia/Seoul') AS day,
            open, high, low, close, volume,
            if(value * 2 < close * volume, value * 1000000, value) AS won
        FROM ls_candles_minute FINAL
        WHERE symbol IN {codes:Array(String)} AND volume > 0"""

# 전날 종가는 앞 거래일의 정규장 종가다. 긴 연휴 뒤에도 찾을 수 있게 20일 앞부터 읽는다.
# 칸의 순서는 TSV_COLUMNS와 같다. 전날 종가를 모르면 빈 칸이고, VM은 빈 칸을 값없음으로 읽는다.
ROWS_QUERY = f"""
WITH
    minutes AS ({LS_MINUTES}
          AND ts >= toDateTime({{since:Int64}}) - INTERVAL 20 DAY AND ts < toDateTime({{until:Int64}})
    ),
    prev_closes AS (
        SELECT symbol, day, lagInFrame(toNullable(regular_close)) OVER (
            PARTITION BY symbol ORDER BY day ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS prev_close
        FROM (
            SELECT symbol, day, argMax(close, opened) AS regular_close
            FROM minutes
            WHERE formatDateTime(opened, '%H:%i', 'Asia/Seoul') BETWEEN '09:00' AND '15:30'
            GROUP BY symbol, day
        )
    )
SELECT
    toUnixTimestamp(bar_open), toUnixTimestamp(bar_open) + 60 * {{minutes:UInt32}},
    b.open, b.high, b.low, b.close, b.volume, b.won, ifNull(toString(p.prev_close), ''), b.symbol
FROM (
    SELECT
        symbol, day,
        toStartOfInterval(opened, toIntervalMinute({{minutes:UInt32}}), 'Asia/Seoul') AS bar_open,
        argMin(minutes.open, opened) AS open,
        max(minutes.high) AS high,
        min(minutes.low) AS low,
        argMax(minutes.close, opened) AS close,
        sum(minutes.volume) AS volume,
        sum(minutes.won) AS won
    FROM minutes
    WHERE opened >= toDateTime({{since:Int64}})
    GROUP BY symbol, day, bar_open
) AS b
LEFT JOIN prev_closes AS p ON p.symbol = b.symbol AND p.day = b.day
ORDER BY bar_open, indexOf({{codes:Array(String)}}, b.symbol)
SETTINGS join_use_nulls = 1
FORMAT TSV
"""

# 일봉은 액면분할이 반영된 가격이고 1분봉은 그대로다. 둘의 비율이 기간의 처음과 끝에서 다르면 그 사이에 주식 수가 바뀌었다.
SPLIT_QUERY = f"""
SELECT m.symbol AS code
FROM (
    SELECT symbol, day, argMax(close, opened) AS last_close
    FROM ({LS_MINUTES}
          AND ts >= toDateTime({{since:Int64}}) AND ts < toDateTime({{until:Int64}})
    )
    GROUP BY symbol, day
) AS m
INNER JOIN (
    SELECT symbol, day, close FROM ls_candles_daily FINAL WHERE symbol IN {{codes:Array(String)}} AND close > 0
) AS d ON d.symbol = m.symbol AND d.day = m.day
GROUP BY code
HAVING abs(argMin(m.last_close / d.close, m.day) / argMax(m.last_close / d.close, m.day) - 1) > 0.05
ORDER BY code
FORMAT JSONEachRow
"""


def find_split_codes(first: date, last: date, codes: list[str]) -> list[str]:
    """기간 안에 액면분할처럼 주식 수가 바뀐 종목. 1분봉의 가격이 이어지지 않아 백테스트할 수 없다."""
    return [row["code"] for row in query(SPLIT_QUERY, codes, **_to_range(first, last))]


def read_rows(first: date, last: date, minutes: int, codes: list[str], leader: str | None, later: Iterable[dict],
              found: set[str]) -> Iterator[str]:
    """VM에 넣을 TSV를 머리글부터 준다. 여러 줄을 한꺼번에 줄 때도 있다. 같은 시각에는 codes에 적힌 순서다.

    later는 저장된 봉이 끝난 뒤의 봉이고, 저장된 봉 뒤에 이어 붙인다. found에는 봉이 있던 종목을 넣는다.
    """
    wanted = list(dict.fromkeys(code for code in (*codes, leader) if code))
    turns = {code: turn for turn, code in enumerate(wanted)}
    later = sorted(later, key=lambda candle: (candle["bar_close_time"], turns[candle["code"]]))
    months = _read_stored_months(first, min(last, LAST_STORED_DAY), minutes, wanted)
    yield "\t".join([*TSV_COLUMNS, *(LEADER_COLUMNS if leader else ())])
    if leader is None:  # 붙일 열이 없으면 나누지 않고 한 달을 그대로 넘기는 쪽이 훨씬 빠르다
        for text in chain(months, map(to_tsv_row, later)):
            found.update(row[-6:] for row in text.split("\n"))  # 줄의 끝은 종목 코드 여섯 자리다
            yield text
        return
    rows = chain((row for text in months for row in text.split("\n")), map(to_tsv_row, later))
    targets = set(codes)
    leader_values = ["", ""]  # 그때까지 끝난 마지막 봉의 종가와 전날 종가
    for _, group in groupby((row.split("\t") for row in rows), key=lambda row: row[1]):
        same_time = list(group)
        for row in same_time:
            if row[9] == leader:
                leader_values = [row[5], row[8]]
        for row in same_time:
            if row[9] in targets:
                found.add(row[9])
                yield "\t".join([*row, leader, *leader_values])


def _read_stored_months(first: date, last: date, minutes: int, codes: list[str]) -> Iterator[str]:
    """한 달의 TSV를 하나씩 준다. 받은 쪽이 한 달을 쓰는 동안 다음 달을 미리 읽는다. 봉이 없는 달은 뺀다."""
    def read(start: date) -> str:
        until = min(start + timedelta(days=DAYS_AT_ONCE - 1), last)
        return query_text(ROWS_QUERY, codes, param_minutes=minutes, **_to_range(start, until)).rstrip("\n")

    starts = [first + timedelta(days=days) for days in range(0, (last - first).days + 1, DAYS_AT_ONCE)]
    with ThreadPoolExecutor(1) as reader:
        reading = None
        for start in (*starts, None):
            ready, reading = reading, reader.submit(read, start) if start else None
            if ready and (text := ready.result()):
                yield text


def _to_range(first: date, last: date) -> dict[str, int]:
    since, until = (int(datetime.combine(day, time(), SEOUL).timestamp()) for day in (first, last + timedelta(days=1)))
    return {"param_since": since, "param_until": until}
