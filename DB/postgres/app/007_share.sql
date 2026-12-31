-- 전략 공유의 글. 코드와 성과 숫자는 올릴 때의 것을 복사해 둔다. 원래 전략이나 결과를 지워도 글은 그대로다.

CREATE TABLE IF NOT EXISTS shared_strategies (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    title text NOT NULL,
    description text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('trade', 'chart')),
    source text NOT NULL,
    performance jsonb,                       -- 차트 전략이면 NULL
    created double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS shared_strategies_user ON shared_strategies (user_id);
