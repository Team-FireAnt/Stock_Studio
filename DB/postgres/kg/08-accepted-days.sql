-- 나온 날과 다른 공시의 접수일. 지식 그래프의 load_times만 쓴다.
-- 18시가 지나 낸 공시는 접수일이 다음 영업일이고, DART의 API는 접수일이 되어야 준다.

CREATE TABLE IF NOT EXISTS 원본.accepted_days (
    disclosure_id text PRIMARY KEY REFERENCES 원본.disclosures (id),
    day           date NOT NULL                     -- 접수일(rcept_dt). 나온 날과 같은 공시는 줄이 없다
);
