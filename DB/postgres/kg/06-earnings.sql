-- 실적. 수집기만 쓴다. DART 다중회사 주요계정(fnlttMultiAcnt)이 준 것을 계산하지 않고 그대로 둔다.
-- 정정 보고서는 접수번호가 달라서 새 줄이 된다. 앞의 줄을 지우지 않는다.

CREATE TABLE IF NOT EXISTS 원본.earnings (
    receipt_no   text        NOT NULL,              -- 정기보고서의 접수번호(rcept_no). 앞 8자리가 낸 날이다
    statement    text        NOT NULL CHECK (statement IN ('CFS', 'OFS')), -- fs_div. CFS는 연결, OFS는 개별
    source       text        NOT NULL CHECK (source IN ('dart', 'sample')),
    company_code text        NOT NULL,              -- stock_code. 종목코드 6자리
    year         integer     NOT NULL,              -- bsns_year
    report       text        NOT NULL CHECK (report IN ('11013', '11012', '11014', '11011')), -- reprt_code. 1분기, 반기, 3분기, 사업보고서
    accounts     jsonb       NOT NULL CHECK (jsonb_typeof(accounts) = 'array'), -- 이 보고서의 list 줄들. 금액의 쉼표와 "-"도 받은 그대로다
    received_at  timestamptz NOT NULL,
    PRIMARY KEY (receipt_no, statement)
);
CREATE INDEX IF NOT EXISTS earnings_company ON 원본.earnings (company_code, year, report);
