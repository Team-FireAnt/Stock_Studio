-- 회사 목록. export.sh와 clickhouse.py가 같이 쓴다.
SELECT corp_code, corp_name, corp_eng_name, stock_code
FROM stock.dart_corps FINAL
FORMAT JSONEachRow
