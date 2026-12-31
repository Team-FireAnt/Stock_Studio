-- 저장한 전략과 관심 종목

CREATE TABLE IF NOT EXISTS strategies (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    name text NOT NULL,
    source text NOT NULL,
    place double precision NOT NULL,         -- 화면에 놓인 순서. 작은 것이 앞이다
    created bigint NOT NULL,
    updated bigint NOT NULL                  -- 고칠 때마다 반드시 커진다. 같은 1초 안의 저장도 가려야 한다
);
CREATE INDEX IF NOT EXISTS strategies_user ON strategies (user_id, place);

CREATE TABLE IF NOT EXISTS watchlists (
    user_id bigint PRIMARY KEY REFERENCES users ON DELETE CASCADE,
    codes text[] NOT NULL
);
