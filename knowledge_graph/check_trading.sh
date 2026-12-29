#!/bin/sh
# 거래가 끊긴 회사와 다시 열린 회사를 찾아 PostgreSQL에 저장한다.
# ClickHouse는 읽기만 한다. 평일 9시 10분과 15시 40분에 돌린다.
# 실행: sh check_trading.sh (저장하지 않고 보려면 뒤에 --dry-run)
set -eu
cd "$(dirname "$0")"
mkdir -p data

query() {
    sudo docker exec -i stock-clickhouse sh -c \
        'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --max_threads 1' \
        > "data/$1.tmp"
    mv "data/$1.tmp" "data/$1"
    wc -l "data/$1"
}

# 정지 날짜는 증권사가 준 원본(raw)에만 있다. 20250324처럼 적혀 있다.
query halts.jsonl <<'SQL'
SELECT symbol, state, toDate(ts) AS noticed_on,
       toDateOrNull(JSONExtractString(raw, 'date')) AS halted_on
FROM stock.market_events
WHERE kind = 'halt'
ORDER BY symbol, ts, recv_ts
FORMAT JSONEachRow
SQL

# 멈춘 적이 있거나 폐지, 코넥스인 회사의 틱만 본다. 전체를 훑지 않는다.
codes=$(awk -F '\t' '!/^#/ && NF { printf "%s\047%s\047", sep, $1; sep = "," }' \
    trading/closed_companies.tsv)
query tick_days.jsonl <<SQL
WITH watched AS (
    SELECT symbol FROM stock.market_events WHERE kind = 'halt'
    UNION DISTINCT SELECT arrayJoin([$codes])
)
SELECT DISTINCT symbol, day FROM (
    SELECT symbol, toDate(ts) AS day FROM stock.ticks_trade
    WHERE symbol IN (SELECT symbol FROM watched)
    UNION ALL
    SELECT symbol, day FROM stock.ticks_trade_history
    WHERE symbol IN (SELECT symbol FROM watched)
)
ORDER BY symbol, day
FORMAT JSONEachRow
SQL

sudo docker compose run --rm -T --entrypoint python extract \
    -m knowledge_graph.trading /data/halts.jsonl /data/tick_days.jsonl "$@"
