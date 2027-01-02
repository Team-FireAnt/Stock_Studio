#!/bin/bash
# 수집기의 ClickHouse에서 공급계약 공시와 회사 목록을 꺼내 압축한 파일 하나로 내보낸다. 읽기만 한다.
# ClickHouse 컨테이너가 있는 서버에서 돌린다: export_collected.sh 공시시각파일 > collected.tar.gz
# 꺼낸 것은 저장소에 올리지 않는다.
set -euo pipefail
TIMES=$1
FOLDER=$(mktemp -d)
trap 'rm -rf "$FOLDER"' EXIT

query() {
  docker exec -i stock-clickhouse sh -c \
    'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -d stock --readonly 1 --max_threads 1'
}

query > "$FOLDER/taken_at.txt" <<'SQL'
SELECT toUnixTimestamp64Micro(now64(6))
SQL
# live: 나오자마자 받은 공시다. 그때만 목록을 받은 시각이 나온 시각에 가깝다.
query > "$FOLDER/contracts.jsonl" <<'SQL'
SELECT rcept_no, rcept_dt, stock_code, report_nm, fields, origin_dt,
       toUnixTimestamp64Micro(recv_ts) AS received_at, live, listed_at
FROM dart_supply_contracts FINAL
LEFT JOIN (
    SELECT rcept_no, live, toUnixTimestamp64Micro(recv_ts) AS listed_at
    FROM dart_disclosures FINAL WHERE live = 1
) AS listed USING (rcept_no)
ORDER BY rcept_no
FORMAT JSONEachRow
SQL
# 시장은 그 회사의 가장 늦은 공시에 적힌 것이다.
query > "$FOLDER/companies.jsonl" <<'SQL'
SELECT corp_name, corp_eng_name, stock_code, corp_cls
FROM dart_corps FINAL
LEFT JOIN (
    SELECT corp_code, argMax(corp_cls, (rcept_dt, seq)) AS corp_cls
    FROM dart_disclosures GROUP BY corp_code
) AS latest USING (corp_code)
ORDER BY corp_code
FORMAT JSONEachRow
SQL
cp "$TIMES" "$FOLDER/disclosure_times.tsv"
tar -czf - -C "$FOLDER" taken_at.txt contracts.jsonl companies.jsonl disclosure_times.tsv
