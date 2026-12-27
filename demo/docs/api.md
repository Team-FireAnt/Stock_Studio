# 서버 API

주소는 `http://localhost:8100`, WebSocket(`/ws`)을 뺀 모든 경로는 `/api`로 시작한다. 주소마다 받는 인자와 본문은 `/api/openapi.json`에서도 볼 수 있다. JSON의 모양은 [web/src/api/types.ts](../web/src/api/types.ts)에 있는 타입 이름으로 적었다.

- 오류는 HTTP 상태 코드와 `{"detail": "사람이 읽을 한국어 문장"}`이다. 422는 보낸 값이 틀린 것, 404는 그런 종목이나 전략, 주소가 없는 것, 409는 지금은 할 수 없는 것이다. 403은 우리 화면이 아닌 곳에서 보낸 요청이거나(`Host`와 `Origin`은 `localhost`나 `127.0.0.1`의 서버 포트, 또는 개발할 때의 5180 포트여야 한다) 남의 글과 댓글을 지우려 한 것이다. 503은 시세 DB나 저장 파일을 쓸 수 없는 것이고, 부탁한 일은 하지 않은 것이므로 그대로 다시 보내도 된다. 500은 우리가 예상하지 못한 오류이고, 까닭은 서버를 켠 창에 적힌다.
- `at`을 받는 주소는 그 시각(epoch 초)까지 **도착한** 데이터만 쓴다. 디버거가 쓴다.
- 서버는 이 컴퓨터 안(127.0.0.1)에서만 열린다. 로그인은 없다.
- 한 번에 받을 수 있는 수: `/candles`의 `count`는 2,000, `/trades`의 `limit`은 1,000, `/ranking`의 `limit`은 3,000까지다. 더 크게 적으면 오류 없이 여기까지만 준다. `/orders`의 `limit`은 1~500이고(안 적으면 100) 벗어나면 422다. `/alerts`는 언제나 최근 100개를 최신부터 준다.
- 보낼 수 있는 값: `cash`는 100,000~10,000,000,000원, `fee_pct`는 0~1, `leader_pct`와 `follow_pct`는 0보다 크고 30 이하, `within_min`은 1~180이다. 코드는 100,000자, 전략 이름과 공유 제목은 60자, 공유 설명은 500자, `/ai/strategy`의 `message`는 2,500자, `/ai/ask`의 `question`은 500자까지다. 벗어나면 422다.
- 주소와 모양은 시세를 어디서 읽든 같다. `sample_data`의 1분봉 파일을 읽을 때는 파일에 없는 것이 빈 답으로 온다(아래의 "파일에 없는 것").

## 시장

| 방법 | 경로 | 결과 |
| --- | --- | --- |
| GET | `/status` | `Status` |
| GET | `/indices` | `Indices` |
| GET | `/ranking?sort=&market=&theme=&min_change=&max_change=&min_value=&min_price=&max_price=&limit=` | `Ranking`. 모두 선택이다. `sort`는 `RankSort` 가운데 하나(기본 `value`), `market`은 `KOSPI`나 `KOSDAQ`, `limit`은 기본 100이다. `reason`은 2% 이상 움직인 종목에서만 찾고, 나머지는 `null`이다 |
| GET | `/themes`, `/themes/{이름}` | `Theme[]`(`members`는 빈 목록 `[]`), `Theme` |
| GET | `/search?q=` | `SearchItem[]`. 이름, 초성, 종목코드, 별칭 |
| GET | `/stocks/{종목코드}` | `StockDetail` |
| GET | `/stocks/{종목코드}/candles?tf=1m&count=400&before=&hours=regular` | `Candles`. `before`보다 오래된 봉 `count`개. `tf`는 분 아홉 가지(`1m` `3m` `5m` `10m` `15m` `30m` `60m` `120m` `240m`)와 `1d`, `1w`, `1mo`, `1y`, `tick`이고, `2m`처럼 여기에 없는 값은 422다. `hours=all`이면 분봉에 08:00~20:00의 봉이 모두 있다 |
| GET | `/stocks/{종목코드}/trades?limit=60&at=` | `TradeTick[]` 최신부터 |
| GET | `/stocks/{종목코드}/orderbook?at=` | `Book` 또는 `null`. 장 시작 전의 호가에는 그날의 전일 종가와 상한가, 하한가(`base`)가 따로 있다. 그때 `Quote`는 아직 앞 거래일의 것이다 |
| GET | `/stocks/{종목코드}/snapshot?at=` | `Snapshot` |
| GET | `/stocks/{종목코드}/flow?day=` | `Flow` |
| GET | `/stocks/{종목코드}/news`, `/disclosures`, `/profile` | `NewsItem[]`, `Disclosure[]`, `Profile` |
| GET | `/watchlist` | `Quote[]` |
| PUT, DELETE | `/watchlist/{종목코드}` | 없음(204) |
| GET | `/pipeline?day=` | `Pipeline`. DB면 `total`, `minutes`, `worst`, `tables`에, 파일이면 `files`와 `bars`에 값이 있다 |

주봉, 월봉, 년봉의 시각은 그 주의 월요일, 그 달의 1일, 그 해의 1월 1일이다. `base`는 마지막 봉에서 지금 보여 주는 거래일(`Status.day`)을 뺀 것이고, 그 기간에 앞의 거래일이 없으면 `null`이다. 화면은 실시간으로 오는 그날의 일봉과 합쳐 마지막 봉을 그린다. 틱은 체결 한 건이 봉 하나다. 시각은 초 단위라서, 같은 초의 체결은 그 초에 0.0001초씩 더해 차례를 나타낸다.

등락률은 소수 여섯 자리까지 보낸다. 두 자리로 줄이는 것은 화면이 한 번만 한다.

### 파일에 없는 것

`Status.has`가 무엇이 있는지 말해 준다. `Status.label`은 화면에 적는 데이터의 이름이다.

| `has` | 없을 때의 답 |
| --- | --- |
| `trades` | `/trades`와 틱 차트의 `bars`가 `[]`. `/flow`에는 날마다의 값(`daily`)만 있다 |
| `book` | `/orderbook`은 `null` |
| `index` | `/indices`의 `items`가 `[]`. 전략에서 지수를 쓰면 경고 `W_NO_INDEX` |
| `news`, `filings` | `/news`, `/disclosures`가 `[]`. `/profile`은 목록이 모두 비고, `note`에 까닭이 있다 |

파일의 봉을 끝까지 보여 준 뒤에는 `Status.feed.state`가 `ended`가 된다. 시계를 파일의 첫 정규장 앞으로 돌리면(`./run.sh live 08:20`) 첫 정규장 봉이 끝나는 09:01까지 `Status.days`가 `[]`이다(`Status.day`는 그날이다). 그동안 `/pipeline`과 `/flow`는 `day`를 붙이면 404이고, 빼면 200으로 그때까지의 값을 준다. 백테스트, 미리보기, 재생은 언제부터 되는지를 적은 409다("첫 1분봉이 끝나는 09:01부터 볼 수 있어요").

## 언어와 전략

| 방법 | 경로 | 결과 |
| --- | --- | --- |
| POST | `/alchemy/compile` `{source, symbol?}` | `CompileOut` |
| GET | `/alchemy/dictionary` | `Word[]` |
| POST | `/alchemy/preview` `{source, symbol?, days?}` | `Preview`. 최근 `days`(1~10, 기본 2)거래일에 돌려 본다. 코드에 오류가 있어도 200이고, 까닭은 `error`에 있다 |
| POST | `/alchemy/share-form` `{source}` | `{source, removed}`. `source`는 매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 뺀 코드다. 매매 규칙이 있던 코드면 주석도 모두 뺀다. `removed`는 뺀 문장들의 설명이다. 코드에 오류가 있으면 422다 |
| GET, POST | `/strategies` | `Strategy[]`, `Strategy`(만들기: `{name?, source?}`. 둘 다 주면 코드의 이름 줄도 name 으로 고치고, 이미 있는 이름이면 번호를 붙인다) |
| GET | `/strategies/examples` | `StrategyExample[]` |
| GET, PUT, DELETE | `/strategies/{id}` | `Strategy`(고치기: `{name?, source?, base?}`). 지우기는 204이고, 켜 둔 전략은 지울 수 없다(409) |
| GET, POST | `/gallery` | `GalleryItem[]`, `GalleryItem`(올리기: `{title, description, source}`. 서버가 매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 빼고, 코드의 이름은 제목으로 바꾼다. 매매 규칙이 있던 코드면 주석도 모두 뺀다. 코드에 오류가 있거나 그릴 것이 남지 않으면 422다. `removed`는 뺀 문장의 수다) |
| DELETE | `/gallery/{id}` | 204. 공유한 차트를 내린다 |
| POST | `/ai/strategy` `AiStrategyRequest` | `AiStrategyReply`. `history`는 앞의 대화이고, `asked`는 바로 앞의 답에 있던 `questions`를 그대로 돌려보낸 것이다. 서버는 대화를 기억하지 않으므로 언제나 둘 다 보낸다. 짧은 답("첫 번째", "2%")을 물음과 이어 읽는 데는 `asked`를, 앞의 말을 이어받은 말("한미반도체도 똑같이")을 읽는 데는 `history`를 쓴다 |
| POST | `/ai/ask` `{symbol, question}` | `AskReply` |

전략을 고칠 때 `base`에 고치기 시작한 코드를 함께 보내면, 그사이 다른 곳에서 바뀐 전략은 덮어쓰지 않고 409로 알린다.

전략이 모의투자로 켜져 있으면 `Strategy.run`에 그 실행이 있고, 켠 뒤에 코드를 고쳤으면 `run_outdated`가 참이다. 켜 둔 전략은 켤 때의 코드로 돈다. `needs_stock`이 참이면 코드에 종목이 없어서, 켜거나 돌릴 때 `symbol`을 함께 보내야 한다. `last_backtest`는 끝까지 돈 백테스트 가운데 가장 최근 것이다. 아직 도는 것, 실패한 것, 이제 읽을 수 없는 날의 시세로 돌린 것은 건너뛴다. 남는 것이 없으면 `null`이다.

## 백테스트와 실행

| 방법 | 경로 | 결과 |
| --- | --- | --- |
| GET, POST | `/backtests` | `BacktestRow[]`, `Backtest`(돌리기: `BacktestRequest`. 시작하자마자 돌려준다). `from`과 `to`, 그리고 `strategy_id`나 `source` 가운데 하나를 보낸다. `cash`(기본 10,000,000)와 `fee_pct`(기본 0.015, 단위는 %)는 빼도 된다 |
| GET, DELETE | `/backtests/{id}` | `Backtest`. `running`이면 화면이 0.5초마다 다시 읽는다. 지우기는 204다 |
| GET | `/backtests/{id}/debug/{거래 번호}` | `DebugSession` |
| GET | `/runs?strategy_id=&mode=` | `RunRow[]` 최근 20개. 전략이나 갈래(`paper`, `replay`)를 주면 그것만 |
| POST | `/runs` `RunRequest` | `Run`. `mode: "paper"`는 전략을 켜는 것이고 `"replay"`는 지난 하루를 재생하는 것이다. 이미 켜 둔 전략이면 409이고, `restart: true`를 주면 고친 코드로 바꿔 켠다 |
| GET | `/runs/{id}` | `Run` |
| POST | `/runs/{id}/control` `{action, value?}` | `Run`. action: `pause resume stop speed seek`. 모의투자에서 `pause`는 새로 사지 않는 것이고, 산 종목의 익절과 손절은 계속 지킨다. `stop`은 전략을 끄는 것이고, 남은 주식은 계좌에 그대로 있다. 재생에서 `pause`는 재생의 시계를 세우고, `stop`은 재생을 끝낸다. `speed`는 1, 10, 30, 60, 300 가운데 하나, `seek`는 epoch 초(둘 다 재생만) |
| GET | `/account` | `Account` 모의 계좌 |
| POST | `/account/reset` | `Account`. 켜 둔 전략이 있으면 409다 |
| GET | `/orders?limit=` | `Order[]`. 최신부터 `limit`개와, 그보다 오래된 주문 가운데 아직 기다리는 것 모두. `run_name`은 그 주문을 낸 전략의 이름이고, 직접 낸 주문이면 "직접 주문"이다. 이 답에만 있다 |
| POST | `/orders` `OrderRequest` | `Order`. `limit_price`를 주면 취소하거나 15:20이 될 때까지 기다린다. `trigger`를 주면 조건주문이다. 받을 수 없는 주문도 200으로 답하고 `status: "rejected"`와 까닭(`note`)을 준다. 거래 헌법에 막혔을 때, 정규장(09:00~15:20)이 아닐 때, 돈이나 주식이 모자랄 때, 상한가와 하한가를 벗어났을 때, 가격을 모르는 종목일 때, 그 종목의 오늘 첫 거래를 받기 전에 건 조건주문일 때, 파일로 볼 때 직전 1분에 거래가 없던 종목을 가격 없이 주문했을 때다. 0주나 호가 단위에 맞지 않는 가격은 422다 |
| PUT | `/orders/{id}` `OrderChange` | `Order` 정정. 기다리는 주문만 고칠 수 있다. 409면 고치지 않은 것이고 원래 주문은 그대로다 |
| DELETE | `/orders/{id}` | `Order` 취소 |
| GET, PUT | `/constitution` | `Constitution`(고치기: `{규칙 id: 값}`) |
| GET | `/alerts` | `Alert[]` |
| POST | `/alerts/read` | 없음(204) |

디버거는 백테스트를 돌린 때의 거래 헌법과 그때 돌린 날의 시세로 하루를 다시 만든다. 그 뒤에 한도를 줄이거나 가격이 올라도 열린다. 시세나 관계 표가 바뀌어서 똑같이 만들 수 없을 때는 409로 알린다. 백테스트가 아직 끝나지 않았을 때도 409다.

백테스트, 재생, 미리보기는 **돌리는 날에** 시세가 있는 종목을 쓴다. 시세가 없어서 뺀 종목은 백테스트의 `notes`에 적는다. 모의투자와 편집기는 지금 시세가 들어오는 종목만 쓴다.

시계를 되돌려 켜면(`./run.sh live`) 모의 계좌와 주문, 알림은 모두 새로 시작하고, 그 시각보다 뒤에 만든 백테스트와 실행은 지운다. 전략, 공유한 차트, 커뮤니티 글은 남긴다. 거래 헌법에서 다음 거래일을 기다리던 값은 켤 때부터 적용한다.

## 지식 그래프

| 방법 | 경로 | 결과 |
| --- | --- | --- |
| GET | `/graph/{종목코드}?at=` | `Graph` |
| GET | `/graph/{앞 종목}/history/{뒤 종목}?leader_pct=3&follow_pct=1&within_min=30` | `EdgeHistory` |

## 커뮤니티

| 방법 | 경로 | 결과 |
| --- | --- | --- |
| GET, POST | `/community/{종목코드}?sort=new&limit=20` | `Posts`(`sort`는 `new` 최신순, `likes` 인기순. 더 보려면 `limit`을 늘린다. 최대 200), `Post`(글쓰기: `{name, text}`) |
| DELETE | `/community/posts/{id}` | 204. 내 글만 지운다 |
| PUT | `/community/posts/{id}/like` `{on}` | `Post` |
| GET, POST | `/community/posts/{id}/comments` | `Comment[]` 오래된 것부터, `Comment`(댓글 쓰기: `{name, text}`) |
| DELETE | `/community/comments/{id}` | 204. 내 댓글만 지운다 |

로그인이 없어서, 서버가 브라우저마다 만든 무작위 번호(쿠키 `stock-studio-visitor`)로 내 글과 좋아요를 가린다. 번호는 글 목록을 처음 읽을 때 쿠키로 주고, 답의 내용에는 적지 않는다.

이름은 12자, 글은 1,000자, 댓글은 300자까지 쓸 수 있고, 비우거나 넘으면 422다. 한 브라우저는 글과 댓글을 합해서 1분에 10개까지 쓸 수 있고, 넘으면 429로 알린다. 같은 곳에 10초 안에 다시 보낸 같은 글은 두 번 누른 것으로 보고 앞의 글을 돌려준다.

## WebSocket `/ws`

주소는 `ws://localhost:8100/ws`다. 앞에 `/api`가 붙지 않는다. 보낼 때는 `{"op":"sub","ch":["quote:000660","book:000660"]}`, 그만 받을 때는 `{"op":"unsub","ch":["book:000660"]}`, 받을 때는 `[{"ch":"quote:000660","d":{…}}]`이다. 우리 화면에서 연 연결만 받으므로, 스크립트로 시험할 때는 `Origin: http://localhost:8100` 머리말을 붙인다. 없거나 다르면 403이다.

| 채널 | 값 | 보내는 때 |
| --- | --- | --- |
| `status` | `Status` | 5초마다. 바뀐 것이 없어도 보낸다. 화면은 16초 동안 아무 채널에서도 값이 오지 않으면 끊긴 것으로 보고 새로 잇는다 |
| `index` | `Indices` | 바뀔 때, 최대 2초에 한 번 |
| `quote:{종목코드}` | `Quote` | 바뀔 때 |
| `candle:{종목코드}:{tf}` | `{bar: BarTuple}` | 지금 봉이 바뀔 때. 같은 시작 시각의 봉을 통째로 바꾼다. `tf`는 `/candles`의 분 아홉 가지와 `1d`만 있고, 다른 값이면 아무것도 오지 않는다. 분봉은 09:00 앞과 15:30 뒤의 봉도 오므로, 정규장만 보는 차트는 그 봉을 버린다 |
| `trades:{종목코드}` | `TradeTick[]` | 새 체결이 있을 때. 최신부터 최대 1,000건이고, 더 많으면 최근 1,000건만 보낸다. 틱 차트는 1,000건이 한꺼번에 오면 앞의 것이 빠졌다고 보고 더 앞부터 다시 읽는다. 늦게 저장된 앞 시각의 체결도 온다 |
| `book:{종목코드}` | `Book` | 호가가 바뀔 때. 정규장이 아니면 체결될 때도 |
| `run:{id}` | `RunPatch` | 실행이 진행될 때 |
| `runs` | `RunRow[]` | 켜 둔 전략이 바뀔 때. 언제나 켜 둔 것 전부를 보낸다 |
| `account` | `Account` | 체결되거나 보유 종목의 가격이 바뀔 때 |
| `posts:{종목코드}` | `{rev}` | 그 종목의 글, 댓글, 좋아요가 바뀔 때. 화면은 REST로 다시 읽는다 |
| `alerts` | `Alert` | 새 알림 |

`trades`, `run`, `alerts`는 하나도 빠뜨리지 않고 차례대로 보낸다. 나머지 채널은 화면이 밀리면 마지막 값만 보내도 된다. `run`의 `events`는 `seq`가 실행마다 1부터 하나씩 커져야 한다. 화면은 번호를 건너뛰면 놓친 것이 있다고 보고 `/runs/{id}`를 다시 읽는다.

연결이 끊기면 화면은 1초, 2초, 4초…(최대 5초) 간격으로 다시 잇고, 보고 있던 것을 REST로 다시 읽는다.
