-- since부터 접수된 공시. export.sh와 clickhouse.py가 같이 쓴다.
-- FINAL이 없으면 같은 공시가 두 번 나올 수 있다.
SELECT rcept_dt, rcept_no, corp_code, corp_name, stock_code, report_nm,
       kind, status, subsidiary, counterparty, item, detail,
       end_dt, signed_dt, origin_dt,
       -- 정정과 해지가 가리키는 앞 공시의 날짜. fields는 [항목, 값]의 목록이다.
       arrayStringConcat(arrayMap(row -> row[2], arrayFilter(
           row -> row[1] LIKE '%관련공시%',
           JSONExtract(fields, 'Array(Array(String))')
       )), ' ') AS related,
       -- 나오자마자 받은 공시만 받은 시각(Unix 초)이 있다. 없으면 null이다.
       nullIf(live_received_at, 0) AS received_at
FROM stock.dart_supply_contracts FINAL
LEFT JOIN (
    SELECT rcept_no, toUnixTimestamp(recv_ts) AS live_received_at
    FROM stock.dart_disclosures FINAL
    WHERE live = 1 AND rcept_dt >= {since:Date}
) AS received USING (rcept_no)
WHERE rcept_dt >= {since:Date}
FORMAT JSONEachRow
