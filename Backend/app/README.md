# 서비스

회원, 전략, 백테스트, 켜 둔 매매 전략, 모의 주문, 거래 헌법, 알림, 공유, 커뮤니티, AI를 맡는다. 할 일은 `Frontend/requirements.md`, 바깥과 주고받는 모양은 `docs/interfaces.md` 4장과 5장을 따른다. 스스로 정한 것은 `결정-기록.md`에 있다.

**진짜 증권사에는 주문을 내지 않는다.** 한국투자증권, 키움증권, 토스증권, LS증권은 "아직 연결할 수 없다"고 답하고, 넣은 키를 저장하지 않는다. 실제 계좌 화면은 지어낸 "시험 증권사"로 본다.

```text
화면 ──/api, /ws/user──> server ──> 시세 서버, 관계 API, Alchemy 컴파일러, Claude API
                           │
                      PostgreSQL <──> trader <── 체결(Redis ticks:trade), 끝난 1분봉(/ws/market)
                           │             └──> 전략마다 alchemy-vm 하나
                           └──> backtest_worker <── 1분봉 파일(var/bars)
```

세 프로그램은 서로 부르지 않는다. PostgreSQL에 적고, 바뀐 것의 번호만 `NOTIFY`로 알린다. 그래서 어느 하나를 껐다 켜도 나머지는 그대로 돈다.

## 켜 보기

맨 위의 `./dev.sh up`이 모두 켠다. 하나씩 켜려면 저장소, 시세 프로그램, 관계 API를 먼저 켜고 `Backend/`에서 돌린다. `CLOCK_OFFSET_SECONDS`는 시세 프로그램과 같아야 한다.

```bash
./.venv/bin/python -m app.server            # 18200
./.venv/bin/python -m app.trader            # 둘을 켜도 하나만 일한다. 다른 하나는 기다리다가 이어받는다
./.venv/bin/python -m app.backtest_worker   # 하나가 CPU 하나를 쓴다. 기다리는 사람이 많으면 더 켠다
```

가입 없이 쓸 회원을 만든다. 비밀번호는 물어본다. 내 컴퓨터의 DB가 아니면 만들지 않는다.

```bash
./.venv/bin/python -m app.create_user me@example.com --nickname 새벽
```

확인 메일은 보내지 않고 `Backend/var/outbox/`에 파일로 둔다. `./dev.sh mail`로 마지막 것을 읽는다.

`./dev.sh up`은 켤 때마다 시계를 시험 날 09:30으로 되돌린다. 그때 `python -m app.restart_day`가 앞서 켰을 때 남은 "지금보다 뒤"의 주문, 체결, 켜 둔 전략을 지우고 모의 계좌를 시작 금액으로 돌린다. 전략, 백테스트, 관심 종목, 글, 로그인은 남는다. 손으로 켤 때도 `server`와 `trader`보다 먼저 돌린다. 내 컴퓨터의 시험 시세가 아니면 돌지 않는다.

## 멈추면

| 멈춘 것 | 그동안 | 다시 켜면 |
|---|---|---|
| `server` | 화면이 답을 받지 못한다. 켜 둔 전략과 백테스트는 계속 돈다 | 화면이 다시 붙어 처음부터 읽는다 |
| `trader` | 전략이 판단하지 않고, 기다리는 주문이 체결되지 않는다. 30초가 지나면 화면에 알린다 | 넣었던 줄을 VM에 다시 넣어 같은 상태를 만든다. 이미 낸 주문은 다시 내지 않는다. 60초보다 오래된 봉의 판단으로는 사지 않고, 파는 것은 한다 |
| `backtest_worker` | 줄이 밀린다 | 스스로 꺼지면 하던 일을 줄로 되돌린다. 갑자기 죽으면 30초 뒤 다른 실행 프로그램이 이어받고, 두 번째도 죽으면 실패로 적는다 |
| 시세 서버 | 주문을 받지 않는다. 전략은 봉을 기다리고, 3분이 지나면 알린다 | 빠진 봉을 받아 이어서 판단한다 |
| 수집기, 거래소와의 연결 | 1분이 지나면 시장가 주문을 받지 않는다. 지정가는 기다린다. 전략은 위와 같다 | 위와 같다 |
| 관계 API | 관계를 쓰는 백테스트는 까닭을 남기고 실패한다. 켜 둔 전략은 관계를 모름으로 두고 가격 판단을 이어 간다 | |
| Redis | 기다리는 주문이 체결되지 않고, 손절은 봉의 종가로만 본다 | 멈춘 데부터 이어 읽는다 |
| PostgreSQL | 모두 멈춘다 | DB에 남은 데서 다시 시작한다 |

전략이 스스로 멈추면 까닭을 알림과 기록에 남긴다. 되살릴 기록이 깨졌으면 짐작해서 잇지 않고 멈춘다.

## 설정

주소와 키는 `.env`에서 읽는다. 이름은 `.env.example`에 있다.

| 환경 변수 | 뜻 |
|---|---|
| `SESSION_SECRET` | 로그인과 메일 토큰을 해시할 때 섞는다. 바꾸면 모두 로그아웃된다 |
| `BROKER_KEY_SECRET` | 증권사 키를 잠그는 열쇠. 바꾸면 연결을 다시 해야 한다 |
| `PUBLIC_URL` | 메일의 링크에 쓴다. `https`면 쿠키도 `https`로만 보낸다. 다른 사이트에서 붙는 WebSocket은 거절한다 |
| `MAIL_MODE` | `outbox`면 파일로 두고, `smtp`면 `SMTP_URL`과 `MAIL_FROM`으로 보낸다 |
| `MARKET_SOURCE` | `sample`이면 켤 때 표를 만들고 "시험 증권사"를 더한다 |
| `ANTHROPIC_API_KEY` | 비우면 정해 둔 규칙으로만 답한다 |
| `ALCHEMY_COMPILER`, `ALCHEMY_VM` | 없으면 `Alchemy/target/release/`를 쓴다 |
| `APP_…` | 한도와 간격. 이름과 기본값은 `config.py`에 있다. 예: `APP_BACKTEST_KEEP=100` |

## AI

`ANTHROPIC_API_KEY`가 있으면 Claude Opus 5.6(`APP_AI_MODEL`)을 쓴다. 없거나 AI가 답하지 못하면 정해 둔 말만 알아듣는 규칙으로 답하고, 답의 `mode`가 `"rules"`다.

- 코드는 언제나 컴파일러의 검사를 통과한 것만 준다. 세 번 고쳐도 안 되면 코드 없이 까닭을 말한다. 언어의 설명서는 `Alchemy/guide/ai-guide.md`를 읽는다. 언어가 바뀌면 그 파일만 고치면 된다.
- 종목에 대한 답은 서버가 직접 찾은 사실만 쓴다. AI의 답에 사실에 없는 숫자, 예측, 추천, 까닭이 있으면 버리고 규칙으로 답한다.
- 보내는 것은 사람이 쓴 말, 전략 코드, 종목 이름, 찾은 사실뿐이다. 메일 주소, 별명, 계좌는 보내지 않는다.
- 이 모델은 보낸 내용을 30일 보관하는 조직에서만 쓸 수 있다. 모델이 안전 때문에 답을 거절하면 API가 다른 모델로 넘기게 해 두었다(`claude.py`의 `fallbacks`).
- 규칙에 말을 더하려면 `assistant/rules.py`의 `_CONDITIONS`나 `_ACTIONS`에 한 줄을 더한다.

## 잰 값

2026-12-31에 이 저장소를 만든 노트북(M1 8코어, 16GB, 배터리)에서 지어낸 시세로 쟀다. 저장소와 프로그램을 모두 한 대에 켰다. 운영 서버의 값이 아니다.

전략 100개(종목 10개씩), 백테스트 10건(20종목 1년), 화면 100개(5종목씩)를 함께 돌렸을 때다.

| 잰 것 | 50% | 95% | 가장 늦음 |
|---|---|---|---|
| 봉이 끝난 때부터 주문까지. 봉마다 주문이 400건쯤 | 4.8초 | 6.7초 | 7.1초 |
| 백테스트를 누른 때부터 결과까지. 5분봉 전략이고 한 건에 2.7~3.9초 | 15.5초 | 29.9초 | 29.9초 |

- 주문이 없으면 전략 101개도 봉이 끝나고 2.4~2.9초 안에 판단을 마친다. 주문은 하나에 0.01초 남짓 걸리고 차례로 나간다. 한 봉에 1,000건이 몰리면 마지막 주문은 20.7초 뒤다.
- 실행 프로그램을 둘 켜고 쟀지만 긴 백테스트는 하나씩 돈다. 하나는 짧은 것을 위해 비워 둔다. 사고판 것이 많은 1분봉 전략은 20종목 1년에 6~7초 걸린다.
- 돈이 떨어진 전략은 봉마다 못 산 주문을 내서 결과가 아주 커진다. 이런 주문은 처음 `BACKTEST_KEEP_BLOCKED`번만 목록에 담고 나머지는 세기만 한다. 줄여도 결과가 `BACKTEST_OUTPUT_MB`를 넘으면 종목이나 기간을 줄이라고 답한다.
- 51,796번 사고판 결과는 JSON이 43MB다. 보내는 데 0.2~0.4초 걸리고, 그동안 다른 요청은 0.07초 안에 답한다. 화면은 0.3초쯤 멈췄다가 나온다.
- 화면까지 늦어진 시간은 `../market_data/README.md`에 있다.

다시 재려면 `./dev.sh up`으로 켜 두고 아래를 돌린다. 회원 100명을 만들어 쓰고, 끝나면 만든 것과 함께 지운다.

```bash
CLOCK_OFFSET_SECONDS=$(cat var/run/clock_offset) ./.venv/bin/python -m tests.app.measure --strategies 100 --backtests 10 --days 245 --minutes 2
```

## 시험

```bash
./.venv/bin/python -m pytest tests/app -q -n 6
```

PostgreSQL의 `stockstudio_app_test`와 Redis 2번만 쓴다. Claude API는 부르지 않는다. 시세 서버와 관계 API는 `tests/app/standins.py`의 대역이고, `test_real_alchemy.py`만 진짜 컴파일러와 VM을 쓴다(없으면 건너뛴다).

## 파일

| 파일 | 하는 일 |
|---|---|
| `server.py`, `routes/`, `web.py` | HTTP와 WebSocket. 로그인 확인, 오류의 모양 |
| `shapes.py` | **밖으로 나가는 모양 전부.** 모양이 바뀌면 여기만 고친다 |
| `views.py`, `push.py`, `events.py` | 여러 표와 시세를 함께 읽기, 바뀐 것을 화면에 보내기, 프로그램끼리 알리기 |
| `config.py` | 한도와 간격 |
| `members.py`, `mailer.py`, `throttle.py`, `create_user.py` | 가입, 로그인, 메일, 횟수 제한 |
| `restart_day.py` | 시험 날을 09:30부터 다시 시작할 때 앞선 기록을 되돌린다. 운영에서는 돌지 않는다 |
| `strategies.py`, `watchlist.py`, `share.py`, `community.py`, `alerts.py` | 전략, 관심 종목, 공유, 커뮤니티, 알림 |
| `orders.py`, `matching.py`, `ledger.py`, `accounts.py`, `money.py` | 주문의 순서, 체결 규칙, 돈과 주식을 적기, 잔고와 손익, 원 단위 계산. **돈을 바꾸는 곳은 먼저 계좌의 줄을 잠근다** |
| `constitution.py` | 거래 헌법 |
| `connection.py`, `brokers/` | 증권사 연결. 실제 주문을 붙일 때 `brokers/`에 증권사마다 파일을 더한다 |
| `backtest/`, `backtest_worker.py` | 줄 세우기, 봉을 VM에 넣기, 결과를 화면의 모양으로 바꾸기 |
| `live/`, `trader.py` | 켜 둔 전략, 큐 읽기, 모의 체결 |
| `vm_rows.py`, `trades.py` | 백테스트와 켜 둔 전략이 함께 쓰는 줄 만들기와 성과 계산 |
| `assistant/` | 말로 전략 만들기, 종목에 대해 묻기 |
| `clients/` | 시세 서버, 관계 API, Alchemy를 부르는 길 |

표는 `DB/postgres/app/*.sql`이다. 여러 번 적용해도 같은 결과가 나와야 하고, 있던 칸은 지우거나 고치지 않는다. 시험 자료로 켜면 새로 생기거나 바뀐 파일만 적용한다(`db.py`).

## 사람에게 열기 전에

1. **증권사.** 주문, 정정, 취소, 잔고, 체결 통보가 어떻게 답하는지 증권사마다 공식 문서와 모의 투자로 확인한다. 연결할 때 받는 칸(앱 키, 비밀 키, 계좌번호)도 임시다. 주문을 보냈는데 답을 받지 못했을 때 다시 묻는 방법을 먼저 정한다. 같은 주문이 두 번 나가면 안 된다.
2. **메일.** `MAIL_MODE=smtp`는 진짜 메일 서버로 보내 본 적이 없다.
3. **AI.** 진짜 Claude API를 불러 본 적이 없다. 키를 넣고 화면의 예시 문장부터 해 본다. 부를 때마다 돈이 든다.
4. **표.** `MARKET_SOURCE=live`에서는 프로그램이 표를 만들지 않는다. `DB/postgres/app/*.sql`을 이름 순서대로 사람이 돌린다.
5. **앞단 서버.** `https`를 붙이고 `X-Forwarded-For`를 넘긴다. 넘기지 않으면 모든 사람이 한 주소로 보여 로그인 횟수 제한에 함께 걸린다. 다른 컴퓨터에 두면 uvicorn이 믿을 주소(`FORWARDED_ALLOW_IPS`)도 정한다.
6. **백업.** PostgreSQL과 `Backend/var/results`를 함께 백업한다. 결과 파일이 없으면 목록에는 있는데 열리지 않는다.
7. **쉬는 날.** `Backend/shared/holidays.json`에 2027년을 채운다. 없으면 쉬는 날에도 주문을 받는다.
