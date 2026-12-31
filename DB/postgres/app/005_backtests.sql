-- 백테스트의 줄과 요약. 거래 목록까지 든 전체 결과는 디스크에 둔다(틱큐 명세 8번).

CREATE TABLE IF NOT EXISTS backtests (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    strategy_id bigint,
    name text NOT NULL,
    request jsonb NOT NULL,
    checked jsonb NOT NULL,                  -- 요청을 받을 때의 코드 검사 결과
    lane text NOT NULL CHECK (lane IN ('short', 'long')),
    status text NOT NULL CHECK (status IN ('waiting', 'running', 'done', 'failed')),
    progress real NOT NULL DEFAULT 0,
    error text,
    worker text,
    heartbeat double precision,
    attempts integer NOT NULL DEFAULT 0,
    created double precision NOT NULL,
    started double precision,
    finished double precision,
    summary jsonb,
    result_file text
);
CREATE INDEX IF NOT EXISTS backtests_user ON backtests (user_id, id DESC);
CREATE INDEX IF NOT EXISTS backtests_waiting ON backtests (created) WHERE status = 'waiting';
-- 한 사람은 한 번에 하나만 돌린다(FE-BT-21). 동시에 둘을 눌러도 하나만 들어간다.
CREATE UNIQUE INDEX IF NOT EXISTS backtests_one ON backtests (user_id) WHERE status IN ('waiting', 'running');

-- 살아 있는 실행 프로그램. 긴 실행이 자리를 모두 차지하지 않게 서로를 센다.
CREATE TABLE IF NOT EXISTS backtest_workers (
    id text PRIMARY KEY,
    seen double precision NOT NULL
);
