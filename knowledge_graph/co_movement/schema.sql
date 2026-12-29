-- 같이 움직임 선. 그래프 서버가 co_movements와 co_movement_parameters를 읽는다.
-- 여러 번 실행해도 이미 있는 표는 건드리지 않는다.
-- 공급 관계를 다시 뽑을 때도 이 표들은 지우지 않는다.

-- 쓰던 값의 기록. parameter_history.py를 그대로 옮긴 것이다.
-- effective_on부터 쓰는 값이고 chosen_until까지의 자료만 보고 골랐다.
-- decided_on은 실제로 적은 날이다.
CREATE TABLE IF NOT EXISTS co_movement_parameters (
    parameter_no  integer PRIMARY KEY,
    window_days   integer NOT NULL CHECK (window_days > 1),
    threshold     double precision NOT NULL,
    chosen_until  date NOT NULL,
    effective_on  date NOT NULL UNIQUE CHECK (effective_on > chosen_until),
    decided_on    date NOT NULL
);

-- 한 달에 한 번 그은 선. 고치지 않고 다음 달 줄을 더한다.
-- score가 비어 있으면 안 비슷한 것이 아니라 모르는 것이다.
-- 기준보다 낮은 점수도 적는다. 쓰는 사람이 기준을 고를 수 있어야 한다.
-- 횟수는 점수와 같은 기간에 센 것이다. buyer_rises는 사는 회사가 3% 이상 오른
-- 날이고, seller_hits는 그중 파는 회사가 시장 평균보다 더 오른 날이다.
-- is_backfilled는 값은 그때 자료로 골랐고 계산만 나중에 했다는 뜻이다.
CREATE TABLE IF NOT EXISTS co_movements (
    started_on    date NOT NULL,
    seller        text NOT NULL,
    buyer         text NOT NULL,
    score         double precision CHECK (score BETWEEN -1.000001 AND 1.000001),
    buyer_rises   integer NOT NULL,
    seller_hits   integer NOT NULL CHECK (seller_hits <= buyer_rises),
    seller_rises  integer NOT NULL,
    buyer_hits    integer NOT NULL CHECK (buyer_hits <= seller_rises),
    known_at      timestamptz NOT NULL,
    is_backfilled boolean NOT NULL,
    parameter_no  integer NOT NULL REFERENCES co_movement_parameters,
    PRIMARY KEY (started_on, seller, buyer)
);

-- 그 달이 끝난 뒤에 매긴 성적. 고객사가 3% 이상 오른 날만 센다.
CREATE TABLE IF NOT EXISTS co_movement_scores (
    started_on     date PRIMARY KEY,
    linked_hits    integer NOT NULL,
    linked_total   integer NOT NULL,
    unlinked_hits  integer NOT NULL,
    unlinked_total integer NOT NULL,
    linked_pairs   integer NOT NULL,
    unlinked_pairs integer NOT NULL,
    unknown_pairs  integer NOT NULL
);
