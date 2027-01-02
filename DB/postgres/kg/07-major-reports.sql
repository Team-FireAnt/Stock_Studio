-- 주요사항보고서. 수집기만 쓴다. 종류마다 칸이 달라서 DART의 답(DS005)을 계산하지 않고 그대로 둔다.
-- 정정 보고서는 접수번호가 달라서 새 줄이 된다. 앞의 줄을 지우지 않는다.

CREATE TABLE IF NOT EXISTS 원본.major_reports (
    receipt_no   text        NOT NULL,              -- 접수번호(rcept_no). 원본.disclosures의 id와 같다
    api          text        NOT NULL,              -- 종류. DART의 API 이름이다. 유상증자 결정은 piicDecsn
    source       text        NOT NULL CHECK (source IN ('dart', 'sample')),
    company_code text        NOT NULL,              -- 종목코드 6자리. 답에는 없어서 corp_code로 찾아 넣는다
    answer       jsonb       NOT NULL CHECK (jsonb_typeof(answer) = 'object'), -- 금액의 쉼표와 "-"도 받은 그대로다
    received_at  timestamptz NOT NULL,
    PRIMARY KEY (receipt_no, api)
);
CREATE INDEX IF NOT EXISTS major_reports_company ON 원본.major_reports (company_code, api);
