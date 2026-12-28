#!/bin/sh
# ClickHouse에서 공시와 회사 목록을 data/ 폴더로 꺼낸다. 읽기만 한다.
# 실행: sh export.sh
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

# FINAL이 없으면 같은 공시가 두 번 나올 수 있다.
query disclosures.jsonl <<'SQL'
SELECT rcept_dt, rcept_no, corp_code, corp_name, stock_code, report_nm,
       kind, status, subsidiary, counterparty, item, detail,
       end_dt, signed_dt, origin_dt,
       -- 해지 공시가 가리키는 원래 공시의 날짜. fields는 [항목, 값]의 목록이다.
       arrayStringConcat(arrayMap(row -> row[2], arrayFilter(
           row -> kind = 'cancelled' AND row[1] LIKE '%관련공시%',
           JSONExtract(fields, 'Array(Array(String))')
       )), ' ') AS related
FROM stock.dart_supply_contracts FINAL
FORMAT JSONEachRow
SQL

query companies.jsonl <<'SQL'
SELECT corp_code, corp_name, corp_eng_name, stock_code
FROM stock.dart_corps FINAL
FORMAT JSONEachRow
SQL
