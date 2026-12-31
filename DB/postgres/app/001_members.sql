-- 회원. 시각은 모두 Unix 초다. 서버의 시각은 shared/clock.py가 정하므로 DB의 now()를 쓰지 않는다.

CREATE TABLE IF NOT EXISTS users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email text NOT NULL UNIQUE,              -- 소문자로 바꿔 둔다
    nickname text NOT NULL,
    password_hash text NOT NULL,             -- scrypt$n$r$p$소금$값
    created double precision NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS users_nickname ON users (lower(nickname));

-- 메일 확인을 기다리는 가입. 비밀번호를 회원이 아니라 가입마다 둔다.
-- 그래야 남이 먼저 내 주소로 가입해 두어도, 내가 받은 링크로는 내가 정한 비밀번호가 들어간다.
CREATE TABLE IF NOT EXISTS signups (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email text NOT NULL,
    nickname text NOT NULL,
    password_hash text NOT NULL,
    created double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS signups_email ON signups (email, created);

-- 메일로 보낸 토큰. 값은 두지 않고 해시만 둔다.
CREATE TABLE IF NOT EXISTS mail_tokens (
    token_hash bytea PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('verify', 'reset')),
    signup_id bigint REFERENCES signups ON DELETE CASCADE,
    user_id bigint REFERENCES users ON DELETE CASCADE,
    expires double precision NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash bytea PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    created double precision NOT NULL,
    expires double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id);

-- 너무 잦은 시도를 막으려고 센다. key에는 주소를 그대로 두지 않고 해시를 둔다.
CREATE TABLE IF NOT EXISTS attempts (
    key text NOT NULL,
    t double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_key ON attempts (key, t);
