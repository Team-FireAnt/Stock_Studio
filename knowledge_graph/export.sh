#!/bin/sh
# ClickHouse에서 공시와 회사 목록을 data/ 폴더로 꺼낸다. 읽기만 한다.
# 실행: sh export.sh
set -eu
cd "$(dirname "$0")"
mkdir -p data

query() {
    sudo docker exec -i stock-clickhouse sh -c \
        'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --max_threads 1 --param_since 1970-01-01' \
        < "supply/$1.sql" > "data/$1.jsonl.tmp"
    mv "data/$1.jsonl.tmp" "data/$1.jsonl"
    wc -l "data/$1.jsonl"
}

query disclosures
query companies
