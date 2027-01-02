-- 있던 표. `인프라 명세/schema.sql`을 그대로 옮겼다. 칸을 지우거나 바꾸지 않는다.
-- 여러 번 돌려도 된다. {db}는 돌리는 쪽이 데이터베이스 이름으로 바꾼다(market_data/schema.py).

-- 실시간 틱 저장 스키마.
-- 종목별 파티션은 쓰지 않는다. 월 파티션 + ORDER BY (symbol, ts) 로 종목별 조회 범위를 줄인다.
-- 실행: python -m tick_collector init-db

CREATE DATABASE IF NOT EXISTS {db};

-- 체결 틱
CREATE TABLE IF NOT EXISTS {db}.ticks_trade
(
    symbol      LowCardinality(String),                          -- 단축 종목코드 (예: 005930)
    ts          DateTime64(3, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- 거래소 체결 시각 (LS 는 초 단위까지 준다)
    recv_ts     DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- 수집기 수신 시각
    source      LowCardinality(String),                          -- 수집한 증권사 (현재 LS 만)
    key_id      LowCardinality(String),                          -- 수집에 쓴 API 키 식별자 (예: jjy_LS)
    venue       LowCardinality(String),                          -- 체결이 일어난 거래소: KRX / NXT
    price       UInt32 CODEC(Delta, ZSTD(1)),                    -- 체결가 (원)
    volume      UInt32 CODEC(ZSTD(1)),                           -- 체결 수량
    side        Enum8('unknown' = 0, 'buy' = 1, 'sell' = 2),     -- 체결 방향
    cum_volume  UInt64 CODEC(Delta, ZSTD(1)),                    -- 당일 누적 거래량 (없으면 0)
    raw         String CODEC(ZSTD(3))                            -- 증권사 원본 메시지 (STORE_RAW_TRADE=1 일 때)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(ts)
ORDER BY (symbol, ts, recv_ts);

-- 호가 스냅샷 (메시지 1건 = 그 시점의 전체 호가)
CREATE TABLE IF NOT EXISTS {db}.ticks_orderbook
(
    symbol            LowCardinality(String),
    ts                DateTime64(3, 'Asia/Seoul') CODEC(Delta, ZSTD(1)),
    recv_ts           DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1)),
    source            LowCardinality(String),
    key_id            LowCardinality(String),
    venue             LowCardinality(String),                    -- UN(KRX+NXT 통합 호가) / KRX
    ask_prices        Array(UInt32) CODEC(ZSTD(1)),              -- 매도호가, 1호가(최우선)부터
    ask_volumes       Array(UInt32) CODEC(ZSTD(1)),
    bid_prices        Array(UInt32) CODEC(ZSTD(1)),              -- 매수호가, 1호가(최우선)부터
    bid_volumes       Array(UInt32) CODEC(ZSTD(1)),
    total_ask_volume  UInt64 CODEC(ZSTD(1)),                     -- 총 매도 잔량
    total_bid_volume  UInt64 CODEC(ZSTD(1)),
    raw               String CODEC(ZSTD(3))                      -- 원본 (STORE_RAW_ORDERBOOK=1 일 때)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(ts)
ORDER BY (symbol, ts, recv_ts);

-- 시장 이벤트: VI 발동·해제, 장 상태, 거래 정지. 봉이 비어 있는 이유를 가릴 때 쓴다.
CREATE TABLE IF NOT EXISTS {db}.market_events
(
    symbol      LowCardinality(String),                          -- 단축 종목코드. 장 상태(market)는 빈 문자열
    ts          DateTime64(3, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- vi 는 거래소 시각, market·halt 는 수집기가 받은 시각
    recv_ts     DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1)),
    source      LowCardinality(String),
    key_id      LowCardinality(String),
    venue       LowCardinality(String),                          -- vi: KRX / NXT, market: KOSPI / KOSDAQ / NXT 등, halt: 빈 문자열
    kind        LowCardinality(String),                          -- vi / market / halt
    state       LowCardinality(String),                          -- vi: off·static·dynamic·both, halt: on·off, market: LS 장 상태 코드(jstatus)
    price       UInt32 CODEC(ZSTD(1)),                           -- VI 발동 가격 (원). 없으면 0
    raw         String CODEC(ZSTD(3))                            -- 증권사 원본
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(ts)
ORDER BY (kind, symbol, ts, recv_ts);

-- 지수 (tick_collector/indices.py). 지금은 코스피와 코스닥만 웹소켓으로 받는다.
CREATE TABLE IF NOT EXISTS {db}.market_index
(
    code         LowCardinality(String),                          -- LS 코드 (예: 001 코스피, NAS@IXIC 나스닥, USDKRWSMBS 원/달러)
    ts           DateTime64(3, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- 그 값이 나온 시각(한국 시간). tr 이 t3521 이면 날짜만 맞고 00:00
    recv_ts      DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- 수집기 수신 시각
    source       LowCardinality(String),
    key_id       LowCardinality(String),
    kind         LowCardinality(String),                          -- kr_index / overseas_index / fx / commodity
    name         LowCardinality(String),
    tr           LowCardinality(String),                          -- IJ_, MK2 웹소켓 / t3518 조회 / t3521 조회(날짜만)
    price        Float64 CODEC(ZSTD(1)),
    change       Float64 CODEC(ZSTD(1)),                          -- 전일 대비 (내리면 음수)
    change_rate  Float64 CODEC(ZSTD(1)),                          -- 전일 대비 등락률(%)
    open         Float64 CODEC(ZSTD(1)),                          -- 없으면 0
    high         Float64 CODEC(ZSTD(1)),
    low          Float64 CODEC(ZSTD(1)),
    volume       UInt64 CODEC(ZSTD(1)),                           -- LS 가 준 누적 거래량 그대로 (국내 지수 단위는 확인 필요)
    value        UInt64 CODEC(ZSTD(1)),                           -- LS 가 준 누적 거래대금 그대로 (국내 지수만)
    raw          String CODEC(ZSTD(3))
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(ts)
ORDER BY (code, ts, recv_ts);

-- LS증권 실시간 뉴스 제목. 본문은 t3102로 realkey를 물어 받는다. 20일이 지나면 지워진다.
CREATE TABLE IF NOT EXISTS {db}.ls_news
(
    realkey      String,                                          -- LS 뉴스 키값
    ts           DateTime64(3, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- LS가 준 날짜와 시각
    recv_ts      DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- 수집기가 받은 시각
    source       LowCardinality(String),
    key_id       LowCardinality(String),
    kind         LowCardinality(String),                          -- 뉴스구분자(id)
    title        String CODEC(ZSTD(3)),
    codes        String CODEC(ZSTD(3)),                           -- 종목마다 12자리(앞의 0 여섯, 종목코드 6자리)를 이어 붙인 것
    category_id  String CODEC(ZSTD(3)),                           -- LS 문서에 없는 칸(categoryid)
    code_accu    String CODEC(ZSTD(3)),                           -- LS 문서에 없는 칸(codeaccu)
    raw          String CODEC(ZSTD(3))
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(recv_ts)
ORDER BY (recv_ts, realkey)
TTL toDateTime(recv_ts) + INTERVAL 20 DAY;

-- LS증권 테마와 종목. 날마다 23:40에 그날 것을 모두 받아 쌓는다(Backend/deploy/graph/ls_night.py). 지난 날은 다시 받을 수 없다.
CREATE TABLE IF NOT EXISTS {db}.ls_themes
(
    day         Date,                                 -- 받은 날
    theme_code  LowCardinality(String),
    theme_name  LowCardinality(String),
    symbol      LowCardinality(String),
    recv_ts     DateTime64(6, 'Asia/Seoul')           -- 하루 치는 모두 같다
) ENGINE = ReplacingMergeTree(recv_ts) ORDER BY (day, theme_code, symbol);

-- LS증권 뉴스 본문. 밤마다 그때까지 받은 제목의 것을 받는다.
CREATE TABLE IF NOT EXISTS {db}.ls_news_bodies
(
    realkey  String,                                  -- ls_news의 realkey
    body     String CODEC(ZSTD(3)),                   -- 받은 그대로. 태그가 섞여 있다. 비어 있으면 LS가 본문을 주지 않은 것
    codes    Array(String),                           -- 본문을 물을 때 함께 온 종목. ls_news의 codes보다 넓다
    recv_ts  DateTime64(6, 'Asia/Seoul')
) ENGINE = ReplacingMergeTree(recv_ts) ORDER BY realkey;

-- 뉴스 기사 (python -m news_collector)
-- 발행 시각 순으로 정렬해 저장한다. 시간 순으로 읽으려면 ORDER BY pub_ts, link.
-- 같은 기사가 다시 들어오면 병합될 때 한 행만 남는다. 병합 전 중복까지 없애려면 FROM news_articles FINAL.
CREATE TABLE IF NOT EXISTS {db}.news_articles
(
    pub_ts        DateTime64(0, 'Asia/Seoul') CODEC(Delta, ZSTD(1)), -- 기사가 네이버에 제공된 시각
    link          String CODEC(ZSTD(3)),                          -- 네이버 뉴스 주소 (네이버에 없는 기사는 원문 주소)
    originallink  String CODEC(ZSTD(3)),                          -- 언론사 원문 주소
    title         String CODEC(ZSTD(3)),
    description   String CODEC(ZSTD(3)),                          -- 본문 일부를 잘라 낸 요약 (본문 전체는 API 가 주지 않는다)
    query         LowCardinality(String),                         -- 이 기사를 처음 찾은 검색어
    source        LowCardinality(String),                         -- 수집 경로 (현재 naver 만)
    recv_ts       DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1))  -- 수집기가 받은 시각
)
ENGINE = ReplacingMergeTree(recv_ts)
PARTITION BY toYYYYMM(pub_ts)
ORDER BY (pub_ts, link);

-- 기사 → 종목 연결 (지식 그래프의 간선). 기사 제목·요약에 종목명이 나오면 한 행.
CREATE TABLE IF NOT EXISTS {db}.news_mentions
(
    symbol    LowCardinality(String),                             -- 단축 종목코드
    pub_ts    DateTime64(0, 'Asia/Seoul') CODEC(Delta, ZSTD(1)),
    link      String CODEC(ZSTD(3)),                              -- news_articles.link
    name      LowCardinality(String),                             -- 기사에서 찾은 종목명
    in_title  UInt8,                                              -- 제목에 나왔으면 1, 요약에만 나왔으면 0
    recv_ts   DateTime64(6, 'Asia/Seoul')
)
ENGINE = ReplacingMergeTree(recv_ts)
PARTITION BY toYYYYMM(pub_ts)
ORDER BY (symbol, pub_ts, link);

-- 과거 수집(1,000건)을 마친 검색어와, 검색어별로 지금까지 받은 가장 최신 기사 시각.
CREATE TABLE IF NOT EXISTS {db}.news_progress
(
    query      String,
    watermark  DateTime64(0, 'Asia/Seoul'),
    updated    DateTime64(6, 'Asia/Seoul')
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY query;

-- 공시 목록 (python -m dart_collector). OpenDART 공시검색(list.json)의 한 건이 한 행.
-- 접수일 순으로 정렬해 저장한다. 하루 안에서 올라온 순서는 seq 로 본다: ORDER BY rcept_dt, seq.
-- OpenDART 는 접수 시각을 주지 않는다. live = 1 인 행은 올라온 직후에 받은 것이라 recv_ts 가 공시 시각에 가깝다.
-- 원문 보기: https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}
CREATE TABLE IF NOT EXISTS {db}.dart_disclosures
(
    rcept_dt    Date,                                             -- 접수일
    rcept_no    String CODEC(ZSTD(3)),                            -- 접수번호(14자리)
    seq         UInt32,                                           -- 그날 DART 목록에서 몇 번째로 올라왔는지 (1 이 그날 첫 공시)
    corp_code   String CODEC(ZSTD(3)),                            -- 고유번호(8자리)
    corp_name   String CODEC(ZSTD(3)),
    stock_code  LowCardinality(String),                           -- 종목코드. 비상장이면 빈 값
    corp_cls    LowCardinality(String),                           -- Y 유가, K 코스닥, N 코넥스, E 기타
    report_nm   String CODEC(ZSTD(3)),                            -- 보고서명. [기재정정] 같은 머리말 포함
    flr_nm      String CODEC(ZSTD(3)),                            -- 제출인
    rm          LowCardinality(String),                           -- 비고: 유 코 채 넥 공 연 정 철
    live        UInt8,                                            -- 1 이면 올라온 직후(수집 주기 안)에 받았다
    recv_ts     DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1)) -- 수집기가 받은 시각
)
ENGINE = ReplacingMergeTree(recv_ts)
PARTITION BY toYear(rcept_dt)
ORDER BY (rcept_dt, rcept_no);

-- 고유번호(회사 코드 ↔ 종목코드). 일주일에 한 번 전체를 다시 받는다. 읽을 때는 FROM dart_corps FINAL.
CREATE TABLE IF NOT EXISTS {db}.dart_corps
(
    corp_code      String,
    corp_name      String,
    corp_eng_name  String,
    stock_code     String,                                        -- 상장한 적 없으면 빈 값. 상장폐지된 회사의 코드도 남아 있다
    modify_date    Date,
    updated        DateTime64(6, 'Asia/Seoul')
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY corp_code;

-- 상세 자료 (DS002~DS006 과 기업개황). API 응답의 한 항목이 한 행이고, 내용은 JSON 그대로 data 에 둔다.
-- 예: SELECT JSONExtractString(data, 'nstk_ostk_cnt') FROM dart_details FINAL WHERE api = 'piicDecsn' AND rcept_no = '...'
-- api 값과 항목 이름은 개발가이드 참고: https://opendart.fss.or.kr/guide/main.do?apiGrpCd=DS002 (~DS006)
CREATE TABLE IF NOT EXISTS {db}.dart_details
(
    api         LowCardinality(String),                           -- API 이름 (요청 주소의 마지막 부분, 예: piicDecsn). 기업개황은 company
    corp_code   String CODEC(ZSTD(3)),
    rcept_no    String CODEC(ZSTD(3)),                            -- 이 자료가 나온 공시. 재무지표와 기업개황은 응답에 접수번호가 없어 조회한 공시 번호 또는 빈 값
    bsns_year   UInt16,                                           -- 정기보고서 자료의 사업연도. 그 밖에는 0
    reprt_code  LowCardinality(String),                           -- 11011 사업, 11012 반기, 11013 1분기, 11014 3분기. 그 밖에는 빈 값
    part        LowCardinality(String),                           -- 전체 재무제표의 CFS/OFS, 재무지표 분류 코드, 증권신고서의 묶음 이름
    hash        UInt64,                                           -- data 의 해시. 같은 항목을 다시 받아도 한 행만 남게 한다
    data        String CODEC(ZSTD(3)),                            -- 항목 JSON
    recv_ts     DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1))
)
ENGINE = ReplacingMergeTree(recv_ts)
ORDER BY (api, corp_code, rcept_no, bsns_year, reprt_code, part, hash);

-- 상세 자료를 챙긴 공시. status: ok 받음, missing 여러 번 조회해도 상세 API 에 나오지 않음.
CREATE TABLE IF NOT EXISTS {db}.dart_detail_done
(
    rcept_no  String,
    status    LowCardinality(String),
    requests  UInt16,
    rows      UInt32,
    updated   DateTime64(6, 'Asia/Seoul')
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY rcept_no;

-- 공급계약 공시(단일판매ㆍ공급계약체결·해지)의 계약 내용. 공시 원문의 표에서 읽는다. 읽을 때는 FROM dart_supply_contracts FINAL.
-- 공시는 파는 회사가 내므로 corp_code·stock_code 가 파는 회사, counterparty 가 사는 회사다.
-- 정정 공시도 따로 한 행이다. origin_dt(처음 공시한 날)와 corp_code 로 처음 공시와 이어 본다.
CREATE TABLE IF NOT EXISTS {db}.dart_supply_contracts
(
    rcept_dt      Date,                                           -- 접수일
    rcept_no      String CODEC(ZSTD(3)),                          -- 접수번호
    corp_code     String CODEC(ZSTD(3)),                          -- 공시를 낸 회사
    corp_name     String CODEC(ZSTD(3)),
    stock_code    LowCardinality(String),
    report_nm     String CODEC(ZSTD(3)),                          -- 보고서명. [기재정정] 같은 머리말 포함
    kind          LowCardinality(String),                         -- signed 체결, cancelled 해지
    status        LowCardinality(String),                         -- ok, partial 일부만 읽음, unreadable 못 읽음, missing 원문 없음
    subsidiary    String CODEC(ZSTD(3)),                          -- 자회사가 맺은 계약이면 그 자회사 이름, 아니면 빈 값
    counterparty  String CODEC(ZSTD(3)),                          -- 계약상대. 공시에 적힌 그대로 (종목코드로 바꾸지 않은 이름)
    item          String CODEC(ZSTD(3)),                          -- 판매ㆍ공급계약 구분 또는 내용
    detail        String CODEC(ZSTD(3)),                          -- 세부내용, 체결계약명
    amount        Nullable(Int64),                                -- 계약금액(원). 해지 공시는 해지금액
    sales_ratio   Nullable(Float64),                              -- 최근 매출액 대비 %
    start_dt      Nullable(Date),                                 -- 계약 시작일
    end_dt        Nullable(Date),                                 -- 계약 종료일
    signed_dt     Nullable(Date),                                 -- 계약(수주)일
    cancelled_dt  Nullable(Date),                                 -- 해지일
    origin_dt     Nullable(Date),                                 -- 정정 공시면 처음 공시를 낸 날
    fields        String CODEC(ZSTD(3)),                          -- 표의 [항목, 값] 전부 (JSON)
    recv_ts       DateTime64(6, 'Asia/Seoul') CODEC(Delta, ZSTD(1))
)
ENGINE = ReplacingMergeTree(recv_ts)
ORDER BY rcept_no;

-- 수집 진행 상태: 과거 공시를 어디까지 받았는지, 오늘 키별로 보낸 요청 수 등.
CREATE TABLE IF NOT EXISTS {db}.dart_state
(
    name     String,
    value    String,
    updated  DateTime64(6, 'Asia/Seoul')
)
ENGINE = ReplacingMergeTree(updated)
ORDER BY name;

-- DART 공시 원문. 소송, 시설투자, 최대주주변경, 배당 같은 공시를 받는다(Backend/deploy/graph/dart_past.py).
CREATE TABLE IF NOT EXISTS {db}.dart_documents
(
    rcept_no  String,
    status    LowCardinality(String),                 -- ok, missing(DART에 원문이 없음), broken(압축을 풀지 못함)
    names     Array(String),                          -- 압축 안의 파일 이름
    texts     Array(String) CODEC(ZSTD(3)),           -- 파일마다 받은 그대로의 글. 태그가 섞여 있다
    fields    String CODEC(ZSTD(3)),                  -- 모든 표의 [항목, 값] (JSON). 줄의 마지막 칸이 값, 그 앞 칸이 항목이다
    recv_ts   DateTime64(6, 'Asia/Seoul')
) ENGINE = ReplacingMergeTree(recv_ts) ORDER BY rcept_no;
