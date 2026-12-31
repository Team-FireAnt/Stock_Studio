-- 화면과 백테스트에 필요해서 더한 작은 표. 명세에 없는 것이라 팀이 확인하기 전의 모양이다. 여러 번 돌려도 된다.

-- 일봉(docs/interfaces.md 7장). 1분봉 저장이 끝난 날마다 한 줄씩 더한다. 읽을 때 FINAL을 붙인다.
-- 종가는 저녁 8시까지의 마지막 체결가이고, prev_close는 바로 앞 일봉의 종가다. 가격과 거래량은 지금 주식 수에 맞춘 값이다. 1분봉은 고치지 않는다.
CREATE TABLE IF NOT EXISTS {db}.candles_day
(
    code          LowCardinality(String),
    day           Date,
    open          Int64,
    high          Int64,
    low           Int64,
    close         Int64,
    volume        Int64,
    traded_value  Int64,
    prev_close    Nullable(Int64),
    saved         DateTime('Asia/Seoul') DEFAULT now()
)
ENGINE = ReplacingMergeTree(saved)
ORDER BY (code, day);

-- 액면분할처럼 주식 수가 바뀐 종목과 날짜(명세 2번 "처음 한 번 채울 것"). 백테스트는 이 목록만 보고, 그날이 든 기간을 거절한다. 읽을 때 FINAL을 붙인다.
-- 잘못 찾은 날은 지우지 않고 ratio가 1인 줄을 더한다. source가 hand인 줄은 프로그램이 고치지 않는다.
CREATE TABLE IF NOT EXISTS {db}.share_changes
(
    code    LowCardinality(String),
    day     Date,                                                 -- 새 주식 수로 거래된 첫날
    ratio   Float64,                                              -- 앞의 가격 / 새 가격. 1주를 5주로 나누면 5
    source  LowCardinality(String),                               -- ticks(체결의 기준 가격) / daily(LS 일봉과 견줌) / hand(사람)
    saved   DateTime64(6, 'Asia/Seoul') DEFAULT now64(6)
)
ENGINE = ReplacingMergeTree(saved)
ORDER BY (code, day);

-- 종목 이름, 시장, 회사 정보. 운영 서버에 이미 있는 stocks 표와 이름이 겹치지 않게 따로 둔다. 읽을 때 FINAL을 붙인다.
CREATE TABLE IF NOT EXISTS {db}.stock_info
(
    code           String,
    name           String,
    market         LowCardinality(String),                        -- KOSPI / KOSDAQ
    sector         Nullable(String),
    summary        Nullable(String),
    founded        Nullable(Date32),
    ceo            Nullable(String),
    homepage       Nullable(String),
    listed_shares  Nullable(UInt64),
    updated        DateTime64(6, 'Asia/Seoul') DEFAULT now64(6)
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY code;

-- 언론사 이름. 뉴스 표에는 원문 주소만 있어서 주소의 호스트로 찾는다. 없으면 모르는 것이다.
CREATE TABLE IF NOT EXISTS {db}.news_press
(
    host     String,
    name     String,
    updated  DateTime64(6, 'Asia/Seoul') DEFAULT now64(6)
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY host;

-- 빠진 체결의 자리. ticks:fill의 gap, done을 DB 저장 프로그램이 적는다. 데이터 상태 화면과 저녁 채우기가 읽는다.
CREATE TABLE IF NOT EXISTS {db}.tick_gaps
(
    day             Date,
    gap_id          String,
    symbol          LowCardinality(String),
    from_ts         DateTime('Asia/Seoul'),                       -- 빠지기 바로 앞 체결의 시각
    to_ts           DateTime('Asia/Seoul'),                       -- 빠진 뒤 처음 온 체결의 시각
    from_cum        UInt64,                                       -- 앞 체결의 누적 거래량
    to_cum          UInt64,                                       -- 뒤 체결의 누적 거래량
    missing_volume  UInt64,
    state           LowCardinality(String),                       -- open / filled / later
    updated         DateTime64(6, 'Asia/Seoul')
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY (day, gap_id);

-- 프로그램끼리 "어디까지 했는지"를 알리는 작은 표. 예: 저녁 채우기가 끝난 날.
CREATE TABLE IF NOT EXISTS {db}.market_state
(
    name     String,
    value    String,
    updated  DateTime64(6, 'Asia/Seoul') DEFAULT now64(6)
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY name;
