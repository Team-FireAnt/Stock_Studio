#!/bin/sh
# ClickHouse에서 가격을 data/prices/ 폴더로 꺼낸다. 읽기만 한다.
# 실행: sh price_reaction/export_prices.sh
# index_daily.tsv와 krx_daily.tsv는 LS증권에서 따로 받아 둔 것이다 (#121).
set -eu
cd "$(dirname "$0")/.."
mkdir -p data/prices

# 수집기가 같은 DB를 쓰고 있어서 메모리를 적게 쓴다.
run_sql() {
    sudo docker exec -i stock-clickhouse sh -c \
        'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --max_threads 1 --max_memory_usage 500000000'
}

query() {
    run_sql > "data/prices/$1.tmp"
    mv "data/prices/$1.tmp" "data/prices/$1"
    wc -l "data/prices/$1"
}

query markets.tsv <<'SQL'
SELECT code, toString(market) FROM stock.stocks FINAL ORDER BY code
SQL

# 지수가 2015년부터 있어서 그 앞의 일봉은 쓰지 않는다.
query daily.tsv <<'SQL'
SELECT toString(symbol) AS code, toYYYYMMDD(day), close, volume, value
FROM stock.ls_candles_daily FINAL
WHERE day >= '2015-01-01'
ORDER BY code, day
SQL

# ts는 봉이 끝난 시각이다. 같은 봉을 다시 받았으면 나중에 받은 것을 쓴다.
# 봉이 3억 개라 종목코드 첫 글자마다 나눠서 묻는다. 표가 종목 순서로 정렬돼
# 있어서 한 종목씩 차례로 세면(in_order) 메모리를 거의 쓰지 않는다.
rm -f data/prices/minute_close.tsv.tmp
for first in 0 1 2 3 4 5 6 7 8 9; do
    run_sql >> data/prices/minute_close.tsv.tmp <<SQL
SELECT toString(symbol) AS code, toYYYYMMDD(ts) AS day,
       argMaxIf(close, (ts, fetched),
                toHour(ts) * 100 + toMinute(ts)
                    -- 수능일에는 장이 한 시간 늦게 끝난다.
                    <= if(toDate(ts) = '2026-11-19', 1630, 1530)) AS regular_close,
       argMax(close, (ts, fetched)) AS last_close
FROM stock.ls_candles_minute
WHERE startsWith(symbol, '$first') AND close > 0
GROUP BY symbol, day
HAVING regular_close > 0
ORDER BY symbol, day
SETTINGS optimize_aggregation_in_order = 1
SQL
done
mv data/prices/minute_close.tsv.tmp data/prices/minute_close.tsv
wc -l data/prices/minute_close.tsv

# 공시가 나온 시각(disclosure_times.tsv)은 KIND에서 따로 받아 둔 것이다 (#133).
query contracts.tsv <<'SQL'
SELECT rcept_no, ifNull(toString(sales_ratio), ''),
       ifNull(toString(start_dt), ''), ifNull(toString(end_dt), '')
FROM stock.dart_supply_contracts FINAL
WHERE kind = 'signed'
ORDER BY rcept_no
SQL
