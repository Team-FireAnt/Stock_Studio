-- 계좌, 보유, 주문, 거래 헌법, 증권사 연결
-- 돈과 주식을 바꾸는 일은 모두 accounts의 그 줄을 먼저 잠그고 한다. 서버와 전략 실행이 함께 바꾸기 때문이다.

CREATE TABLE IF NOT EXISTS accounts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('mock', 'real')),
    broker text,                             -- 모의면 NULL
    active boolean NOT NULL,                 -- 지금 주문이 나가는 계좌. 사람마다 하나
    start_cash bigint,                       -- 실제 계좌는 입금과 출금을 몰라 NULL
    cash bigint NOT NULL CHECK (cash >= 0),
    realized bigint NOT NULL DEFAULT 0,      -- 확정 손익의 합
    created double precision NOT NULL,
    reset_at double precision NOT NULL,      -- 처음으로 돌린 때. 이보다 앞의 체결은 손익 셈에 넣지 않는다
    connected_t double precision,
    UNIQUE NULLS NOT DISTINCT (user_id, kind, broker)
);
CREATE UNIQUE INDEX IF NOT EXISTS accounts_active ON accounts (user_id) WHERE active;

CREATE TABLE IF NOT EXISTS holdings (
    account_id bigint NOT NULL REFERENCES accounts ON DELETE CASCADE,
    code text NOT NULL,
    shares bigint NOT NULL CHECK (shares > 0),
    cost bigint NOT NULL,                    -- 남은 주식을 산 값의 합. 평균 단가는 cost / shares
    buy_fee bigint NOT NULL,                 -- 아직 손익에 넣지 않은 매수 수수료
    first_t double precision NOT NULL,       -- 이번 보유를 처음 산 때
    PRIMARY KEY (account_id, code)
);

-- 전략이 산 것만 따로 센다. 사용자가 직접 산 주식을 전략이 팔지 않게 한다(Alchemy 명세 12.3).
-- strategy_id에 외래 키를 두지 않는다. 전략을 지워도 기록은 남아야 한다(FE-RUN-12).
CREATE TABLE IF NOT EXISTS strategy_holdings (
    account_id bigint NOT NULL REFERENCES accounts ON DELETE CASCADE,
    strategy_id bigint NOT NULL,
    code text NOT NULL,
    shares bigint NOT NULL CHECK (shares > 0),
    cost bigint NOT NULL,
    buy_fee bigint NOT NULL,
    first_t double precision NOT NULL,
    PRIMARY KEY (account_id, strategy_id, code)
);

CREATE TABLE IF NOT EXISTS orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    account_id bigint NOT NULL REFERENCES accounts ON DELETE CASCADE,
    day date NOT NULL,                       -- 주문을 낸 거래일
    code text NOT NULL,
    name text NOT NULL,                      -- 주문할 때의 종목 이름
    side text NOT NULL CHECK (side IN ('buy', 'sell')),
    order_type text NOT NULL CHECK (order_type IN ('market', 'limit')),
    limit_price bigint,
    trigger_price bigint,                    -- 조건 주문이 기다리는 가격
    trigger_when text CHECK (trigger_when IN ('above', 'below')),
    shares bigint NOT NULL CHECK (shares > 0),
    filled_shares bigint NOT NULL DEFAULT 0 CHECK (filled_shares <= shares),
    filled_amount bigint NOT NULL DEFAULT 0,
    fee bigint NOT NULL DEFAULT 0,
    tax bigint NOT NULL DEFAULT 0,
    fee_pct numeric(9, 6) NOT NULL,
    tax_pct numeric(9, 6) NOT NULL,
    status text NOT NULL CHECK (status IN ('armed', 'waiting', 'partial', 'filled', 'cancelled', 'rejected')),
    reason text,                             -- 취소되거나 거절된 까닭. 사람에게 보여 줄 문장
    unfilled text,                           -- 같은 까닭의 이름(화면 명세 8.2의 unfilled)
    ordered_t double precision NOT NULL,
    updated_t double precision NOT NULL,
    filled_t double precision,
    waiting_since double precision NOT NULL, -- 이때보다 뒤의 시장 체결로만 채운다. 값을 고치면 다시 적는다
    seen_volume bigint NOT NULL DEFAULT 0,   -- 그날 이 누적 거래량까지의 시장 체결은 다시 쓰지 않는다
    expires_t double precision,              -- 지정가가 기다리는 마지막 때. NULL이면 그날 장이 끝날 때까지
    source text NOT NULL CHECK (source IN ('user', 'strategy')),
    live_id text,                            -- 아래는 매매 전략이 낸 주문에만 있다
    live_epoch integer,
    vm_order_id text,
    strategy_id bigint,
    strategy_name text,
    order_reason text CHECK (order_reason IN ('strategy', 'stop_loss')),
    judged_t bigint,                         -- 주문을 낸 봉이 끝난 때
    signal_price double precision,
    conditions jsonb,
    UNIQUE (live_id, live_epoch, vm_order_id) -- 다시 켜져도 같은 주문을 두 번 내지 않는다
);
CREATE INDEX IF NOT EXISTS orders_user ON orders (user_id, id DESC);
CREATE INDEX IF NOT EXISTS orders_account_day ON orders (account_id, day);
CREATE INDEX IF NOT EXISTS orders_open ON orders (account_id) WHERE status IN ('armed', 'waiting', 'partial');
CREATE INDEX IF NOT EXISTS orders_strategy ON orders (user_id, id DESC) WHERE source = 'strategy';

CREATE TABLE IF NOT EXISTS order_fills (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL REFERENCES orders ON DELETE CASCADE,
    account_id bigint NOT NULL,
    code text NOT NULL,
    side text NOT NULL,
    t double precision NOT NULL,
    bar_t bigint NOT NULL,                   -- 이 체결이 든 1분봉이 끝나는 때(FE-VM-15)
    price bigint NOT NULL,
    shares bigint NOT NULL CHECK (shares > 0),
    fee bigint NOT NULL,
    tax bigint NOT NULL,
    profit bigint,                           -- 매도의 확정 손익. 매수는 NULL
    -- 매매 전략의 매도가 판 몫. 계좌에는 사용자가 산 주식이 섞여 있어 전략의 손익은 이 값으로 따로 셈한다.
    lot_cost bigint,
    lot_buy_fee bigint,
    lot_first_t double precision,
    cum_volume bigint,                       -- 이 체결을 만든 시장 체결. 호가로 바로 체결했으면 NULL
    UNIQUE (order_id, cum_volume)
);
CREATE INDEX IF NOT EXISTS order_fills_order ON order_fills (order_id);
CREATE INDEX IF NOT EXISTS order_fills_account ON order_fills (account_id, t);

CREATE TABLE IF NOT EXISTS constitutions (
    user_id bigint PRIMARY KEY REFERENCES users ON DELETE CASCADE,
    limits jsonb NOT NULL,
    pending jsonb,                           -- 느슨하게 바꾼 칸만. 다음 거래일에 limits에 더한다
    pending_from date,
    loss_alerted date                        -- 하루 손실 한도에 닿았다고 알린 날
);

CREATE TABLE IF NOT EXISTS blocked_orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    day date NOT NULL,
    t double precision NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    shares bigint NOT NULL,
    price bigint,
    rule text NOT NULL,
    message text NOT NULL,
    source text NOT NULL,
    live_id text
);
CREATE INDEX IF NOT EXISTS blocked_orders_user ON blocked_orders (user_id, day);

CREATE TABLE IF NOT EXISTS broker_keys (
    account_id bigint PRIMARY KEY REFERENCES accounts ON DELETE CASCADE,
    sealed bytea NOT NULL,                   -- BROKER_KEY_SECRET으로 잠근 값
    saved double precision NOT NULL
);
