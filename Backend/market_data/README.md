# 시세

주가 체결을 받아 저장하고, 1분봉을 만들고, 화면에 실시간으로 보낸다. 구조는 `인프라 명세/틱큐-명세.md`, 바깥과 주고받는 모양은 `docs/interfaces.md` 1~3장과 7장을 따른다. 스스로 정한 것은 `결정-기록.md`에 있다.

**지금 나오는 시세, 종목, 뉴스는 모두 지어낸 것이다.** 진짜 LS증권에는 한 번도 붙어 보지 않았다.

```text
fake_ls ──체결──> collector ──> Redis ticks:trade ──┬──> db_writer ──> ClickHouse ──> minute_store ──> var/bars
   ^                  │                             └──> server ──> 화면(/api, /ws/market)
   └──빠진 체결 조회──┘──호가, VI, 지수, 뉴스 제목──────────> ClickHouse ──> server
```

체결은 큐를 거친다. 그래서 DB 저장이 멈춰도 화면은 계속 나오고, 화면 서버를 다시 켜도 저장은 이어진다.

## 켜 보기

서비스 전체를 한꺼번에 켜려면 저장소 맨 위에서 `./dev.sh up`을 돌린다. 시세만 켜려면 `DB/README.md`대로 저장소 세 개를 켜고 `Backend/`에서 아래를 차례로 돌린다. 네 프로그램은 터미널을 따로 쓰고, `CLOCK_OFFSET_SECONDS`는 모든 터미널에서 같아야 한다.

```bash
# 1. 시계를 시험 날(2026-12-30) 09:30으로 맞춘다
export CLOCK_OFFSET_SECONDS=$(./.venv/bin/python -c "import time; from market_data.sample_market import SampleMarket; print(SampleMarket().live_starts_at - time.time())")

# 2. 지난 기록. 처음 한 번만 30초쯤 걸리고, 다음부터는 바로 끝난다
./.venv/bin/python -m market_data.load_sample

# 3. 시험 날을 08:00부터 지금까지 채운다
./.venv/bin/python -m market_data.load_sample --today

# 4. 켜는 순서는 아무래도 된다. 먼저 켠 것이 기다린다
./.venv/bin/python -m market_data.fake_ls       # 18090. 체결을 빠뜨려 보려면 --drop-rate 0.003
./.venv/bin/python -m market_data.db_writer
./.venv/bin/python -m market_data.collector
./.venv/bin/python -m market_data.server        # 18100

# 저녁(20:05 뒤)까지 켜 둘 때만. 끝난 날의 1분봉을 저장하고 파일로 복사한다
./.venv/bin/python -m market_data.minute_store
```

확인: `curl "localhost:18100/api/bars?code=990010&interval=1m&count=3"`

**09:30부터 다시 시작하기:** 켠 프로그램을 모두 끄고(Ctrl+C) 1, 3, 4번을 다시 한다. 3번은 그날의 줄, 그날의 봉 파일, 큐만 지운다. 지난 기록은 그대로다.

- `load_sample --days 20`은 1분봉을 마지막 20거래일만 넣는다. `--force`는 비우고 다시 넣는다.
- `load_sample`과 표를 만드는 `market_data.schema`는 `MARKET_SOURCE=sample`이고 ClickHouse와 Redis가 이 컴퓨터에 있을 때만 돈다. 스스로 넣지 않은 줄이 있는 데이터베이스에도 손대지 않는다. 터널을 열어 두면 운영 DB도 이 컴퓨터처럼 보이기 때문이다.

## 멈추면

| 멈춘 것 | 그동안 | 다시 켜면 |
|---|---|---|
| `db_writer` | 화면은 그대로다. 큐가 2시간까지 갖고 있고, 5분 밀리면 `ALERT`를 남긴다 | 이어서 저장한다 |
| `server` | 저장은 그대로다 | 오늘 체결을 DB에서 읽고 10분 앞부터 큐를 이어 읽는다. 켜기 전과 같은 봉이 나온다 |
| `collector` | 새 체결이 없다 | 꺼져 있던 동안을 빠진 곳으로 보고 LS에서 다시 받는다. 호가는 다시 받을 수 없다 |
| Redis | 화면이 멈춘다. 체결은 수집기의 메모리에, 20만 건을 넘으면 파일에 쌓인다 | 오래된 것부터 다시 넣는다 |
| Redis의 메모리가 꽉 참 | 위와 같다 | 켤 것이 없다. 수집기가 5초마다 오래된 것을 지우고, 자리가 나면 스스로 다시 넣는다 |
| ClickHouse | 새 체결과 오늘 봉은 그대로 나온다. 지난 봉과 호가는 503이거나 멈춘다 | 큐에 남은 것부터 저장한다 |
| `minute_store` | 그날이 백테스트에서 빠진다 | 지난 10거래일 가운데 빠진 날을 저장한다. 하루만 하려면 `--day 2026-12-30`, 파일 복사만 하려면 `--copy` |

### 멈춘 것을 알리기

`python -m market_data.watcher`가 1분마다 확인한다. 세 번 이어서 잘못되면 한 번, 돌아오면 한 번 알린다. 시험에서는 보내지 않고 `Backend/var/alerts`에 파일로 둔다. `./dev.sh up`으로 켜면 함께 켜진다.

| `MARKET_WATCH`에 적는 이름 | 보는 것 |
|---|---|
| `queue`, `storage` | Redis와 ClickHouse가 답하는지 |
| `trades` | 체결이 1분 넘게 없는지. 거래일 08:00~20:00 가운데 원래 조용한 08:50~09:00과 15:20~15:40은 뺀다 |
| `storing` | 저장이 5분 넘게 밀렸는지 |
| `minute_bars` | 자정이 지나도 그날의 1분봉이 저장되지 않았는지 |
| `market_server`, `graph_server` | 서버가 답하는지 |
| `app_server` | 서버가 답하는지. 전략 실행과 백테스트 실행 프로그램도 이 서버에 물어본다 |

기본은 모두 본다. 꺼진 서버는 스스로 알릴 수 없으므로, 서버가 둘이면 양쪽에 켜고 서로의 것만 적는다. 두 서버가 함께 꺼지는 것은 AWS CloudWatch로 본다(명세 6번).

## 일부러 고장 내기

가짜 LS의 스위치다. 여러 개를 한 번에 보내도 된다.

```bash
curl -X POST localhost:18090/control -d '{"drop_next": {"code": "990010", "count": 5}}'
```

| 스위치 | 하는 일 |
|---|---|
| `{"drop_rate": 0.003}` | 체결을 그 비율로 빠뜨린다 |
| `{"drop_next": {"code": "990010", "count": 5}}` | 그 종목의 다음 5건을 빠뜨린다 |
| `{"delay_next": {"code": "990010", "count": 5, "seconds": 3}}` | 다음 5건을 3초 늦게 보낸다 |
| `{"hold": 10}` | 10초 모았다가 한꺼번에 보낸다 |
| `{"burst": {"code": "990010", "count": 14000}}` | 2초 뒤 1초에 14,000건을 몰아넣는다 |
| `{"cut": 1}`, `{"cut": 0}` | 연결을 하나, 모두 끊는다 |
| `{"refuse": 20}` | 20초 동안 연결을 받지 않는다 |
| `{"reject": {"tr_key": "U990010   ", "times": 1}}` | 그 등록을 한 번 거절한다 |
| `{"max_sessions": 0, "cut": 0}`, `{"max_sessions": null}` | 모두 끊고 다시 붙을 때 연결 수 초과(`[10011]`)를 낸다, 되돌린다 |
| `{"reject_queries": 3}`, `{"query_seconds": 2}` | 조회를 세 번 거절한다, 답을 2초 늦춘다 |

`GET /control`은 보낸 수, 빠뜨린 체결, 1초에 가장 많이 등록한 수를 보여 준다.

## 설정

주소와 키 이름은 `.env`에서 읽는다. 나머지 숫자는 `config.py`에 기본값과 까닭이 있고, `MARKET_`과 대문자 이름의 환경 변수로 바꾼다.

| 환경 변수 | 기본값 | 뜻 |
|---|---|---|
| `MARKET_TRADE_STORE` | `queue` | `collector`면 수집기가 체결을 DB에 바로 넣는다. 이때 `db_writer`는 켜지지 않는다 |
| `MARKET_FILL` | `on` | `off`면 빠진 체결을 찾아 적기만 한다 |
| `MARKET_ALLOCATION_FILE` | | 키마다 맡는 종목. `{"키 이름": ["990010", …]}`. 없는 파일을 적으면 처음에 만든다 |
| `MARKET_SERVER_PORT` | `18100` | 서버를 하나 더 켤 때 바꾼다. 큐를 따로 읽어서 다른 것은 고치지 않아도 된다 |
| `MARKET_MAX_CONNECTIONS`, `MARKET_MAX_CONNECTIONS_PER_PERSON` | `500`, `10` | 화면의 연결 수 |
| `MARKET_MAX_TICK_CODES`, `MARKET_MAX_QUOTE_CODES`, `MARKET_MAX_BOOK_CODES` | `20`, `200`, `20` | 연결 하나가 보는 종목 수 |
| `MARKET_EVENING_AT`, `MARKET_EVENING_UNTIL` | `20:05`, `23:30` | 못 채운 체결을 마지막으로 묻는 시간 |
| `MARKET_WATCH`, `MARKET_WATCH_SECONDS` | 모두, `60` | 감시할 것과 간격 |
| `ALERT_MODE`, `ALERT_TOPIC_ARN` | `outbox`, | `sns`면 AWS SNS의 그 주제로 보낸다 |

## 시험

```bash
./.venv/bin/python -m pytest tests/market_data -q -n 5 --dist worksteal
```

약 1분 걸린다. ClickHouse의 `market_test_*`와 Redis 1번만 쓰므로 켜 둔 시험 시세를 건드리지 않는다. 진짜 LS에 붙는 시험은 없다.

## 잰 값

2026-12-31, 8코어 16GB Mac 한 대에 프로그램과 저장소를 모두 켜고, 다른 일도 함께 돌 때다. 종목은 40개다. 시간은 가짜 LS가 보낸 때부터 WebSocket으로 받은 때까지이고, 0.2초 묶음이 들어 있다. 인터넷을 지나는 시간은 없다. CPU는 코어 하나를 다 쓰면 100%다.

| 조건 | 체결 | 50% | 95% | 가장 늦음 | `collector` | `db_writer` | `server` |
|---|---|---|---|---|---|---|---|
| 09:30, 화면 2개가 20종목씩, 60초 | 1초에 43건 | 0.11초 | 0.22초 | 0.23초 | 2.9%, 49MB | 0.8%, 37MB | 2.7%, 55MB |
| 09:00 개장, 화면 100개가 5종목씩, 60초 | 1초에 195건 | 0.14초 | 0.22초 | 0.27초 | 4.0%, 51MB | 0.9%, 50MB | 6.7%, 63MB |
| 12:55, 화면 100개가 5종목씩. 전략 100개와 백테스트 10건도 함께, 90초 | 1초에 22건 | 0.16초 | 0.25초 | 0.29초 | 2.0%, 39MB | 0.6%, 33MB | 5.1%, 57MB |
| 화면 400개가 20종목씩, 40초 | 1초에 179건 | 0.17초 | 0.64초 | 1.91초 | | | 17.7%, 80MB |
| 한 종목에 1초 14,000건, 화면 20개가 20종목씩 | | 0.20초 | 0.26초 | 0.26초 | 8.1% | 1.9% | 5.1% |

- 다섯 경우 모두 빠지거나 두 번 온 체결이 없었다. 14,000건은 `snapshot`으로 바꿔 보냈고 DB에는 모두 들어갔다.
- 화면 400개의 늦은 꼬리는 400개를 한꺼번에 붙인 재는 프로그램 쪽에서 생겼다. 서버가 스스로 잰 시간은 95%가 0.25초였다.
- 실제는 2,657종목이라 체결이 훨씬 많다. **진짜 종목 수와 다른 컴퓨터의 화면으로는 재지 않았다.**

다시 재려면 네 프로그램을 켜 두고 `./.venv/bin/python -m tests.market_data.measure --seconds 60 --screens 2 --pid server=번호`를 돌린다. 빠진 체결과 두 번 온 체결도 센다. 전략과 백테스트는 `tests.app.measure`로 함께 돌린다(`../app/README.md`).

`server`, `collector`, `db_writer`는 1분마다 받은 수, 늦어진 시간, CPU, 메모리를 로그에 남긴다. 서버가 CPU 70%나 0.5초를 넘으면 `WARNING`이 된다. 이때 서버를 하나 더 켠다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `config.py`, `db.py`, `schema.py` | 설정, ClickHouse 연결, 시험용 표 만들기 |
| `tick.py`, `tick_queue.py` | 체결의 모양, Redis Streams. 다른 큐로 바꾸면 `tick_queue.py`만 고친다 |
| `ls.py` | LS에만 있는 이름, 모양, 한도 전부. 다른 증권사로 바꾸면 이 파일만 고친다 |
| `collector.py`, `queue_sender.py`, `tables.py` | 받은 것을 나누기, 큐에 넣기, 호가·VI·지수·LS 뉴스 제목을 DB에 넣기 |
| `graph_outbox.py` | LS 뉴스 제목을 그래프 DB에도 따로 넣게 파일로 내놓기. 넣는 일은 `deploy/graph/`가 한다 |
| `halts.py` | 거래 정지 목록을 5분마다 받아 달라진 종목을 저장하기 |
| `gaps.py`, `gap_match.py`, `coverage.py` | 빠진 체결 찾기와 묻기, KRX와 NXT의 순서 맞추기, 채운 구간 기억하기 |
| `db_writer.py`, `trade_store.py` | 큐의 체결을 두 번 넣지 않고 저장하기 |
| `minute_bars.py`, `intervals.py` | 1분봉의 규칙, 긴 봉으로 묶기 |
| `minute_store.py`, `bar_tables.py`, `bar_files.py` | 끝난 날의 1분봉과 일봉, 백테스트가 읽는 파일 |
| `share_changes.py` | 액면분할처럼 주식 수가 바뀐 종목과 날짜의 목록. 체결로 만든 날을 잘못 찾았으면 표에 `source`가 `hand`인 줄을 더하고 `minute_store --day 그날`을 돌린다. 앞날의 일봉도 되돌린다 |
| `old_bars.py` | LS에서 받아 둔 옛 봉(2026-01-02~12-24)을 우리 표로 한 번 옮긴다 |
| `server.py`, `hub.py`, `shapes.py` | HTTP, WebSocket, **밖으로 나가는 모양 전부** |
| `live_market.py`, `live_tables.py`, `history.py` | 오늘의 체결(메모리), 호가와 지수, 지난 시세 |
| `board.py`, `themes.py`, `status.py`, `answers.py` | 순위와 검색, 테마, 받은 시세의 양, 같은 답 함께 쓰기 |
| `watcher.py`, `operator_mail.py` | 멈춘 것을 찾아 운영하는 사람에게 알리기 |
| `hangul.py`, `prices.py`, `metrics.py` | 초성 찾기, 등락률과 상한가, 얼마나 바쁜지 1분마다 로그에 남기기 |
| `fake_ls.py`, `sample_market.py`, `sample_rows.py`, `load_sample.py` | 가짜 LS, 지어낸 시세, 시험 자료 넣기 |

`bar_files.py`, `intervals.py`, `tick.py`, `tick_queue.py`는 `Backend/app`도 가져다 쓴다. 고치기 전에 알린다.

## 진짜 LS와 운영 서버에 붙이기 전에

1. 장이 없는 날에 한다. 같은 키로 두 수집기가 붙으면 지금 도는 수집기가 끊긴다.
2. `결정-기록.md`의 "확인 필요"를 LS 문서나 저장된 원본으로 하나씩 맞춰 본다. 틀리면 `ls.py`만 고친다.
3. `DB/clickhouse/*.sql`은 사람이 읽고 직접 돌린다. 프로그램은 운영 DB의 표를 만들거나 바꾸지 않는다.
4. `stock_info`(종목 이름과 시장)와 `news_press`(언론사 이름)를 채운다. 비어 있으면 이름 자리에 코드가 나온다.
   지난 봉은 장이 끝난 저녁에 `python -m market_data.old_bars`로 한 번 옮긴다. 1분봉과 일봉, 액면분할 목록이 함께 채워진다. 장이 열리면 스스로 멈추고, 다시 돌리면 이어서 한다. **지어낸 표로만 시험했다.** 끝나면 `share_changes`에 적힌 날이 실제 액면분할과 맞는지 훑어본다. 틀린 것은 `ratio` 1, `source` `hand`인 줄을 더하고 `minute_store --copy`를 돌린다.
5. `Backend/shared/holidays.json`에는 2026년과 2027년 1월 1일의 휴장일만 있다. **2027년 휴장일을 거래소 공지로 채운다.** 없으면 쉬는 날에 새 거래일을 시작해 화면이 빈다.
6. 운영에서는 `CLOCK_OFFSET_SECONDS=0`, `MARKET_SOURCE=live`다. 키는 `{이름}_LS_app_key`, `{이름}_LS_app_secret`에 두고 `LS_KEYS`에는 이름만 적는다.
7. 명세의 "옮기는 순서"대로 처음에는 `MARKET_TRADE_STORE=collector`, `MARKET_FILL=off`로 켜고 지금 수집기의 결과와 견준다.
8. 알림을 메일로 받으려면 AWS SNS에 주제를 만들어 받을 사람을 넣고, `pip install -e '.[aws]'` 뒤에 `ALERT_MODE=sns`, `ALERT_TOPIC_ARN`을 채운다. 키는 적지 않고 서버에 그 주제로 보낼 권한만 준다. **진짜 SNS로는 보내 보지 않았다.**
9. 프로그램이 꺼지면 다시 켜 주는 일은 서버의 설정에 맡긴다. 서버에서는 `Backend/Dockerfile`로 이미지를 만들어 컨테이너로 돌린다. `Backend/deploy/up.sh`가 시세 서버와 1분봉 저장을 켜고, 꺼지면 도커가 다시 켠다. 수집기와 db_writer는 아직 넣지 않았다. `Backend/deploy/compare.py`는 큐로 만든 봉이 DB의 체결과 같은지 본다.
10. LS증권의 시세를 남에게 보여 줘도 되는지 약관을 확인한다.
