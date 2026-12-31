-- 틱 큐 명세 2번에서 더하는 칸과 표. 있던 칸은 그대로 두고 더하기만 한다. 여러 번 돌려도 된다.
-- 값이 없는 것과 0을 가려야 해서 Nullable이다. 이미 저장한 체결은 이 칸들이 비어 있다.

ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS sell_n Nullable(UInt32) CODEC(ZSTD(1));

ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS buy_n Nullable(UInt32) CODEC(ZSTD(1));

ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS sell_vol Nullable(UInt64) CODEC(ZSTD(1));

ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS buy_vol Nullable(UInt64) CODEC(ZSTD(1));

-- 그날 누적 거래대금(백만 원). 채운 체결은 비운다. LS 조회에 이 값이 없다.
ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS value Nullable(UInt64) CODEC(ZSTD(1));

-- 전날 종가와의 차이(원, 부호 있음)
ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS change Nullable(Int32) CODEC(ZSTD(1));

-- 채운 체결인데 KRX와 NXT 가운데 어느 쪽이 먼저인지 몰라 순서를 추정했으면 true
ALTER TABLE {db}.ticks_trade ADD COLUMN IF NOT EXISTS order_estimated Bool DEFAULT false;

-- 끝난 날의 1분봉. 읽을 때 FINAL을 붙인다.
CREATE TABLE IF NOT EXISTS {db}.candles_minute
(
    code            LowCardinality(String),
    time            DateTime('Asia/Seoul'),                       -- 봉이 시작한 시각
    bar_close_time  DateTime('Asia/Seoul'),
    session         LowCardinality(String),                       -- pre / regular / after
    open            Int64,
    high            Int64,
    low             Int64,
    close           Int64,
    volume          Int64,                                        -- 누적 거래량의 차이로 센 값
    traded_value    Int64,                                        -- 원
    prev_close      Nullable(Int64),                              -- 직전 거래일의 KRX 정규장 종가. 모르면 비운다
    saved           DateTime('Asia/Seoul') DEFAULT now()
)
ENGINE = ReplacingMergeTree(saved)
ORDER BY (code, time);

-- 봉의 거래량 합이 그날 마지막 누적 거래량과 모두 맞은 날만 적는다. 읽을 때 FINAL을 붙인다.
CREATE TABLE IF NOT EXISTS {db}.candles_minute_days
(
    day    Date,
    bars   UInt64,
    saved  DateTime('Asia/Seoul') DEFAULT now()
)
ENGINE = ReplacingMergeTree(saved)
ORDER BY day;
