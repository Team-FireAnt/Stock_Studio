# 폴더 사이의 약속

폴더를 나눠 맡아도 서로 맞물리게 하려고, 폴더끼리 주고받는 것만 적는다. 폴더 안에서만 쓰는 것은 그 폴더의 `README.md`에 있다.

- 명세에 모양이 있으면 **명세가 먼저다.** 화면이 받는 모양은 `Frontend/requirements.md` 8장, 언어와 VM은 `Alchemy/Alchemy-Compiler-VM-Spec-수정본.md`, 관계 자료는 `knowledge-graph-spec.md`, 큐와 저장은 `인프라 명세/틱큐-명세.md`를 따른다.
- **지식 그래프의 JSON은 화면이 받는 것도 `knowledge-graph-spec.md` 10절을 따른다**(2026-12-31에 정함). 화면 명세 8.2의 "지식 그래프"는 10절에 없는 계약, 공시의 말, 함께 움직인 날을 더 읽는 데에만 쓴다. 6절의 `/relations`다.
- 이 문서는 명세가 "모양을 적지 않았다"고 한 것과, 명세끼리 다른 곳을 어떻게 이었는지를 적는다. **팀이 확인하기 전의 약속이다.** 바꾸려면 쓰는 쪽과 주는 쪽을 함께 고친다.
- 바깥 모양으로 바꾸는 코드는 폴더마다 한 파일에 모은다. 시세 `Backend/market_data/shapes.py`, 서비스 `Backend/app/shapes.py`, 관계 `KG/knowledge_graph/api/shapes.py`, VM `Alchemy/vm/src/browser.rs`.

## 1. 프로그램

| 프로그램 | 폴더 | 켜는 방법 | 시험용 포트 |
|---|---|---|---|
| Redis, ClickHouse, PostgreSQL | `DB/` | `docker compose` (`realtime-test-*`) | 16379, 18123, 15432 |
| 가짜 LS 서버와 가짜 체결 | `Backend/` | `python -m market_data.fake_ls` | 18090 |
| 수집기(빠진 체결 채우기 포함) | `Backend/` | `python -m market_data.collector` | |
| DB 저장 | `Backend/` | `python -m market_data.db_writer` | |
| 1분봉 저장, 봉 파일 복사 | `Backend/` | `python -m market_data.minute_store` | |
| 시세 서버 | `Backend/` | `python -m market_data.server` | 18100 |
| 서비스 서버(회원, 전략, 주문, 알림) | `Backend/` | `python -m app.server` | 18200 |
| 전략 실행과 모의 체결 | `Backend/` | `python -m app.trader` | |
| 백테스트 실행 | `Backend/` | `python -m app.backtest_worker` | |
| 감시와 알림 | `Backend/` | `python -m market_data.watcher` | |
| 그래프 서버(beyond4j)와 관계 API | `KG/` | `python -m knowledge_graph.graph_server` | 18300(HTTP), 18301(VM용 TCP) |
| 화면 | `Frontend/` | `npm run dev` | 5273 |

- 모두 `127.0.0.1`에만 연다. 주소와 비밀번호는 환경 변수로만 받는다. 이름은 `.env.example`에 있다.
- 화면은 주소를 하나만 안다. `/api/*`와 `/ws/*`를 개발 때는 Vite가, 운영에서는 앞단 서버가 나눠 보낸다(3장, 4장의 표).

### 시각

- 모든 서버 프로그램은 `Backend/shared/clock.py`의 `now()`만 쓴다. `CLOCK_OFFSET_SECONDS`를 더한 시각이다. 장이 쉬는 날이나 밤에도 시험 자료로 장중을 흉내 낼 때 쓴다. 운영에서는 0이다.
- 화면은 자기 컴퓨터의 시각을 쓰지 않고 서버가 준 `t`에 맞춘다(FE-SHELL-09).

### 시험 자료

- 가짜 LS 서버가 주는 종목, 가격, 기사, 공시, 계약은 **모두 지어낸 것이다.** 실제 회사 이름을 쓰지 않는다. 종목 코드는 `99`로 시작하는 6자리다. 목록은 `Backend/shared/sample_companies.json` 하나에 두고 시세와 관계가 함께 읽는다.
- 시험 자료를 쓰는 동안 `GET /api/market/state`의 `source`가 `"sample"`이고, 화면은 늘 "시험 시세"라고 적는다.

## 2. 모든 HTTP와 WebSocket의 규칙

- Frontend 명세 8.1을 따른다. 시각은 Unix 초, 비율은 %, 종목은 `code`, 없음은 `[]`, 모름은 `null`, 나눠 받는 목록에는 `more`.
- 실패하면 HTTP 상태와 함께 `{"error": {"code": "not_verified", "message": "사람이 읽을 한 문장"}}`을 준다. `code`는 화면이 가르는 이름, `message`는 그대로 보여 줄 문장이다.
- 로그인은 쿠키 `ss_session`(HttpOnly, SameSite=Lax)이다. `GET`이 아닌 요청에는 머리글 `X-Requested-With: stock-studio`가 있어야 한다. 없으면 403이다.
- 로그인이 필요한데 안 했으면 401 `login_required`.
- 요청의 큰 답은 gzip으로 보낸다.

## 3. 시세 서버 `/api/*`, `/ws/market`

로그인하지 않아도 읽는다. `[8.2]`는 Frontend 명세 8.2의 모양 그대로다.

| 주소 | 답 |
|---|---|
| `GET /api/market/state` | 아래 "장 상태" |
| `GET /api/market/days?from=&to=` | `{"days": [{"day": "2026-12-30", "ready": true}]}`. 시세가 있는 거래일. `ready`는 1분봉 저장이 끝난 날(백테스트에 쓸 수 있는 날) |
| `GET /api/stocks?codes=A,B` | `{"stocks": [종목 [8.2]]}`. 200개까지 |
| `GET /api/stocks/search?q=&limit=20` | `{"stocks": [종목]}`. 이름, 초성, 코드. 맞는 정도, 거래대금 순 |
| `GET /api/stocks/{code}` | 아래 "종목 상세" |
| `GET /api/ranking?by=&market=&theme=&change_min=&change_max=&value_min=&value_max=&price_min=&price_max=&codes=&limit=100` | 아래 "순위" |
| `GET /api/themes` | `{"t": 0, "themes": [{"id": "T1", "name": "…", "change_pct": 1.2, "up": 4, "down": 2, "flat": 0, "value": 0, "codes": ["990010"]}]}`. 모르면 `themes`가 `null` |
| `GET /api/indices` | `{"indices": [{"name": "KOSPI", "value": 0, "change": 0, "change_pct": 0, "t": 0, "up": 0, "down": 0, "flat": 0, "value_traded": 0, "spark": [[t, value]]}]}` |
| `GET /api/bars?code=&interval=&count=600&before=` | 봉 [8.2]. `before`보다 먼저 끝난 봉을 오래된 것부터. `code`에 `KOSPI`, `KOSDAQ`도 된다 |
| `GET /api/bars?code=&interval=&from=&to=` | 끝난 시각이 `from`~`to`(양끝 포함)인 봉. 20,000개까지. 넘으면 `more`가 `true`이고 앞쪽이 잘린다 |
| `GET /api/ticks?code=&count=100&before_cum=` | 틱 [8.2]에 `"more"`. 오래된 것부터. `from_cum`(초과), `to_cum`(이하)으로 구간을, `day`로 날짜를 고른다 |
| `GET /api/orderbook?code=&t=` | 호가 [8.2]. `t`를 빼면 지금. 없으면 `{"code": "…", "t": null, "asks": null, "bids": null, "total_ask": null, "total_bid": null}` |
| `GET /api/trade-stats?code=` | 아래 "체결 통계" |
| `GET /api/flow?code=&day=` | 아래 "거래 현황" |
| `GET /api/news?code=&before=&from=&to=&limit=20` | `{"items": [{"t": 0, "title": "…", "press": "…", "link": "https://…"}], "more": false, "known_from": 0}`. 본문은 주지 않는다. 받는 곳이 없으면 `items`가 `null` |
| `GET /api/disclosures?code=&before=&from=&to=&limit=20` | `{"items": [{"t": 0, "title": "…", "link": "https://…"}], "more": false, "known_from": 0}` |
| `GET /api/data/status?day=` | 아래 "받은 시세의 양" |
| `GET /api/data/days` | `{"days": ["2026-12-30"]}`. 늦은 날부터 |

- 봉 길이 이름은 `1m 3m 5m 10m 15m 30m 60m 120m 240m 1d 1w 1mo 1y`다. 대소문자만 다른 이름을 피하려고 월봉은 `1mo`다. 틱 차트는 `/api/ticks`로 그린다.
- 분봉의 칸은 한국 시각 0시부터 나눈다. `extended=0`을 붙이면 정규장(`regular`) 체결만으로 만든다. 빼면 1이다. 일봉부터는 `extended`를 보지 않는다.
- 일봉의 `t`는 그날 20:00(한국 시각)이다. 주·월·년봉의 `t`는 그 기간의 마지막 거래일 20:00이고, 만들어지는 봉도 달력으로 셈한 마지막 거래일을 쓴다. 화면은 `t`가 똑같은지가 아니라 같은 날·주·월·년인지로 봉을 맞춘다.
- 마지막 줄은 만들어지는 봉일 수 있다. `t`가 지금보다 뒤다. `cum_volume`은 마지막 봉이 **지금 거래일의** 누적 거래량을 얼마까지 반영했는지다. 그 거래일의 체결이 아직 들어 있지 않으면 0이다. 화면은 이보다 뒤의 틱만 더한다.
- 지난 봉의 답은 여러 사람이 함께 쓰도록 서버가 기억한다.

**장 상태**

```jsonc
{
  "t": 1798592400,          // 서버의 지금
  "day": "2026-12-30",      // 지금 보여 주는 거래일. 쉬는 날이면 마지막 거래일
  "is_today": true,         // day가 오늘인지
  "session": "regular",     // "pre" 08:00~09:00 | "regular" 09:00~15:40 | "after" 15:40~20:00 | "closed"
  "holiday": null,          // 쉬는 날이면 까닭("주말", "연말 휴장"). 아니면 null
  "next_open_t": null,      // 닫혀 있을 때 다음에 열리는 시각
  "last_tick_t": 1798592399,// 마지막 체결 시각. 없으면 null
  "source": "sample"        // "sample" 지어낸 시험 자료 | "live" 받은 시세
}
```

**종목 상세**: 종목 [8.2]에 아래를 더한다. 모르는 칸은 `null`이다.

```jsonc
{
  "open": 0, "high": 0, "low": 0, "upper_limit": 0, "lower_limit": 0,
  "prev_volume": 0, "high_52w": 0, "low_52w": 0,
  "market_cap": null, "listed_shares": null,
  "company": { "sector": "…", "summary": "…", "founded": "1999-03-02", "ceo": "…", "homepage": null },
  "themes": [ { "id": "T1", "name": "…" } ]
}
```

**순위**: `by`는 `value` 거래대금, `volume` 거래량, `rise` 오름, `fall` 내림, `surge` 5분 급등락, `volume_surge` 거래량 급증, `codes` 관심 종목(`codes=`로 준 것만).

```jsonc
{
  "t": 0, "by": "value", "total": 48,          // total은 거르고 남은 종목 수
  "rows": [ {
    /* 종목 [8.2] */ "rank": 1,
    "spark": [71000, 71100],                    // 하루 흐름. 종가 40개까지
    "surge_pct": 1.4,                           // 5분 등락률. 모르면 null
    "volume_ratio": 3.1,                        // 같은 시각까지의 평소 거래량의 몇 배. 모르면 null
    "today": { "count": 2, "title": "…", "link": "https://…", "t": 0 }   // 그날 함께 있던 뉴스·공시. 없으면 { "count": 0 }. 읽지 못했거나, 뉴스나 공시를 받는 곳이 없는데 찾은 것도 없으면 null
  } ]
}
```

**체결 통계**: 화면은 여기에 `cum_volume`보다 뒤의 틱을 더해 간다.

```jsonc
{
  "code": "990010", "day": "2026-12-30", "cum_volume": 1820012,
  "by_price":  { "columns": ["price", "buy", "sell", "unknown"], "rows": [] },
  "by_minute": { "columns": ["t", "buy", "sell"], "rows": [] }     // t는 1분봉의 끝난 시각
}
```

**거래 현황**

```jsonc
{
  "code": "990010", "day": "2026-12-30",
  "investors": null,          // [{ "who": "외국인", "buy": 0, "sell": 0, "net": 0 }] 주. 받는 곳이 없으면 null
  "sides": { "buy": 0, "sell": 0, "unknown": 0 },   // 체결을 매수·매도로 나눈 수량
  "by_half_hour": { "columns": ["t", "buy", "sell"], "rows": [] }
}
```

**받은 시세의 양**

```jsonc
{
  "day": "2026-12-30", "t": 0, "live": true,
  "totals": { "ticks": 0, "orderbooks": 0, "symbols": 0, "active_symbols": 0, "stored_ticks": 0, "minute_bars": 0, "minute_ready": false },
  "by_minute": { "columns": ["t", "ticks", "orderbooks"], "rows": [] },
  "gaps": [ { "code": "990010", "name": "…", "from_t": 0, "to_t": 0, "missing_volume": 0, "state": "open" } ],   // "open" | "filled" | "later". 모르면 null
  "symbols": { "columns": ["code", "name", "ticks", "first_t", "last_t", "cum_volume", "bar_volume", "state"], "rows": [] }   // state: "ok" | "gap" | "quiet"
}
```

### `/ws/market`

틱큐 명세 3번의 `/ticks`와 `/live`를 하나로 합쳤다. 그 절은 "임시값이고 화면 명세를 따른다"고 되어 있다. 묶는 간격(0.2초), 300건·1,000건 규칙, `alive`는 그대로다.

화면이 보낸다. 다시 보내면 통째로 바뀐다.

```jsonc
{ "type": "watch", "ticks": ["990010"], "quotes": ["990020"], "orderbook": ["990010"] }   // 20, 200, 20개까지
```

서버가 보낸다.

| `type` | 담는 것 |
|---|---|
| `hello` | `state`: 장 상태. 연결하면 바로 |
| `snapshot` | `code`, `cum_volume`, `columns`, `rows`: 최근 틱 100개(오래된 것부터). `ticks`에 새로 넣은 종목마다, 그리고 밀려서 건너뛸 때 |
| `ticks` | `columns`, `rows`: 틱 [8.2]. 여러 종목이 섞여 있다. 0.2초마다 |
| `fill` | `ticks`와 같은 모양. 나중에 채운 체결. `cum_volume` 자리에 끼워 넣는다 |
| `bars` | `code`, `interval`: `"1m"`, `columns`, `rows`, `gaps`, `cum_volume`: 방금 끝났거나 고쳐진 1분봉. `ticks`로 보는 종목만. `gaps`는 그 가운데 아직 빠진 체결이 있는 봉의 `t`다. 채워지면 그 봉을 다시 보낸다 |
| `quotes` | `columns`: `["code", "price", "change_pct", "volume", "value", "t"]`, `rows`. 1초마다, 바뀐 종목만 |
| `orderbook` | 호가 [8.2]. 0.2초마다 |
| `indices` | `indices`: 지수 [8.2] 목록. 바뀌면 |
| `market` | `state`: 장 상태. 바뀌면 |
| `alive` | `t`. 1초마다. 3초 동안 안 오면 화면이 다시 연결한다 |
| `error` | `message`. 연결은 그대로다. 연결이 너무 많아 받지 않을 때는 `hello` 없이 이것만 보내고 4429로 닫는다. 화면은 `message`를 보여 주고 30초마다 다시 해 본다 |

## 4. 서비스 서버 `/api/*`, `/ws/user`

표에 "공개"라고 적지 않은 것은 로그인이 필요하다.

### 회원

| 주소 | 하는 일 |
|---|---|
| `GET /api/health` | 공개. `{"trader": true, "backtest_worker": true}`. 주소가 없는 두 프로그램이 살아 있는지. 감시 프로그램이 묻는다 |
| `GET /api/me` | 공개. `{"user": null}` 또는 `{"user": {"id": 1, "email": "…", "nickname": "…", "created": 0}}` |
| `POST /api/auth/signup` | 공개. `{email, password, nickname}` → 202 `{"sent": true}`. 확인 메일을 보낸다 |
| `POST /api/auth/verify` | 공개. `{token}` → 로그인하고 `{"user": …}` |
| `POST /api/auth/resend`, `POST /api/auth/forgot` | 공개. `{email}` → 늘 202. 가입한 주소인지 알려 주지 않는다 |
| `POST /api/auth/reset` | 공개. `{token, password}` → 로그인하고 `{"user": …}` |
| `POST /api/auth/login` | 공개. `{email, password}` → `{"user": …}`. 틀리면 401 `bad_credentials`, 메일 확인 전이면 403 `not_verified`, 너무 잦으면 429 `too_many` |
| `POST /api/auth/logout` | 204 |

메일의 링크는 `/login?verify=토큰`, `/login?reset=토큰`이다.

### 전략

| 주소 | 하는 일 |
|---|---|
| `GET /api/strategies` | `{"strategies": [전략 [8.2]]}`. 화면에 놓인 순서 |
| `POST /api/strategies` | `{name, source}` → 전략 |
| `GET /api/strategies/{id}` | 전략 |
| `PUT /api/strategies/{id}` | `{name?, source?, base_updated}` → 전략. 그사이 다른 곳에서 고쳤으면 409 `conflict`와 `"current": 전략` |
| `DELETE /api/strategies/{id}` | 204. 켜져 있으면 409 `in_use` |
| `POST /api/strategies/{id}/copy` | 전략 |
| `PUT /api/strategies/order` | `{"ids": [3, 1]}` → 204 |
| `GET /api/strategies/examples` | 공개. `{"examples": [{"id": "above-average", "name": "…", "description": "…", "kind": "chart", "source": "…"}]}`. `Alchemy/examples`에서 읽는다 |
| `POST /api/strategies/chat` | `{"messages": [{"role": "user", "text": "…"}], "source": "…", "code": "990010"}` → `{"reply": "…", "source": "검사를 통과한 새 코드 또는 null", "mode": "ai"}`. `mode`는 `"ai"` 또는 AI가 연결되지 않았을 때의 `"rules"` |

### 백테스트

| 주소 | 하는 일 |
|---|---|
| `GET /api/backtests?strategy_id=` | `{"backtests": [백테스트 하나 [8.2]], "count": 3, "limit": 50}`. `result`에는 `summary`만 |
| `POST /api/backtests` | 요청 [8.2] → 202 백테스트 하나. 도는 것이 있으면 409 `running`, 50개면 409 `full`, 코드가 틀리면 422 `bad_source`와 `"check"`: 검사 결과 |
| `GET /api/backtests/{id}` | 백테스트 하나. `result` 전체 |
| `DELETE /api/backtests/{id}` | 204. 도는 중이면 멈추고 지운다 |

`status`는 줄에 서 있을 때도 `"running"`이고 `"queue_ahead"`(앞에 남은 수)를 더한다. 결과에는 8.2에 없는 칸 `"skipped_days"`(1분봉이 아직 저장되지 않아 뺀 날), `"notes"`(결과를 읽기 전에 알릴 문장)를 더한다. 호가 단위에 맞지 않아 내지 않은 주문에는 `"near_prices": [바로 아래, 바로 위의 맞는 가격]`을 더한다(FE-RUN-13).

### 켜 둔 매매 전략

| 주소 | 하는 일 |
|---|---|
| `GET /api/live` | `{"strategies": [켜 둔 매매 전략 [8.2]]}`. 켜진 것과, 마지막으로 꺼지거나 멈춘 것 하나. `state`는 사람이 끄면 `"off"`, 서버가 멈추면(계산하지 못함, 하루 손실 한도) `"error"`이고 까닭은 `ended`에 있다. 전략을 돌리는 프로그램이 답하지 않으면 `errors`에 보여 줄 문장이 오고 `no_data_since`도 그때부터다 |
| `POST /api/live` | 요청 [8.2] → 켜 둔 매매 전략. 이미 켠 것이 있으면 409 `already_on` |
| `DELETE /api/live/{id}` | 끈다 → 켜 둔 매매 전략 |
| `GET /api/live/orders?code=&from=&to=&before=&limit=` | `{"orders": [주문], "more": false}`. 백테스트 결과의 `orders`와 같은 모양에 `id`, `live_id`, `strategy_name`을 더한다. 차트 전략의 `fill.*`에 그대로 넣는다. `filled_t`는 1분봉의 끝난 시각. `had_gap`이 `true`면 판단한 봉에 끝내 채워지지 않은 체결이 있었다 |
| `GET /api/live/report` | `{"holdings": [보유], "trades": [], "equity": {…}, "summary": {…}, "runs": [지난 실행]}`. 명세 8.2 "켜 둔 매매 전략"의 설명대로 `return_pct`는 `null`, `equity`는 손익(원). 가진 주식의 현재가를 모르면 `summary.pnl`도 `null` |

### 계좌와 주문

| 주소 | 하는 일 |
|---|---|
| `GET /api/account` | 아래 "계좌" |
| `POST /api/account/reset` | 모의 계좌를 처음으로 → 계좌. 켜 둔 매매 전략이 있으면 409 `in_use` |
| `GET /api/orders?day=&status=&code=&before=&limit=50` | `{"orders": [주문], "more": false}` |
| `POST /api/orders` | `{code, side, order_type, limit_price, shares, trigger_price}` → 주문. 거래 헌법에 막히면 409 `blocked`와 `"rule"`, 받지 않는 시간이면 409 `closed`, 호가 단위에 안 맞으면 422 `invalid_price`와 `"near": [아래, 위]`, 돈이나 주식이 모자라면 409 `not_enough` |
| `PUT /api/orders/{id}` | `{limit_price?, shares?}` → 주문 |
| `DELETE /api/orders/{id}` | 취소 → 주문 |
| `GET /api/constitution`, `PUT /api/constitution` | 아래 "거래 헌법". `PUT`은 `{"limits": {…}}` |
| `GET /api/connection`, `POST /api/connection`, `DELETE /api/connection` | 계좌 연결 [8.2]. `POST`는 `{broker, values, confirmed: true}` |

**계좌**

```jsonc
{
  "kind": "mock", "broker": null, "t": 0,
  "start_cash": 10000000, "cash": 0, "orderable_cash": 0,
  "stock_value": 0, "total": 0,                 // 현재가를 모르는 보유가 있으면 null
  "pnl": { "today": 0, "unrealized": 0, "realized": 0 },
  "holdings": [ {
    "code": "990010", "name": "…", "shares": 10, "orderable_shares": 10,
    "avg_price": 0, "price": 0, "value": 0, "pnl": 0, "pnl_pct": 0, "weight_pct": 0
  } ]
}
```

**주문**

```jsonc
{
  "id": 1, "code": "990010", "name": "…", "side": "buy", "order_type": "limit",
  "limit_price": 71000, "trigger_price": null,   // 조건 주문이면 이 가격에 닿을 때 주문한다
  "shares": 10, "filled_shares": 4, "avg_price": 71000,
  "status": "partial",                           // "armed" 조건을 기다림 | "waiting" | "partial" | "filled" | "cancelled" | "rejected"
  "ordered_t": 0, "updated_t": 0, "filled_t": null,
  "fee": 0, "tax": 0,
  "fills": [ { "t": 0, "price": 71000, "shares": 4 } ],
  "source": "user", "strategy_name": null, "live_id": null,   // source: "user" | "strategy"
  "account": "mock", "reason": null              // 취소되거나 거절된 까닭. 문장
}
```

**거래 헌법**

```jsonc
{
  "limits":  { "daily_buy": 5000000, "daily_loss": 300000, "order_amount": 2000000, "stock_weight_pct": 30, "repeat_seconds": 30 },
  "pending": { "limits": { "daily_buy": 7000000 }, "from": "2027-01-04" },   // 느슨하게 바꾼 것. 없으면 null
  "used":    { "daily_buy": 0, "daily_loss": 0 },
  "blocked": [ { "t": 0, "code": "990010", "name": "…", "shares": 10, "price": 71000, "rule": "daily_buy", "message": "…", "source": "user" } ]
}
```

### 그 밖

| 주소 | 하는 일 |
|---|---|
| `GET /api/watchlist`, `PUT /api/watchlist` | `{"codes": ["990010"]}`. 놓인 순서 |
| `GET /api/alerts?before=&limit=50` | `{"alerts": [{"id": 1, "t": 0, "kind": "order", "title": "…", "body": "…", "link": "/my/orders", "read": false}], "unread": 3, "more": false}`. `kind`는 `order` `strategy` `backtest` `blocked` `account` |
| `POST /api/alerts/read` | `{"ids": [1]}` 또는 `{"all": true}` → `{"unread": 0}` |
| `GET /api/share?kind=&q=&before=&limit=20` | 공개. `{"posts": [전략 공유의 글 [8.2]], "more": false}` |
| `POST /api/share` | `{title, description, strategy_id, backtest_id}` → 글. 매매 전략인데 같은 코드의 백테스트가 없으면 409 `needs_backtest` |
| `GET /api/share/{id}` | 공개. 글 |
| `POST /api/share/{id}/import` | 내 전략으로 → 전략 |
| `DELETE /api/share/{id}` | 204. 내 글만 |
| `GET /api/community/{code}/posts?sort=latest&before=&limit=20` | 공개. `{"posts": [{"id": 1, "code": "…", "author": "…", "text": "…", "t": 0, "likes": 0, "comments": 0, "liked": false, "mine": false}], "more": false}`. `sort`는 `latest`, `popular` |
| `POST /api/community/{code}/posts` | `{text}` → 글 |
| `DELETE /api/community/posts/{id}` | 204. 내 글만 |
| `PUT /api/community/posts/{id}/like` | `{"liked": true}` → 글 |
| `GET`, `POST /api/community/posts/{id}/comments` | 공개, 로그인. `{"comments": [{"id": 1, "author": "…", "text": "…", "t": 0, "mine": false}]}` |
| `DELETE /api/community/comments/{id}` | 204 |
| `POST /api/ask` | `{code, question}` → `{"answer": "…", "facts": ["…"], "mode": "rules"}`. 저장된 시세와 관계에서 찾은 사실만 |
| `GET /api/graph?id=&at=&kind=&limit=` | 공개. 관계 명세 10.2의 `/graph`. KG의 답을 손대지 않고 전한다. `id`가 없으면 422, 읽을 수 없는 `id`, `at`, `kind`면 400, 그래프 서버가 꺼져 있으면 503 `no_graph` |
| `GET /api/graph/changes?id=&from=&to=` | 공개. 관계 명세 10.3의 `/graph/changes`. 위와 같다 |
| `GET /api/relations?code=&t=` | 공개. 계약, 공시의 말, 함께 움직인 날. KG의 `/relations` |
| `GET /api/relations/history?code=&from=&to=` | 공개. 기간 동안의 관계 [8.2]. KG의 `/relations/history`. 화면의 VM에 넣는다 |

### `/ws/user`

화면이 `{"type": "watch", "community": ["990010"], "graph": ["company:990010"]}`을 보낸다. 로그인하지 않아도 붙지만 커뮤니티와 그래프만 받는다.

| `type` | 담는 것 |
|---|---|
| `hello` | `user` |
| `order` | `order`: 주문. 새로 생기거나 바뀌면 |
| `account` | `account`: 계좌. 체결, 취소, 입출금으로 바뀌면 |
| `constitution` | 없음. 한도를 바꿨거나 주문이 막혔으면. 화면이 `/api/constitution`으로 다시 묻는다 |
| `live` | `strategy`: 켜 둔 매매 전략 |
| `backtest` | `id`, `status`, `progress`, `queue_ahead`, `error` |
| `alert` | `alert`, `unread` |
| `community` | `code`, `post_id`, `what`: `"post"` `"comment"` `"like"` `"delete"` |
| `graph` | `changed`: 보고 있는 것 가운데 바뀐 `id`의 목록. 화면이 `/api/graph`로 다시 묻는다 |
| `alive` | `t` |

## 5. Alchemy

### 명령줄

명세 10.2를 따른다. 서비스 서버가 쓰려고 더한 것은 아래뿐이다.

| 더한 것 | 뜻 |
|---|---|
| `alchemy-compiler check --json SOURCE` | 검사 결과(명세 4.10, 화면 명세 8.2 "코드 검사의 결과")를 JSON 한 줄로. `SOURCE`가 `-`면 표준입력 |
| `alchemy-vm … --json --hits` | Report에 `condition_hits`(화면 명세 8.2)를 더한다 |
| `alchemy-vm … --json --progress` | 표준 오류로 `progress 0.42`를 한 줄씩. 1% 이상 나아갔을 때만 |
| `alchemy-vm … --no-signals` | 결과에서 `signals`를 뺀다. 백테스트와 켜 둔 전략에는 읽는 곳이 없는데, 봉마다 맞는 신호가 있으면 결과가 수백 MB가 된다 |
| `alchemy-vm … --memory-limit MB` | 지표와 모은 결과가 이만큼을 넘게 쓰면 그 봉에서 까닭을 알리고 끝난다(명세 11.1의 실행별 상한). 실제로 쓰는 메모리는 이것의 1.5배까지 갈 수 있다 |
| `alchemy-vm STRATEGY --stream --external-fills` | 장중 실행. VM이 체결을 흉내 내지 않고 주문 의도만 내며, 체결은 계좌 쪽이 알려 준다(명세 7.5, 5.9의 `apply`) |

바이너리 자리는 환경 변수 `ALCHEMY_COMPILER`, `ALCHEMY_VM`이고, 없으면 `Alchemy/target/release/`를 본다.

`--external-fills`의 표준입력은 한 줄에 하나다. TSV 헤더 다음부터 봉은 TSV 줄이고, `{`로 시작하는 줄은 아래 JSON이다. 줄마다 답 JSON이 한 줄 온다.

```jsonc
// 체결이나 끝남을 알린다. 한 주문이 나뉘어 체결되면 여러 번 온다
{"type": "order", "order_id": "3", "status": "filled", "shares": 4, "price": 71000, "fee": 42, "tax": 0, "t": 1798592460}   // status: "filled"(이번에 체결된 수량) | "closed"(남은 수량이 취소·만료·거절됨. "reason" 포함)
// 보유 종목의 시장 체결. 체결가 손절 판단에만 쓴다(명세 8장)
{"type": "tick", "code": "990010", "price": 70100, "cum_volume": 1820012, "t": 1798592461}
// 켤 때 계좌에 이미 있던 이 전략의 보유
{"type": "position", "code": "990010", "shares": 10, "avg_entry_price": 71000}
```

답은 명세 10.6의 스트림 결과에 `intents`를 더한 것이다.

```jsonc
"intents": [ { "order_id": "3", "code": "990010", "side": "buy", "shares": 10, "order_type": "limit", "limit_price": 71000, "expires_t": 1798592760, "reason": "strategy", "ordered_at": 1798592400, "signal_price": 71000, "conditions": [] } ]
```

명세 10.5와 10.6에 없는데 더한 칸이다. 서비스 서버가 읽으므로 이름을 바꾸면 함께 고친다.

| 칸 | 있는 곳 | 뜻 |
|---|---|---|
| `cancels` | `--external-fills`의 모든 답 | 손절이 먼저라서 거둬 달라는 주문. `[{"order_id", "code", "reason"}]`. 거둔 뒤 `closed`로 알려 주면 남은 수량을 판다 |
| `conditions` | `--external-fills`에서 봉의 답 | 그 봉에서 본 조건마다의 값(화면 명세 8.2의 조건) |
| `rejected` | 받지 않은 줄의 답 | 받지 않은 까닭 한 문장 |
| `fill_id` | 넣는 `filled` 줄. 없어도 된다 | 같은 번호의 체결은 한 번만 센다 |
| `fill_model`, `stop_mode` | 모든 Report | 체결과 손절을 가린 방법. 체결을 밖에서 정하면 `fill_model`은 `null` |
| `order_reason` | `unfilled` | 주문을 낸 까닭(`strategy`, `stop_loss`). `reason`은 체결되지 못한 까닭 |
| `near_prices` | 호가 단위에 맞지 않은 `unfilled` | 바로 아래와 위의 맞는 가격 |
| `is_estimated` | 어림한 체결에만 | 언제나 `true` |
| `trigger` | 체결가로 낸 손절에만 | 손절을 부른 체결. `{"at", "price", "cum_volume"}` |
| `at` | 봉 사이에 일어난 체결과 미체결 | 그 일이 난 시각. `bar_close_time`은 그 일이 든 봉의 마감 |

- `expires_t`는 `intents`에서만 Unix 초이고, 나머지에서는 명세 10.5처럼 RFC 3339 글자다.
- 체결되지 못한 까닭 `reason`에는 명세 5.6의 것과 함께 `cancelled`(손절이 먼저라서 거둔 주문)가 온다.

### 브라우저 `Alchemy/browser/`

`alchemy.js`(ES 모듈), `alchemy.d.ts`, `alchemy.wasm`. 화면은 Worker에서 부른다.

```ts
export function loadAlchemy(wasm: ArrayBuffer | Uint8Array | WebAssembly.Module): Promise<Alchemy>;
interface Alchemy {
  check(source: string): CheckResult;             // 명세 4.10 + 화면 명세 8.2
  run(request: RunRequest): Report;               // 명세 10.4, 10.5
  evaluate(request: EvaluateRequest): Evaluated;  // 화면 명세 8.2 "VM에 넣는 것과 받는 것"
  open(request: EvaluateRequest): { session: number; result: Evaluated };  // 계산을 이어받는다
  push(session: number, bars: Bars[]): Evaluated; // 끝난 봉을 더 넣는다. 새로 넣은 봉의 값만 돌려준다
  peek(session: number, bars: Bars[]): Evaluated; // 만들어지는 봉. 값만 구하고 상태는 그대로다
  close(session: number): void;
}
```

- `bars`는 `[계산할 종목의 봉, 기준 종목의 봉]`이고 모양은 봉 [8.2]다(`{code, interval, columns, rows}`). 봉 길이는 코드의 `candle(…)`과 달라도 된다. 지표는 봉의 순서만 본다(FE-VM-08). 같은 `t`가 이어져도 된다(틱).
- `day_open` `day_high` `day_low` `day_volume` `day_traded_value`는 넣은 봉으로 한국 날짜마다 셈한다.
- `plots[].values`의 값 없는 자리는 JSON에서 `null`이고, `alchemy.js`가 `NaN`으로 바꾼 `Float64Array`를 준다.
- `evaluate`에 `position`을 넣으면 마지막 봉의 조건을 그 보유로 계산하고 체결은 흉내 내지 않는다. 넣지 않으면(`null`) 미리 보기처럼 체결을 흉내 낸다. 이때 현금은 따지지 않는다.
- `relations`는 화면 명세의 "기간 동안의 관계"에서 `relations` 배열이다.
- `conditions[].text`는 코드에 적힌 그대로이고, 카드의 `text`는 변수를 풀어 쓴 글이다. 화면은 변수를 풀어 둘을 짝짓는다(`Frontend/src/alchemy/conditions.ts`).

## 6. 관계 API(KG)

| 주소 | 답 |
|---|---|
| `GET /graph?id=&at=&kind=&limit=` | 관계 명세 10.2의 칸 그대로 |
| `GET /graph/changes?id=&from=&to=` | 관계 명세 10.3의 칸 그대로 |
| `/graph/live`(웹소켓) | `{"changed": ["company:990010"], "no": 501}`. `changed`가 `null`이면 무엇이든 바뀌었을 수 있으니 보던 것을 모두 다시 묻는다 |
| `GET /graph/impact?id=event:77&at=` | 사건 뒤에 회사들이 함께 움직였는지. 주가가 있어야 해서 `/graph`와 나눴다 |
| `GET /relations?code=&t=` | 화면 명세 8.2 "지식 그래프". 10절에 없는 `contracts`, `keywords`, `co_movement`를 읽는 데 쓴다 |
| `GET /relations/history?code=&from=&to=` | 화면 명세 8.2 "기간 동안의 관계". `from` 때의 모습이 첫 줄 |
| `GET /themes/members?t=` | `{"themes": [{"id": "T1", "name": "…", "codes": ["990010"]}]}`. 시세 서버가 평균을 낸다 |
| `GET /companies/{code}/themes?t=` | `{"themes": [{"id": "T1", "name": "…"}]}` |
| `GET /health` | `{"ok": true, "last_change": 501}` |

- `at`, `from`, `to`는 `2026-05-20T15:30:00+09:00`과 Unix 초를 모두 읽는다. `id`나 `at`, `kind`를 읽을 수 없으면 400이다.
- 명세 10.2의 `detail`은 `event`의 칸 이름만 보기로 적혀 있다. 나머지는 이렇게 지었다. 회사 `code`, `recent_event_count`. 이슈 `started_on`, `last_news_at`, `articles_by_day`(`[{"day": "2026-05-20", "count": 3}]`, 받지 못한 날은 `null`). 테마 `average_change`, `risen_percent`(둘 다 %), `source`.
- `kind`와 `limit`를 빼면 둘레의 사건과 이슈는 최근 30일(`recent_event_days`)의 것만 준다. `counts`에는 옛것도 들어 있어서 화면이 몇 개가 더 있는지 안다.
- TCP 18301은 Alchemy 명세 9.1의 `SUPPLIERS 코드 시각`, `CUSTOMERS 코드 시각`에 한 줄로 답한다. `["990010"]`, `[]`, `null`.
- 함께 움직인 기록의 가격은 ClickHouse의 일봉에서 읽는다.

### 본 것보다 옛 답을 받지 않으려면

그래프 서버가 두 대면 한쪽이 새 관계를 늦게 받아, 새로 고쳤을 때 방금 본 관계가 사라질 수 있다. 번호를 돌려보내면 그 서버가 거기까지 따라온 뒤에 답한다. JSON은 그대로다.

1. 성공한 답(200)마다 머리말 `Graph-Number: 501`이 온다. 몇 번까지 넣은 그래프로 답했는지다. `/health`와 실패한 답에는 없다.
2. 화면은 받은 번호 가운데 **가장 큰 것** 하나를 들고 있다가, 다음 물음에 같은 이름의 머리말로 보낸다. 주소나 회사가 달라도 번호는 하나다.
3. 페이지를 새로 열면 메모리의 번호는 사라지므로 `sessionStorage`에 둔다.
4. `/graph/live`의 `no`도 같은 번호다. 신호를 받고 다시 물을 때 이것까지 견줘 큰 것을 보내면, 알림을 받았는데 아직 옛 그림인 일이 없다.

- 번호를 안 보내면 가진 것으로 바로 답한다.
- 뒤처진 서버는 최대 3초(`catch_up_seconds`) 기다린다. 그래도 못 따라오면 503 `graph_behind`다. 보던 그림은 그대로 두고, 번호도 지우지 말고 잠시 뒤에 다시 묻는다.
- 숫자가 아니면 400이다. DB에 아직 없는 큰 번호는 늦는 것과 가릴 수 없어 3초 뒤 503이다. DB를 옛 백업으로 되돌리면 화면이 든 번호가 더 클 수 있다. 그때는 탭을 새로 열어야 한다.
- **아직 화면까지 이어져 있지 않다.** 서비스 서버(`Backend/app/clients/graph.py`의 `raw`, `Backend/app/routes/others.py`의 `/api/graph`, `/api/graph/changes`, `/api/relations`와 `_passed`)가 이 머리말을 양쪽으로 전해 줘야 쓸모가 생긴다. `/graph/live`의 `no`도 지금은 전하지 않는다.

## 7. 저장하는 곳

| 곳 | 표 | 주인 |
|---|---|---|
| ClickHouse | `DB/clickhouse/*.sql`. 있던 표(`인프라 명세/schema.sql`)에 틱큐 명세 2번의 칸과 표를 더한다 | `Backend/market_data` |
| PostgreSQL `stockstudio_app` | `DB/postgres/app/*.sql` | `Backend/app` |
| PostgreSQL `stockstudio_kg` | `DB/postgres/kg/*.sql`. `원본`, `지식` 스키마 | `KG` |
| Redis | `ticks:trade` `ticks:fill` `ticks:focus` | 틱큐 명세. 호가는 `ticks:book`이 켜지기 전까지 ClickHouse를 거친다 |
| 디스크 `Backend/var/bars` | 종목별 1분봉 파일 | `market_data`가 쓰고 백테스트가 읽는다 |
| 디스크 `Backend/var/results` | 백테스트 전체 결과(압축) | `Backend/app` |

- 일봉은 ClickHouse `candles_day`에 둔다. 칸은 `code, day Date, open, high, low, close, volume, traded_value, prev_close Nullable, saved`이고 `candles_minute`처럼 같은 줄은 나중 것을 쓴다. 1분봉 저장이 끝난 날마다 한 줄씩 더한다. 가격과 거래량은 지금 주식 수에 맞춘 값이라, 액면분할이 있으면 그 종목의 앞날 줄도 바뀐다. 1분봉은 고치지 않는다. 관계 쪽은 이 표를 읽기만 한다. 지수의 하루 값은 `market_index`의 그날 마지막 줄이다.
- 로그인 정보와 사용자의 전략은 관계 자료와 다른 데이터베이스에 둔다(관계 명세 3절).
- 1분봉 파일은 `market_data/bar_files.py`의 함수로만 읽고 쓴다.

```python
MINUTE_BAR = np.dtype([("time", "i8"), ("bar_close_time", "i8"), ("open", "i8"), ("high", "i8"),
                       ("low", "i8"), ("close", "i8"), ("volume", "i8"), ("traded_value", "i8"),
                       ("prev_close", "i8"), ("session", "i1")])   # 시각은 Unix 초, prev_close 모르면 -1, session 0 pre 1 regular 2 after
def read_minute_bars(code: str, first_day: date, last_day: date) -> np.ndarray: ...
def read_bars_before(code: str, day: date, count: int) -> np.ndarray: ...   # day 0시 앞의 마지막 count개. 지표 준비용
def ready_days(first_day: date, last_day: date) -> list[date]: ...
def share_changes() -> dict[str, list[date]] | None: ...   # 액면분할처럼 주식 수가 바뀐 종목과, 새 주식 수로 거래된 첫날. 목록이 아직 없으면 None
```
