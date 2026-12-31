-- 지식 19개 표. 지식 그래프 프로그램 하나만 쓴다.
--
-- 줄은 더하기만 한다(append-only). 정정, 해지, 떼기, 합치기는 모두 새 줄이다.
-- seq는 바뀐 것의 번호이고 지식.changes에서 받는다.
--
-- 번호의 약속: 사건, 관계, 이슈 같은 것의 번호는 "그것을 처음 만든 줄의 seq"다.
-- 그래서 다른 표가 (event_id, event_id)로 지식.events의 (event_id, seq)를 가리키면,
-- 새 줄을 아무리 더해도 "가리키는 줄이 반드시 있다"를 DB가 지켜 준다.

CREATE TABLE IF NOT EXISTS 지식.changes (
    seq      bigint      PRIMARY KEY CHECK (seq > 0),
    saved_at timestamptz NOT NULL,
    "table"  text        NOT NULL,   -- 바뀐 줄이 있는 표. 그 표에 같은 seq의 줄이 있어야 한다(04-signals.sql)
    id       bigint      NOT NULL    -- 그 표에서 바뀐 것의 번호
);

-- ---------------------------------------------------------------- 목록과 기록

CREATE TABLE IF NOT EXISTS 지식.event_kinds (
    id          bigint      NOT NULL,
    seq         bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    name        text        NOT NULL,
    meaning     text        NOT NULL,
    status      text        NOT NULL CHECK (status IN ('확인됨', '새 종류', '합침', '버림')),
    merged_into bigint,
    starts_at   timestamptz NOT NULL,
    UNIQUE (id, seq),
    FOREIGN KEY (id, id) REFERENCES 지식.event_kinds (id, seq),
    FOREIGN KEY (merged_into, merged_into) REFERENCES 지식.event_kinds (id, seq),
    CHECK ((status = '합침') = (merged_into IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS 지식.relation_kinds (
    id        bigint      NOT NULL,
    seq       bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    name      text        NOT NULL,
    status    text        NOT NULL CHECK (status IN ('합격', '확인 중', '탈락')),
    gap       double precision,      -- 관계 점수(점). 재지 않았으면 null
    count     integer,               -- 잰 사건 수
    starts_at timestamptz NOT NULL,
    UNIQUE (id, seq),
    FOREIGN KEY (id, id) REFERENCES 지식.relation_kinds (id, seq)
);

CREATE TABLE IF NOT EXISTS 지식.methods (
    method_no integer     PRIMARY KEY,
    seq       bigint      NOT NULL UNIQUE REFERENCES 지식.changes (seq),
    what      text        NOT NULL,
    starts_at timestamptz NOT NULL,
    reason    text        NOT NULL
);

CREATE TABLE IF NOT EXISTS 지식.parameters (
    seq         bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    name        text        NOT NULL,
    value       jsonb       NOT NULL,
    starts_at   timestamptz NOT NULL,
    reason      text        NOT NULL,
    approved_by text        NOT NULL
);
CREATE INDEX IF NOT EXISTS parameters_name ON 지식.parameters (name, starts_at);

-- ---------------------------------------------------------------- 점

CREATE TABLE IF NOT EXISTS 지식.companies (
    id      bigint NOT NULL,
    seq     bigint PRIMARY KEY REFERENCES 지식.changes (seq),
    name    text   NOT NULL,
    name_en text,
    code    text   UNIQUE,           -- 해외와 비상장은 null
    market  text   CHECK (market IN ('KOSPI', 'KOSDAQ')),
    country text   NOT NULL,
    UNIQUE (id, seq),
    CHECK (id = seq)                 -- 회사는 한 줄뿐이다
);

CREATE TABLE IF NOT EXISTS 지식.themes (
    id        bigint      NOT NULL,
    seq       bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    code      text        NOT NULL,
    name      text        NOT NULL,
    source    text        NOT NULL,
    starts_at timestamptz NOT NULL,
    ends_at   timestamptz,
    UNIQUE (id, seq),
    FOREIGN KEY (id, id) REFERENCES 지식.themes (id, seq)
);
CREATE UNIQUE INDEX IF NOT EXISTS themes_code ON 지식.themes (source, code) WHERE id = seq;

CREATE TABLE IF NOT EXISTS 지식.events (
    event_id     bigint      NOT NULL,
    seq          bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at     timestamptz NOT NULL,
    kind_id      bigint      NOT NULL,
    stage        text        NOT NULL CHECK (stage IN ('소문', '진행 중', '확정', '취소')),
    checked      boolean     NOT NULL,   -- false면 "확인 중"
    checked_by   text        CHECK (checked_by IN ('body', 'summary', 'disclosure')),
    summary      text        NOT NULL,
    status       text        NOT NULL CHECK (status IN ('active', 'removed')),
    merged_into  bigint,
    live         boolean     NOT NULL,   -- 실시간으로 받아 만들었으면 true
    happened_on  date,                   -- 그 일이 있던 날. 적혀 있지 않으면 null
    -- 아래는 기사나 공시에 적혀 있을 때만 채운다. 없으면 null이다.
    amount       numeric,
    currency     text,
    counterparty text,
    subject_name text,
    people       text[],
    unsure       boolean     NOT NULL,
    UNIQUE (event_id, seq),
    FOREIGN KEY (event_id, event_id) REFERENCES 지식.events (event_id, seq),
    FOREIGN KEY (merged_into, merged_into) REFERENCES 지식.events (event_id, seq),
    FOREIGN KEY (kind_id, kind_id) REFERENCES 지식.event_kinds (id, seq),
    CHECK (checked = (checked_by IS NOT NULL)),
    CHECK (merged_into IS NULL OR status = 'removed'),
    CHECK ((amount IS NULL) = (currency IS NULL))
);

CREATE TABLE IF NOT EXISTS 지식.issues (
    issue_id bigint      NOT NULL,
    seq      bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at timestamptz NOT NULL,
    name     text        NOT NULL,
    event_id bigint      NOT NULL,
    "order"  integer     NOT NULL,       -- 시간 순서. 원인이라는 뜻이 아니다
    status   text        NOT NULL CHECK (status IN ('active', 'removed')),
    UNIQUE (issue_id, seq),
    FOREIGN KEY (issue_id, issue_id) REFERENCES 지식.issues (issue_id, seq),
    FOREIGN KEY (event_id, event_id) REFERENCES 지식.events (event_id, seq)
);

-- ---------------------------------------------------------------- 선

CREATE TABLE IF NOT EXISTS 지식.event_sources (
    event_id      bigint      NOT NULL,
    seq           bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at      timestamptz NOT NULL,
    article_id    bigint      REFERENCES 원본.articles (id),
    disclosure_id text        REFERENCES 원본.disclosures (id),
    duplicate_of  bigint      REFERENCES 원본.articles (id),   -- 베낀 기사면 원래 기사. 하나로 센다
    evidence      text        NOT NULL CHECK (evidence <> ''),  -- 그 기사나 공시에 글자 그대로 있는 문장
    read_from     text        NOT NULL CHECK (read_from IN ('title', 'summary', 'body', 'disclosure')),
    reading       jsonb       NOT NULL,   -- 여기서 읽은 것. 사건의 모습은 붙어 있는 것들의 이 칸으로 다시 셈한다
    status        text        NOT NULL CHECK (status IN ('active', 'removed')),
    FOREIGN KEY (event_id, event_id) REFERENCES 지식.events (event_id, seq),
    CHECK (num_nonnulls(article_id, disclosure_id) = 1)
);
CREATE INDEX IF NOT EXISTS event_sources_event ON 지식.event_sources (event_id);
CREATE INDEX IF NOT EXISTS event_sources_article ON 지식.event_sources (article_id);
CREATE INDEX IF NOT EXISTS event_sources_disclosure ON 지식.event_sources (disclosure_id);

-- 어느 기사나 공시가 이 회사를 적었는지까지 남긴다. 기사를 떼면 그 기사가 이은 것만 끊는다.
CREATE TABLE IF NOT EXISTS 지식.event_links (
    event_id      bigint      NOT NULL,
    seq           bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at      timestamptz NOT NULL,
    company_id    bigint,
    theme_id      bigint,
    role          text        NOT NULL CHECK (role IN ('subject', 'mentioned')),
    article_id    bigint      REFERENCES 원본.articles (id),
    disclosure_id text        REFERENCES 원본.disclosures (id),
    evidence      text        NOT NULL CHECK (evidence <> ''),
    status        text        NOT NULL CHECK (status IN ('active', 'removed')),
    FOREIGN KEY (event_id, event_id) REFERENCES 지식.events (event_id, seq),
    FOREIGN KEY (company_id, company_id) REFERENCES 지식.companies (id, seq),
    FOREIGN KEY (theme_id, theme_id) REFERENCES 지식.themes (id, seq),
    CHECK (num_nonnulls(company_id, theme_id) = 1),
    CHECK (num_nonnulls(article_id, disclosure_id) = 1)
);
CREATE INDEX IF NOT EXISTS event_links_event ON 지식.event_links (event_id);

CREATE TABLE IF NOT EXISTS 지식.relations (
    relation_id     bigint      NOT NULL,
    seq             bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at        timestamptz NOT NULL,
    kind_id         bigint      NOT NULL,
    from_company_id bigint      NOT NULL,
    to_company_id   bigint,
    to_theme_id     bigint,
    starts_at       timestamptz NOT NULL,   -- 이 관계를 처음 쓸 수 있게 된 때
    ends_at         timestamptz,            -- 이 시각부터 끝난다. 정해지지 않았으면 null
    status          text        NOT NULL CHECK (status IN ('active', 'ended')),
    strength        double precision,       -- from의 소식이 to에게. 모르면 null
    strength_back   double precision,       -- to의 소식이 from에게. 모르면 null
    label           text,                   -- 무엇으로 이어졌나. 공시에 없으면 null
    evidence        text        NOT NULL CHECK (evidence <> ''),
    link            text,
    disclosure_id   text        REFERENCES 원본.disclosures (id),
    article_id      bigint      REFERENCES 원본.articles (id),
    computed_later  boolean     NOT NULL DEFAULT false,   -- 나중에 계산한 옛날 달
    UNIQUE (relation_id, seq),
    FOREIGN KEY (relation_id, relation_id) REFERENCES 지식.relations (relation_id, seq),
    FOREIGN KEY (kind_id, kind_id) REFERENCES 지식.relation_kinds (id, seq),
    FOREIGN KEY (from_company_id, from_company_id) REFERENCES 지식.companies (id, seq),
    FOREIGN KEY (to_company_id, to_company_id) REFERENCES 지식.companies (id, seq),
    FOREIGN KEY (to_theme_id, to_theme_id) REFERENCES 지식.themes (id, seq),
    CHECK (num_nonnulls(to_company_id, to_theme_id) = 1),
    CHECK (from_company_id IS DISTINCT FROM to_company_id)
);
CREATE INDEX IF NOT EXISTS relations_disclosure ON 지식.relations (disclosure_id);

-- ---------------------------------------------------------------- 계산 결과와 판단

-- 한 번 계산한 것을 한 번호로 함께 넣는다. 그래서 seq가 같은 줄이 여럿이다.
CREATE TABLE IF NOT EXISTS 지식.event_scores (
    event_id             bigint      NOT NULL,
    seq                  bigint      NOT NULL REFERENCES 지식.changes (seq),
    known_at             timestamptz NOT NULL,
    company_id           bigint      NOT NULL,
    score                double precision NOT NULL CHECK (score > 0 AND score <= 1),
    rank                 integer     NOT NULL,
    rank_without_subject integer,                -- 주인공이면 null
    hops                 integer     NOT NULL,   -- 주인공은 0
    reasons              jsonb       NOT NULL,
    method_no            integer     NOT NULL REFERENCES 지식.methods (method_no),
    PRIMARY KEY (seq, company_id),
    FOREIGN KEY (event_id, event_id) REFERENCES 지식.events (event_id, seq),
    FOREIGN KEY (company_id, company_id) REFERENCES 지식.companies (id, seq)
);
CREATE INDEX IF NOT EXISTS event_scores_event ON 지식.event_scores (event_id);

CREATE TABLE IF NOT EXISTS 지식.article_decisions (
    id           bigint      GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    article_id   bigint      NOT NULL REFERENCES 원본.articles (id),
    decided_at   timestamptz NOT NULL,
    read_from    text        NOT NULL CHECK (read_from IN ('title', 'summary', 'body')),
    keep         boolean     NOT NULL,
    reason       text,                          -- 뺀 이유. 남겼으면 null
    unsure       boolean     NOT NULL,
    duplicate_of bigint      REFERENCES 원본.articles (id),
    CHECK (keep = (reason IS NULL))
);
CREATE INDEX IF NOT EXISTS article_decisions_article ON 지식.article_decisions (article_id);
CREATE INDEX IF NOT EXISTS article_decisions_duplicate ON 지식.article_decisions (duplicate_of) WHERE duplicate_of IS NOT NULL;

CREATE TABLE IF NOT EXISTS 지식.ai_answers (
    id            bigint      GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    question_hash text        NOT NULL,
    model         text        NOT NULL,
    asked_at      timestamptz NOT NULL,
    article_id    bigint      REFERENCES 원본.articles (id),
    disclosure_id text        REFERENCES 원본.disclosures (id),
    answer        text,                         -- 답한 그대로. 답하지 않았으면 null
    accepted      boolean     NOT NULL,
    reject_reason text,
    CHECK (num_nonnulls(article_id, disclosure_id) = 1),
    CHECK (accepted OR reject_reason IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ai_answers_question ON 지식.ai_answers (question_hash, model);
CREATE INDEX IF NOT EXISTS ai_answers_answered ON 지식.ai_answers (asked_at) WHERE answer IS NOT NULL;

-- resolved_at만 나중에 적는다. 나머지 칸은 고치지 않는다.
CREATE TABLE IF NOT EXISTS 지식.unresolved (
    id            bigint      GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    saved_at      timestamptz NOT NULL,
    disclosure_id text        REFERENCES 원본.disclosures (id),
    article_id    bigint      REFERENCES 원본.articles (id),
    what          text        NOT NULL CHECK (what IN ('이름', '정정', '해지', '종료일 없음', '표')),
    text          text        NOT NULL,
    reason        text        NOT NULL,
    resolved_at   timestamptz,
    CHECK (num_nonnulls(article_id, disclosure_id) = 1)
);
CREATE INDEX IF NOT EXISTS unresolved_disclosure ON 지식.unresolved (disclosure_id);

-- ---------------------------------------------------------------- 기간

-- 여기에 적힌 기간만 자료가 있다. 그 밖은 "모름"이다. 회사와 테마가 둘 다 null이면 그 자료 전체의 기간이다.
-- '주가'는 같이 움직임을 계산할 만큼 주가가 있던 기간이다.
CREATE TABLE IF NOT EXISTS 지식.coverage (
    coverage_id bigint      NOT NULL,
    seq         bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at    timestamptz NOT NULL,
    company_id  bigint,
    theme_id    bigint,
    data        text        NOT NULL CHECK (data IN ('뉴스', '공시', '지분', '테마', '주가')),
    source      text        NOT NULL,
    starts_at   timestamptz NOT NULL,
    ends_at     timestamptz,
    complete    boolean     NOT NULL DEFAULT true,
    UNIQUE (coverage_id, seq),
    FOREIGN KEY (coverage_id, coverage_id) REFERENCES 지식.coverage (coverage_id, seq),
    FOREIGN KEY (company_id, company_id) REFERENCES 지식.companies (id, seq),
    FOREIGN KEY (theme_id, theme_id) REFERENCES 지식.themes (id, seq),
    CHECK (num_nonnulls(company_id, theme_id) <= 1)
);

CREATE TABLE IF NOT EXISTS 지식.trading_gaps (
    gap_id     bigint      NOT NULL,
    seq        bigint      PRIMARY KEY REFERENCES 지식.changes (seq),
    known_at   timestamptz NOT NULL,
    company_id bigint      NOT NULL,
    stopped_at timestamptz NOT NULL,
    resumed_at timestamptz,
    reason     text        NOT NULL,
    UNIQUE (gap_id, seq),
    FOREIGN KEY (gap_id, gap_id) REFERENCES 지식.trading_gaps (gap_id, seq),
    FOREIGN KEY (company_id, company_id) REFERENCES 지식.companies (id, seq)
);

-- 떨어진 시험도 적는다. 지우지 않는다.
CREATE TABLE IF NOT EXISTS 지식.experiments (
    id        bigint      GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    ran_at    timestamptz NOT NULL,
    what      text        NOT NULL,
    period    text        NOT NULL CHECK (period IN ('연습', '모의고사', '진짜 시험')),
    values    jsonb       NOT NULL,
    method_no integer     NOT NULL REFERENCES 지식.methods (method_no),
    result    jsonb       NOT NULL,
    count     integer     NOT NULL
);
