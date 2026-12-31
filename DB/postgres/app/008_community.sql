CREATE TABLE IF NOT EXISTS posts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    code text NOT NULL,
    body text NOT NULL,
    t double precision NOT NULL,
    likes integer NOT NULL DEFAULT 0,
    comments integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS posts_latest ON posts (code, id DESC);
CREATE INDEX IF NOT EXISTS posts_popular ON posts (code, likes DESC, id DESC);

CREATE TABLE IF NOT EXISTS post_likes (
    post_id bigint NOT NULL REFERENCES posts ON DELETE CASCADE,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    PRIMARY KEY (post_id, user_id)
);

CREATE TABLE IF NOT EXISTS comments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    post_id bigint NOT NULL REFERENCES posts ON DELETE CASCADE,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    body text NOT NULL,
    t double precision NOT NULL
);
CREATE INDEX IF NOT EXISTS comments_post ON comments (post_id, id);
