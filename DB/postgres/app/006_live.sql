-- 켜 둔 매매 전략. 지우지 않는다(FE-RUN-12).

CREATE TABLE IF NOT EXISTS live_runs (
    id text PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    strategy_id bigint NOT NULL,             -- 전략을 지워도 기록은 남는다
    name text NOT NULL,
    request jsonb NOT NULL,                  -- 그때의 코드가 들어 있다
    names jsonb NOT NULL,                    -- 켤 때의 종목 이름. {"990010": "…"}
    checked jsonb NOT NULL,
    account_id bigint NOT NULL REFERENCES accounts,
    epoch integer NOT NULL DEFAULT 1,        -- 계좌가 바뀌어 VM을 새로 시작할 때마다 하나씩 커진다
    state text NOT NULL CHECK (state IN ('on', 'off', 'error')),
    started_t double precision NOT NULL,
    ended_t double precision,
    ended text,
    judged_t bigint,
    no_data_since double precision,
    conditions jsonb NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS live_runs_user ON live_runs (user_id, started_t DESC);
-- 매매 전략은 사람마다 하나까지 켠다(FE-STRAT-11).
CREATE UNIQUE INDEX IF NOT EXISTS live_runs_one ON live_runs (user_id) WHERE state = 'on';

-- 이 주문을 판단한 봉에 빠진 체결이 있었는지. 뒤에 채워져도 주문은 바꾸지 않고 이렇게 적어만 둔다(틱큐 명세 7).
ALTER TABLE orders ADD COLUMN IF NOT EXISTS had_gap boolean NOT NULL DEFAULT false;

-- VM에 넣은 줄을 넣은 순서대로 남긴다. 다시 켤 때 그대로 넣어 같은 상태를 만든다(Alchemy 명세 11.3).
CREATE TABLE IF NOT EXISTS live_inputs (
    live_id text NOT NULL REFERENCES live_runs ON DELETE CASCADE,
    epoch integer NOT NULL,
    seq bigint NOT NULL,
    lines bytea NOT NULL,                    -- 줄바꿈으로 이은 줄들을 압축한 것
    PRIMARY KEY (live_id, epoch, seq)
);

-- 매매 전략이 낸 손익의 5분 간격 값(원). 화면의 손익 곡선이다.
CREATE TABLE IF NOT EXISTS live_profits (
    account_id bigint NOT NULL REFERENCES accounts ON DELETE CASCADE,
    t bigint NOT NULL,
    value bigint NOT NULL,
    PRIMARY KEY (account_id, t)
);

-- 전략 실행 프로그램이 큐를 어디까지 읽었는지와 살아 있는지
CREATE TABLE IF NOT EXISTS trader_state (
    name text PRIMARY KEY,
    value text NOT NULL,
    t double precision NOT NULL
);
