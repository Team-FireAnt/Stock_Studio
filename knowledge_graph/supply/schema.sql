-- 지식 그래프의 원본. 그래프 서버가 켤 때 여기서 읽는다.
-- 여러 번 실행해도 이미 있는 표는 건드리지 않는다.

-- 관계 한 줄. 고치지 않고 새 줄로 더한다.
-- line_no가 큰 줄이 나중 줄이다. known_at이 같으면 나중 줄이 맞다.
CREATE TABLE IF NOT EXISTS relations (
    line_no       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    relation_id   text NOT NULL UNIQUE,
    relation_type text NOT NULL,
    from_id       text NOT NULL,
    to_id         text NOT NULL,
    contract_id   text NOT NULL,
    status        text NOT NULL CHECK (status IN ('active', 'cancelled')),
    known_at      timestamptz NOT NULL,
    valid_until   date NOT NULL,
    evidence      text NOT NULL,
    source_url    text NOT NULL
);

-- 관계의 근거 문장에서 찾은 키워드. contract_keywords.tsv를 바꾸면 관계를
-- 다시 뽑아야 바뀐다.
CREATE TABLE IF NOT EXISTS relation_keywords (
    relation_id text NOT NULL REFERENCES relations (relation_id),
    position    integer NOT NULL,
    keyword     text NOT NULL,
    PRIMARY KEY (relation_id, position)
);

-- 종목코드가 있는 회사. 여기 없는 종목의 공급사는 "없음"이 아니라 "모름"이다.
CREATE TABLE IF NOT EXISTS stocks (
    stock_code   text PRIMARY KEY,
    company_name text NOT NULL
);

-- 처리한 공시. contract_id가 비어 있으면 어느 계약인지 못 찾은 것이다.
CREATE TABLE IF NOT EXISTS processed_disclosures (
    disclosure_id text PRIMARY KEY,
    disclosed_on  date NOT NULL,
    contract_id   text
);
-- 나오자마자 처리한 공시만 저장된 시각이 있다. 전체를 다시 뽑아도 지킨다.
ALTER TABLE processed_disclosures ADD COLUMN IF NOT EXISTS saved_at timestamptz;

-- 관계로 못 만든 이유. 사람이 확인한다.
CREATE TABLE IF NOT EXISTS disclosure_issues (
    disclosure_id text NOT NULL REFERENCES processed_disclosures,
    reason        text NOT NULL,
    detail        text NOT NULL
);

-- 종목코드로 못 바꾼 이름.
CREATE TABLE IF NOT EXISTS unmatched_names (
    disclosure_id text NOT NULL REFERENCES processed_disclosures,
    written_name  text NOT NULL,
    reason        text NOT NULL
);

-- 한 줄만 있다. data_start보다 앞선 시각은 모두 "모름"이다.
CREATE TABLE IF NOT EXISTS graph_info (
    only_row   boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    data_start date NOT NULL,
    built_at   timestamptz NOT NULL DEFAULT now()
);

-- 거래가 끊긴 기간. 그래프 서버가 화면에 줄 답에서 이 기간의 회사를 숨긴다.
-- 하루 두 번 통째로 바꾼다. 관계를 다시 뽑을 때는 건드리지 않는다.
-- closed_on부터 숨기고 reopened_on부터 다시 보인다. 비어 있으면 아직이다.
CREATE TABLE IF NOT EXISTS trading_gaps (
    stock_code  text NOT NULL,
    closed_on   date NOT NULL,
    reopened_on date CHECK (reopened_on > closed_on),
    reason      text NOT NULL,
    PRIMARY KEY (stock_code, closed_on)
);
