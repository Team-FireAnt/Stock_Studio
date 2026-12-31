CREATE TABLE IF NOT EXISTS alerts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    t double precision NOT NULL,
    kind text NOT NULL CHECK (kind IN ('order', 'strategy', 'backtest', 'blocked', 'account')),
    title text NOT NULL,
    body text NOT NULL,
    link text,
    read boolean NOT NULL DEFAULT false,
    once_key text,                           -- 같은 일을 되풀이해 알리지 않게 한다
    UNIQUE (user_id, once_key)
);
CREATE INDEX IF NOT EXISTS alerts_user ON alerts (user_id, id DESC);
CREATE INDEX IF NOT EXISTS alerts_unread ON alerts (user_id) WHERE NOT read;
