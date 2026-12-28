# 코드 로직 안내

`web/src`의 소스 파일 407개(테스트 제외) 가운데 로직의 뼈대가 되는 **24개**(약 3,500줄)를 읽는 순서대로 풀어 쓴 문서다. TypeScript나 웹 개발을 배운 적이 없어도 읽을 수 있게 썼다.

- **1부**는 어떤 파일을 어떤 순서로 읽을지 정리한 지도이고, 이 문서의 차례이기도 하다.
- **2부**는 코드를 읽기 전에 알아야 할 낱말과 문법이다. 이미 아는 사람은 건너뛰어도 된다.
- **3부부터 8부**까지는 파일 24개의 풀이다. 번호는 1부터 26까지인데, 화면을 없애면서 20과 21이 비었다. 코드를 몇 줄씩 끊어 보여 주고, 바로 아래에 줄마다 무슨 일을 하는지 적었다. 코드 왼쪽의 숫자는 그 파일의 줄 번호다.

2026년 12월 28일의 코드를 옮겨 적은 것이다. 코드가 바뀌면 줄 번호와 내용이 어긋날 수 있으니, 다르면 코드가 맞다. 설명에 나오는 가격과 종목 번호는 예로 든 것이다.

## 1부. 어떤 파일을 어떤 순서로 읽을까

공통 파일 네 개를 먼저 읽고, 그다음부터는 궁금한 화면만 골라 읽으면 된다. 묶음 안에서는 읽기 쉬운 순서로 놓았다. 번호를 누르면 이 문서의 풀이로, 파일 이름을 누르면 코드로 간다.

### 공통: 서버와 값을 주고받는 곳

| 풀이 | 코드 | 하는 일 |
|---|---|---|
| [1](#f01) | [`App.tsx`](../src/App.tsx) | 주소마다 어떤 화면을 여는지 정한다. |
| [2](#f02) | [`api/client.ts`](../src/api/client.ts) | 받을 곳이 정해지지 않은 HTTP 요청이 여기를 지난다. 전략과 백테스트 결과는 이 브라우저에 저장하고, 나머지는 보내지 않고 "아직 연결되지 않았어요"로 답한다. `useApi`(124줄)부터 본다. |
| [3](#f03) | [`api/live.ts`](../src/api/live.ts) | 서버가 먼저 보내는 값을 듣는 자리다. 지금은 보내 주는 곳이 없어 비어 있다. `listen`(13줄)부터 본다. 장중 봉과 호가를 받는 [`api/liveCandles.ts`](../src/api/liveCandles.ts)도 이 풀이의 끝에서 본다. |
| [4](#f04) | [`state/shared.ts`](../src/state/shared.ts) | 처음에는 HTTP로 읽고 그 뒤에는 채널로 온 소식으로 고치는 값이다. |

화면이 쓰는 데이터의 모양은 [`api/types.ts`](../src/api/types.ts)에 모여 있다. 938줄이라 처음부터 읽지 않고, 모르는 이름이 나올 때 찾아본다. 시세 서버와 주고받는 모양은 그 요청을 보내는 파일에 함께 있다([`api/candles.ts`](../src/api/candles.ts), [`api/stocks.ts`](../src/api/stocks.ts), [`api/orderbook.ts`](../src/api/orderbook.ts), [`api/liveCandles.ts`](../src/api/liveCandles.ts), [`api/relations.ts`](../src/api/relations.ts)).

### 차트

| 풀이 | 코드 | 하는 일 |
|---|---|---|
| [5](#f05) | [`chart/candleFeed.ts`](../src/chart/candleFeed.ts) | 시세 서버에서 봉을 읽고, 옛 봉과 실시간 봉을 하나로 합친다. |
| [6](#f06) | [`chart/model.ts`](../src/chart/model.ts) | 지표 선, 신호, 체결을 몇 번째 봉에 놓을지 정한다. |
| [7](#f07) | [`chart/viewport.ts`](../src/chart/viewport.ts) | 봉 번호를 가로 위치로 바꾸고, 줌과 드래그를 계산한다. |
| [8](#f08) | [`chart/frame.ts`](../src/chart/frame.ts) | 세로축의 범위를 정한다. 가격을 세로 위치로 바꾸는 식은 [`chart/scale.ts`](../src/chart/scale.ts)의 `yOf`다. |
| [9](#f09) | [`chart/engine.ts`](../src/chart/engine.ts) | 언제 무엇을 다시 그릴지 정한다. 534줄이라 `update`, `askOlder`, `drawBase`만 먼저 본다. |

### 전략 편집과 AI 대화

| 풀이 | 코드 | 하는 일 |
|---|---|---|
| [10](#f10) | [`pages/strategies/Workspace.tsx`](../src/pages/strategies/Workspace.tsx) | 코드, 컴파일 결과, 차트, 대화를 이어 준다. |
| [11](#f11) | [`editor/useCompile.ts`](../src/editor/useCompile.ts) | 입력이 0.25초 멈추면 시세 서버에 코드 검사를 맡긴다. |
| [12](#f12) | [`pages/strategies/file.ts`](../src/pages/strategies/file.ts) | 되돌리기, 자동 저장, 다른 탭과 부딪쳤을 때를 맡는다. |
| [13](#f13) | [`editor/CodeEditor.tsx`](../src/editor/CodeEditor.tsx) | 밖에서 바뀐 코드를 편집기에 넣고, 오류에 밑줄을 긋는다. 색 입히기([`editor/language.ts`](../src/editor/language.ts))와 낱말 사전([`editor/words.ts`](../src/editor/words.ts))은 실제 Alchemy 문법을 따른다. |
| [14](#f14) | [`pages/strategies/talk.ts`](../src/pages/strategies/talk.ts) | AI가 준 코드를 넣을지 정한다. `judge`와 `ask`를 먼저 본다. |

### 백테스트와 디버거

| 풀이 | 코드 | 하는 일 |
|---|---|---|
| [15](#f15) | [`pages/Backtests.tsx`](../src/pages/Backtests.tsx) | 실행한 뒤 끝날 때까지 다시 읽고 결과를 연다. 돌리는 것은 시세 서버의 `/strategy/run`이고, 결과는 이 브라우저에 저장한다. |
| [16](#f16) | [`pages/backtests/curve.ts`](../src/pages/backtests/curve.ts) | 평가 금액을 수익률 곡선과 낙폭으로 바꾼다. |
| [17](#f17) | [`pages/backtests/useDrawings.ts`](../src/pages/backtests/useDrawings.ts) | 지표 선을 얻으려고 `/strategy/run`으로 그 종목의 그 하루를 다시 돌린다. |
| [18](#f18) | [`pages/debug/Debugger.tsx`](../src/pages/debug/Debugger.tsx) | 멈춘 봉 하나의 값을 모든 칸에 나눠 준다. |
| [19](#f19) | [`pages/debug/frames.ts`](../src/pages/debug/frames.ts) | 그 시각에 아직 몰랐던 주문 결과를 가린다. |

### 실행 상황

켜 둔 전략이 지금 무엇을 하는지 보는 화면이다. 하루 재생 화면을 없애서 번호 20과 21은 비어 있다.

| 풀이 | 코드 | 하는 일 |
|---|---|---|
| [22](#f22) | [`pages/runs/runFeed.ts`](../src/pages/runs/runFeed.ts) | 전체를 한 번 읽고 바뀐 부분만 받는다. 놓치면 전체를 다시 읽는다. |
| [23](#f23) | [`pages/runs/merge.ts`](../src/pages/runs/merge.ts) | 바뀐 부분을 시계, 주문, 그림, 코스피 선에 합치는 규칙이다. |
| [24](#f24) | [`pages/runs/RunCharts.tsx`](../src/pages/runs/RunCharts.tsx) | 보는 종목과 사고파는 종목의 차트를 위아래로 놓고, 봉과 그림과 주문을 넘긴다. |

### 관계 그래프

| 풀이 | 코드 | 하는 일 |
|---|---|---|
| [25](#f25) | [`pages/stock/Analysis.tsx`](../src/pages/stock/Analysis.tsx) | 관계를 읽어 그림과 목록에 나눠 준다. |
| [26](#f26) | [`pages/stock/analysis/parts.ts`](../src/pages/stock/analysis/parts.ts) | 관계를 납품사, 고객사, 같은 테마로 나눈다. |

시세 서버의 `/relations` 답을 화면이 쓰는 모양으로 바꾸는 곳은 [`state/relations.ts`](../src/state/relations.ts)다. 67줄로 짧아서 따로 풀이하지 않았고, 파일 25의 풀이에서 함께 설명한다.

### 나머지는 언제 볼까

- **나중에 봐도 되는 것:** 단추나 창 같은 화면 부품(`ui/`)과 꾸밈(css), 그리고 발표 범위에 없는 홈, 내 투자, 데이터 상태, 멀티차트, 커뮤니티다.
- **직접 주문하는 로직이 궁금하면:** [`pages/stock/order/OrderForm.tsx`](../src/pages/stock/order/OrderForm.tsx)와 [`pages/stock/order.ts`](../src/pages/stock/order.ts)를 본다.
- **어려운 파일은 테스트부터 본다.** 테스트의 이름이 한국어 문장이라 훑기만 해도 규칙이 보인다. [`chart/viewport.test.ts`](../src/chart/viewport.test.ts), [`pages/strategies/file.test.ts`](../src/pages/strategies/file.test.ts), [`pages/runs/merge.test.ts`](../src/pages/runs/merge.test.ts)가 특히 좋다.

### 요구 사항과 다르게 움직이는 곳

[requirements.md](requirements.md)의 차트 요구 사항 여덟 개 가운데 두 개는 코드가 조금 다르게 움직인다. 읽으면서 어느 쪽이 맞는지 정하면 된다.

- **FE-CHART-04:** 세로축을 최고가와 최저가로만 정하지 않는다. 지표 선이 보이게 넓히고(위아래로 각각 봉이 차지한 높이의 절반까지), 기준선과 전일 종가는 가까이 있을 때만 보이게 넓힌다. 사용자가 축을 끌면 그 범위를 쓴다. → [파일 8](#f08)의 `priceRange`(71줄)와 143줄
- **FE-CHART-07:** 끝난 봉도 다시 받는다. 새 봉이 생기면 3초 뒤에 최근 봉 10개를 다시 읽는다. → [파일 5](#f05)의 `onBar`(168줄). 1분봉이 아닌 차트는 `listen`(97줄)에서 그렇게 한다.

## 2부. 읽기 전에 알아 둘 것

### 화면과 서버

- **프론트엔드**는 브라우저 안에서 도는 프로그램이다. 이 폴더(`web/`)가 그것이고, 보여 주고 누르는 일을 맡는다.
- **서버(백엔드)** 는 다른 곳에서 도는 프로그램이다. 시세를 모으고, 전략을 돌리고, 저장한다. 화면은 서버의 데이터베이스를 직접 읽지 못하고, 늘 서버에 부탁한다.
- **API**는 "이렇게 물으면 이렇게 답한다"고 정해 둔 약속이다.

화면이 서버와 이야기하는 방법은 두 가지다.

| 방법 | 비유 | 언제 쓰나 | 코드 |
|---|---|---|---|
| **HTTP** | 편지. 한 번 묻고 한 번 답을 받는다 | 지난 봉 읽기, 저장하기, 주문하기 | 시세 서버에 묻는 것은 [`api/market.ts`](../src/api/market.ts), 나머지는 [파일 2](#f02) |
| **WebSocket** | 끊지 않은 전화. 서버가 먼저 말할 수 있다 | 장중 봉과 호가 | [`api/liveCandles.ts`](../src/api/liveCandles.ts)([파일 3](#f03)의 끝) |

**지금 화면이 붙는 서버는 시세 서버 하나다.** 그래서 화면에 나오는 것은 둘로 나뉜다.

- **시세 서버에서 받는 것:** 차트의 봉(1분, 5분, 15분, 30분, 1시간, 일), 종목 정보와 검색, 호가, 회사 사이의 납품 관계다. 코드 검사와 전략 돌리기도 시세 서버가 한다(아래에 따로 적었다). 화면은 `/market`으로 시작하는 주소로 묻는다. 시세 서버의 진짜 주소와 열쇠는 `.env`라는 파일에만 적고 저장소에 올리지 않는다. 개발 서버가 `/market` 요청을 시세 서버로 넘기면서 열쇠를 붙이므로, 화면 코드에는 둘 다 들어가지 않는다.
- **브라우저에 저장하는 것:** 전략의 이름과 코드, 그리고 백테스트 결과다. 전략은 서버에 저장할 곳이 없어서 [`api/localStrategies.ts`](../src/api/localStrategies.ts)가 이 브라우저의 저장 공간(`localStorage`)에 담는다. 다른 기기나 다른 브라우저에서는 보이지 않고, 로그인이 생기면 서버로 옮긴다. 새 전략을 시작할 때 고르는 예제는 언어 팀이 저장소의 `alchemy/examples`에 써 둔 `.alc` 파일이고, [`api/alchemyExamples.ts`](../src/api/alchemyExamples.ts)가 빌드할 때 글자 그대로 묶어 온다.
- **시세 서버에 맡기는 것:** 코드 검사, 전략 화면의 차트 미리 보기, 백테스트다. 보내는 함수는 모두 [`api/strategyRequests.ts`](../src/api/strategyRequests.ts)에 있다.
  - **코드 검사**는 `POST /strategy/check`로 한다([`api/compile.ts`](../src/api/compile.ts)). 서버는 통과했는지와 틀린 곳만 알려 준다. 조건 카드, 검사 목록, 실행 명령은 서버가 주지 않아 비어 있다.
  - **전략 화면의 차트 미리 보기**는 그 종목의 마지막 하루를 `POST /strategy/run`으로 돌린 것이다([`api/preview.ts`](../src/api/preview.ts)). 기준 종목(`leader`)을 쓰는 코드는 여기서 기준 종목을 고를 수 없어서 미리 보지 못한다.
  - **백테스트**도 `POST /strategy/run`으로 돌린다. 사고팔 종목(`codes`, 10개까지), 기준 종목(`leader`), 처음에 가진 돈(`cash`), 수수료와 세금(`fee_pct`, `tax_pct`)을 화면에서 골라 보낸다. 서버에는 결과를 저장할 곳이 없어서 결과는 이 브라우저에 8개까지 저장한다([`api/localBacktests.ts`](../src/api/localBacktests.ts)). 서버의 결과를 화면이 쓰는 모양으로 바꾸는 것은 [`api/backtestResult.ts`](../src/api/backtestResult.ts)다.
- **편집기가 아는 문법:** 색 입히기([`editor/language.ts`](../src/editor/language.ts))와 자동 완성에 쓰는 낱말 사전([`editor/words.ts`](../src/editor/words.ts))은 서버에서 받지 않고 화면 코드에 들어 있다. 둘 다 실제 Alchemy 문법을 따른다. `guard { stop_loss = 3% }`, `on candle(1m)`, `buy(10주)`, `plot(값, "색")` 같은 모양이다.
- **아직 받을 곳이 없는 것:** AI 대화, 전략 켜기(모의투자), 관계의 과거 기록, 홈의 순위와 지수, 뉴스, 관심 종목, 내 투자 같은 나머지다. 이런 요청은 [파일 2](#f02)가 보내지 않고 곧바로 "아직 연결되지 않았어요"로 답한다. 주봉·월봉·년봉과 틱 차트도 시세 서버가 주지 않아 비어 있다.

무엇이 어디까지 이어졌는지는 [`README.md`](../README.md)의 "서버와 주고받는 것"에 표로 있다. 2026년 12월 28일에 시세 서버에 실제로 이어서 지난 봉, 종목 정보와 검색, 그때의 호가, 납품 관계가 오는 것을 확인했다. 장중에 WebSocket으로 오는 1분봉과 호가는 정규장 시간에 보지 못해서, 그 부분은 코드를 읽고 적은 것이다.

HTTP로 부탁할 때는 무엇을 하려는지 앞에 적는다. `GET`은 읽기, `POST`는 만들거나 시키기, `PUT`은 고치기, `DELETE`는 지우기다. 답에는 숫자가 붙는다. `200`은 잘 됐다, `204`는 잘 됐고 돌려줄 것은 없다, `403`은 허락되지 않았다(시세 서버에서는 열쇠가 없거나 틀렸을 때다), `404`는 그런 것이 없다, `409`는 다른 것과 부딪쳤다, `5`로 시작하면 서버 쪽 문제다.

주고받는 글은 **JSON**이라는 모양이다. `{"name": "예시", "price": 100}`처럼 이름과 값을 짝지어 적는다.

### 프로그램이 시작하는 순서

1. 브라우저가 주소를 열면 `index.html`을 받는다. 안은 거의 비어 있다. 밝은 테마인지 어두운 테마인지 정하는 짧은 코드와, `src/main.tsx`를 부르라는 줄이 전부다.
2. `main.tsx`가 빈 자리에 `App`을 붙인다.
3. `App.tsx`([파일 1](#f01))가 주소를 보고 화면을 고른다.
4. 그 화면이 서버에 값을 묻고, 답이 오면 그린다. 받을 곳이 없는 값이면 "아직 연결되지 않았어요"를 그린다.

개발할 때는 vite라는 도구가 이 파일들을 브라우저가 읽을 수 있게 바꿔 준다. `/market`으로 시작하는 요청은 vite가 `.env`에 적어 둔 시세 서버로 넘기면서 열쇠를 붙인다(`vite.config.ts`). `.env`에 서버 주소를 적지 않았으면 넘기지 않고, 화면에는 "시세 서버에 연결하지 못했어요"로 시작하는 문장이 나온다(`api/market.ts`).

파일 이름의 끝이 `.tsx`면 `<div>…</div>` 같은 화면 모양이 적힌 코드이고, `.ts`면 그것이 없는 코드다. 계산뿐 아니라 서버와 주고받는 일이나 캔버스에 차트를 그리는 일도 `.ts`에 있다. `.test.ts`면 그 코드가 맞는지 확인하는 테스트다.

### TypeScript 문법

JavaScript는 브라우저가 아는 언어이고, TypeScript는 거기에 "이 값은 어떤 모양이다"라는 표시를 더한 언어다. 표시는 실수를 미리 잡으려는 것이고, 프로그램이 돌 때는 모두 지워진다. 그래서 **표시를 읽지 못해도 하는 일은 이해할 수 있다.**

`//` 뒤에 적은 글과 `/** … */` 사이에 적은 글은 **주석**이다. 사람이 읽으라고 적은 설명이고, 프로그램은 건너뛴다.

**값에 이름 붙이기**

| 적은 모양 | 뜻 |
|---|---|
| `const a = 1` | `a`라는 이름으로 1을 부른다. 이 이름에 다른 값을 넣을 수는 없다. 다만 상자나 목록이면 그 안의 것은 바꿀 수 있다. |
| `let a = 1` | 같지만 나중에 바꿀 수 있다. |
| `'글자'`, `` `가격 ${a}원` `` | 글자다. 뒤의 것은 `${…}` 자리에 값이 들어간다. |
| `null`, `undefined` | 값이 없다. `null`은 "없다고 적은 것", `undefined`는 "아예 적지 않은 것"이다. |
| `NaN`, `Infinity` | 숫자가 아님(값을 모름), 끝없이 큰 수다. |
| `1_000` | 1000이다. 밑줄은 읽기 쉬우라고 넣는다. |

**묶음**

| 적은 모양 | 뜻 |
|---|---|
| `[1, 2, 3]` | 목록(배열). `a[0]`이 첫 번째이고, 번호는 **0부터** 센다. |
| `{ name: '예시', price: 100 }` | 이름이 붙은 묶음(객체). `a.name`으로 꺼낸다. |
| `new Map()` | 이름표와 값을 짝지어 두는 상자. `get`으로 꺼내고 `set`으로 넣는다. |
| `new Set()` | 같은 것을 두 번 넣지 않는 상자. `has`로 있는지 묻는다. |
| `const { name, price } = a` | 묶음에서 두 값을 꺼내 바로 이름을 붙인다. |
| `const { model: { bars }, count = 1 } = a` | 묶음 안의 묶음(`a.model.bars`)에서 꺼내기도 한다. `= 1`은 값이 없을 때 대신 쓸 값이다. |
| `const [first, second] = list` | 목록에서 첫째와 둘째를 꺼내 이름을 붙인다. |
| `{ ...a, price: 200 }` | `a`를 그대로 펼친 다음 `price`만 바꾼 **새 묶음**이다. 원래 것은 그대로다. |
| `[...a, 4]` | `a`의 내용 뒤에 4를 더한 새 목록이다. |
| `Math.max(...list)` | 목록을 펼쳐 하나씩 넣는다. |

**셈하기**

| 적은 모양 | 뜻 |
|---|---|
| `x += 2`, `x -= 2` | `x`에 2를 더한다, 뺀다. |
| `x++`, `++x` | 1을 더한다. 앞의 것은 더하기 전의 값을, 뒤의 것은 더한 뒤의 값을 준다. |
| `a ** b` | `a`를 `b`번 곱한 값이다. |
| `Math.max(a, b)`, `Math.min(a, b)` | 큰 쪽, 작은 쪽. |
| `Math.round`, `Math.floor`, `Math.ceil`, `Math.abs` | 반올림, 내림, 올림, 부호를 뗀 크기. |

**함수**

| 적은 모양 | 뜻 |
|---|---|
| `function add(a, b) { return a + b; }` | 값 둘을 받아 더해서 돌려주는 함수다. |
| `const add = (a, b) => a + b` | 같은 함수를 짧게 적은 것이다. `=>`의 왼쪽이 받는 값, 오른쪽이 돌려주는 값이다. |
| `(a) => { …; return 값; }` | 할 일이 여러 줄이면 중괄호로 묶는다. 이때는 `return`에 적은 것만 돌려준다. 묶음을 바로 돌려줄 때는 `(a) => ({ … })`처럼 괄호로 감싼다. |
| `add(1, 2)` | 함수를 부른다. 괄호가 없으면 부르지 않고 함수 자체를 가리킨다. |
| `f?.()` | `f`가 있을 때만 부른다. |

이 코드는 **함수를 값처럼 건네는 일**이 많다. "일이 끝나면 이 함수를 불러 달라"고 맡기는 식이다.

**고르기**

| 적은 모양 | 뜻 |
|---|---|
| `if (조건) … else …` | 조건이 맞으면 앞, 아니면 뒤를 한다. |
| `if (a)` | 견주는 것 없이 값만 적으면 "값이 있는가"를 묻는다. `null`, `undefined`, `0`, `NaN`, 빈 글자는 거짓이고 나머지는 참이다. 빈 목록도 참이다. |
| `조건 ? 가 : 나` | 조건이 맞으면 가, 아니면 나라는 **값**이다. |
| `a && b` | 둘 다 맞는가. `a`가 거짓이면 `b`는 보지도 않는다. 그래서 "`a`일 때만 `b`를 해라"로도 쓴다. |
| `a \|\| b` | 하나라도 맞는가. "`a`가 거짓이면 `b`를 써라"로도 쓴다. |
| `!a` | `a`가 거짓인가. |
| `a ?? b` | `a`가 없으면(`null`이나 `undefined`면) `b`를 쓴다. |
| `a?.b`, `a?.[0]` | `a`가 있으면 `a.b`나 `a[0]`을, 없으면 `undefined`를 준다. |
| `a ??= b`, `a \|\|= b` | `a`가 비어 있을 때만(또는 거짓일 때만) `b`를 넣는다. |
| `===`, `!==`, `<=`, `>=` | 같다, 다르다, 작거나 같다, 크거나 같다. |
| `x instanceof ApiError`, `typeof x === 'string'` | `ApiError`라는 틀로 만든 것인가, 글자인가. |

**목록 다루기**

| 적은 모양 | 뜻 |
|---|---|
| `list.length`, `set.size` | 들어 있는 것의 수. |
| `list.map(f)` | 하나하나를 `f`로 바꾼 새 목록. |
| `list.map((x, i) => …)` | 둘째 자리의 `i`는 몇 번째인지다. 쓰지 않는 자리에는 `_`를 적는다. |
| `list.forEach(f)` | 하나하나에 `f`를 한다. 돌려주는 것은 없다. |
| `list.push(x)`, `list.includes(x)` | 끝에 넣기, 들어 있는지 묻기. |
| `list.sort((a, b) => a - b)` | 작은 것부터 줄 세운다. `sort`는 원래 목록을 바꾸고, `toSorted`는 새 목록을 준다. |
| `list.filter(f)` | `f`가 참인 것만 남긴 새 목록. |
| `list.flatMap(f)` | 바꾸면서 펼친다. `[]`를 돌려주면 그 자리는 빠진다. |
| `list.find(f)`, `list.findLast(f)` | `f`가 참인 첫 번째 것, 마지막 것. 없으면 `undefined`. |
| `list.findIndex(f)` | 그것의 번호. 없으면 -1. |
| `list.some(f)`, `list.every(f)` | 하나라도 참인가, 모두 참인가. |
| `list.at(-1)` | 마지막 것. |
| `list.slice(1, 3)` | 1번부터 3번 앞까지 잘라 낸 새 목록. |
| `list.reduce(f, 처음 값)` | 하나씩 합쳐 값 하나로 줄인다. |
| `for (const x of list) …` | 하나씩 꺼내 되풀이한다. `continue`는 다음 것으로 건너뛴다. |
| `for (let i = 0; i < n; i++) …` | `i`를 0부터 1씩 늘리며 `n`보다 작은 동안 되풀이한다. |
| `while (조건) …` | 조건이 맞는 동안 되풀이한다. |

**기다리기**

서버의 답처럼 시간이 걸리는 일은 **약속**(`Promise`)으로 받는다. "지금은 없지만 나중에 값이 온다"는 표다.

| 적은 모양 | 뜻 |
|---|---|
| `await 약속` | 값이 올 때까지 이 함수를 멈춰 둔다. 그동안 화면은 멈추지 않는다. |
| `async function` | 안에서 `await`를 쓰는 함수다. |
| `약속.then(f)` | 값이 오면 `f`를 부른다. |
| `try { … } catch (e) { … } finally { … }` | 해 보다가 오류가 나면 `catch`로, 되든 안 되든 마지막에 `finally`를 한다. |
| `throw 오류` | 오류를 던진다. 가장 가까운 `catch`가 받는다. |
| `void 일` | 그 일이 돌려주는 것을 쓰지 않겠다는 표시다. 약속 앞에 붙이면 기다리지 않고 넘어간다는 뜻이 된다. |
| `setTimeout(f, 1000)` | 1초(1,000밀리초) 뒤에 `f`를 부른다. `clearTimeout`으로 거둔다. |
| `new AbortController()` | 보낸 요청을 도중에 그만두게 하는 끈이다. |

**모양 표시 (돌 때는 사라지는 것)**

| 적은 모양 | 뜻 |
|---|---|
| `price: number` | `price`는 숫자다. |
| `name?: string` | 있을 수도 없을 수도 있다. |
| `number \| null` | 숫자이거나 없다. |
| `Trade[]` | 거래의 목록이다. |
| `interface Trade { … }`, `type Side = …` | 모양에 이름을 붙인다. |
| `Promise<T>`, `useApi<Graph>(…)` | 꺾쇠 안은 "무엇이 담겼는지"다. |
| `(f: () => void) => void` | 함수의 모양이다. `=>`의 왼쪽이 받는 것, 오른쪽이 돌려주는 것이고, `void`는 돌려주는 것이 없다는 뜻이다. |
| `Record<K, V>` | 이름표가 `K`, 값이 `V`인 묶음이다. |
| `Pick<T, 'a' \| 'b'>`, `Omit<T, 'a'>` | `T`의 모양에서 적은 이름만 고른 것, 적은 이름만 뺀 것이다. |
| `Partial<T>` | `T`와 같지만 모두 없어도 되는 모양이다. |
| `T['a']`, `keyof T`, `ReturnType<…>`, `typeof x` | 다른 것에서 떼어 온 모양이다. 차례대로 `T`에 든 `a`의 모양, `T`에 있는 이름들, 어떤 함수가 돌려주는 것의 모양, `x`의 모양이다. |
| `readonly T[]`, `as const` | 바꾸지 않는 목록, 적은 그대로 바꾸지 않는 값이다. |
| `a!` | "여기에는 틀림없이 값이 있다"고 알려 준다. |
| `a as Trade`, `a satisfies Trade` | 앞의 것은 "이것을 거래로 봐 달라", 뒤의 것은 "거래의 모양에 맞는지 확인해 달라"는 말이다. |
| `import type …` | 모양만 가져온다. |

**파일끼리 잇기와 틀**

| 적은 모양 | 뜻 |
|---|---|
| `export` / `import … from '…'` | 다른 파일이 쓰게 내보내기 / 가져오기. |
| `export default` | 이 파일의 대표를 내보낸다. 가져올 때 중괄호를 쓰지 않는다. |
| `class A { … }`, `new A()` | 값과 함수를 함께 담은 틀, 그 틀로 하나 찍어 내기. |
| `this.x` | 이 틀로 찍어 낸 "나 자신"의 `x`. |
| `constructor(…)` | 찍어 낼 때 한 번 도는 준비. |
| `private`, `protected`, `readonly` | 안에서만 쓴다, 물려받은 틀에서도 쓴다, 바꿀 수 없다. |
| `constructor(private readonly path)` | 받는 값 앞에 이런 말을 붙이면, 받은 값이 저절로 `this.path`에 담긴다. |
| `get idle() { … }` | 괄호 없이 `a.idle`로 읽는 값. 읽을 때마다 계산한다. |
| `class B extends A` | A를 물려받아 조금 바꾼 틀. |

<a id="react"></a>

### React: 화면을 그리는 방법

React에서는 "값이 이러면 화면은 이렇다"를 함수로 적는다. 값이 바뀌면 React가 함수를 다시 부르고, 달라진 부분만 화면에서 고친다. 핵심은 **값을 바꾸면 화면이 따라온다**는 것이다.

- **컴포넌트**는 화면 조각을 돌려주는 함수다. 이름이 대문자로 시작하고, `<Chart bars={bars} />`처럼 쓴다.
- **JSX**는 코드 안에 적는 `<div>…</div>` 모양의 화면이다. 중괄호 `{ }` 안에는 값이 들어간다.
- **props**는 바깥 조각이 안쪽 조각에 넘겨주는 값이다. `bars={bars}`가 그것이다. `<Chart regular />`처럼 이름만 적으면 `regular={true}`와 같고, `<Top {...{ a, b }} />`는 `<Top a={a} b={b} />`를 줄여 적은 것이다.
- **state**는 조각이 기억하는 값이다. 바꾸면 그 조각이 다시 그려진다.
- `{조건 && <Chart />}`는 "조건이 맞을 때만 이 조각을 그려라"다. `className={styles.box}`는 붙일 꾸밈(css)의 이름이고, `ref={box}`는 화면에 그려진 그 조각을 `box.current`에 넣어 달라는 부탁이다.
- `key={…}`는 조각을 구별하는 이름표다. 이름표가 바뀌면 React가 그 조각을 버리고 새로 만들어서, 기억하던 값도 사라진다.

이름이 `use`로 시작하는 함수는 **훅**이다. 컴포넌트에 기능을 하나씩 붙인다.

| 훅 | 하는 일 |
|---|---|
| `const [값, 바꾸는 함수] = useState(처음 값)` | 기억할 값 하나와, 그것을 바꾸는 함수를 준다. |
| `useEffect(f, [a, b])` | 화면에 나타난 뒤에 `f`를 한다. `a`나 `b`가 바뀌면 다시 한다. `f`가 돌려준 함수는 **치우는 일**이고, 다시 하기 전과 사라질 때 불린다. 뒤가 빈 목록 `[]`이면 처음 한 번만 하고, 뒤가 아예 없으면 그릴 때마다 한다. |
| `useLayoutEffect` | 같지만 화면에 보이기 바로 전에 한다. |
| `useMemo(f, [a])` | 계산한 값을 기억해 두고, `a`가 바뀔 때만 다시 계산한다. |
| `useCallback(f, [a])` | 함수를 기억해 둔다. |
| `useRef(처음 값)` | 바뀌어도 화면을 다시 그리지 않는 주머니. `.current`로 넣고 꺼낸다. |
| `useSyncExternalStore(등록, 읽기)` | React 밖에 있는 값을 화면에 잇는다. |

이 프로젝트가 만든 훅도 있다. `useApi`, `useCompile`, `useCandles`처럼 여러 훅을 묶어 이름을 붙인 것이다.

### 차트와 시세의 낱말

- **체결(틱)** 은 사고판 일 하나다. 가격, 수량, 시각이 있다.
- **봉**은 정해진 시간 동안의 체결을 묶은 것이다. 1분봉이면 1분 동안의 첫 가격(시가), 가장 높은 가격(고가), 가장 낮은 가격(저가), 마지막 가격(종가)과 거래량을 담는다.
- **전일 종가**는 전날 장이 끝났을 때의 가격이다. 등락률은 이것과 견준다.
- **호가**는 사겠다거나 팔겠다고 걸어 둔 가격과 수량이다. 호가 단위는 가격이 움직이는 가장 작은 폭이다.
- **지표**는 봉으로 계산한 선이다. 이동평균은 최근 몇 개 봉의 종가를 평균 낸 것이다.
- **Alchemy**는 이 팀이 만든 전략 언어다. 편집기에 적는 코드가 이것이다.
- **픽셀**은 화면의 점이다. 가로 좌표 x는 오른쪽으로, 세로 좌표 y는 **아래로** 갈수록 커진다.
- **캔버스**는 코드로 그림을 그리는 도화지다. 화면은 보통 1초에 60번 새로 그려지고, 그 한 번을 **프레임**이라고 한다.

### 이 프로젝트에서 되풀이되는 모양

아래 네 가지는 여러 파일에 거듭 나온다. 한 번 알아 두면 읽는 속도가 빨라진다.

1. **시각은 초로 센 숫자다.** `Epoch`라고 적힌 값은 1970년 1월 1일부터 센 초다. 화면에 적을 때만 "10:08"처럼 바꾼다. 봉의 시각은 언제나 봉이 **시작한** 때다.
2. **봉 하나는 숫자 일곱 개짜리 목록이다.** `[시작 시각, 시가, 고가, 저가, 종가, 거래량, 거래대금]` 순서이고, `bar[CLOSE]`처럼 칸의 이름으로 꺼낸다. `CLOSE`는 4라는 숫자다. 시세 서버에서 온 봉에는 여덟째 칸에 봉이 끝난 시각이 더 붙는다. 이 칸은 없을 수도 있어서 `chart/bars.ts`의 `endOf`로 읽는다.
3. **듣기 시작하는 함수는 그만두는 함수를 돌려준다.** `const off = listen(…)`로 시작하고 `off()`로 끝낸다. 화면이 사라질 때 이것을 부르지 않으면 보이지 않는 화면이 계속 일하게 된다.
4. **늦게 온 답은 버린다.** 묻고 기다리는 사이에 사용자가 다른 종목으로 옮길 수 있다. 그래서 답이 오면 "아직도 이것이 필요한가"를 먼저 확인한다. `aborted`, `mine`, `job` 같은 이름이 나오면 그 확인이다. [파일 22](#f22)의 `turn`도 그렇다. [파일 2](#f02)의 `turn`은 "이번 차례"라는 다른 뜻이다.

<a id="part3"></a>

## 3부. 공통: 서버와 값을 주고받는 곳 (파일 1–4)

어느 화면을 읽든 이 네 파일이 바탕에 깔려 있다. 화면 코드에 나오는 `useApi`, `api.post`, `listen`, `shared`가 모두 여기서 만들어진다.

<a id="f01"></a>

### 1. `App.tsx`: 주소마다 어떤 화면을 여는지

**한마디로:** 브라우저 주소창의 주소를 보고 "이 주소면 이 화면"을 정하는 표다. 화면을 보다가 "이건 어느 파일이지?" 싶으면 여기부터 찾는다.

**언제 도나:** 브라우저가 `index.html`을 받으면, 거기 적힌 `main.tsx`가 이 파일의 `App`을 화면에 붙인다. 그 뒤로는 주소가 바뀔 때마다 이 표가 알맞은 화면으로 바꿔 끼운다.

#### 가져오기 (1–7줄)

```tsx
  1  import { Suspense, type ComponentType } from 'react';
  2  import { createBrowserRouter, type RouteObject } from 'react-router';
  3  import { RouterProvider } from 'react-router/dom';
  4  import { NotFound, PageBones, PageError } from './shell/Fallback';
  5  import { lazyFile } from './shell/lazyFile';
  6  import { Shell } from './shell/Shell';
  7  import { usePageTitle } from './state/title';
```

- **1–3줄** 남이 만든 도구를 가져온다. `react`는 화면을 그리는 도구이고, `react-router`는 주소와 화면을 짝지어 주는 도구다. 앞에 `type`이 붙은 `ComponentType`과 `RouteObject`는 값이 아니라 모양의 이름이라서, 프로그램이 돌 때는 사라진다.
- **4줄** `NotFound`는 없는 주소일 때, `PageBones`는 사이트를 처음 열며 화면 파일을 받는 동안, `PageError`는 화면이 고장 났을 때 보여 줄 화면이다.
- **5줄** `lazyFile`은 화면 파일을 미리 받지 않고, 처음 필요할 때 받게 해 주는 도구다.
- **6줄** `Shell`은 모든 화면을 감싸는 틀이다. 위의 메뉴, 오른쪽의 내 종목 막대, 아래의 상태 줄이 여기 들어 있다.
- **7줄** `usePageTitle`은 브라우저 탭의 제목을 바꾸는 함수다.

#### 화면 하나를 표의 한 줄로 만드는 함수 (9–24줄)

```tsx
  9  /** 처음 열 때 그 화면의 파일만 받는다. 오류는 그 화면 안에서만 난다 */
 10  function page(path: string, title: string, load: () => Promise<{ default: ComponentType }>): RouteObject {
 11    const Body = lazyFile(load);
 12    return {
 13      path,
 14      errorElement: <PageError />,
 15      element: (
 16        <>
 17          <PageTitle text={title} />
 18          <Suspense fallback={<PageBones />}>
 19            <Body />
 20          </Suspense>
 21        </>
 22      ),
 23    };
 24  }
```

- **10줄** `page`라는 함수를 만든다. 세 가지를 받는다. `path`는 주소, `title`은 탭 제목, `load`는 화면 파일을 받아 오는 함수다. `Promise<…>`는 "지금은 없고 나중에 온다"는 뜻이다. 괄호 뒤의 `: RouteObject`는 이 함수가 돌려주는 값의 모양이다.
- **11줄** `load`를 바로 부르지 않고 `lazyFile`에 맡긴다. 그래서 그 화면을 처음 열 때만 파일을 받고, 첫 화면이 빨리 뜬다. 아래 19줄의 `<Body />`처럼 `< />` 안에 대문자로 적은 이름은 화면 조각(컴포넌트)이다.
- **12–13줄** 표의 한 줄이 될 값을 돌려준다. `path`라고만 쓴 것은 `path: path`를 줄여 쓴 것이다.
- **14줄** 이 화면에서 오류가 났을 때 대신 보여 줄 것이다. 화면마다 따로 달아 두어서, 한 화면이 고장 나도 위의 메뉴는 그대로 쓸 수 있다.
- **15–22줄** 실제로 그릴 것이다. `<>…</>`는 여러 개를 하나로 묶는 빈 껍데기다. 그 안에 제목을 정하는 `PageTitle`과 화면 본문이 차례로 있다.
- **18–20줄** `Suspense`는 안의 것이 아직 준비되지 않았으면 `fallback`에 적은 것을 대신 보여 준다. 여기서는 사이트를 처음 열며 화면 파일을 받는 동안 회색 뼈대인 `PageBones`가 보인다. 다른 화면으로 옮길 때는 새 파일이 올 때까지 앞의 화면이 그대로 남아 있다.

#### 탭 제목을 정하는 조각 (26–30줄)

```tsx
 26  /** 화면보다 먼저 놓아서, 화면이 useTitle 로 "삼성전자" 같은 더 자세한 제목을 정하면 그것이 남는다 */
 27  function PageTitle({ text }: { text: string }) {
 28    usePageTitle(text);
 29    return null;
 30  }
```

- **27줄** `{ text }: { text: string }`은 넘겨받은 묶음에서 `text`만 꺼내 쓴다는 뜻이고, 뒤쪽은 그 묶음의 모양이다.
- **28줄** 탭의 제목을 "홈 · Stock Studio"처럼 바꾼다.
- **29줄** 화면에 그릴 것은 없으므로 `null`을 돌려준다.

#### 주소 표 (32–51줄)

```tsx
 32  const router = createBrowserRouter([
 33    {
 34      element: <Shell />,
 35      errorElement: <PageError />,
 36      children: [
 37        page('/', '홈', () => import('./pages/Home')),
 38        page('/stock/:symbol/:tab?', '종목', () => import('./pages/Stock')),
 39        page('/strategies/:id?/:view?/:run?', '전략', () => import('./pages/Strategies')),
 40        page('/backtests/:id?', '백테스트', () => import('./pages/Backtests')),
 41        page('/backtests/:id/debug/:no', '전략 디버거', () => import('./pages/Debug')),
 42        page('/runs/:id?', '실행', () => import('./pages/Runs')),
 43        page('/charts', '멀티차트', () => import('./pages/Charts')),
 44        page('/my/:tab?', '내 투자', () => import('./pages/My')),
 45        page('/data', '데이터 상태', () => import('./pages/Data')),
 46        { path: '*', element: <NotFound /> },
 47      ],
 48    },
 49  ]);
 50
 51  export const App = () => <RouterProvider router={router} />;
```

- **32줄** 주소 표를 만들어 `router`에 담는다. 파일을 읽을 때 딱 한 번 만든다.
- **33–36줄** 가장 바깥 줄은 `Shell`이다. 아래 `children`의 화면들은 모두 이 틀 안의 가운데 자리에 들어간다.
- **37줄** 주소가 `/`이면 홈 화면이다. `import('./pages/Home')`은 "이 파일을 지금 받아 와라"는 뜻이고, 앞에 `() =>`가 있어서 부를 때까지 기다린다.
- **38줄** `:symbol`은 아무 글자나 올 수 있는 자리다. 주소가 `/stock/000660/analysis`면 `symbol`은 `000660`, `tab`은 `analysis`가 된다. 끝에 붙은 `?`는 없어도 된다는 뜻이다. 관계 그래프([파일 25](#f25))가 이 화면의 분석 탭에 있다.
- **39줄** 전략 화면이다. 그 안의 편집 화면이 [파일 10](#f10)이다.
- **40–41줄** 백테스트([파일 15](#f15))와 디버거([파일 18](#f18))다. 디버거 주소의 `:id`는 몇 번째 백테스트인지, `:no`는 그 안의 몇 번째 거래인지다.
- **42줄** `/runs`는 화면이 아니라 길잡이다. 번호가 있으면 그 실행이 어느 전략의 것인지 알아내어 그 전략의 실행 상황([7부](#part7))으로, 없으면 전략 화면으로 보낸다.
- **43–45줄** 멀티차트, 내 투자, 데이터 상태 화면이다.
- **46줄** `*`는 "위의 어디에도 맞지 않는 주소"다.
- **51줄** 이 파일이 밖으로 내보내는 단 하나의 조각이다. `RouterProvider`에 주소 표를 건네면, 주소를 지켜보다가 맞는 화면을 그려 준다.

<a id="f02"></a>

### 2. `api/client.ts`: 받을 곳이 정해지지 않은 HTTP 요청이 지나가는 곳

**한마디로:** 화면이 서버에 무엇을 묻거나 시킬 때 쓰는 창구다. 요청을 보내는 `api`와, 읽은 값을 화면에 이어 주는 `useApi`가 있다. 다만 **지금은 이 창구 뒤에 받아 줄 서버가 없다.** 그래서 전략을 읽고 쓰는 요청(`api/localStrategies.ts`)과 백테스트를 돌리고 읽는 요청(`api/localBacktests.ts`)만 이 브라우저의 저장 공간에서 답하고, 나머지는 보내지 않고 곧바로 "아직 연결되지 않았어요"라는 오류로 답한다.

**흐름:** 화면이 `useApi('/graph/000660/history/042700')`을 부른다 → 기억해 둔 값이 있으면 먼저 보여 준다 → `api.get`으로 묻는다 → 지금은 곧바로 "아직 연결되지 않았어요"라는 실패가 돌아와, 화면이 그 문장을 보여 준다. 받을 곳이 생겨 답이 오게 되면, 답을 기억해 두고 그 값을 쓰는 화면을 다시 그리는 뒷부분이 그대로 움직인다.

**여기를 지나지 않는 것:** 봉, 종목 정보, 호가는 시세 서버에 묻는다. 그 요청은 이 파일이 아니라 [`api/market.ts`](../src/api/market.ts)의 `marketGet`이 보내고, 부르는 곳은 `api/candles.ts`, `api/stocks.ts`, `api/orderbook.ts`다. 코드 검사(`/strategy/check`)와 전략 돌리기(`/strategy/run`)도 시세 서버에 맡긴다. 이 둘은 `api/market.ts`의 `marketPost`가 보내고, 부르는 곳은 [`api/strategyRequests.ts`](../src/api/strategyRequests.ts)다. 봉을 읽는 길은 [파일 5](#f05)에서 따라가 본다.

#### 가져오기 (1–4줄)

```ts
  1  import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from 'react';
  2  import { onReconnect } from './live';
  3  import { localBacktests } from './localBacktests';
  4  import { LocalRefusal, localStrategies } from './localStrategies';
```

- **1줄** React의 훅들을 가져온다. 이름이 `use`로 시작하는 함수가 훅이고, 하는 일은 [2부](#react)에 적어 두었다.
- **2줄** "다시 읽어야 할 때 불러 달라"고 부탁하는 함수다. [파일 3](#f03)에 있다.
- **3줄** 백테스트를 돌리고 그 결과를 이 브라우저에 담아 두는 함수다(`api/localBacktests.ts`).
- **4줄** 전략을 이 브라우저에 담아 두는 함수와, 그 함수가 거절할 때 던지는 오류다(`api/localStrategies.ts`).

#### 서버 오류를 담는 모양 (6–14줄)

```ts
  6  /** 서버가 돌려준 오류. message 는 그대로 화면에 보여 줄 수 있는 한국어 문장이다. */
  7  export class ApiError extends Error {
  8    constructor(
  9      message: string,
 10      readonly status: number,
 11    ) {
 12      super(message);
 13    }
 14  }
```

- **7줄** 언어에 원래 있는 `Error`(오류)를 바탕으로 `ApiError`를 새로 만든다. `extends`는 "이것을 물려받아 조금 더한다"는 뜻이다.
- **8–11줄** 새 오류를 만들 때 받는 값이다. `message`는 화면에 그대로 보여 줄 한국어 문장이고, `status`는 404 같은 HTTP 상태 번호다. `readonly`가 붙으면 받은 값이 저절로 이 오류에 담기고, 그 뒤로 바꿀 수 없다.
- **12줄** 문장은 물려받은 `Error`에 맡긴다.

#### 아직 받을 곳이 없을 때 (16–24줄)

```ts
 16  /** 받을 곳이 아직 없는 값을 물었을 때의 말. 팀 서버에 그 값을 주는 곳이 생기면 그 요청을 연결한다(#89, #97, #98) */
 17  export const UNLINKED = '아직 연결되지 않았어요';
 18  const UNLINKED_STATUS = 501;
 19
 20  /** 받을 곳이 없다는 오류 */
 21  export const unlinked = () => new ApiError(UNLINKED, UNLINKED_STATUS);
 22
 23  /** 받을 곳이 없어서 실패한 것인지. 다시 해도 같은 답이므로 다시 시도 버튼을 보여 주지 않는다 */
 24  export const isUnlinked = (error: unknown): boolean => error instanceof ApiError && error.status === UNLINKED_STATUS;
```

- **17줄** 받을 곳이 없는 값을 물었을 때 보여 줄 문장을 한 군데에 적어 둔다. `export`가 붙어서 다른 파일도 이 문장을 가져다 쓴다(`pages/Data.tsx`).
- **18줄** 이 오류에 붙일 번호다. 501은 HTTP에서 "그 기능은 아직 없다"는 뜻으로 쓰는 번호다. 서버가 보낸 번호가 아니라 화면이 스스로 붙이는 번호다.
- **21줄** `unlinked()`를 부르면 그 문장과 번호를 담은 `ApiError`를 하나 만들어 준다. `() => …`는 받는 것 없이 값을 돌려주는 짧은 함수다. [파일 5](#f05)도 시세 서버가 주지 않는 길이의 봉을 물었을 때 이것을 쓴다.
- **24줄** 어떤 오류가 "받을 곳이 없어서" 난 것인지 묻는 함수다. `ApiError`이고 번호가 501이면 참이다. `&&`는 "그리고"다. 오류를 보여 주는 상자(`ui/Empty.tsx`의 `ErrorBox`)가 이것을 묻고, 참이면 다시 시도 단추를 두지 않는다. 다시 해도 같은 답이기 때문이다.

#### 요청 하나: 전략과 백테스트는 브라우저에서, 나머지는 거절하기 (26–41줄)

```ts
 26  /**
 27   * 시세 서버가 주지 않는 값은 받을 곳이 없다. 보내지 않고 곧바로 "아직 연결되지 않았어요"로 답한다.
 28   * 봉, 종목 정보, 호가는 여기를 거치지 않고 시세 서버에 묻는다(candles.ts, stocks.ts, orderbook.ts).
 29   * 전략은 서버 대신 이 브라우저에 저장한다(localStrategies.ts).
 30   */
 31  async function request<T>(method: string, path: string, body?: unknown, _signal?: AbortSignal): Promise<T> {
 32    let answer: unknown;
 33    try {
 34      answer = localStrategies(method, path, body);
 35      if (answer === undefined) answer = localBacktests(method, path, body);
 36    } catch (e) {
 37      throw e instanceof LocalRefusal ? new ApiError(e.message, e.status) : e;
 38    }
 39    if (answer === undefined) throw unlinked();
 40    return answer as T;
 41  }
```

- **26–30줄** 이 함수를 설명하는 주석이다. 시세 서버가 주지 않는 값은 받을 곳이 없으므로 보내지 않고, 전략만은 이 브라우저에 저장한다고 적혀 있다.
- **31줄** 요청 하나를 맡는 함수다. `async`는 "기다릴 일이 있는 함수"라는 표시이고, 이런 함수는 언제나 약속(`Promise`)을 돌려준다. `<T>`는 "답의 모양은 부르는 쪽이 정한다"는 뜻이다. 무엇을 할지(`method`), 주소(`path`), 보낼 내용(`body`), 도중에 그만두게 하는 끈(`_signal`)을 받는다. 이름 뒤의 물음표는 없어도 된다는 뜻이고, 이름 앞의 밑줄은 "받기는 하지만 쓰지 않는다"는 표시다.
- **32–34줄** 먼저 전략을 읽고 쓰는 요청인지 본다. `localStrategies`(`api/localStrategies.ts`)는 주소가 `/strategies`로 시작하면 브라우저의 저장 공간(`localStorage`)에서 읽거나 쓴 결과를 돌려주고, 다른 주소면 `undefined`를 돌려준다.
- **35줄** 전략의 요청이 아니었으면 백테스트의 요청인지 본다. `localBacktests`(`api/localBacktests.ts`)는 주소가 `/backtests`로 시작하면 답하고, 다른 주소면 `undefined`를 돌려준다. 실행해 달라는 요청(`POST /backtests`)이면 "도는 중"이라고 적은 기록을 이 브라우저의 저장 공간에 넣고 그것을 곧바로 돌려준다. 그 뒤에서 시세 서버의 `/strategy/run`에 코드를 보내 돌리고, 답이 오면 기록에 결과를 채운다. 기록은 가장 새것부터 8개까지만 남긴다. 목록이나 결과 하나를 읽는 요청이면 담아 둔 것을 돌려준다.
- **36–38줄** 지워진 전략을 읽으려 했거나(404), 다른 탭에서 먼저 고친 코드를 덮어쓰려 했을 때(409)는 `LocalRefusal`이 던져진다. 그것을 화면이 아는 `ApiError`로 바꿔 다시 던진다. 그래서 화면은 서버가 거절했을 때와 똑같이 움직인다.
- **39줄** 전략의 요청도 백테스트의 요청도 아니면 받을 곳이 없는 것이다. 위의 `unlinked()`를 던져 "아직 연결되지 않았어요"로 끝낸다. 이 파일은 브라우저의 요청 보내기(`fetch`)를 부르지 않는다. 백테스트를 돌릴 때 시세 서버로 나가는 요청은 `api/localBacktests.ts`가 `api/strategyRequests.ts`를 거쳐 보낸다.
- **40줄** 전략이나 백테스트의 요청이었으면 그 답을 돌려준다. `as T`는 "이 값을 `T` 모양으로 보겠다"는 표시다.

#### 네 가지 요청 (43–48줄)

```ts
 43  export const api = {
 44    get: <T>(path: string, signal?: AbortSignal) => request<T>('GET', path, undefined, signal),
 45    post: <T>(path: string, body: unknown = {}, signal?: AbortSignal) => request<T>('POST', path, body, signal),
 46    put: <T>(path: string, body: unknown = {}) => request<T>('PUT', path, body),
 47    del: <T>(path: string) => request<T>('DELETE', path),
 48  };
```

- **43–44줄** 부탁하는 방법 네 가지를 `api`라는 이름 하나로 묶는다. `api.get`은 읽기다. 보낼 내용이 없다.
- **45줄** `api.post`는 새로 만들거나 시키기다. 백테스트 실행, 주문, AI에게 묻기가 여기에 든다. `= {}`는 내용을 주지 않았을 때 쓸 값이다.
- **46줄** `api.put`은 있는 것을 고치기다. 전략 저장이 여기에 든다.
- **47줄** `api.del`은 지우기다.

네 가지 모두 위의 `request`를 부르므로, 지금은 전략과 백테스트의 주소가 아니면 넷 다 "아직 연결되지 않았어요"로 끝난다. 화면의 코드는 예전처럼 `api.get(…)`, `api.post(…)`를 부르고, 실패했을 때 보여 주던 자리에 이 문장이 나온다.

#### 주소 뒤의 물음표 부분 만들기 (50–56줄)

```ts
 50  /** `{sort:'value', market:undefined}` → `?sort=value`. 비어 있는 값은 뺀다. */
 51  export function query(params: Record<string, string | number | boolean | null | undefined>): string {
 52    const q = new URLSearchParams();
 53    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
 54    const text = q.toString();
 55    return text ? `?${text}` : '';
 56  }
```

- **51줄** `{ tf: '5m', count: 300 }` 같은 묶음을 받아 `?tf=5m&count=300`이라는 글자로 바꾸는 함수다. `Record<string, …>`는 "이름마다 값이 하나씩 있는 묶음"이다.
- **52줄** 브라우저가 주는 도구를 쓴다. 한글이나 띄어쓰기도 주소에 넣을 수 있게 알아서 바꿔 준다.
- **53줄** 이름과 값을 하나씩 꺼내서, 값이 비어 있지 않은 것만 넣는다.
- **54–55줄** 넣은 것이 있으면 앞에 `?`를 붙이고, 하나도 없으면 빈 글자를 돌려준다.

#### 읽은 값을 기억해 두기 (58–67줄)

```ts
 58  // ---- 읽기 훅 ------------------------------------------------------------------
 59
 60  /** 마지막으로 읽은 값. 화면을 오갈 때 빈 화면 대신 먼저 보여 주고 뒤에서 다시 읽는다. */
 61  const cache = new Map<string, unknown>();
 62  const listeners = new Map<string, Set<() => void>>();
 63
 64  function store(path: string, value: unknown) {
 65    cache.set(path, value);
 66    listeners.get(path)?.forEach((f) => f());
 67  }
```

- **61줄** 주소마다 마지막으로 읽은 값을 적어 두는 공책이다. `Map`은 이름표와 값을 짝지어 두는 상자다. 화면을 나갔다 들어와도 빈 화면 대신 이 값을 먼저 보여 준다.
- **62줄** 주소마다 "값이 바뀌면 불러 달라"고 한 함수들을 모아 둔다.
- **64–67줄** 값을 공책에 적고, 그 주소를 보던 곳을 모두 부른다. `?.`는 앞의 것이 없으면 조용히 넘어간다는 뜻이다. 보던 곳이 하나도 없을 수 있어서 붙였다.

#### 답을 들을 사람 (69–72줄)

```ts
 69  interface Hearer<T> {
 70    done: (value: T) => void;
 71    failed: (error: ApiError) => void;
 72  }
```

- **69–72줄** 다음에 나오는 `Reading`이 답을 누구에게 전할지 정한 모양이다. 성공하면 `done`, 실패하면 `failed`를 부른다.

#### 주소 하나를 거듭 읽는 일꾼 (74–108줄)

```ts
 74  /** 주소 하나를 거듭 읽는다. 요청은 한 번에 하나만 보낸다 */
 75  export class Reading<T> {
 76    private running: AbortController | null = null;
 77
 78    constructor(
 79      private readonly path: string,
 80      private readonly hearer: Hearer<T>,
 81    ) {}
 82
 83    /** 가 있던 요청을 버리고 지금 새로 읽는다. 저장한 뒤처럼 옛 답이 필요 없을 때 쓴다. 답이 오거나 버려지면 끝난다 */
 84    now(): Promise<void> {
 85      this.running?.abort();
 86      const control = new AbortController();
 87      this.running = control;
 88      return api
 89        .get<T>(this.path, control.signal)
 90        .then(this.hearer.done)
 91        .catch((e: unknown) => {
 92          if (!control.signal.aborted) this.hearer.failed(e instanceof ApiError ? e : new ApiError(String(e), 0));
 93        })
 94        .finally(() => {
 95          if (this.running === control) this.running = null;
 96        });
 97    }
 98
 99    /** 답을 기다리는 중이면 이번 차례를 거른다. 답이 주기보다 늦을 때 요청을 버리고 다시 보내기만 하는 일을 막는다 */
100    readonly turn = () => {
101      if (!this.running) void this.now();
102    };
103
104    stop() {
105      this.running?.abort();
106      this.running = null;
107    }
108  }
```

- **75–76줄** `Reading`은 한 주소를 맡는 일꾼이다. `running`에는 지금 가 있는 요청을 그만두게 하는 끈이 들어 있다. 쉬는 중이면 `null`이다.
- **78–81줄** 일꾼을 만들 때 주소(`path`)와 답을 들을 사람(`hearer`)을 받는다. `private`은 이 일꾼 안에서만 쓴다는 표시다.
- **84–85줄** `now`는 "지금 당장 새로 읽어라"다. 가 있던 요청이 있으면 버린다.
- **86–87줄** 이번 요청을 그만두게 할 끈을 새로 만들고 적어 둔다.
- **88–90줄** `api.get`으로 묻고, 답이 오면 `done`에 전한다. `.then`은 "답이 오면 이어서 이것을 해라"다.
- **91–93줄** 실패했을 때다. 우리가 버린 요청이면 아무 말도 하지 않는다. 진짜 실패만 `failed`에 전하고, 모르는 종류의 오류는 `ApiError`로 감싼다. 지금은 `api.get`이 언제나 "아직 연결되지 않았어요"로 실패하므로, 버린 요청이 아니면 늘 이 길로 온다.
- **94–96줄** 성공이든 실패든 끝나면 끈을 치운다. 그 사이에 새 요청이 시작됐을 수 있어서, 내 것일 때만 치운다.
- **100–102줄** `turn`은 정해진 시간마다 불리는 차례다. 앞의 답을 아직 기다리는 중이면 이번 차례는 거른다. 그러지 않으면 답이 느린 날에 요청을 버리고 다시 보내기만 하게 된다.
- **104–107줄** `stop`은 화면이 사라질 때 부른다. 가 있던 요청을 버린다.

#### 화면이 받아 쓰는 묶음 (110–118줄)

```ts
110  export interface ApiState<T> {
111    data: T | undefined;
112    error: ApiError | null;
113    loading: boolean;
114    /** 다시 읽는다. 성공이든 실패든 답이 오면 끝난다 */
115    reload: () => Promise<void>;
116    /** 서버 응답을 기다리지 않고 화면의 값을 바꾼다. 실시간 값을 합칠 때 쓴다. */
117    set: (next: T | ((prev: T | undefined) => T | undefined)) => void;
118  }
```

- **110–113줄** `useApi`가 돌려주는 묶음의 모양이다. `data`는 읽은 값이고, 아직 없으면 `undefined`다. `error`는 실패한 이유, `loading`은 처음 읽는 중인지다.
- **115줄** `reload`는 다시 읽게 하는 함수다. 화면의 새로 고침 단추가 이것을 부른다.
- **117줄** `set`은 서버에 묻지 않고 화면의 값만 바꾸는 함수다. 새 값을 바로 줄 수도 있고, 지금 값을 받아 새 값을 만드는 함수를 줄 수도 있다.

#### useApi: 기억해 둔 값에 이어 붙이기 (120–134줄)

```ts
120  /**
121   * GET 한 번. every(ms) 를 주면 그 간격으로 다시 읽는다. path 가 null 이면 쉬고, 같은 path 를 쓰는 화면끼리는 값을 함께 쓴다.
122   * WebSocket 이 끊겼다 다시 이어지면 놓친 것이 있을 수 있으므로 저절로 다시 읽는다.
123   */
124  export function useApi<T>(path: string | null, options: { every?: number } = {}): ApiState<T> {
125    const subscribe = useCallback(
126      (f: () => void) => {
127        if (path === null) return () => {};
128        const set = listeners.get(path) ?? new Set();
129        listeners.set(path, set.add(f));
130        return () => void set.delete(f);
131      },
132      [path],
133    );
134    const data = useSyncExternalStore(subscribe, () => (path === null ? undefined : (cache.get(path) as T | undefined)));
```

- **124줄** 화면이 부르는 훅이다. `path`가 `null`이면 아무것도 읽지 않고 쉰다. `every`를 주면 그 간격(밀리초)마다 다시 읽는다.
- **125–133줄** "이 주소의 값이 바뀌면 불러 달라"고 등록하는 함수다. 그 주소의 목록에 `f`를 넣고(128–129줄), 그만 들을 때 부를 함수를 돌려준다(130줄). `??`는 앞의 것이 없을 때 뒤의 것을 쓴다는 뜻이다. 끝의 `[path]`는 주소가 바뀔 때만 이 함수를 새로 만들라는 뜻이다.
- **134줄** `useSyncExternalStore`는 React 밖에 있는 값(여기서는 공책 `cache`)을 화면에 잇는 훅이다. 첫 번째로 등록하는 방법을, 두 번째로 지금 값을 꺼내는 방법을 준다. 공책의 값이 바뀌면 이 훅을 쓴 화면이 다시 그려진다.

#### useApi: 실패를 기억하고 일꾼 만들기 (135–147줄)

```ts
135    const [failed, setFailed] = useState<{ path: string; error: ApiError } | null>(null);
136    const reading = useMemo(
137      () =>
138        path === null ? null : new Reading<T>(path, {
139          done(value) {
140            store(path, value);
141            setFailed(null);
142          },
143          failed: (error) => setFailed({ path, error }),
144        }),
145      [path],
146    );
147    const reload = useCallback(async () => reading?.now(), [reading]);
```

- **135줄** 실패한 이유를 이 화면의 상태로 둔다. 어느 주소에서 실패했는지도 함께 적는다.
- **136–146줄** 주소 하나를 맡을 일꾼을 만든다. `useMemo`는 만든 것을 기억해 두었다가 `path`가 바뀔 때만 새로 만든다. 답이 오면 공책에 적고 앞의 실패를 지운다(139–142줄). 실패하면 이유를 적는다(143줄). 전략과 백테스트의 주소가 아니면 지금은 늘 143줄로 가서 "아직 연결되지 않았어요"가 적힌다.
- **147줄** 다시 읽기는 일꾼에게 "지금 읽어라"고 시키는 것이다.

#### useApi: 화면이 뜰 때 읽고, 사라질 때 치우기 (149–159줄)

```ts
149    useEffect(() => {
150      if (!reading) return;
151      void reading.now();
152      const off = onReconnect(() => void reload());
153      const timer = options.every ? setInterval(reading.turn, options.every) : undefined;
154      return () => {
155        off();
156        clearInterval(timer);
157        reading.stop();
158      };
159    }, [reading, reload, options.every]);
```

- **149줄** `useEffect`는 화면에 나타난 뒤에 할 일을 적는 자리다.
- **150줄** 일꾼이 없으면(주소가 `null`이면) 할 일도 없다.
- **151줄** 나타나자마자 한 번 읽는다. `void`는 "답을 기다리지 않고 넘어간다"는 표시다.
- **152줄** "다시 읽어야 할 때 불러 달라"고 [파일 3](#f03)의 `onReconnect`에 부탁해 둔다. 다만 그 부탁을 한꺼번에 불러 주는 `rereadAll`을 부르는 곳이 지금 소스에는 없어서, 이 부탁이 실제로 불리는 일은 없다.
- **153줄** `every`를 받았으면 그 간격마다 일꾼의 차례를 부른다.
- **154–158줄** 돌려준 함수는 화면이 사라질 때 불린다. 부탁을 거두고, 시계를 멈추고, 가 있던 요청을 버린다. 이렇게 치우지 않으면 화면을 옮겨도 계속 일하게 된다.
- **159줄** 이 목록의 값이 바뀌면 치웠다가 다시 시작한다. 예를 들어 다른 종목을 고르면 `path`가 바뀌어 `reading`도 새것이 된다.

#### useApi: 화면의 값만 바꾸고, 묶어서 돌려주기 (161–173줄)

```ts
161    const set = useCallback<ApiState<T>['set']>(
162      (next) => {
163        if (path === null) return;
164        const prev = cache.get(path) as T | undefined;
165        const value = typeof next === 'function' ? (next as (p: T | undefined) => T | undefined)(prev) : next;
166        if (value !== prev) store(path, value);
167      },
168      [path],
169    );
170
171    const error = failed && failed.path === path ? failed.error : null;
172    return { data, error, loading: data === undefined && !error && path !== null, reload, set };
173  }
```

- **161–169줄** `set`이다. 새 값이 함수로 왔으면 지금 값(`prev`)을 넣어 새 값을 얻고, 아니면 그대로 쓴다(165줄). 달라졌을 때만 공책에 적는다(166줄).
- **171줄** 적어 둔 실패가 지금 주소의 것일 때만 오류로 본다. 주소가 막 바뀌었는데 앞 주소의 오류가 보이는 일을 막는다.
- **172줄** 화면이 쓸 다섯 가지를 묶어 돌려준다. `loading`은 "값도 없고 오류도 없다", 곧 처음 읽는 중이라는 뜻이다. 다시 읽는 동안에는 옛 값이 있으므로 `loading`이 아니다.

#### 기억해 둔 값 버리기 (175–178줄)

```ts
175  /** 다른 화면이 읽어 둔 값을 버린다. 저장하거나 지운 뒤에 쓴다. 앞부분이 같은 path 를 모두 지운다. */
176  export function forget(prefix: string) {
177    for (const key of [...cache.keys()]) if (key.startsWith(prefix)) cache.delete(key);
178  }
```

- **176–177줄** 주소의 앞부분이 `prefix`와 같은 것을 공책에서 모두 지운다. `[...cache.keys()]`는 이름표 목록을 따로 베껴 두고 그것을 돈다는 뜻이다.

<a id="f03"></a>

### 3. `api/live.ts`: 서버가 먼저 보내는 값을 듣는 자리 (지금은 비어 있다)

**한마디로:** HTTP가 "묻고 답 받기"라면 WebSocket은 "전화를 걸어 두고 계속 듣기"다. 이 파일은 그 전화로 오는 소식(채널)을 화면마다 나눠 주던 곳이다. **지금은 이 채널들을 보내 주는 서버가 없어서 전화를 걸지 않는다.** 화면이 쓰던 함수의 이름과 모양만 남아 있고, 값은 오지 않는다.

**흐름:** 화면이 `listen('account', 함수)`를 부른다 → 아무 일도 일어나지 않는다 → "그만 듣기" 함수를 받는다(불러도 하는 일이 없다). 화면의 코드는 고치지 않아도 되고, 그 채널의 값이 오지 않을 뿐이다.

**실시간은 이제 어디서 받나:** 장중 봉과 호가는 [`api/liveCandles.ts`](../src/api/liveCandles.ts)의 `watchLive`가 시세 서버의 WebSocket으로 받는다. 이 절의 끝에서 짧게 본다.

#### 가져오기와 이름 붙이기 (1–8줄)

```ts
  1  import { useEffect, useRef } from 'react';
  2  import type { Channels } from './types';
  3
  4  /**
  5   * 서버가 먼저 보내 주는 값을 듣는 자리. 지금은 이 채널들을 보내 주는 곳이 없어서 아무것도 오지 않는다.
  6   * 장중 봉과 호가는 시세 서버의 /live 에서 따로 받는다(liveCandles.ts).
  7   */
  8  export type LiveState = 'connecting' | 'open' | 'lost';
```

- **1줄** React의 훅을 가져온다.
- **2줄** `Channels`는 채널 이름마다 어떤 값이 오는지 적어 둔 표다. `api/types.ts`에 있다. `import type`은 모양만 가져온다는 뜻이다.
- **4–7줄** 파일 전체를 설명하는 주석이다. 이 채널들을 보내 주는 곳이 없어서 아무것도 오지 않고, 장중 봉과 호가는 `liveCandles.ts`가 따로 받는다고 적혀 있다.
- **8줄** 연결의 상태를 적는 이름 셋이다. 거는 중(`connecting`), 이어짐(`open`), 끊김(`lost`)이다. 이 모양을 쓰는 화면이 있어서 남겨 두었다. 아래 48줄에서 보듯 지금은 언제나 `open`이다.

#### 다시 읽을 곳의 목록 (10줄)

```ts
 10  const rereaders = new Set<() => void>();
```

- **10줄** "다시 읽어야 할 때 불러 달라"고 맡긴 함수들을 모아 둔다. `Set`은 같은 것을 두 번 넣지 않는 상자다. 이 파일이 기억하는 것은 이것 하나뿐이다.

#### listen: 지금은 아무것도 듣지 않는다 (12–15줄)

```ts
 12  /** 채널을 듣는다. 보내 주는 곳이 없어 불리지 않는다. 돌려준 함수를 부르면 그만 듣는다. */
 13  export function listen<K extends keyof Channels & string>(_channel: K, _handler: (data: Channels[K]) => void): () => void {
 14    return () => {};
 15  }
```

- **13줄** 채널 이름과, 값이 왔을 때 부를 함수를 받는다. 앞의 `<K …>` 덕분에 채널 이름만 보고 값의 모양이 저절로 정해진다. 이름 앞의 밑줄은 "받기는 하지만 쓰지 않는다"는 표시다. 돌려주는 것은 "그만 듣기" 함수다.
- **14줄** `() => {}`는 아무 일도 하지 않는 함수다. 서버에 전화를 걸지도, 받은 함수를 적어 두지도 않는다. 그래서 받은 함수(`_handler`)는 한 번도 불리지 않는다.

이 함수를 부르는 곳은 그대로 남아 있다. `state/account.ts`(계좌), `state/strategies.ts`(켜 둔 전략), `pages/runs/runFeed.ts`([파일 22](#f22)), `chart/periodFeed.ts`(주봉·월봉·년봉), `chart/tickFeed.ts`(틱)가 그렇다. 모두 "듣기 시작하는 함수는 그만두는 함수를 돌려준다"는 약속에 맞춰 쓰고 있어서, 이 함수가 약속의 모양만 지켜 주면 고장 나지 않는다.

#### 다시 읽어 달라고 부탁하기 (17–24줄)

```ts
 17  /** 끊겼다가 다시 이어졌을 때와 거래일이 바뀌었을 때 부른다. 그 사이에 놓친 것을 다시 읽는 데 쓴다. */
 18  export function onReconnect(f: () => void): () => void {
 19    rereaders.add(f);
 20    return () => void rereaders.delete(f);
 21  }
 22
 23  /** 화면마다 읽어 둔 것을 모두 다시 읽게 한다 */
 24  export const rereadAll = () => rereaders.forEach((f) => f());
```

- **18–21줄** 함수를 하나 맡기고, 맡긴 것을 거두는 함수를 돌려준다. `void`는 "돌려받은 값은 쓰지 않는다"는 표시다. [파일 2](#f02)의 `useApi`, [파일 4](#f04)의 `shared`, [파일 5](#f05)의 봉 읽기가 이것을 쓴다.
- **24줄** 맡긴 함수를 모두 부른다. 화면마다 읽어 둔 것을 새로 읽게 하는 단추 같은 것이다. 다만 **지금 소스에는 `rereadAll`을 부르는 곳이 없다.** 예전에는 전화가 다시 이어졌을 때 이 파일이 스스로 불렀는데, 그 코드가 사라졌기 때문이다. 그래서 `onReconnect`에 맡긴 함수들은 맡겨지기만 하고 불리지 않는다.

#### 화면에서 쓰는 훅 (26–33줄)

```ts
 26  /** 컴포넌트가 떠 있는 동안 채널을 듣는다. channel 이 null 이면 쉰다. */
 27  export function useChannel<K extends keyof Channels & string>(channel: K | null, handler: (data: Channels[K]) => void) {
 28    const latest = useRef(handler);
 29    useEffect(() => {
 30      latest.current = handler;
 31    });
 32    useEffect(() => (channel === null ? undefined : listen(channel, (d) => latest.current(d))), [channel]);
 33  }
```

- **27줄** `listen`을 화면 조각 안에서 쓰기 쉽게 감싼 훅이다. 채널이 `null`이면 쉰다.
- **28–31줄** `useRef`는 다시 그려도 사라지지 않는 주머니다. 화면이 다시 그려질 때마다 함수도 새로 만들어지므로, 늘 최신 함수를 주머니에 넣어 둔다.
- **32줄** 채널이 바뀔 때만 다시 듣는다. 값이 오면 주머니 속의 최신 함수를 부르게 되어 있다. 지금은 `listen`이 아무것도 하지 않으므로 이 훅을 써도 값은 오지 않는다.

#### 여러 채널을 한꺼번에 듣기 (35–46줄)

```ts
 35  /** 여러 채널을 한꺼번에 듣는다. 순위 표처럼 줄마다 채널이 다를 때 쓴다. */
 36  export function useChannels<K extends keyof Channels & string>(channels: K[], handler: (channel: K, data: Channels[K]) => void) {
 37    const latest = useRef(handler);
 38    useEffect(() => {
 39      latest.current = handler;
 40    });
 41    const key = channels.join(' ');
 42    useEffect(() => {
 43      const offs = (key ? (key.split(' ') as K[]) : []).map((c) => listen(c, (d) => latest.current(c, d)));
 44      return () => offs.forEach((f) => f());
 45    }, [key]);
 46  }
```

- **36–40줄** 위와 같고, 채널이 여러 개라는 점만 다르다. 순위 표처럼 줄마다 종목이 다를 때 쓴다.
- **41줄** 채널 이름을 한 줄의 글자로 이어 붙인다. 목록은 다시 그릴 때마다 새것으로 보이지만, 글자는 내용이 같으면 같은 것으로 본다.
- **42–45줄** 그 글자가 바뀔 때만 모두 그만 듣고 새로 듣는다.

#### 연결 상태와 마지막으로 들은 때 (48–51줄)

```ts
 48  export const useLiveState = (): LiveState => 'open';
 49
 50  /** 서버의 말을 마지막으로 들은 때(이 컴퓨터의 시각, 밀리초) */
 51  export const lastHeard = () => Date.now();
```

- **48줄** 연결 상태를 묻는 훅이다. 살필 전화가 없으므로 언제나 `'open'`(이어짐)이라고 답한다. `shell/Fallback.tsx`가 이것을 보고 "서버에 연결하지 못했어요"를 보여 줄지 정하는데, 답이 늘 `open`이라 그 안내는 나오지 않는다.
- **51줄** 서버의 말을 마지막으로 들은 때를 묻는 함수다. 들은 말이 없으므로 언제나 "지금"(`Date.now()`, 이 컴퓨터의 시각을 밀리초로 적은 값)을 돌려준다. `state/status.ts`의 `heardUntil`이 이것을 쓴다.

#### 실시간은 이제 여기서 받는다: `api/liveCandles.ts`

이 파일은 번호를 매긴 풀이 대상이 아니어서 핵심만 본다. 아래 코드에는 줄 번호를 붙이지 않았고, 제목과 풀이의 괄호 안 숫자가 `api/liveCandles.ts`의 줄 번호다. 정규장 시간에 실제로 받아 보지는 못해서, 아래는 코드를 읽고 적은 것이다.

**한마디로:** 시세 서버의 WebSocket에 전화를 **하나만** 걸어 두고, 보고 싶은 종목의 목록을 말한다. 그러면 서버가 그 종목들의 장중 1분봉과 호가를 보내 준다. 채널 이름 대신 종목 번호로 나눠 준다는 점이 예전의 `listen`과 다르다.

**서버가 보내는 말 네 가지 (15–22줄)**

```ts
export type LiveMessage =
  /** watch 의 답. 오늘 이미 끝난 봉 전부다. 받으면 차트를 비우고 다시 그린다 */
  | { type: 'history'; candles: TeamCandle[] }
  /** 아직 끝나지 않은 봉 하나와 가장 최근 호가. 바뀐 것이 없어도 종목마다 1초에 한 번 온다. 오늘 받은 호가가 없으면 book 이 null 이다 */
  | { type: 'forming'; candle: TeamCandle; book: TeamBook | null }
  /** 방금 끝난 봉이나 고쳐진 봉 하나 */
  | { type: 'candle'; candle: TeamCandle }
  | { type: 'error'; message: string };
```

- `|`는 "또는"이다. 받는 말은 `type`에 적힌 이름에 따라 넷 가운데 하나다.
- `history`는 "이 종목을 보겠다"는 말의 답이다. 오늘 이미 끝난 봉 전부가 `candles`에 담겨 온다.
- `forming`은 아직 끝나지 않은 봉 하나(`candle`)와 가장 최근 호가(`book`)다. 주석에 따르면 바뀐 것이 없어도 종목마다 1초에 한 번 오고, 오늘 받은 호가가 없으면 `book`이 `null`이다.
- `candle`은 방금 끝났거나 고쳐진 봉 하나다.
- `error`는 서버가 문장으로 알려 주는 오류다.

봉 하나의 모양(`TeamCandle`)은 `api/candles.ts`에, 호가의 모양(`TeamBook`)은 `api/orderbook.ts`에 있다.

**보는 종목을 서버에 말하기 (39–41줄)**

```ts
function tell() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'watch', codes: [...watchers.keys()].slice(0, MOST_CODES) } satisfies LiveWatch));
}
```

- 전화가 이어져 있을 때만 말한다. `watchers`는 종목 번호마다 "소식이 오면 불러 줄 함수들"을 모아 둔 상자이고, 그 이름표(종목 번호)들을 `{"type":"watch","codes":["000660", …]}` 같은 글자로 바꿔 보낸다.
- `.slice(0, MOST_CODES)`는 앞에서 20개까지만 자른다. 한 연결로 볼 수 있는 종목이 20개까지라서다.
- `satisfies LiveWatch`는 "이 값이 `LiveWatch` 모양에 맞는지 검사만 해 달라"는 표시다. 이름을 잘못 적으면 미리 알려 준다.

**전화 걸기 (43–64줄)**

```ts
function connect() {
  if (socket || !watchers.size || typeof WebSocket === 'undefined') return;
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/market/live`);
  socket = ws;
  ws.onopen = tell;
  ws.onmessage = (event) => {
    let message: LiveMessage;
    try {
      message = JSON.parse(String(event.data)) as LiveMessage;
    } catch {
      return;
    }
    const code = codeOf(message);
    // history 는 종목마다 따로 온다. error 는 어느 종목의 것인지 알 수 없어 모두에게 알린다
    (code === undefined ? [...watchers.values()] : [watchers.get(code) ?? new Set<Heard>()]).forEach((set) => set.forEach((f) => f(message)));
  };
  ws.onclose = () => {
    if (socket === ws) socket = null;
    clearTimeout(retry);
    if (watchers.size) retry = setTimeout(connect, RETRY_MS);
  };
}
```

- **44줄** 이미 걸려 있거나, 보는 종목이 하나도 없거나, WebSocket을 쓸 수 없는 곳이면 걸지 않는다.
- **45줄** 지금 페이지의 주소를 보고 WebSocket 주소를 만든다. 페이지가 `https`면 암호화된 `wss`, 아니면 `ws`다. 주소는 `/market/live`다. 시세 서버의 진짜 주소는 여기에 없다. `/market`으로 시작하는 요청을 개발 서버(`vite.config.ts`)가 `.env`에 적어 둔 시세 서버로 넘기면서 열쇠를 붙인다.
- **46–47줄** 지금 전화로 적어 두고, 이어지면 곧바로 보는 종목을 말한다(`tell`).
- **48–54줄** 말이 왔을 때다. 글자를 값으로 바꾸고, 바꾸지 못하면 그 말은 버린다.
- **55–57줄** 어느 종목의 말인지 알아내어(`codeOf`, 37줄) 그 종목을 듣는 함수들에게만 전한다. 종목을 알 수 없는 말은 모든 종목의 함수들에게 전한다. `error`가 그렇고, 봉이 하나도 없는 `history`도 첫 봉에서 종목을 읽을 수 없어 그렇게 된다.
- **59–63줄** 끊겼을 때다. 전화를 비우고, 아직 보는 종목이 있으면 3초(`RETRY_MS`) 뒤에 다시 건다.

**watchLive: 종목 하나 듣기 시작하고 그만두기 (70–84줄)**

```ts
export function watchLive(code: string, heard: Heard): () => void {
  const set = watchers.get(code) ?? new Set<Heard>();
  watchers.set(code, set.add(heard));
  if (set.size === 1) tell();
  connect();
  return () => {
    set.delete(heard);
    if (set.size) return;
    watchers.delete(code);
    if (watchers.size) return tell();
    clearTimeout(retry);
    socket?.close();
    socket = null;
  };
}
```

- **70줄** 종목 번호(`code`)와, 말이 왔을 때 부를 함수(`heard`)를 받는다. 돌려주는 것은 "그만 듣기" 함수다.
- **71–72줄** 그 종목을 듣는 함수들의 목록을 찾고, 없으면 새로 만들어 이 함수를 넣는다.
- **73줄** 이 종목을 듣는 곳이 처음 생긴 것이면 서버에 보는 종목을 다시 말한다.
- **74줄** 전화를 건다. 이미 걸려 있으면 `connect`가 아무 일도 하지 않는다.
- **75–77줄** 그만 들을 때다. 목록에서 빼고, 같은 종목을 듣는 곳이 남아 있으면 여기서 끝낸다.
- **78–79줄** 이 종목을 듣는 곳이 없으면 종목을 지운다. 다른 종목이 남아 있으면 줄어든 목록을 서버에 다시 말한다.
- **80–82줄** 보는 종목이 하나도 없으면 다시 걸기 예약을 지우고 전화를 끊는다.

`watchLive`를 쓰는 곳은 둘이다. [파일 5](#f05)의 `listen`(94줄)이 봉을 받고, `pages/stock/useBook.ts`가 `forming`에 함께 오는 호가를 받는다. 주석(66–69줄)에 따르면 전화가 다시 이어지면 서버가 `history`를 새로 보내므로, 끊긴 동안 빠진 봉이 채워진다.

<a id="f04"></a>

### 4. `state/shared.ts`: 한 번 읽고, 그 뒤로는 소식을 들으며 고치는 값

**한마디로:** 내 계좌, 지수, 관심 종목, 전략 목록, 알림처럼 **여러 화면이 함께 보는 값**을 만드는 도구다. 처음에는 HTTP로 전체를 읽는다. 그 뒤로 내 계좌(`state/account.ts`의 6줄)와 지수(`state/indices.ts`의 5줄)는 채널로 온 값으로 바로 바꾸고, 전략 목록(`state/strategies.ts`의 47줄)은 켜고 끈 소식이 오면 HTTP로 다시 읽게 되어 있다. 관심 종목(`state/watchlist.ts`의 7줄)은 듣는 채널이 없어서, 화면이 `set`으로 시세를 넣어 준다.

**지금은:** 이 파일의 코드는 바뀌지 않았다. 다만 처음 읽는 요청은 [파일 2](#f02)가 "아직 연결되지 않았어요"로 거절하고, 채널은 [파일 3](#f03)의 `listen`이 아무것도 듣지 않는다. 그래서 `shared`로 만든 값은 화면이 보기 시작해도 값이 없고 오류만 담긴 채로 있다. 서버의 상태(`state/status.ts`)는 예전에는 `shared`로 만든 값이었지만 이제는 `shared`를 쓰지 않는다. 알려 주는 서버가 없어서, 이 컴퓨터의 시각으로 상태를 만든다.

**앞의 파일과 다른 점:** `useApi`는 화면 하나가 주소 하나를 읽는 도구다. `shared`는 화면이 몇 개든 요청 하나, 구독 하나로 묶는다.

#### 가져오기 (1–3줄)

```ts
  1  import { ApiError, api } from '../api/client';
  2  import { onReconnect } from '../api/live';
  3  import { createStore, useStore, type Store } from './store';
```

- **1–2줄** 요청 보내기와, 다시 이어졌을 때 알려 달라는 부탁을 가져온다.
- **3줄** `createStore`는 값 하나와 "바뀌면 불러 줄 함수들"을 담는 작은 상자를 만든다. 하는 일은 셋이다. `get`은 지금 값 보기, `set`은 바꾸기, `subscribe`는 바뀌면 불러 달라고 하기다.

#### 모양 정하기 (5–18줄)

```ts
  5  export interface SharedState<T> {
  6    data: T | undefined;
  7    error: ApiError | null;
  8  }
  9  export interface Shared<T> {
 10    /** 컴포넌트가 떠 있는 동안 값을 읽는다 */
 11    use: () => SharedState<T>;
 12    get: () => T | undefined;
 13    /** 값의 일부만 읽는 훅을 만들 때 쓴다. 듣는 동안은 use 처럼 읽는 곳으로 센다 */
 14    subscribe: (f: () => void) => () => void;
 15    /** 서버 응답을 기다리지 않고 값을 바꾼다 */
 16    set: (next: T | undefined | ((prev: T | undefined) => T | undefined)) => void;
 17    reload: () => Promise<void>;
 18  }
```

- **5–8줄** 상자에 담길 것이다. 읽은 값(`data`)과 실패한 이유(`error`).
- **9–18줄** `shared`가 돌려주는 도구 묶음이다. 화면에서는 `use`를, 화면 밖에서는 `get`을 쓴다. `set`은 서버를 기다리지 않고 값을 바꾸고, `reload`는 다시 읽는다.

#### 만들 때 받는 것 (20–34줄)

```ts
 20  /**
 21   * REST 로 한 번 읽고 채널로 계속 고치는 값. 몇 군데에서 읽든 요청과 구독은 하나다.
 22   * 처음 읽는 곳이 생기면 시작하고, 아무도 읽지 않으면 채널을 끊는다. 다시 읽기 시작하면 REST 부터 새로 읽는다.
 23   * arrived 는 REST 로 읽은 값을 화면보다 먼저 보고, 화면에 둘 값을 돌려준다. held 는 그때까지 갖고 있던 값이고,
 24   * before 는 읽기 시작할 때 갖고 있던 값이다. 둘의 차이가 읽는 사이에 채널로 온 것이다.
 25   */
 26  export function shared<T>(
 27    path: string,
 28    follow?: (set: Shared<T>['set']) => () => void,
 29    arrived: (data: T, held: T | undefined, before: T | undefined) => T = (data) => data,
 30  ): Shared<T> {
 31    const state = createStore<SharedState<T>>({ data: undefined, error: null });
 32    let readers = 0;
 33    let stop: (() => void) | null = null;
 34    let asked = 0;
```

- **26줄** 여러 화면이 함께 볼 값을 하나 만드는 함수다.
- **27줄** `path`는 처음에 읽을 주소다.
- **28줄** `follow`는 어떤 채널을 들으며 어떻게 고칠지 적은 함수다. 없으면 채널을 듣지 않는다.
- **29줄** `arrived`는 HTTP로 읽은 값이 화면에 가기 전에 한 번 손보는 함수다. 주지 않으면 받은 값을 그대로 쓴다.
- **30–31줄** 값을 담을 상자를 만든다. 처음에는 값도 오류도 없다.
- **32줄** 지금 이 값을 보고 있는 곳의 수다.
- **33줄** 그만 들을 때 부를 함수다. 듣고 있지 않으면 `null`이다.
- **34줄** 요청을 몇 번 보냈는지 센다. 늦게 온 옛 답을 가려내는 데 쓴다.

#### 값 바꾸기 (36–40줄)

```ts
 36    const set: Shared<T>['set'] = (next) =>
 37      state.set((prev) => {
 38        const data = typeof next === 'function' ? (next as (prev: T | undefined) => T | undefined)(prev.data) : next;
 39        return data === prev.data ? prev : { data, error: null };
 40      });
```

- **36–38줄** 새 값을 바로 받거나, 지금 값을 넣으면 새 값을 주는 함수를 받는다.
- **39줄** 바뀐 것이 없으면 앞의 묶음을 그대로 돌려준다. 그러면 화면이 다시 그려지지 않는다. 바뀌었으면 오류를 지우고 새 값을 담는다.

#### 다시 읽기 (42–55줄)

```ts
 42    async function reload() {
 43      const mine = ++asked;
 44      const before = state.get().data;
 45      let next: SharedState<T>;
 46      try {
 47        const data = await api.get<T>(path);
 48        if (mine !== asked) return; // 먼저 보낸 요청이 나중에 도착했다
 49        next = { data: arrived(data, state.get().data, before), error: null };
 50      } catch (e) {
 51        if (mine !== asked) return;
 52        next = { data: state.get().data, error: e instanceof ApiError ? e : new ApiError(String(e), 0) };
 53      }
 54      state.set(next);
 55    }
```

- **42–43줄** 다시 읽는 함수다. 이번 요청의 번호를 받는다. `++asked`는 1을 더한 뒤의 값이다.
- **44줄** 읽기 시작할 때 갖고 있던 값을 적어 둔다. 읽는 사이에 채널로 무엇이 왔는지 견주려는 것이다.
- **45줄** 상자에 새로 담을 것을 놓을 자리다.
- **46–47줄** 서버에 묻고 답을 기다린다.
- **48줄** 기다리는 동안 더 새로운 요청이 나갔으면 이 답은 버린다. 먼저 보낸 요청의 답이 나중에 올 수도 있기 때문이다.
- **49줄** 받은 값을 `arrived`에 넣어 화면에 둘 값을 정한다.
- **50–53줄** 실패했을 때다. 값은 갖고 있던 것을 그대로 두고 이유만 적는다. 화면의 숫자가 갑자기 사라지지 않는다.
- **54줄** 상자에 담는다. 보고 있던 화면들이 다시 그려진다.

#### 시작하기 (57–61줄)

```ts
 57    function start() {
 58      void reload();
 59      const offs = [follow?.(set), onReconnect(() => void reload())];
 60      return () => offs.forEach((off) => off?.());
 61    }
```

- **57–58줄** 처음 보는 화면이 생겼을 때 시작하는 함수다. 먼저 HTTP로 한 번 읽는다.
- **59줄** 채널을 듣기 시작하고, 다시 이어졌을 때 새로 읽도록 부탁한다. 두 함수 모두 "그만두기" 함수를 돌려주므로 `offs`에 모아 둔다.
- **60줄** 그만둘 때는 모아 둔 것을 모두 부른다.

#### 보는 곳의 수를 세기 (63–83줄)

```ts
 63    const counted: Store<SharedState<T>> = {
 64      ...state,
 65      subscribe(f) {
 66        const off = state.subscribe(f);
 67        readers += 1;
 68        if (!stop) stop = start();
 69        else if (readers === 1 && state.get().error) void reload(); // 실패한 채로 다시 열렸다
 70        return () => {
 71          off();
 72          readers -= 1;
 73          // 화면을 옮기면 곧바로 다시 읽는 일이 많아서, 조금 뒤에도 아무도 없을 때만 끊는다
 74          setTimeout(() => {
 75            if (readers > 0) return;
 76            stop?.();
 77            stop = null;
 78          }, 1_000);
 79        };
 80      },
 81    };
 82    return { use: () => useStore(counted), get: () => state.get().data, subscribe: counted.subscribe, set, reload };
 83  }
```

- **63–64줄** 위의 상자를 그대로 베끼되, `subscribe`만 바꾼 새 상자를 만든다. `...state`는 "state에 든 것을 모두 펼쳐 넣는다"는 뜻이다.
- **65–67줄** 보는 곳이 하나 생기면 수를 1 늘린다.
- **68줄** 아직 시작하지 않았으면 시작한다. 그래서 아무도 보지 않는 값은 읽지도 않는다.
- **69줄** 모두 나간 지 1초가 안 되어 다시 보기 시작했는데 앞서 실패한 채였으면 다시 읽는다. 다른 곳이 이미 보고 있으면 다시 읽지 않는다.
- **70–72줄** 그만 볼 때 부르는 함수다. 수를 1 줄인다.
- **74–78줄** 1초 뒤에도 보는 곳이 없으면 채널을 끊는다. 화면을 옮기면 곧바로 다시 보는 일이 많아서다. [파일 5](#f05)의 `subscribe`에도 같은 1초 기다리기가 있다.
- **82줄** 만든 도구들을 묶어 돌려준다. `use`는 이 상자를 화면에 잇는 훅이다.

`shared`로 만든 값은 `state/account.ts`(내 계좌), `state/indices.ts`(지수), `state/strategies.ts`(내 전략), `state/watchlist.ts`(관심 종목), `state/alerts.ts`(알림), `pages/strategies/examples.ts`(예시 전략)에 있다. 이 파일을 읽고 나서 19줄짜리 `state/account.ts`를 열어 보면 쓰임새가 바로 보인다.

<a id="part4"></a>

## 4부. 차트 (파일 5–9)

다섯 파일은 한 줄로 이어진다. 봉을 받아(파일 5) → 화면에 그릴 재료로 정리하고(파일 6) → 가로 위치(파일 7)와 세로 위치(파일 8)를 정한 다음 → 알맞은 때에 그린다(파일 9).

이 다섯을 이어 주는 것은 `chart/useCandles.ts`와 `chart/Chart.tsx`다. 화면은 `useCandles`로 파일 5의 봉을 받아 `Chart`에 넘긴다. `Chart`는 그 봉을 파일 6의 `buildModel`에 넣고, 나온 것을 파일 9의 `engine.update`에 건넨다. 파일 7과 8은 파일 9가 부른다.

관련 이슈: [#27 차트](https://github.com/Team-FireAnt/Stock_Studio/issues/27), [#28 차트 조작](https://github.com/Team-FireAnt/Stock_Studio/issues/28), [#29 차트 표시](https://github.com/Team-FireAnt/Stock_Studio/issues/29)

<a id="f05"></a>

### 5. `chart/candleFeed.ts`: 봉을 받아 한 줄로 잇는 곳

**한마디로:** 종목 하나, 봉 간격 하나의 봉 목록을 책임진다. 시세 서버에서 한꺼번에 읽은 옛 봉과 실시간으로 하나씩 오는 새 봉을 **빠짐없이 하나의 목록으로** 잇는다.

**흐름:**

1. 차트가 보기 시작하면 최근 봉 600개를 시세 서버에서 읽는다(`refresh` → `read`).
2. 1분봉 차트는 실시간으로 온 봉을 목록에 합친다(`listen` → `onBar`). 새 봉이 시작되면 3초 뒤에 최근 봉 10개를 다시 읽어, 막 끝난 봉을 바로잡는다.
3. 1분봉이 아닌 차트는 실시간 봉을 합치지 않는다. 시세 서버가 실시간으로 주는 봉은 1분봉뿐이어서다. 그 대신 1분봉 하나가 끝났다는 소식이 올 때마다 3초 뒤에 최근 봉 10개를 다시 읽는다.
4. 사용자가 왼쪽으로 가면 더 옛 봉 600개를 읽어 앞에 붙인다(`loadOlder`).

**시세 서버와 이어진 곳:** 봉을 읽는 곳은 `read`(181줄)이고, 실시간으로 듣는 곳은 `listen`(93줄)이다. 시세 서버의 봉은 이름이 붙은 묶음(`{"time": …, "open": …}`)이고 여기서 쓰는 봉은 숫자를 차례로 늘어놓은 배열이라, `api/candles.ts`의 `barOf`와 `candlesOf`가 그 사이를 바꿔 준다. 시세 서버가 주는 봉의 길이는 1분, 5분, 15분, 30분, 1시간, 일뿐이다. 그 밖의 분봉(3분, 10분, 120분, 240분)과 주봉·월봉·년봉(`periodFeed.ts`), 틱(`tickFeed.ts`)은 `read`가 "아직 연결되지 않았어요"로 끝난다. 봉을 읽는 쪽은 2026년 12월 28일에 시세 서버에 실제로 이어 확인했고, 실시간으로 듣는 쪽은 정규장 시간에 보지 못해 코드를 읽고 적은 것이다.

#### 가져오기 (1–8줄)

```ts
  1  import { barOf, candlesOf, fetchCandles, intervalOf } from '../api/candles';
  2  import { ApiError, unlinked } from '../api/client';
  3  import { onReconnect } from '../api/live';
  4  import { watchLive } from '../api/liveCandles';
  5  import type { BarTuple, Candles, Epoch, Hours, MinuteFrame, Timeframe } from '../api/types';
  6  import { serverNow } from '../state/clock';
  7  import { mergeBar, mergePage, sameDay, TIME } from './bars';
  8  import { isRegular } from './time';
```

- **1줄** 시세 서버의 봉을 다루는 도구다. `fetchCandles`는 지난 봉을 묻고, `candlesOf`는 그 답을, `barOf`는 봉 하나를 화면의 모양으로 바꾼다. `intervalOf`는 화면이 쓰는 봉 길이의 이름을 서버가 쓰는 이름으로 바꾼다.
- **2줄** 오류의 모양(`ApiError`)과, "아직 연결되지 않았어요" 오류를 만드는 `unlinked`다. [파일 2](#f02)에 있다.
- **3줄** "다시 읽어야 할 때 불러 달라"고 부탁하는 함수다. [파일 3](#f03)에 있다.
- **4줄** 시세 서버의 실시간 봉을 듣는 `watchLive`다. [파일 3](#f03)의 끝에서 보았다.
- **5줄** 모양의 이름들이다. `BarTuple`이 봉 하나이고, `[시작 시각, 시가, 고가, 저가, 종가, 거래량, 거래대금]` 순서의 배열이다. 시세 서버에서 온 봉에는 여덟째 칸에 끝난 시각이 더 붙는다. `Epoch`는 1970년 1월 1일부터 센 초로 적은 시각이다. `MinuteFrame`은 `'1m'`, `'5m'` 같은 분봉 길이의 이름이고, `Timeframe`은 거기에 일·주·월·년과 틱까지 더한 것이다.
- **6줄** `serverNow`는 서버의 시계에 맞춘 지금이다. 맞추는 함수(`state/clock.ts`의 `syncClock`)를 부르는 곳이 테스트 말고는 없어서, 지금은 이 컴퓨터의 시각과 같다.
- **7줄** 봉을 다루는 도구다. `mergeBar`는 봉 하나를, `mergePage`는 봉 여러 개를 목록에 합친다. `TIME`은 0이고, `bar[TIME]`은 "봉의 첫 칸", 곧 시작 시각이다.
- **8줄** 정규장의 봉인지 묻는 함수다.

#### 차트가 받아 보는 것 (10–18줄)

```ts
 10  export interface FeedState {
 11    bars: BarTuple[];
 12    /** 마지막 날의 전일 종가. 주·월·년 봉에서도 지난주의 종가가 아니다 */
 13    prevClose: number | null;
 14    /** 첫 봉을 기다리는 중 */
 15    loading: boolean;
 16    /** 마지막 읽기가 실패했다. 이미 받은 봉은 그대로 있다 */
 17    error: ApiError | null;
 18  }
```

- **10–18줄** 봉 목록(`bars`), 전일 종가(`prevClose`), 첫 봉을 기다리는 중인지(`loading`), 마지막 읽기가 실패한 이유(`error`)다. 실패해도 이미 받은 봉은 지우지 않는다.

#### 정해 둔 숫자 (20–27줄)

```ts
 20  /** 한 번에 읽는 봉의 수 */
 21  export const PAGE = 600;
 22  /** 끝난 봉을 확인하려고 다시 읽는 봉의 수 */
 23  export const RECENT = 10;
 24  /** 새 봉이 생기고 나서 끝난 봉을 다시 읽기까지 기다리는 시간(ms) */
 25  const SETTLE = 3_000;
 26  /** 보던 봉을 다시 읽지 못했을 때 스스로 다시 해 보기까지 기다리는 시간(ms) */
 27  const AGAIN = 5_000;
```

- **21줄** 한 번에 읽는 봉은 600개다.
- **23줄** 막 끝난 봉을 바로잡으려고 다시 읽는 봉은 10개다.
- **25줄** 새 봉이 생기고 3초 뒤에 다시 읽는다. 늦게 도착하는 체결을 기다리는 시간이다.
- **27줄** 읽기에 실패하면 5초 뒤에 스스로 다시 해 본다.

#### 기억하는 것 (29–56줄)

```ts
 29  /**
 30   * 종목 하나, 단위 하나의 봉. REST 로 읽은 구간과 실시간으로 받은 봉을 하나로 합친다.
 31   * 듣는 곳이 있는 동안에만 서버와 이야기하고, 아무도 듣지 않으면 가진 봉만 기억한다.
 32   * 분봉과 일봉은 이대로 쓰고, 실시간으로 받는 것이 다른 주·월·년 봉(PeriodFeed)과 틱(TickFeed)은 여기서 몇 가지만 바꾼다.
 33   */
 34  export class CandleFeed {
 35    private state: FeedState = { bars: [], prevClose: null, loading: true, error: null };
 36    protected bars: BarTuple[] = [];
 37    /** 첫 구간을 받았는지. 그 전에 온 실시간 봉은 모아만 두고 보여 주지 않는다 */
 38    protected ready = false;
 39    protected more = true;
 40    /** 왼쪽으로 가서 더 읽은 봉의 수 */
 41    protected older = 0;
 42    private paging = false;
 43    private readAt = 0;
 44    /** 여기까지는 서버에서 이어서 읽어 빠진 봉이 없다. 실시간으로 받은 봉은 사이가 비어 있을 수 있어 세지 않는다 */
 45    private solidTo: Epoch = -Infinity;
 46    private timer: ReturnType<typeof setTimeout> | undefined;
 47    private stop: (() => void) | null = null;
 48    private readonly readers = new Set<() => void>();
 49
 50    /** until 을 주면 그 시각 앞의 봉만 읽고 실시간으로 바뀌지 않는다. */
 51    constructor(
 52      protected readonly symbol: string,
 53      protected readonly tf: Timeframe,
 54      private readonly hours: Hours,
 55      private readonly until: Epoch | null,
 56    ) {}
```

- **34줄** `CandleFeed`라는 틀을 만든다. 종목과 간격마다 이 틀로 하나씩 찍어 낸다. 분봉과 일봉이 이 틀을 그대로 쓴다. 주봉·월봉·년봉과 틱은 이 틀을 물려받아 몇 군데만 바꾼 `PeriodFeed`, `TickFeed`를 쓴다.
- **35줄** 차트에 보여 주는 묶음이다. 처음에는 비어 있고 기다리는 중이다.
- **36줄** 실제로 모으고 있는 봉 목록이다. `protected`는 이 틀과, 이 틀을 물려받은 것만 쓴다는 표시다.
- **38줄** 첫 600개를 받았는지다. 그 전에 온 실시간 봉은 모아만 두고 보여 주지 않는다.
- **39줄** 더 옛 봉이 있는지다.
- **41줄** 왼쪽으로 가서 더 읽은 봉의 수다. 틱 차트가 쓴다.
- **42줄** 옛 봉을 읽는 중인지다. 두 번 겹쳐 읽지 않게 막는다.
- **43줄** 마지막으로 읽은 때다.
- **45줄** 여기까지는 빠진 봉이 없다고 믿을 수 있는 시각이다. `-Infinity`는 "아직 아무 데도 아니다"라는 뜻이다.
- **46줄** 다시 읽기로 예약해 둔 시계다.
- **47줄** 그만 들을 때 부를 함수다. `null`이면 쉬는 중이다.
- **48줄** 봉이 바뀌면 불러 줄 함수들이다.
- **51–56줄** 만들 때 받는 네 가지다. 종목(`symbol`), 봉 간격(`tf`), 정규장만 볼지(`hours`), 어느 시각 앞까지만 볼지(`until`). `until`을 주면 지난 봉만 읽고 실시간으로 바뀌지 않는다. 디버거와 끝난 실행의 차트가 그렇게 쓴다.

#### 보기 시작하고 그만 보기 (58–76줄)

```ts
 58    readonly get = () => this.state;
 59
 60    readonly subscribe = (f: () => void) => {
 61      this.readers.add(f);
 62      this.stop ??= this.start();
 63      return () => {
 64        this.readers.delete(f);
 65        // 화면을 옮기면 곧바로 다시 듣는 일이 많아서, 조금 뒤에도 아무도 없을 때만 끊는다
 66        setTimeout(() => {
 67          if (this.readers.size) return;
 68          this.stop?.();
 69          this.stop = null;
 70        }, 1_000);
 71      };
 72    };
 73
 74    get idle() {
 75      return this.stop === null;
 76    }
```

- **58줄** 지금 묶음을 돌려준다.
- **60–61줄** 차트가 "바뀌면 불러 달라"고 등록한다.
- **62줄** `??=`는 "비어 있을 때만 채워라"다. 쉬고 있었으면 시작하고, 이미 듣고 있으면 그대로 둔다.
- **63–70줄** 돌려준 함수를 부르면 그만 본다. 1초 뒤에도 아무도 없으면 서버와의 이야기를 끊는다. 모아 둔 봉은 그대로 남아서, 다시 열면 바로 보인다.
- **74–76줄** 쉬는 중인지 알려 준다.

#### 읽기와 듣기 시작 (78–102줄)

```ts
 78    private start(): () => void {
 79      void this.refresh();
 80      if (this.until !== null) return () => {};
 81      const offs = [this.listen(), onReconnect(this.reload)];
 82      return () => {
 83        offs.forEach((off) => off());
 84        clearTimeout(this.timer);
 85        this.timer = undefined;
 86      };
 87    }
 88
 89    /**
 90     * 새로 생긴 봉을 듣는다. 돌려준 함수를 부르면 그만 듣는다.
 91     * 시세 서버의 장중 봉은 1분봉뿐이다. 다른 길이의 차트는 1분봉이 끝날 때마다 끝난 봉을 다시 읽는다.
 92     */
 93    protected listen(): () => void {
 94      return watchLive(this.symbol, (message) => {
 95        if (message.type === 'error') return;
 96        if (this.tf !== '1m') {
 97          if (message.type === 'candle' && this.ready) this.later(SETTLE, () => this.refresh(RECENT));
 98          return;
 99        }
100        (message.type === 'history' ? message.candles : [message.candle]).forEach((c) => this.onBar(barOf(c)));
101      });
102    }
```

- **78–79줄** 먼저 최근 봉을 읽는다.
- **80줄** 지난 봉만 보는 경우면 실시간으로 들을 것이 없으니 여기서 끝낸다.
- **81줄** 실시간 봉을 듣기 시작하고, "다시 읽어야 할 때 불러 달라"고 `reload`를 맡겨 둔다. [파일 3](#f03)에서 보았듯 맡긴 함수를 부르는 곳이 지금은 없다.
- **82–86줄** 그만둘 때 할 일이다. 듣기를 멈추고 예약을 지운다.
- **89–92줄** 주석이다. 시세 서버가 실시간으로 주는 봉은 1분봉뿐이라고 적혀 있다.
- **93–94줄** 이 종목의 실시간 소식을 듣는다. `watchLive`가 돌려준 "그만 듣기" 함수를 그대로 돌려준다. 소식(`message`)이 올 때마다 아래가 불린다.
- **95줄** 서버가 오류라고 알려 온 말은 여기서는 쓰지 않는다.
- **96–99줄** 1분봉 차트가 아닐 때다. 실시간으로 온 1분봉을 5분봉 목록에 그대로 넣을 수는 없으므로 합치지 않는다. 그 대신 1분봉 하나가 끝났다는 소식(`candle`)이 오고 첫 봉을 이미 받았으면(`ready`), 3초 뒤에 최근 10개를 다시 읽도록 예약한다. 그 밖의 소식은 버린다.
- **100줄** 1분봉 차트일 때다. `history`면 담겨 온 봉 전부를, `forming`이나 `candle`이면 봉 하나를 꺼낸다. 하나씩 `barOf`로 화면의 봉으로 바꿔 `onBar`에 넘긴다. `조건 ? 가 : 나`는 조건이 맞으면 가, 아니면 나다.

주봉·월봉·년봉과 틱은 `listen`을 바꿔 쓴다(`periodFeed.ts`의 18줄, `tickFeed.ts`의 33줄). 두 파일은 지금도 [파일 3](#f03)의 `listen`으로 채널을 듣게 되어 있어서, 실시간 값이 오지 않는다.

#### 다시 읽기 예약 (104–124줄)

```ts
104    /** ms 뒤에 다시 읽는다. 이미 기다리고 있으면 그대로 둔다. */
105    protected later(ms: number, read: () => Promise<void>) {
106      this.timer ??= setTimeout(() => {
107        this.timer = undefined;
108        void read();
109      }, ms);
110    }
111
112    /**
113     * 보던 봉을 다시 읽지 못했을 때, 듣는 동안은 잠시 뒤 스스로 다시 해 본다. 연결이 막 이어졌을 때는 서버도 바빠서 실패하기 쉬운데,
114     * 일봉처럼 새 봉이 드문 차트에는 실패했다는 말이 종일 남는다.
115     */
116    protected again(read: () => Promise<void>) {
117      if (this.ready && !this.idle) this.later(AGAIN, read);
118    }
119
120    /** 처음부터 다시 읽는다. 실패한 뒤나 연결이 끊겼다 이어졌을 때 쓴다. */
121    readonly reload = () => {
122      if (this.state.error) this.publish({ error: null, loading: !this.ready });
123      void this.refresh();
124    };
```

- **105–110줄** 몇 밀리초 뒤에 읽도록 예약한다. 이미 예약이 있으면 새로 잡지 않으므로, 여러 번 불려도 한 번만 읽는다.
- **116–118줄** 실패한 뒤에 다시 해 보기다. 봉을 한 번이라도 받았고 누군가 보고 있을 때만 한다. 처음부터 읽지 못한 차트는 스스로 다시 해 보지 않는다.
- **121–124줄** 처음부터 다시 읽기다. 앞의 오류를 먼저 지우고 읽는다. 81줄에서 맡겨 둔 함수가 이것이다.

#### 옛 봉을 앞에 붙이기 (126–142줄)

```ts
126    /** 왼쪽 끝에 가까워졌을 때 더 오래된 봉을 앞에 붙인다. */
127    readonly loadOlder = () => {
128      const oldest = this.bars[0];
129      if (this.paging || !this.more || !this.ready || !oldest) return;
130      this.paging = true;
131      void this.read(PAGE, oldest[TIME])
132        .then((page) => {
133          if (!page || this.bars[0]![TIME] !== oldest[TIME]) return; // 읽는 사이에 앞의 봉을 버렸으면 이어지지 않는다
134          this.more = page.more;
135          this.older += page.bars.length;
136          this.bars = [...page.bars, ...this.bars];
137          this.publish({ error: null });
138        })
139        .finally(() => {
140          this.paging = false;
141        });
142    };
```

- **127–128줄** 왼쪽 끝에 가까워졌을 때 불린다. 지금 갖고 있는 가장 옛 봉이다.
- **129줄** 이미 읽는 중이거나, 더 옛 봉이 없거나, 아직 첫 봉을 받지 못했으면 아무것도 하지 않는다. `||`는 "또는"이다.
- **130–131줄** 읽는 중이라고 적고, 가장 옛 봉의 시각보다 **앞의** 600개를 읽는다.
- **132–133줄** 답이 왔다. 그 사이에 목록이 바뀌어 이을 자리가 달라졌으면 버린다.
- **134–137줄** 더 있는지 적고, 읽은 봉을 앞에, 갖고 있던 봉을 뒤에 놓아 새 목록을 만든 뒤 차트에 알린다.
- **139–141줄** 끝나면 읽는 중 표시를 지운다. 성공이든 실패든 지운다.

#### 더 나중 시각으로 옮겼을 때 (144–147줄)

```ts
144    /** 오늘 안에서 시각을 앞으로 옮길 때, 마지막으로 읽은 뒤에 생긴 봉이 필요하면 다시 읽는다. */
145    cover(at: Epoch) {
146      if (this.ready && at > this.readAt) void this.refresh();
147    }
```

- **145–146줄** 디버거처럼 지난 시각을 보는 차트에서 더 나중 시각으로 옮겼는데, 그 시각이 마지막으로 읽은 때보다 뒤면 다시 읽는다.

#### 최근 봉 읽기 (149–166줄)

```ts
149    protected async refresh(count = PAGE): Promise<void> {
150      const at = serverNow();
151      const page = await this.read(count, this.until);
152      if (!page) return this.again(() => this.refresh(count));
153      this.readAt = at;
154      const first = page.bars[0]?.[TIME];
155      if (first !== undefined) {
156        // 컴퓨터가 잠들어 있던 사이에 봉이 많이 생기면 읽은 구간이 갖고 있던 봉에 닿지 않는다.
157        // 넉넉히 다시 읽고, 그래도 닿지 않으면 앞의 봉을 버린다. 버린 봉은 왼쪽으로 가면 다시 읽는다
158        const hole = first > this.solidTo;
159        if (hole && count < PAGE) return this.refresh();
160        this.bars = mergePage(hole ? this.bars.filter((b) => b[TIME] > first) : this.bars, page.bars);
161        this.solidTo = page.bars.at(-1)![TIME];
162      }
163      if (this.bars[0]?.[TIME] === first) this.more = page.more; // 이번에 읽은 구간이 가장 오래된 봉이다
164      this.ready = true;
165      this.publish({ prevClose: page.prev_close, error: null });
166    }
```

- **149줄** `count`를 주지 않으면 600개를 읽는다.
- **150–151줄** 읽기 시작한 때를 적고 서버에 묻는다.
- **152–153줄** 실패했으면 잠시 뒤에 다시 해 보기로 하고(위의 `again`) 끝낸다. 성공했으면 읽은 때를 적는다.
- **154–155줄** 받은 첫 봉의 시각이다. 봉이 하나도 없으면 아래를 건너뛴다.
- **158줄** 이번에 받은 첫 봉이 `solidTo`(45줄, 빠짐없이 읽은 마지막 봉)보다 뒤면 사이가 빈 것이다(`hole`). 컴퓨터가 잠들었다 깨면 이런 일이 생긴다. 처음 읽을 때도 `solidTo`가 아직 없어서 비었다고 본다.
- **159줄** 10개만 읽었는데 사이가 비었으면 600개를 다시 읽는다.
- **160줄** 그래도 비어 있으면, 새로 받은 첫 봉까지의 옛 봉은 버리고 그 뒤에 실시간으로 온 봉만 남겨 새로 받은 것과 합친다. 비어 있지 않으면 갖고 있던 봉과 모두 합친다. 같은 시각의 봉은 거래량이 큰 쪽을 남긴다.
- **161줄** 여기까지는 빠진 봉이 없다고 적는다.
- **163줄** 이번에 읽은 구간이 가장 옛 봉이면, 더 있는지도 이번 답을 따른다.
- **164–165줄** 이제 보여 줄 수 있다고 적고 차트에 알린다.

#### 실시간 봉 하나가 왔을 때 (168–178줄)

```ts
168    protected onBar(bar: BarTuple) {
169      if (this.hours === 'regular' && !isRegular(bar[TIME])) return; // 채널은 장 시작 전과 장 마감 뒤의 봉도 보낸다
170      const last = this.bars.at(-1);
171      this.bars = mergeBar(this.bars, bar);
172      if (!this.ready) return;
173      if (last && bar[TIME] > last[TIME]) {
174        // 밀린 값이 있으면 채널의 마지막 값만 온다. 방금 끝난 봉의 마지막 체결이 빠졌을 수 있다
175        this.later(SETTLE, () => this.refresh(RECENT));
176      }
177      this.publish(last && !sameDay(last, bar) ? { prevClose: null } : {}); // 어제의 기준은 오늘 봉에 맞지 않는다
178    }
```

- **168–169줄** 1분봉 차트에 실시간 봉이 하나 올 때마다 불린다(100줄). `history`로 한꺼번에 온 봉들도 하나씩 여기를 지난다. 정규장만 보는 차트면 장 시작 전과 장 마감 뒤의 봉은 버린다.
- **170–171줄** 지금의 마지막 봉을 기억해 두고, 새로 온 봉을 합친다. 시작 시각이 같은 봉이 있으면 거래량이 더 많은 쪽, 곧 나중 것을 남긴다. 없으면 시각의 차례에 맞는 자리에 넣는다.
- **172줄** 첫 600개를 받기 전이면 모아만 둔다.
- **173–176줄** 새 봉이 시작됐다는 것은 앞 봉이 끝났다는 뜻이다. 3초 뒤에 최근 10개를 다시 읽어, 막 끝난 봉에 빠진 체결이 있으면 바로잡는다.
- **177줄** 차트에 알린다. 날이 바뀌었으면 어제의 전일 종가는 더 쓰지 않는다.

#### 시세 서버에 묻고, 차트에 알리기 (180–199줄)

```ts
180    /** 시세 서버에서 읽은 끝난 봉 한 구간. 실패하면 error 에 적고 null 을 돌려준다. */
181    protected async read(count: number, before: Epoch | null): Promise<Candles | null> {
182      try {
183        const interval = intervalOf(this.tf as MinuteFrame | '1d');
184        if (!interval) throw unlinked(); // 시세 서버가 주지 않는 길이의 봉이다
185        const page = await fetchCandles({ code: this.symbol, interval, before: before ?? undefined, count });
186        // 정규장만 볼 때는 장 시작 전과 장 마감 뒤의 봉을 뺀다. 일봉은 session 이 null 이다
187        const candles = this.hours === 'regular' ? page.candles.filter((c) => c.session === 'regular' || c.session === null) : page.candles;
188        return candlesOf({ ...page, candles }, this.symbol, this.tf as MinuteFrame);
189      } catch (e) {
190        this.publish({ loading: false, error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
191        return null;
192      }
193    }
194
195    protected publish(patch: Partial<FeedState>) {
196      this.state = { ...this.state, ...(this.ready ? { bars: this.bars, loading: false } : {}), ...patch };
197      this.readers.forEach((f) => f());
198    }
199  }
```

- **181줄** 봉 한 구간을 읽는 함수다. 몇 개를 읽을지(`count`)와 어느 시각 앞의 것을 읽을지(`before`)를 받는다. `before`가 `null`이면 지금까지의 봉이다.
- **183줄** 화면의 봉 길이를 서버가 쓰는 이름으로 바꾼다. 예를 들어 화면의 `'60m'`은 서버의 `'1h'`다. `as …`는 "이 값을 이 모양으로 보아 달라"고 TypeScript에 말하는 것이고, 값을 바꾸지는 않는다.
- **184줄** 서버에 없는 길이면 `intervalOf`가 `null`을 준다. 그때는 묻지 않고 "아직 연결되지 않았어요" 오류를 던진다. `throw`는 하던 일을 멈추고 아래의 `catch`로 건너뛴다는 뜻이다.
- **185줄** 시세 서버에 묻고 답을 기다린다. `before ?? undefined`는 `null`을 "주지 않음"으로 바꾼다. `fetchCandles`는 `/market/candles?code=…&interval=…&count=…` 같은 주소로 묻는다(`api/candles.ts`의 56–59줄, `api/market.ts`의 `marketGet`).
- **186–187줄** 정규장만 보는 차트면 `session`이 `regular`인 봉만 남긴다. 일봉은 `session`이 `null`이라 그대로 둔다. `filter`는 조건에 맞는 것만 골라 새 목록을 만든다.
- **188줄** 답을 화면의 봉 묶음으로 바꿔 돌려준다. `{ ...page, candles }`는 답을 펼쳐 놓고 봉 목록만 방금 거른 것으로 바꾼 것이다. `candlesOf`는 봉마다 `barOf`를 부르고, 전일 종가로 마지막 봉의 것을 쓴다.
- **189–192줄** 실패하면 이유를 차트에 알리고 `null`을 돌려준다. 184줄에서 던진 오류도 여기로 온다.
- **195–196줄** 묶음을 새로 만든다. 지금 것을 펼치고, 준비가 됐으면 봉 목록을 넣고, 마지막으로 바꿀 것(`patch`)을 덮어쓴다. 뒤에 적은 것이 앞의 것을 이긴다.
- **197줄** 보고 있던 차트를 모두 부른다.

<a id="f06"></a>

### 6. `chart/model.ts`: 봉, 지표, 신호, 체결을 봉 번호에 맞추는 곳

**한마디로:** 차트에 그릴 재료를 **"몇 번째 봉의 값"** 으로 정리한다. 서버가 준 것은 대부분 "몇 시 몇 분의 값"인데, 차트는 봉을 0번, 1번, 2번으로 세어 그리기 때문이다.

**왜 따로 두나:** 여기까지는 화면의 크기와 상관이 없다. 그래서 봉이나 지표가 바뀔 때만 다시 계산하고, 끌거나 확대할 때는 만들어 둔 것을 그대로 쓴다.

**팀의 결과와 맞추는 곳:** 언어 팀의 실행 결과(#72)는 봉이 **끝난** 시각을 적는다. 여기서는 봉이 **시작한** 시각을 기준으로 맞추므로(151, 166, 181, 222줄의 함수), 그대로 넣으면 한 봉씩 밀린다. 그래서 `api/strategyResult.ts`의 `runOf`가 끝난 시각이 같은 봉을 찾아 그 봉의 시작 시각으로 옮기고, 단위의 이름도 화면의 것으로 바꾸게 되어 있다. 시세 서버에서 온 봉은 여덟째 칸에 끝난 시각을 담고 있어서 그것으로 찾는다. `runOf`는 전략 화면의 미리 보기(`api/preview.ts`)와 백테스트의 거래 차트(`pages/backtests/useDrawings.ts`)가 부른다. 이 둘은 봉을 넘기지 않아서, 끝난 시각에서 봉의 길이만큼 앞을 시작 시각으로 본다.

#### 가져오기 (1–5줄)

```ts
  1  import type { BarTuple, Drawings, Epoch, Order, Side, Timeframe, Unit } from '../api/types';
  2  import { num, pct, short } from '../format';
  3  import { CLOSE, closedCount, column, countBefore, endOf, HIGH, lastAtOrBefore, previousCloses, TIME, type Bars } from './bars';
  4  import { computeStudy, decimal, warmup, isHex, type Color, type Layer, type Pane, type Study } from './studies';
  5  import { dayEnd, dayStarts, spansDays } from './time';
```

- **1줄** 서버가 주는 것들의 모양이다. `Drawings`는 전략 코드가 그리라고 한 것(선, 배경, 표시)이고, `Order`는 주문이다.
- **2줄** 숫자를 글자로 바꾸는 함수들이다. `num`은 `1,234`, `pct`는 `+1.23%`, `short`는 `1.2억`처럼 짧게 적는다.
- **3줄** 봉을 다루는 도구다. `CLOSE`, `HIGH`, `TIME`은 봉 배열의 칸 번호이고, `lastAtOrBefore`는 "이 시각이거나 그보다 앞선 마지막 봉의 번호"를 찾는다. `endOf`는 봉이 끝나는 시각을 준다. 서버가 봉의 여덟째 칸에 끝나는 시각을 적어 보냈으면 그것을 쓰고, 없으면 시작 시각에 봉의 길이를 더해 계산한다.
- **4줄** 지표를 계산하는 도구와 그 모양이다. `Pane`은 위아래로 나뉜 칸, `Layer`는 칸 안의 지표 하나다. `Color`는 색을 적는 값의 모양으로, `red` 같은 이름이거나 `#FF8800` 같은 `#RRGGBB` 글자다. `isHex`는 글자가 그런 `#RRGGBB` 모양인지 본다.
- **5줄** 시각을 다루는 도구다. `dayEnd`는 그날이 끝나는 시각, `dayStarts`는 날마다 첫 봉의 번호, `spansDays`는 봉 하나가 하루보다 긴 간격인지를 준다.

#### 받는 재료 (7–24줄)

```ts
  7  /** 봉과 함께 견주어 볼 퍼센트 선 */
  8  export interface Compare {
  9    name: string;
 10    points: [Epoch, number][];
 11  }
 12
 13  export interface ModelInput {
 14    symbol: string;
 15    tf: Timeframe;
 16    bars: BarTuple[];
 17    prevClose?: number | null;
 18    studies?: Study[];
 19    drawings?: Drawings;
 20    orders?: Order[];
 21    compare?: Compare;
 22    cursor?: Epoch | null;
 23    hideAfterCursor?: boolean;
 24  }
```

- **8–11줄** 봉과 함께 견주어 볼 선(코스피 등)이다. `[시각, 퍼센트]`가 여러 개 들어 있다.
- **13–24줄** 모델을 만들 때 넣는 것이다. 종목, 간격, 봉은 꼭 있어야 하고, 물음표가 붙은 것은 없어도 된다. `studies`는 사용자가 켠 지표, `drawings`는 전략이 그린 것, `orders`는 주문, `cursor`는 디버거에서 멈춰 놓은 시각이다. `hideAfterCursor`가 참이면 멈춘 시각 뒤의 봉을 숨긴다.

#### 정리된 재료의 모양 (26–57줄)

```ts
 26  /** 조건이 참인 구간의 배경 */
 27  export interface Band {
 28    from: number;
 29    to: number;
 30    name: string;
 31    color: Color;
 32  }
 33  export interface Level {
 34    id: string;
 35    value: number;
 36    name: string;
 37    color: Color;
 38    /** 그릴 칸의 번호 */
 39    pane: number;
 40  }
 41  /** 조건이 참인 봉. 왼쪽 봉부터 차례로 둔다 */
 42  export interface Mark {
 43    index: number;
 44    name: string;
 45    color: Color;
 46    /** 이름이 같은 앞의 표시에서 떨어진 봉 수. 첫 표시는 Infinity */
 47    since: number;
 48  }
 49  /** 봉 하나에서 같은 방향으로 체결된 주문들 */
 50  export interface Deal {
 51    index: number;
 52    side: Side;
 53    /** 수량으로 가중한 평균 체결가 */
 54    price: number;
 55    /** 먼저 체결된 것부터 */
 56    orders: Order[];
 57  }
```

- **27–32줄** `Band`는 조건이 참이던 구간의 배경이다. `from`번 봉부터 `to`번 봉까지다.
- **33–40줄** `Level`은 가로로 긋는 기준선이다. 어느 칸에 그을지(`pane`)도 적는다.
- **42–48줄** `Mark`는 조건이 맞은 봉에 찍는 표시다. `since`는 같은 이름의 앞 표시에서 몇 봉 떨어졌는지이고, 가까우면 이름을 되풀이해 적지 않는 데 쓴다.
- **50–57줄** `Deal`은 한 봉에서 같은 방향으로 체결된 주문을 묶은 것이다. `price`는 수량을 따져서 낸 평균 가격이다.

#### 완성된 모델 (59–86줄)

```ts
 59  /** 화면 크기와 상관없이 정해지는 것. 봉이나 지표가 바뀔 때만 다시 만들고, 끌거나 확대할 때는 그대로 쓴다. */
 60  export interface Model {
 61    symbol: string;
 62    tf: Timeframe;
 63    bars: Bars;
 64    closes: Float64Array;
 65    /** 가장 비쌌던 가격. 가격 축의 너비를 정한다 */
 66    highest: number;
 67    /** 날마다 첫 봉의 번호 */
 68    days: number[];
 69    /** 봉마다 견줄 앞의 종가. 분봉과 틱은 그날의 전일 종가, 일봉부터는 바로 앞 봉의 종가다. 모르면 NaN */
 70    base: Float64Array;
 71    /** [0] 은 언제나 가격 */
 72    panes: Pane[];
 73    bands: Band[];
 74    levels: Level[];
 75    marks: Mark[];
 76    /** 봉 하나에 겹친 표시의 가장 많은 수 */
 77    stacked: number;
 78    deals: Deal[];
 79    compare: Layer | null;
 80    /** index 는 멈춘 시각까지 끝난 마지막 봉 */
 81    cursor: { t: Epoch; index: number } | null;
 82    /** 지금 가격으로 보여 줄 봉. 멈춰 있으면 멈춘 봉이다. 그 뒤의 봉은 아직 모르는 것이라서 그날의 마지막 가격을 적으면 안 된다. 없으면 -1 */
 83    now: number;
 84    /** 화면의 첫 봉보다 이만큼 앞의 봉부터 있어야 지표의 값이 정해진다 */
 85    warmup: number;
 86  }
```

- **60–63줄** 종목과 간격과 봉 목록이다.
- **64줄** 종가만 따로 뽑은 것이다. `Float64Array`는 숫자만 담는 빠른 배열이다. 지표 계산이 이것을 거듭 읽는다.
- **66줄** 가장 비쌌던 가격이다. 가격 축에 글자가 얼마나 긴지 잴 때 쓴다.
- **68줄** 날이 바뀌는 봉의 번호들이다. 날짜 선을 긋는 데 쓴다.
- **70줄** 봉마다 견줄 앞의 종가다. 등락률을 계산하는 데 쓴다.
- **72줄** 칸들이다. 0번은 언제나 가격 칸이고, 거래량이나 RSI가 그 아래 칸이 된다.
- **73–79줄** 배경, 기준선, 표시, 체결, 비교 선이다. `stacked`는 봉 하나에 표시가 가장 많이 겹친 수다. 그만큼 위를 비운다.
- **81줄** 멈춘 시각과, 그때까지 끝난 마지막 봉의 번호다.
- **83줄** "지금 가격"으로 보여 줄 봉의 번호다. 멈춰 있으면 멈춘 봉이다.
- **85줄** 지표가 제 값을 내려면 앞에 봉이 몇 개 더 있어야 하는지다. 20봉 평균은 앞의 봉이 있어야 나온다.

#### 모델 만들기: 봉과 종가 (88–98줄)

```ts
 88  export function buildModel(input: ModelInput): Model {
 89    const { symbol, tf, drawings, cursor = null } = input;
 90    const closed = cursor === null ? input.bars.length : closedCount(input.bars, tf, cursor);
 91    const hiding = cursor !== null && input.hideAfterCursor === true;
 92    const bars = hiding ? input.bars.slice(0, closed) : input.bars;
 93    const known = (t: Epoch) => !hiding || t <= cursor;
 94
 95    const allDays = dayStarts(input.bars);
 96    const base = previousCloses(input.bars, allDays, spansDays(tf) ? null : (input.prevClose ?? null)).subarray(0, bars.length);
 97    const days = allDays.filter((i) => i < bars.length);
 98    const closes = column(bars, CLOSE);
```

- **88–89줄** 이 파일의 중심 함수다. 재료를 받아 그릴 것을 돌려준다. 자주 쓸 것을 꺼낸다. `cursor`가 없으면 `null`로 친다.
- **90줄** 끝난 봉의 수를 센다. 멈춘 시각이 없으면 전부다.
- **91–92줄** 멈춘 시각 뒤를 숨겨야 하면 봉을 거기까지만 자른다.
- **93줄** "이 시각의 일을 보여 줘도 되는가"를 묻는 작은 함수다. 숨기는 중이면 멈춘 시각까지만 된다.
- **95줄** 날마다 첫 봉의 번호를 찾는다.
- **96줄** 봉마다 견줄 앞의 종가를 채운다. 자르기 **전의** 봉으로 계산하고 나서 앞부분만 쓴다. 서버가 준 전일 종가(`prevClose`)는 목록의 마지막 날 것이다. 먼저 잘라서 마지막 날이 바뀌면 그 값이 엉뚱한 날에 붙는다.
- **97–98줄** 보이는 날만 남기고, 종가만 뽑는다.

#### 모델 만들기: 칸과 선 (100–119줄)

```ts
100    const panes: Pane[] = [{ id: 'price', unit: 'price', layers: [], guides: [], axis: num }];
101    for (const study of input.studies ?? []) {
102      const { layer, pane } = computeStudy(study, { bars, closes, days, tf });
103      if (pane) panes.push({ ...pane, layers: [layer] });
104      else panes[0]!.layers.push(layer);
105    }
106    for (const plot of drawings?.plots ?? []) {
107      if (plot.symbol !== symbol) continue;
108      const text = UNIT_TEXT[plot.unit];
109      const values = alignPoints(bars, tf, plot.points, drawings!.interval);
110      const layer: Layer = { id: plot.id, label: plot.name, text, lines: [{ name: '', color: colorName(plot.color), look: 'line', values }] };
111      const unit = plot.pane === 'price' ? 'price' : plot.unit;
112      // 단위가 같으면 이미 있는 칸에 함께 그린다. 거래량 평균은 거래량 막대 위에 놓여야 견줄 수 있다.
113      const home = panes.find((p) => p.unit === unit);
114      if (home) home.layers.push(layer);
115      else {
116        const axis = unit === 'quantity' ? short : text;
117        panes.push({ id: `plot-${unit}`, unit, layers: [layer], axis, guides: [] });
118      }
119    }
```

- **100줄** 가격 칸 하나로 시작한다.
- **101–105줄** 사용자가 켠 지표를 하나씩 계산한다. 제 칸이 필요한 것(RSI, 거래량)은 칸을 새로 만들고, 아니면(이동평균) 가격 칸에 얹는다.
- **106–107줄** 전략 코드가 그린 선을 하나씩 본다. 다른 종목의 것은 건너뛴다. `continue`는 "이번 것은 넘어가고 다음 것으로"다.
- **108–110줄** 값을 봉 번호에 맞추고(`alignPoints`) 선 하나로 만든다.
- **111–114줄** 단위가 같은 칸이 이미 있으면 거기에 얹는다.
- **115–118줄** 없으면 칸을 새로 만든다.

#### 모델 만들기: 묶어서 돌려주기 (121–134줄)

```ts
121    const marks = (drawings?.marks ?? []).filter((m) => m.symbol === symbol)
122      .flatMap((m) => toMarks(bars, tf, m, drawings!.interval)).sort((a, b) => a.index - b.index);
123    return {
124      symbol, tf, bars, closes, days, base, panes, highest: bars.reduce((most, b) => Math.max(most, b[HIGH]), 0),
125      bands: (drawings?.highlights ?? []).filter((h) => h.symbol === symbol).flatMap((h) => toBands(bars, tf, h, drawings!.interval)),
126      levels: bars.length ? toLevels(panes, symbol, drawings) : [],
127      marks, stacked: mostInARow(marks.map((m) => m.index)),
128      deals: toDeals(input.bars, tf, (input.orders ?? []).filter((o) => o.symbol === symbol && known(filledAt(o)))),
129      compare: input.compare ? compareLayer(bars, tf, input.compare, known) : null,
130      cursor: cursor === null ? null : { t: cursor, index: closed - 1 },
131      now: closed - 1,
132      warmup: Math.max(0, ...(input.studies ?? []).map(warmup)),
133    };
134  }
```

- **121–122줄** 이 종목의 표시만 골라 봉 번호로 바꾸고, 왼쪽부터 차례로 놓는다.
- **123–127줄** 앞에서 만든 것과 배경, 기준선, 표시를 묶는다. `reduce`는 목록을 돌며 값 하나로 줄이는 함수로, 여기서는 가장 높은 고가를 찾는다.
- **128줄** 체결을 봉에 붙인다. 숨긴 시각의 체결은 뺀다.
- **129–132줄** 비교 선, 멈춘 봉, 지금 봉, 지표에 필요한 앞 봉의 수를 채운다. 봉 번호는 0부터 세므로 마지막은 `closed - 1`이다.

#### 단위와 색 (136–145줄)

```ts
136  // ---- 코드가 그린 것 ---------------------------------------------------------------
137
138  /** 값의 단위마다 숫자를 적는 법. 비율은 0.03 이 3% 다. */
139  const UNIT_TEXT: Record<Unit, (v: number) => string> = {
140    price: num, quantity: num, money: (v) => `${short(v)}원`, ratio: (v) => pct(v * 100), number: decimal,
141  };
142
143  const COLORS: readonly string[] = ['red', 'blue', 'green', 'orange', 'yellow', 'purple', 'pink', 'teal', 'gray'];
144  /** 아는 이름과 #RRGGBB 는 그대로 그린다. 그 밖의 값은 무슨 색인지 알 수 없어 회색으로 그린다 */
145  const colorName = (name: string): Color => (COLORS.includes(name) || isHex(name) ? (name as Color) : 'gray');
```

- **139–141줄** 단위마다 숫자를 적는 법이다. 비율은 0.03을 3%로 적으려고 100을 곱한다.
- **143줄** 이름으로 쓸 수 있는 색이다.
- **144–145줄** 전략이 적은 색을 그릴 색으로 바꾼다. 위의 이름 가운데 하나이거나 `#FF8800` 같은 `#RRGGBB`이면 그대로 쓰고, 그 밖의 값은 무슨 색인지 알 수 없어 회색으로 그린다.

#### 시각으로 온 값을 봉 번호에 맞추기 (147–164줄)

```ts
147  /**
148   * [시각, 값] 목록을 차트의 봉마다 하나로 맞춘다. 봉 하나에 여러 값이 있으면 마지막 것을 쓰고, null 이 온 봉에서는 선이 끊긴다.
149   * 값 하나는 interval 분 동안 쓴다(5분봉 전략의 값은 1분봉 다섯 개에 걸친다). interval 이 없으면 다음 값이 올 때까지 이어 쓴다.
150   */
151  export function alignPoints(bars: Bars, tf: Timeframe, points: readonly (readonly [Epoch, number | null])[], interval?: number): Float64Array {
152    const out = new Float64Array(bars.length).fill(NaN);
153    let next = 0; // 아직 지나지 않은 첫 값
154    for (let i = 0; i < bars.length; i++) {
155      const start = bars[i]![TIME];
156      const end = endOf(bars[i]!, tf);
157      while (next < points.length && points[next]![0] < end) next++;
158      const point = points[next - 1];
159      if (!point) continue;
160      const lasts = interval === undefined ? next < points.length : point[0] + interval * 60 > start;
161      if (lasts || point[0] >= start) out[i] = point[1] ?? NaN;
162    }
163    return out;
164  }
```

이 파일에서 가장 중요한 함수다. 예를 들어 5분봉 전략이 "10:00의 평균은 100원"이라고 했고 차트가 1분봉이면, 10:00부터 10:04까지 봉 다섯 개에 모두 100원을 적어야 한다.

- **151줄** 봉 목록, 간격, `[시각, 값]` 목록, 값 하나가 몇 분짜리인지(`interval`)를 받는다.
- **152줄** 봉의 수만큼 빈칸을 만든다. `NaN`은 "값 없음"이다. 0으로 채우면 선이 바닥으로 떨어지므로 0과 구별한다.
- **153줄** 값 목록에서 어디까지 지나왔는지 가리키는 손가락이다.
- **154–156줄** 봉을 왼쪽부터 하나씩 보며 시작 시각과 끝 시각을 구한다. 끝 시각은 `endOf`로 읽는다.
- **157줄** 이 봉이 끝나기 전의 값들은 모두 지나간다. 손가락이 뒤로 가지 않으므로 봉이 많아도 빠르다.
- **158–159줄** 손가락 바로 앞의 값이 이 봉에 쓸 마지막 값이다. 없으면 빈칸으로 둔다.
- **160줄** 그 값이 이 봉까지 이어지는지 본다. `interval`이 있으면 "값의 시각 + 몇 분"이 이 봉의 시작을 넘는지로, 없으면 뒤에 값이 더 있는지로 정한다.
- **161–163줄** 이어지거나 이 봉 안에서 나온 값이면 적는다. 값이 `null`이면 `NaN`으로 바꿔 선을 끊는다. 다 적은 목록을 돌려준다.

#### 배경이 칠해질 봉 (166–178줄)

```ts
166  function toBands(bars: Bars, tf: Timeframe, h: Drawings['highlights'][number], interval: number): Band[] {
167    const out: Band[] = [];
168    for (const [start, end] of h.ranges) {
169      const at = lastAtOrBefore(bars, start);
170      const from = at >= 0 && start < endOf(bars[at]!, tf) ? at : at + 1;
171      const to = lastAtOrBefore(bars, end + interval * 60 - 1);
172      const last = out.at(-1);
173      // 봉이 길면 한 봉에 구간이 여럿 든다. 겹쳐 칠하면 옅은 배경이 짙어져 봉을 가리므로 하나로 잇는다
174      if (last && from <= last.to) last.to = Math.max(last.to, to);
175      else if (from <= to) out.push({ from, to, name: h.name, color: colorName(h.color) });
176    }
177    return out;
178  }
```

- **166–168줄** 조건이 참이던 `[시작, 끝]` 시각을 하나씩 본다.
- **169–170줄** 시작 시각이 든 봉을 찾는다. 봉과 봉 사이의 빈 시간이면 다음 봉부터다.
- **171줄** 끝 시각의 봉이 덮는 마지막 봉을 찾는다. 1을 빼는 것은 바로 다음 봉이 끼지 않게 하려는 것이다.
- **172–177줄** 앞 구간과 겹치면 하나로 잇고, 아니면 새로 넣는다. 겹쳐 칠하면 옅은 색이 짙어져 봉을 가리기 때문이다.

#### 표시를 붙일 봉 (180–187줄)

```ts
180  /** 조건은 전략의 봉이 끝나야 알 수 있으므로, 더 짧은 봉의 차트에서는 그 안의 마지막 봉에 붙인다. 긴 봉에 여러 번 들면 하나만 찍는다. */
181  function toMarks(bars: Bars, tf: Timeframe, m: Drawings['marks'][number], interval: number): Mark[] {
182    const found = [...new Set(m.times.flatMap((t) => {
183      const index = lastAtOrBefore(bars, t + interval * 60 - 1);
184      return index >= 0 && t < endOf(bars[index]!, tf) ? [index] : [];
185    }))];
186    return found.map((index, k) => ({ index, name: m.name, color: colorName(m.color), since: index - (found[k - 1] ?? -Infinity) }));
187  }
```

- **181–185줄** 조건이 맞은 시각마다 봉 번호를 찾는다. 5분봉의 조건은 5분이 끝나야 알 수 있으므로, 1분봉 차트에서는 그 5분의 마지막 1분봉에 붙인다. `new Set(…)`에 넣었다 빼면 같은 번호가 하나로 줄어든다.
- **186줄** 번호마다 표시를 만들고, 앞 표시에서 몇 봉 떨어졌는지 적는다.

#### 가장 많이 겹친 수 (189–198줄)

```ts
189  /** 같은 수가 잇달아 나온 가장 긴 길이 */
190  function mostInARow(sorted: number[]): number {
191    let most = 0;
192    let run = 0;
193    sorted.forEach((n, i) => {
194      run = n === sorted[i - 1] ? run + 1 : 1;
195      most = Math.max(most, run);
196    });
197    return most;
198  }
```

- **190–197줄** 줄 세운 번호에서 같은 번호가 잇달아 몇 번 나오는지 센다. 앞과 같으면 1을 더하고, 다르면 1부터 다시 센다. 그 가운데 가장 큰 수를 돌려준다.

#### 기준선과 비교 선 (200–212줄)

```ts
200  /** 단위가 같은 칸에 긋는다. 그 단위의 선이 하나도 없으면 그을 자리가 없어 뺀다. */
201  function toLevels(panes: Pane[], symbol: string, drawings?: Drawings): Level[] {
202    return (drawings?.hlines ?? []).flatMap((h) => {
203      const pane = panes.findIndex((p) => p.unit === h.unit);
204      return h.symbols.includes(symbol) && pane >= 0 ? [{ id: h.id, value: h.value, name: h.name, color: colorName(h.color), pane }] : [];
205    });
206  }
207
208  function compareLayer(bars: Bars, tf: Timeframe, compare: Compare, known: (t: Epoch) => boolean): Layer {
209    const points = compare.points.filter(([t]) => known(t));
210    const values = alignPoints(bars, tf, points);
211    return { id: 'compare', label: compare.name, text: (v) => pct(v), lines: [{ name: '', color: 'gray', look: 'dash', values, daily: true }] };
212  }
```

- **201–205줄** 전략이 그은 가로선마다 단위가 같은 칸을 찾는다. 이 종목의 것이 아니거나 맞는 칸이 없으면 뺀다.
- **208–211줄** 코스피 같은 비교 선을 회색 점선으로 만든다. 값 하나가 몇 분짜리인지 모르므로 `alignPoints`에 `interval`을 주지 않는다.

#### 체결을 봉에 붙이기 (214–239줄)

```ts
214  // ---- 주문 --------------------------------------------------------------------
215
216  export const filledAt = (o: Order): Epoch => o.fills[0]?.t ?? o.t;
217
218  /**
219   * 체결된 주문을 봉과 방향으로 묶는다. 아직 봉이 만들어지기 전에 체결됐으면 마지막 봉의 바로 다음 자리에 둔다.
220   * 틱에는 기다릴 봉이 없으므로, 주문이 체결된 초까지 시장에서 마지막으로 체결된 것에 붙인다.
221   */
222  function toDeals(bars: Bars, tf: Timeframe, orders: Order[]): Deal[] {
223    const out = new Map<string, Deal>();
224    const last = bars.at(-1);
225    if (!last) return [];
226    const end = tf === 'tick' ? dayEnd(last[TIME]) : endOf(last, tf);
227    for (const order of orders.toSorted((a, b) => filledAt(a) - filledAt(b))) {
228      const t = filledAt(order);
229      if (!order.filled || order.avg_price === null || t < bars[0]![TIME] || t >= end + (end - last[TIME])) continue;
230      const index = t >= end ? bars.length : countBefore(bars, Math.floor(t) + 1) - 1;
231      const key = `${index}${order.side}`;
232      const deal = out.get(key) ?? { index, side: order.side, price: 0, orders: [] };
233      const held = deal.orders.reduce((n, o) => n + o.filled, 0);
234      deal.price = (deal.price * held + order.avg_price * order.filled) / (held + order.filled);
235      deal.orders.push(order);
236      out.set(key, deal);
237    }
238    return [...out.values()].sort((a, b) => a.index - b.index);
239  }
```

- **216줄** 주문이 체결된 시각이다. 체결 기록이 있으면 첫 체결의 시각, 없으면 주문한 시각이다.
- **222–225줄** 봉이 하나도 없으면 붙일 곳이 없다.
- **226줄** 마지막 봉이 끝나는 시각이다. 틱 차트에는 기다릴 다음 봉이 없으므로 그날 밤 12시로 잡는다. 그래서 마지막 틱 뒤에 체결된 주문도 마지막 틱에 붙는다.
- **227–228줄** 주문을 먼저 체결된 것부터 하나씩 본다.
- **229줄** 체결된 수량이 없거나, 평균 가격이 없거나, 첫 봉보다 앞이거나, 마지막 봉이 끝나고도 한 봉 넘게 지난 것은 뺀다.
- **230줄** 몇 번째 봉인지 찾는다. 마지막 봉이 끝난 뒤에 체결됐으면 아직 없는 다음 봉의 자리에 둔다.
- **231–232줄** 같은 봉, 같은 방향이면 하나로 묶는다. 묶음이 없으면 새로 만든다.
- **233–234줄** 묶음의 평균 가격을 다시 낸다. (앞까지의 평균 × 앞까지의 수량 + 이번 가격 × 이번 수량) ÷ 모두 더한 수량이다.
- **235–236줄** 주문을 묶음에 넣는다.
- **238줄** 왼쪽 봉부터 차례로 돌려준다.

<a id="f07"></a>

### 7. `chart/viewport.ts`: 몇 번째 봉을 화면의 어디에 놓을지

**한마디로:** 봉 번호를 가로 위치(픽셀)로 바꾸는 계산을 모아 둔 곳이다. 끌기, 확대, "마지막 봉 따라가기"가 모두 숫자 두 개를 바꾸는 일로 정리되어 있다.

**숫자 두 개:** 화면의 오른쪽 끝에 오는 봉 번호(`right`)와 봉 하나의 너비(`barW`)다. 봉이 300개(0번부터 299번), 그리는 곳의 너비가 600픽셀, `right`가 299, `barW`가 6이라고 하자. 화면에는 600 ÷ 6 = 100개의 봉이 들어가고, 299번 봉이 오른쪽 끝에 온다. 아래 설명도 이 숫자로 셈한다.

**읽는 법:** 이 파일의 함수는 모두 값을 받아 값을 돌려줄 뿐, 화면을 건드리지 않는다. 그래서 `chart/viewport.test.ts`를 먼저 읽으면 "무엇을 넣으면 무엇이 나오는지"가 문장으로 적혀 있어 쉽다.

#### 가져오기 (1–4줄)

```ts
  1  import type { Epoch, Timeframe } from '../api/types';
  2  import type { Bars } from './bars';
  3  import { lastAtOrBefore, TIME } from './bars';
  4  import { clamp } from './scale';
```

- **1–3줄** 시각과 봉 간격의 모양, 봉 목록의 모양, 시각으로 봉을 찾는 함수다.
- **4줄** `clamp`는 값을 정해진 범위 안으로 밀어 넣는 함수다. `clamp(12, 0, 10)`은 10이고 `clamp(-3, 0, 10)`은 0이다.

#### 보이는 구간의 모양 (6–15줄)

```ts
  6  /** 화면에 보이는 구간. 봉은 시각이 아니라 번호로 같은 간격에 놓는다. 그래서 밤이나 동시호가 시간에 빈칸이 없다. */
  7  export interface Viewport {
  8    /** 그림의 오른쪽 끝에 오는 봉 번호. 소수이고, 마지막 봉보다 크면 그만큼 오른쪽이 빈다 */
  9    right: number;
 10    /** 봉 하나가 차지하는 너비(px) */
 11    barW: number;
 12  }
 13
 14  const WIDEST = 48;
 15  const NARROWEST = 0.1;
```

- **7–12줄** 앞에서 말한 숫자 두 개다. 봉을 시각이 아니라 번호로 늘어놓기 때문에, 장이 열리지 않는 밤이나 주말이 빈칸으로 남지 않는다.
- **14–15줄** 봉의 너비는 48픽셀보다 굵어지지 않고, 0.1픽셀보다 가늘어지지 않는다.

#### 봉 번호와 가로 위치 바꾸기 (17–20줄)

```ts
 17  /** 봉 가운데의 x. width 는 봉을 그리는 곳의 너비다. */
 18  export const xOf = (v: Viewport, width: number, index: number) => width - (v.right - index) * v.barW;
 19  /** x 에 있는 봉 번호(소수) */
 20  export const indexAt = (v: Viewport, width: number, x: number) => v.right - (width - x) / v.barW;
```

- **18줄** 봉 번호를 가로 위치로 바꾼다. 오른쪽 끝에서 몇 봉이나 떨어졌는지 세어 봉 너비를 곱하고, 전체 너비에서 뺀다. 289번 봉은 600 − (299 − 289) × 6 = 540픽셀에 온다.
- **20줄** 거꾸로 가로 위치를 봉 번호로 바꾼다. 540픽셀이면 299 − (600 − 540) ÷ 6 = 289번이다. 마우스가 가리키는 봉을 찾을 때 쓴다.

#### 화면에 보이는 봉 (22–28줄)

```ts
 22  /** 조금이라도 보이는 첫 봉과 마지막 봉. 하나도 없으면 from > to */
 23  export function visibleRange(v: Viewport, width: number, count: number): { from: number; to: number } {
 24    return {
 25      from: Math.max(0, Math.ceil(v.right - width / v.barW - 0.5)),
 26      to: Math.min(count - 1, Math.floor(v.right + 0.5)),
 27    };
 28  }
```

- **23–27줄** 보이는 첫 봉과 마지막 봉의 번호를 구한다. 0.5를 빼고 더하는 것은, 봉이 가운데를 기준으로 양쪽에 반씩 걸쳐 있어서 반만 보이는 봉도 넣으려는 것이다. `Math.ceil`은 올림, `Math.floor`는 내림이다. `Math.max(0, …)`와 `Math.min(count - 1, …)`은 없는 봉의 번호가 나오지 않게 막는다.

#### 처음에 보여 줄 구간 (30–41줄)

```ts
 30  const usualWidth = (width: number) => clamp(width / 130, 4, 8);
 31  /** 마지막 봉을 화면 오른쪽 끝에 붙이지 않고 비워 두는 봉 수 */
 32  const margin = (width: number, barW: number) => clamp((width * 0.06) / barW, 1.5, 12);
 33
 34  /** 마지막 봉을 보여 주는 구간. barW 를 주지 않으면 너비에 맞게 정하고, 봉이 몇 개뿐이면 굵게 그린다. */
 35  export function latestView(width: number, count: number, barW = clamp((width * 0.9) / Math.max(count, 1), usualWidth(width), 40)): Viewport {
 36    return { barW, right: Math.max(count - 1, 0) + margin(width, barW) };
 37  }
 38
 39  /** first 번 봉부터 마지막 봉까지 모두 보이는 구간. 오른쪽에는 margin 이 비우는 만큼(너비의 6%까지)을 남긴다. 그런 봉이 없으면 latestView 다. */
 40  export const sinceView = (width: number, count: number, first: number) =>
 41    latestView(width, count, first < count ? Math.min(40, (width * 0.94) / (count - first)) : undefined);
```

- **30줄** 보통 때의 봉 너비다. 화면 너비의 130분의 1이고, 4픽셀과 8픽셀 사이다.
- **32줄** 마지막 봉의 오른쪽에 비워 둘 봉 수다. 너비의 6%쯤이고, 1.5봉과 12봉 사이다.
- **35–37줄** 마지막 봉을 보여 주는 구간이다. `barW = …`는 너비를 주지 않았을 때 쓸 값이다. 봉이 몇 개뿐이면 화면을 채우도록 굵게(40픽셀까지) 그린다.
- **40–41줄** `first`번 봉부터 끝까지 모두 보이게 봉 너비를 정한다. 끝난 실행에서 그날 전체를 한눈에 보여 줄 때 쓴다([파일 24](#f24)의 99줄).

#### 너무 멀리 가지 않게 막기 (43–50줄)

```ts
 43  /** 봉이 모두 화면 밖으로 나가거나, 화면의 절반보다 작게 줄지 않게 막는다. */
 44  export function clampView(v: Viewport, width: number, count: number): Viewport {
 45    const smallest = Math.min(usualWidth(width), Math.max(NARROWEST, (width * 0.5) / Math.max(count, 1)));
 46    const barW = clamp(v.barW, smallest, WIDEST);
 47    const half = width / barW / 2;
 48    const last = Math.max(count - 1, 0);
 49    return { barW, right: clamp(v.right, Math.min(last, half), last + half) };
 50  }
```

- **44–45줄** 보는 구간이 봉이 있는 데서 너무 벗어나지 않게 붙잡는 함수다. 45줄은 가장 많이 줄였을 때의 봉 너비다. 봉이 많으면 봉 전체가 화면의 절반이 될 때까지 줄일 수 있다. 봉이 적으면 보통 너비(30줄)까지만 줄일 수 있고, 이때는 봉 전체가 절반보다 좁을 수도 있다.
- **46줄** 봉 너비를 그 값과 48픽셀 사이로 맞춘다.
- **47–48줄** 화면의 절반에 들어가는 봉 수와, 마지막 봉의 번호다.
- **49줄** 오른쪽 끝도 막는다. 마지막 봉을 지나 화면의 절반까지만 갈 수 있고, 첫 봉 쪽으로도 화면의 절반까지만 갈 수 있다. 그래서 봉이 화면에서 모두 사라지는 일이 없다.

#### 확대하기 (52–59줄)

```ts
 52  /** x 에 있는 봉을 그 자리에 두고 확대하거나 줄인다. 다만 줄이느라 마지막 봉의 오른쪽이 전보다 넓게 비지는 않게 한다. */
 53  export function zoomAt(v: Viewport, width: number, count: number, x: number, factor: number): Viewport {
 54    const anchor = indexAt(v, width, x);
 55    const { barW } = clampView({ ...v, barW: v.barW * factor }, width, count);
 56    const last = count - 1;
 57    const empty = Math.max(((v.right - last) * v.barW) / barW, margin(width, barW));
 58    return clampView({ barW, right: Math.min(anchor + (width - x) / barW, last + empty) }, width, count);
 59  }
```

- **53–54줄** 마우스 자리(`x`)를 가운데 두고 확대하거나 줄인다. 마우스가 놓인 자리의 봉 번호를 먼저 적어 둔다. 확대한 뒤에도 이 봉이 같은 자리에 있어야 한다.
- **55줄** 봉 너비에 `factor`를 곱한다. 1보다 크면 확대, 작으면 축소다. 너무 크거나 작아지지 않게 `clampView`를 거친다.
- **56–57줄** 줄일 때 오른쪽의 빈자리가 전보다 넓어지지 않게, 비워도 되는 봉 수를 구한다. 빈자리가 없었어도 보통 여백(32줄)까지는 비운다.
- **58줄** 적어 둔 봉이 `x`에 그대로 오도록 `right`를 다시 셈한다. 18줄의 식을 `right`에 대해 푼 것이다.

#### 끌기와 따라가기 (61–66줄)

```ts
 61  /** 오른쪽으로 dx 만큼 끈다. 옛 봉이 나온다. */
 62  export const panBy = (v: Viewport, width: number, count: number, dx: number) =>
 63    clampView({ ...v, right: v.right - dx / v.barW }, width, count);
 64
 65  /** 마지막 봉이 화면 안에 있는지. 이때는 새 봉이 생기면 따라간다. */
 66  export const atLatest = (v: Viewport, count: number) => v.right >= count - 1;
```

- **62–63줄** 오른쪽으로 `dx`픽셀 끌면 `right`가 그만큼(`dx`를 봉 너비로 나눈 수) 줄어든다. 번호가 작은 봉, 곧 옛 봉이 나온다.
- **66줄** 마지막 봉이 화면 안에 있는지다. 있으면 새 봉이 생길 때 따라간다.

#### 처음부터 다시 맞출지 정하기 (68–85줄)

```ts
 68  /** 무엇을 보는 차트인지. 보는 구간은 이것이 바뀔 때 처음부터 다시 맞춘다 */
 69  export interface Scene {
 70    symbol: string;
 71    tf: Timeframe;
 72    since: Epoch | null;
 73    /** 멈춘 봉이 있는지 */
 74    paused: boolean;
 75  }
 76
 77  /**
 78   * 보던 자리를 버리고 처음부터 다시 맞출지. moved 는 사용자가 끌거나 확대해 놓았는지다.
 79   * 보던 재생이 끝나서 since 가 생겼을 때는 옮겨 놓은 자리를 지킨다. 멈춘 봉에서 돌아온 것이면 하루 전체를 보려고 누른 것이다.
 80   */
 81  export function startsOver(before: Scene, after: Scene, moved: boolean): boolean {
 82    if (before.symbol !== after.symbol || before.tf !== after.tf) return true;
 83    const ended = before.since === null && !before.paused;
 84    return before.since !== after.since && !(ended && moved);
 85  }
```

- **69–75줄** 무엇을 보는 차트인지를 네 가지로 적는다. 종목, 간격, 어디서부터 볼지(`since`), 멈춘 봉이 있는지(`paused`)다.
- **81–82줄** 종목이나 간격이 바뀌었으면 보던 자리는 뜻이 없으므로 처음부터 다시 맞춘다.
- **83–84줄** `since`가 바뀌었을 때도 다시 맞춘다. 다만 보고 있던 실행이 끝나서 `since`가 생긴 것이고 사용자가 화면을 옮겨 놓았으면, 그 자리를 지킨다. 코드의 설명 글에 있는 "재생"은 하루 재생 화면이 있던 때의 말이고, 지금은 끝난 실행이 이 길을 쓴다.

#### 봉이 늘어도 보던 자리 지키기 (87–94줄)

```ts
 87  /** 봉이 새로 생기거나 앞에 옛 봉이 붙어도 보던 자리를 지킨다. 마지막 봉을 보고 있었으면 새 마지막 봉을 따라간다. */
 88  export function carryView(v: Viewport, width: number, before: Bars, after: Bars): Viewport {
 89    if (!before.length || !after.length) return latestView(width, after.length);
 90    if (atLatest(v, before.length)) return clampView({ ...v, right: v.right + (after.length - before.length) }, width, after.length);
 91    const anchor = clamp(Math.round(v.right), 0, before.length - 1);
 92    const moved = lastAtOrBefore(after, before[anchor]![TIME]);
 93    return clampView({ ...v, right: v.right + (moved - anchor) }, width, after.length);
 94  }
```

- **88–89줄** 바뀌기 전 목록이나 바뀐 뒤 목록에 봉이 하나도 없으면 지킬 자리가 없으니 마지막 봉을 보여 준다.
- **90줄** 마지막 봉을 보고 있었으면 늘어난 봉 수만큼 `right`를 더한다. 새 마지막 봉을 따라가는 셈이다.
- **91–93줄** 옛 봉을 보고 있었으면, 오른쪽 끝에 있던 봉이 새 목록에서 몇 번이 됐는지 **시각으로** 찾아서 그 차이만큼 옮긴다. 앞에 옛 봉 600개가 붙으면 모든 봉의 번호가 600씩 밀리는데, 이 계산 덕분에 화면은 그대로다.

#### 봉 하나를 화면 안으로 들이기 (96–102줄)

```ts
 96  /** index 가 화면 밖이나 가장자리에 있으면 보이게 옮긴다. place(0 왼쪽 끝 ~ 1 오른쪽 끝)를 주지 않으면 가까운 쪽 끝에 둔다. */
 97  export function reveal(v: Viewport, width: number, count: number, index: number, place?: number): Viewport {
 98    const at = xOf(v, width, index) / width;
 99    if (at >= 0.03 && at <= 0.97) return v;
100    const target = place ?? clamp(at, 0.03, 0.97);
101    return clampView({ ...v, right: index + ((1 - target) * width) / v.barW }, width, count);
102  }
```

- **97–99줄** `index`번 봉이 화면에 보이게 옮기는 함수다. 그 봉이 화면의 왼쪽에서 몇 % 자리에 있는지 본다. 3%와 97% 사이면 이미 잘 보이므로 그대로 둔다.
- **100–101줄** 아니면 `place`로 받은 자리에, 없으면 가까운 쪽 끝에 오도록 `right`를 다시 셈한다.

<a id="f08"></a>

### 8. `chart/frame.ts`: 가격을 화면의 어느 높이에 놓을지

**한마디로:** 한 번 그리는 데 필요한 자리를 모두 정한다. 가격 칸과 거래량 칸의 높이, 각 칸의 가장 큰 값과 가장 작은 값, 축의 자리가 여기서 나온다. 그리는 함수들은 이 결과를 읽기만 한다.

**높이를 정하는 식은 이웃 파일에 있다.** `chart/scale.ts`의 14줄 `yOf`다.

```ts
export const yOf = (s: Scale, value: number) => s.bottom - ((value - s.min) / (s.max - s.min)) * (s.bottom - s.top);
```

화면의 세로 좌표는 위가 0이고 **아래로 갈수록 커진다.** 그래서 바닥(`bottom`)에서 시작해 값이 클수록 빼 준다. 칸이 위 20픽셀부터 아래 220픽셀까지고 가격 범위가 100원부터 200원까지라면, 150원은 220 − 0.5 × 200 = 120픽셀에 온다. 이 식에 넣을 `min`, `max`, `top`, `bottom`을 정하는 것이 이 파일이 하는 일이다.

#### 가져오기 (1–7줄)

```ts
  1  import type { Side, Timeframe } from '../api/types';
  2  import { CLOSE, HIGH, LOW } from './bars';
  3  import type { Deal, Model } from './model';
  4  import type { Pen } from './pen';
  5  import { extend, reach, tickSize, widen, type Range, type Scale } from './scale';
  6  import type { Pane } from './studies';
  7  import { visibleRange, xOf, type Viewport } from './viewport';
```

- **1–4줄** 쓰는 것들의 모양과, 봉 배열의 칸 번호다.
- **5줄** 범위를 다루는 도구다. `extend`는 값들이 다 들어가게 넓히고, `reach`는 가까운 값 하나만 넣고, `widen`은 너무 좁으면 벌리고, `tickSize`는 그 가격대의 호가 단위를 준다.
- **6–7줄** 칸의 모양과, [파일 7](#f07)의 가로 계산이다.

#### 그리는 모양 (9–11줄)

```ts
  9  export type ChartKind = 'candle' | 'line' | 'area';
 10  /** 정말로 그리는 모양. 틱 하나는 가격이 하나뿐이라 캔들로 그리면 점처럼 흩어진다. 그래서 선으로 잇는다 */
 11  export const kindFor = (tf: Timeframe, kind: ChartKind): ChartKind => (tf === 'tick' && kind === 'candle' ? 'line' : kind);
```

- **9줄** 봉 차트(`candle`), 선(`line`), 아래를 칠한 선(`area`) 셋 가운데 하나다.
- **11줄** 틱 차트에서 봉을 골랐으면 선으로 바꾼다. 틱 하나는 가격이 하나뿐이라 봉의 몸통이 생기지 않는다.

#### 칸과 네모의 모양 (13–28줄)

```ts
 13  /** 칸 하나의 자리와 눈금. y0~y1 은 칸 전체, top~bottom 은 값이 놓이는 안쪽이다. */
 14  export interface Box extends Scale {
 15    pane: Pane;
 16    y0: number;
 17    y1: number;
 18    /** 보이는 구간에 값이 하나도 없다. 눈금을 적지 않는다 */
 19    blank: boolean;
 20  }
 21
 22  /** 글자나 표시, 범례가 차지한 네모. 뒤에 그리는 것이 비켜 간다 */
 23  export interface Taken {
 24    x0: number;
 25    x1: number;
 26    y0: number;
 27    y1: number;
 28  }
```

- **14–20줄** `Box`는 칸 하나다. `y0`부터 `y1`까지가 칸 전체이고, 물려받은 `top`부터 `bottom`까지가 값이 놓이는 안쪽이다. `blank`는 보여 줄 값이 하나도 없다는 표시다.
- **23–28줄** `Taken`은 이미 글자가 차지한 네모다. 다른 글자가 겹치지 않게 피하는 데 쓴다.

#### 한 번 그릴 때 필요한 모든 것 (30–51줄)

```ts
 30  /** 한 번 그리는 데 필요한 모든 것. 그리는 함수는 이것을 읽기만 한다. */
 31  export interface Frame {
 32    pen: Pen;
 33    model: Model;
 34    kind: ChartKind;
 35    compact: boolean;
 36    view: Viewport;
 37    width: number;
 38    height: number;
 39    /** 봉을 그리는 곳. 왼쪽에는 비교 축, 오른쪽에는 가격 축, 아래에는 시간 축이 있다 */
 40    left: number;
 41    right: number;
 42    bottom: number;
 43    boxes: Box[];
 44    /** 가격 칸의 범례가 덮은 자리 */
 45    legend: Taken;
 46    /** 비교 선의 왼쪽 축 */
 47    compare: Scale | null;
 48    /** 조금이라도 보이는 봉. 하나도 없으면 from > to */
 49    from: number;
 50    to: number;
 51  }
```

- **31–38줄** 그리는 도구(`pen`), 재료(`model`), 그리는 모양(`kind`), 작은 차트인지(`compact`), 보이는 구간(`view`), 전체 크기다.
- **40–43줄** 봉을 그리는 곳의 왼쪽, 오른쪽, 아래쪽 끝과 칸들이다.
- **45–47줄** 범례가 덮은 자리와, 비교 선이 쓰는 왼쪽 축이다.
- **49–50줄** 화면에 보이는 첫 봉과 마지막 봉의 번호다.

#### 정해 둔 크기와 봉의 가로 위치 (53–59줄)

```ts
 53  /** 보통 크기의 차트에서 범례가 놓인 곳. 봉을 그리는 곳의 왼쪽 위에서 잰다 */
 54  export const LEGEND_AT = { top: 8, left: 10 };
 55  /** 표시 하나의 높이. 한 봉에 여럿이면 이만큼씩 위로 쌓는다. 이름을 적은 것과 점만 찍은 것 */
 56  export const NAMED = 28;
 57  export const DOT = 12;
 58
 59  export const barX = (f: Frame, index: number) => f.left + xOf(f.view, f.right - f.left, index);
```

- **54줄** 범례가 놓이는 자리다. 위에서 8픽셀, 왼쪽에서 10픽셀이다.
- **56–57줄** 표시 하나의 높이다. 이름을 적으면 28픽셀, 점만 찍으면 12픽셀이다.
- **59줄** 봉 번호를 이 그림에서의 가로 위치로 바꾼다. [파일 7](#f07)의 `xOf`에 왼쪽 여백을 더한 것이다.

#### 칸의 높이 나누기 (61–68줄)

```ts
 61  /** 칸의 높이를 나눈다. 가격 칸이 언제나 절반에 가깝게 남는다. */
 62  export function layoutPanes(count: number, height: number, compact: boolean): { y0: number; y1: number }[] {
 63    const own = count - 1;
 64    const each = own > 0 ? Math.min(compact ? 64 : 110, Math.max(44, height * 0.2), (height * 0.55) / own) : 0;
 65    const main = Math.round(height - each * own);
 66    return Array.from({ length: count }, (_, i) =>
 67      i === 0 ? { y0: 0, y1: main } : { y0: Math.round(main + each * (i - 1)), y1: Math.round(main + each * i) });
 68  }
```

- **62–63줄** 칸의 수와 전체 높이를 받는다. `own`은 가격 칸을 뺀 나머지 칸의 수다.
- **64줄** 나머지 칸 하나의 높이다. 전체의 20%쯤이고(적어도 44픽셀), 110픽셀(작은 차트는 64픽셀)을 넘지 않는다. 모두 합쳐 전체의 55%도 넘지 않는다. 셋 가운데 가장 작은 값을 고른다.
- **65줄** 남은 높이가 가격 칸이다.
- **66–67줄** 칸마다 위와 아래의 위치를 만든다. `Array.from({ length: count }, …)`은 "`count`번 되풀이해 목록을 만들어라"다.

#### 가격 칸의 범위 (70–89줄)

```ts
 70  /** 보이는 봉에 맞춘 가격 범위. 봉이 없으면 null */
 71  export function priceRange(model: Model, kind: ChartKind, from: number, to: number): Range | null {
 72    let range: Range | null = null;
 73    for (let i = from; i <= to; i++) {
 74      const bar = model.bars[i]!;
 75      const low = kind === 'candle' ? bar[LOW] : bar[CLOSE];
 76      const high = kind === 'candle' ? bar[HIGH] : bar[CLOSE];
 77      range = range ? { min: Math.min(range.min, low), max: Math.max(range.max, high) } : { min: low, max: high };
 78    }
 79    if (!range) return null;
 80    const own = widen(range, tickSize(range.max) * 8);
 81    range = own;
 82    for (const layer of model.panes[0]!.layers) for (const line of layer.lines) range = extend(range, line.values, from, to)!;
 83    // 멀리 떨어진 지표까지 다 담으면 봉이 납작해진다. 위아래로 봉이 차지한 높이의 절반까지만 넓힌다
 84    const room = (own.max - own.min) / 2;
 85    range = { min: Math.max(range.min, own.min - room), max: Math.min(range.max, own.max + room) };
 86    for (const level of model.levels) if (level.pane === 0) range = reach(range, level.value);
 87    const base = model.base[model.now];
 88    return base === undefined || Number.isNaN(base) ? range : reach(range, base);
 89  }
```

세로축이 어디까지 보일지 정하는, 이 파일의 핵심이다.

- **71–72줄** 화면에 보이는 봉의 번호를 받고, 범위를 아직 모르는 상태에서 시작한다.
- **73–78줄** 보이는 봉을 하나씩 보며 가장 낮은 값과 가장 높은 값을 찾는다. 봉 차트면 저가와 고가를, 선이면 종가를 쓴다.
- **79줄** 보이는 봉이 없으면 범위도 없다.
- **80–81줄** 너무 좁으면 적어도 호가 여덟 칸만큼은 벌린다. 가격이 한 칸만 움직였는데 화면 끝에서 끝까지 뛴 것처럼 보이는 일을 막는다. `own`은 "봉만 봤을 때의 범위"로 남겨 둔다.
- **82줄** 가격 칸에 그리는 지표 선(이동평균 등)도 들어가게 넓힌다.
- **83–85줄** 하지만 지표가 멀리 있으면 봉이 납작해진다. 그래서 위아래로 봉 높이의 절반까지만 넓힌다.
- **86줄** 전략이 그은 기준선은 가까울 때만 넣는다. 넣어서 범위가 1.5배를 넘으면 넣지 않는다.
- **87–88줄** 전일 종가도 같은 방식으로 넣는다.

요구사항 FE-CHART-04의 "세로축"이 바로 이 함수다. 지표 선은 봉 높이의 절반까지, 기준선과 전일 종가는 가까울 때만 넓힌다는 점과, 사용자가 축을 끌면 이 함수를 쓰지 않고 끈 범위를 쓴다는 점(143줄)을 함께 확인하면 된다.

#### 가격이 아닌 칸의 범위 (91–102줄)

```ts
 91  /** 가격이 아닌 칸의 범위. 보이는 값이 없으면 null */
 92  function paneRange(model: Model, index: number, from: number, to: number): Range | null {
 93    const pane = model.panes[index]!;
 94    if (pane.fixed) return pane.fixed;
 95    let range: Range | null = null;
 96    for (const layer of pane.layers) for (const line of layer.lines) range = extend(range, line.values, from, to);
 97    if (!range) return null;
 98    const lines = [...pane.guides, ...(pane.fromZero ? [0] : []), ...model.levels.filter((l) => l.pane === index).map((l) => l.value)];
 99    range = extend(range, lines, 0, lines.length - 1)!;
100    if (range.max > range.min) return range;
101    return pane.fromZero ? { min: 0, max: 1 } : widen(range, Math.abs(range.max) * 0.02 || 1);
102  }
```

- **92–94줄** 가격이 아닌 칸(거래량, RSI)의 범위다. RSI처럼 0부터 100까지로 정해진 칸은 그대로 쓴다.
- **95–97줄** 아니면 보이는 값으로 범위를 구한다. 값이 없으면 `null`이다.
- **98–99줄** 가로 기준선, 거래량 칸의 0, 전략이 그은 선도 들어가게 넓힌다.
- **100–101줄** 위아래가 벌어졌으면 끝이다. 값이 모두 같아 벌어지지 않았으면 조금 벌린다.

#### 비교 선의 왼쪽 축 (104–116줄)

```ts
104  /**
105   * 비교 선(코스피)의 왼쪽 축. 1% 의 높이가 가격 축의 1% 보다 커지지 않게 잡는다.
106   * 축을 따로 두면 작은 움직임도 크게 그릴 수 있어서, 지수가 종목만큼 움직인 것처럼 보이는 것을 막는다.
107   */
108  function compareScale(model: Model, price: Box, from: number, to: number): Scale | null {
109    const values = model.compare?.lines[0]!.values;
110    const range = values && extend(null, values, from, to);
111    if (!range) return null;
112    const base = model.base[to] || model.bars[to]?.[CLOSE] || price.max;
113    const span = Math.max((range.max - range.min) * 1.1, ((price.max - price.min) / base) * 100, 0.1);
114    const mid = (range.min + range.max) / 2;
115    return { min: mid - span / 2, max: mid + span / 2, top: price.top, bottom: price.bottom };
116  }
```

- **108–111줄** 비교 선(코스피 등)의 보이는 값으로 범위를 구한다. 없으면 그리지 않는다.
- **112줄** 종목의 등락률을 잴 기준 가격이다. 화면에 보이는 마지막 봉의 전일 종가를 쓰고, 없으면 그 봉의 종가를 쓴다.
- **113줄** 축의 폭이다. 종목 가격 축이 몇 %를 담고 있는지 계산해서, 적어도 그만큼은 벌린다. 그러지 않으면 0.1% 움직인 지수가 5% 움직인 종목만큼 크게 그려진다.
- **114–115줄** 가운데를 맞추고, 가격 칸과 같은 높이에 놓는다.

#### 받는 재료 (118–134줄)

```ts
118  export interface FrameInput {
119    pen: Pen;
120    model: Model;
121    kind: ChartKind;
122    compact: boolean;
123    view: Viewport;
124    width: number;
125    height: number;
126    left: number;
127    axisW: number;
128    axisH: number;
129    /** 왼쪽 위 범례의 크기 */
130    legendH: number;
131    legendW: number;
132    /** 사용자가 축을 끌어 정한 가격 범위. null 이면 보이는 봉에 맞춘다 */
133    manual: Range | null;
134  }
```

- **118–131줄** [파일 9](#f09)의 엔진이 넘겨주는 것이다. 그리는 도구, 재료, 크기, 축의 너비, 범례의 크기가 들어 있다.
- **133줄** 사용자가 가격 축을 끌어서 정한 범위다. 없으면 `null`이다.

#### 자리를 모두 정하기 (136–158줄)

```ts
136  export function makeFrame(input: FrameInput): Frame {
137    const { model, kind, compact, view, width, height, left, axisW, axisH, legendH, legendW, manual } = input;
138    const right = width - axisW;
139    const bottom = height - axisH;
140    const { from, to } = visibleRange(view, right - left, model.bars.length);
141    const boxes = layoutPanes(model.panes.length, bottom, compact).map(({ y0, y1 }, i): Box => {
142      const pane = model.panes[i]!;
143      const range = from > to ? null : i > 0 ? paneRange(model, i, from, to) : (manual ?? priceRange(model, kind, from, to));
144      const box = { ...(range ?? { min: 0, max: 1 }), blank: range === null, pane, y0, y1 };
145      if (i > 0) return { ...box, top: y0 + 22, bottom: y1 - (pane.fromZero ? 0 : 6) };
146      // 위에는 범례, 최고가, 매도 표시가, 아래에는 최저가와 매수 표시가 들어갈 자리를 비운다
147      const flags = !compact && model.deals.length + model.marks.length > 0 ? 18 : 0;
148      const piled = (Math.min(model.stacked, 3) - 1) * (compact ? DOT : NAMED);
149      const small = model.marks.length > 0 ? 17 : 10; // 작은 차트는 이름 없이 점만 찍는다. 가장 높은 봉의 점도 잘리지 않게 한다
150      const top = Math.min(legendH + (compact ? small : 24) + flags + Math.max(0, piled), (y1 - y0) * 0.4);
151      return { ...box, top, bottom: Math.max(top + 1, y1 - (compact ? 14 : 26) - flags) };
152    });
153    return {
154      pen: input.pen, model, kind, compact, view, width, height, left, right, bottom, boxes, from, to,
155      legend: { x0: left, x1: left + LEGEND_AT.left + legendW, y0: 0, y1: LEGEND_AT.top + legendH },
156      compare: from <= to ? compareScale(model, boxes[0]!, from, to) : null,
157    };
158  }
```

- **136–139줄** 받은 것을 꺼내고, 오른쪽의 가격 축과 아래쪽의 시간 축을 뺀 나머지를 봉을 그리는 곳으로 잡는다.
- **140줄** 화면에 보이는 봉의 번호를 구한다.
- **141–142줄** 칸마다 높이를 나누고 하나씩 만든다.
- **143줄** 이 칸의 범위를 정한다. 보이는 봉이 없으면 없음, 아래 칸이면 `paneRange`, 가격 칸이면 사용자가 끈 범위를 먼저 쓰고 없으면 `priceRange`를 쓴다.
- **144–145줄** 범위와 자리를 묶는다. 아래 칸은 위에 이름을 적을 22픽셀을 비운다. 거래량처럼 0에서 시작하는 칸이 아니면 아래도 6픽셀 비운다.
- **146–149줄** 가격 칸의 위아래에 비울 자리를 셈한다. 체결이나 신호 표시가 있으면 더 비우고(147줄), 한 봉에 표시가 여럿 쌓이면 그만큼 더 비운다(148줄).
- **150–151줄** 다만 위쪽을 칸 높이의 40%보다 많이 비우지는 않는다. 아래쪽은 26픽셀(작은 차트는 14픽셀)을 비우고, 표시가 있으면 147줄의 자리를 더한다. 40% 제한은 위쪽에만 있다.
- **153–157줄** 정한 것을 모두 묶어 돌려준다.

#### 가까운 체결 모으기, 칸 찾기 (160–176줄)

```ts
160  /**
161   * 보이는 주문의 자리. 새것부터 준다. 멀리서 보면 표시가 겹쳐 봉을 덮으므로, apart(px) 보다 가까운 이웃은 새 주문의 표시에 모은다.
162   */
163  export function gatherDeals(f: Frame, side: Side, apart = 8): { deal: Deal; x: number }[] {
164    const out: { deal: Deal; x: number }[] = [];
165    for (const deal of f.model.deals.toReversed()) {
166      const x = barX(f, deal.index);
167      if (deal.side !== side || x < f.left || x > f.right) continue;
168      const newer = out.at(-1);
169      if (newer && newer.x - x < apart) newer.deal.orders.unshift(...deal.orders);
170      else out.push({ x, deal: { ...deal, orders: [...deal.orders] } });
171    }
172    return out;
173  }
174
175  /** y 가 속한 칸의 번호. 시간 축이면 -1 */
176  export const boxAt = (f: Frame, y: number) => f.boxes.findIndex((b) => y >= b.y0 && y < b.y1);
```

- **163–165줄** 매수와 매도 가운데 한쪽을 받아, 새 체결부터 거꾸로 본다.
- **166–167줄** 가로 위치를 구하고, 방향이 다르거나 화면 밖이면 건너뛴다.
- **168–172줄** 바로 앞에 넣은 것과 8픽셀보다 가까우면 거기에 합치고, 아니면 새로 넣는다. 멀리서 볼 때 표시가 겹쳐 봉을 덮는 일을 막는다.
- **176줄** 세로 위치가 몇 번째 칸에 있는지 찾는다.

<a id="f09"></a>

### 9. `chart/engine.ts`: 언제 무엇을 다시 그릴지 정하는 곳

**한마디로:** 차트의 운전사다. 새 봉이 오거나, 마우스가 움직이거나, 화면 크기가 바뀌면 이 파일이 "무엇을 다시 그려야 하는지" 판단하고, 화면이 바뀌는 박자에 맞춰 한 번만 그린다.

**캔버스가 두 장이다.** 캔버스는 코드로 그림을 그리는 도화지다. 아래 장에는 봉, 지표, 축처럼 드물게 바뀌는 것을, 위 장에는 십자선처럼 마우스를 따라 계속 바뀌는 것을 그린다. 마우스만 움직였으면 위 장만 다시 그리므로 가볍다.

**이 다섯 함수부터 읽는다.** 나머지는 여기에 살을 붙인 것이다.

1. `update`(141줄): 새 재료를 받는다.
2. `redraw`(419줄): "다음 화면 갱신 때 그려 달라"고 예약한다.
3. `draw`(456줄): 예약된 때가 되면 불린다.
4. `drawBase`(478줄): 아래 장을 그린다.
5. `askOlder`(273줄): 왼쪽 끝에 가까우면 옛 봉을 부른다.

#### 가져오기 (1–24줄)

```ts
  1  import type { Epoch } from '../api/types';
  2  import { num } from '../format';
  3  import { serverNow } from '../state/clock';
  4  import { onThemeChange } from '../state/theme';
  5  import { barDuring, countBefore, endOf, lastAtOrBefore, TIME } from './bars';
  6  import { describeBar } from './describe';
  7  import { boxAt, makeFrame, type ChartKind, type Frame } from './frame';
  8  import type { Model } from './model';
  9  import { paintBase } from './paintBase';
 10  import type { DealBox } from './paintNotes';
 11  import { paintOverlay, type Cross } from './paintOverlay';
 12  import { Pen } from './pen';
 13  import { Pencil } from './pencil';
 14  import { clamp, stretch, valueAt, type Range } from './scale';
 15  import type { Point } from './shapes';
 16  import { shapeStore } from './shapeStore';
 17  import { joinSync, type SharedRange, type Span, type SyncGroup, type SyncMember } from './sync';
 18  import { readTheme } from './theme';
 19  import { countdown, isMinutes } from './time';
 20  import type { UiStore } from './ui';
 21  import {
 22    atLatest, carryView, clampView, indexAt, latestView, panBy, reveal, sinceView, startsOver, visibleRange, xOf, zoomAt, type Scene,
 23    type Viewport,
 24  } from './viewport';
```

- **1–8줄** 시각, 숫자 적기, 서버 시계, 밝은 화면과 어두운 화면의 전환, 봉 찾기, 봉을 말로 설명하기, 자리 정하기([파일 8](#f08)), 재료의 모양([파일 6](#f06))이다.
- **9–13줄** 실제로 그리는 함수들이다. `paintBase`가 아래 장, `paintOverlay`가 위 장을 그린다. `Pen`은 캔버스에 선과 글자를 긋는 도구, `Pencil`은 사용자가 추세선을 긋는 도구다.
- **14–20줄** 세로 계산, 사용자가 그린 선을 담은 상자, 여러 차트를 맞추는 도구, 색, 시각, 화면에 알릴 작은 상태다.
- **21–24줄** [파일 7](#f07)의 가로 계산이다.

#### 받는 재료 (26–35줄)

```ts
 26  export interface EngineInput {
 27    model: Model;
 28    kind: ChartKind;
 29    live: boolean;
 30    compact: boolean;
 31    tools: boolean;
 32    since: Epoch | null;
 33    onPick?: (t: Epoch) => void;
 34    onNeedOlder?: () => void;
 35  }
```

- **26–27줄** 차트가 엔진에 건네는 재료의 모양이다. `model`은 [파일 6](#f06)이 만든 재료다.
- **28–32줄** 그리는 모양, 실시간인지, 작은 차트인지, 그리기 도구를 쓰는지, 어디서부터 볼지다.
- **33–34줄** 사용자가 봉을 골랐을 때(`onPick`)와 옛 봉이 필요할 때(`onNeedOlder`) 부를 함수다. 뒤의 것이 [파일 5](#f05)의 `loadOlder`로 이어진다.

#### 정해 둔 숫자 (37–53줄)

```ts
 37  /** 마지막 봉이나 멈춘 봉으로 돌아가는 움직임의 길이(ms) */
 38  const GLIDE = 160;
 39  /** 옛 봉을 불렀는데 답이 없으면 다시 부를 때까지 기다리는 시간(ms) */
 40  const ASK_AGAIN = 3_000;
 41  /** 멈춘 봉을 놓는 가로 자리(0 왼쪽 끝 ~ 1 오른쪽 끝). 그 앞의 흐름을 볼 수 있게 오른쪽에 치우쳐 둔다 */
 42  const CURSOR_AT = 0.7;
 43  /** 너비나 높이가 이보다 작으면 범례를 접는다 */
 44  const SMALL = 420;
 45  /** 비교 선의 왼쪽 축 너비 */
 46  const COMPARE_AXIS = 54;
 47  /** 봉이 끝나고 다음 봉의 첫 체결을 기다리는 시간(초). 이름표가 깜빡이지 않게 그동안 00:00 을 둔다 */
 48  const NEXT_BAR = 5;
 49
 50  const sceneOf = ({ model: { symbol, tf, cursor }, since }: EngineInput): Scene => ({ symbol, tf, since, paused: cursor !== null });
 51
 52  /** 브라우저가 알려 준 기기 픽셀 수. 개발자 도구로 화면 배율을 흉내 낼 때는 배율이 빠진 값이 오므로, 어림한 값과 비슷할 때만 믿는다. */
 53  const devicePixels = (guess: number, exact = guess) => Math.round(Math.abs(exact - guess) < 1 ? exact : guess);
```

- **38줄** 마지막 봉으로 돌아갈 때 0.16초 동안 미끄러지듯 움직인다.
- **40줄** 옛 봉을 불렀는데 답이 없으면, 3초가 지나야 다시 부를 수 있다.
- **42줄** 멈춘 봉은 화면의 왼쪽에서 70% 자리에 둔다.
- **44줄** 너비나 높이가 420픽셀보다 작으면 범례를 접는다.
- **46줄** 비교 선이 있을 때 왼쪽 축의 너비다.
- **48줄** 봉이 끝난 뒤 다음 체결이 올 때까지 5초 동안은 남은 시간을 00:00으로 둔다.
- **50줄** 받은 재료에서 "무엇을 보는 차트인지"만 뽑는다. [파일 7](#f07)의 `Scene`이다.
- **53줄** 캔버스의 크기를 화면의 실제 점 수에 맞추는 계산이다. 맞지 않으면 선이 번져 보인다.

#### 기억하는 것 (55–90줄)

```ts
 55  /**
 56   * 캔버스 두 장을 맡는다. 아래 장에는 봉과 축을, 위 장에는 십자선과 사용자가 그린 것을 그린다.
 57   * 바뀐 것이 있을 때만 다음 화면 갱신에 맞춰 한 번 그린다.
 58   */
 59  export class Engine implements SyncMember {
 60    readonly pencil: Pencil;
 61    private input: EngineInput | null = null;
 62    private theme = readTheme();
 63    private size = { width: 0, height: 0, dpr: 1 };
 64    /** 가격 축의 너비. shared 는 함께 보는 차트 가운데 가장 넓은 것 */
 65    private axis = { own: 0, shared: 0 };
 66    /** 범례의 높이. used 만큼 봉을 내려 그린다 */
 67    private legend = { height: 0, used: 0 };
 68
 69    /** 봉이 없거나 처음부터 다시 맞춰야 하면 null */
 70    private view: Viewport | null = null;
 71    /** 아직 끌거나 확대하지 않았다. 그동안은 봉이 늘거나 크기가 바뀌면 화면에 다시 맞춘다 */
 72    private untouched = true;
 73    /** 가격 축을 끌어서 정한 범위. null 이면 보이는 봉에 맞춘다 */
 74    private manual: Range | null = null;
 75    private glide: { from: number; to: number; start: number } | null = null;
 76
 77    private pointer: Point | null = null;
 78    private cross: Cross | null = null;
 79
 80    private frame: Frame | null = null;
 81    private deals: DealBox[] = [];
 82    /** 지금 화면에 적혀 있는 남은 시간 */
 83    private rest: string | null = null;
 84    private baseStale = true;
 85    private request = 0;
 86    private asked = { oldest: 0, at: 0 };
 87
 88    private sync: { name: string; group: SyncGroup; leave: () => void } | null = null;
 89    private shapes: { symbol: string; leave: () => void } | null = null;
 90    private readonly cleanup: (() => void)[] = [];
```

- **59–60줄** `Engine`이라는 틀이다. `implements SyncMember`는 "다른 차트와 맞추는 데 필요한 함수들을 갖추겠다"는 약속이다.
- **61–63줄** 마지막으로 받은 재료, 색, 크기다. `dpr`은 화면의 점이 얼마나 촘촘한지다. 맥북 화면에서는 보통 2다.
- **65–67줄** 가격 축의 너비와 범례의 높이다.
- **70줄** 지금 보는 구간이다. `null`이면 "처음부터 다시 맞춰라"는 뜻이다.
- **72줄** 사용자가 아직 끌거나 확대하지 않았는지다. 손대지 않았으면 봉이 늘거나 크기가 바뀔 때 알아서 다시 맞춘다.
- **74줄** 사용자가 가격 축을 끌어 정한 범위다.
- **75줄** 미끄러지는 중이면 어디서 어디로 가는지다.
- **77–78줄** 마우스의 위치와 십자선이다.
- **80–86줄** 마지막으로 정한 자리, 체결 표시의 자리, 적혀 있는 남은 시간, 아래 장을 다시 그려야 하는지(`baseStale`), 예약 번호(`request`), 마지막으로 옛 봉을 부른 때다.
- **88–90줄** 다른 차트와의 연결, 사용자가 그린 선과의 연결, 치울 때 부를 함수들이다.

#### 만들어질 때 한 번 하는 준비 (92–131줄)

```ts
 92    constructor(
 93      host: HTMLElement,
 94      private readonly key: HTMLElement,
 95      private readonly base: HTMLCanvasElement,
 96      private readonly overlay: HTMLCanvasElement,
 97      private readonly ui: UiStore,
 98    ) {
 99      this.pencil = new Pencil({
100        symbol: () => this.input!.model.symbol,
101        frame: () => this.frame,
102        redraw: () => this.redraw(false),
103        onTool: (tool) => {
104          overlay.style.touchAction = tool === 'cursor' ? '' : 'none'; // 손가락으로 위아래로 그을 때 화면이 내려가지 않게
105          ui.set({ tool, typing: null });
106        },
107        onType: (at, point) => ui.set({ typing: { at, point } }),
108      });
109      const resize = new ResizeObserver((entries) => {
110        for (const entry of entries) if (entry.target === host) this.resize(entry);
111        else this.legendResized(entry.contentRect.height);
112      });
113      resize.observe(key); // 처음 그릴 때 범례의 높이를 알 수 있게 먼저 본다
114      // 기기 픽셀로 센 크기를 받아야 캔버스가 번지지 않는다. 사파리는 이 값을 주지 않아서 resize 에서 직접 계산한다
115      resize.observe(host, 'devicePixelContentBoxSize' in ResizeObserverEntry.prototype ? { box: 'device-pixel-content-box' } : undefined);
116      const clock = setInterval(() => {
117        if (this.countdown() !== this.rest) this.redraw();
118      }, 500);
119      const relook = () => {
120        this.theme = readTheme();
121        this.redraw();
122      };
123      document.fonts.addEventListener('loadingdone', relook); // 글꼴이 늦게 오면 글자 너비가 달라진다
124      this.cleanup.push(
125        () => resize.disconnect(),
126        () => clearInterval(clock),
127        () => cancelAnimationFrame(this.request),
128        () => document.fonts.removeEventListener('loadingdone', relook),
129        onThemeChange(relook),
130      );
131    }
```

- **92–97줄** 차트가 놓인 상자, 범례, 캔버스 두 장, 화면에 알릴 상태를 받는다.
- **99–108줄** 추세선을 긋는 도구를 만들고, 그 도구가 필요할 때 부를 함수들을 건넨다. 종목, 마지막 자리, 다시 그리기, 도구가 바뀌었을 때, 글자를 적을 때다.
- **109–112줄** 상자나 범례의 크기가 바뀌면 브라우저가 알려 주게 한다.
- **113–115줄** 범례와 상자를 지켜보기 시작한다. 될 수 있으면 실제 점 수로 센 크기를 받는다.
- **116–118줄** 0.5초마다 남은 시간의 글자가 달라졌는지 보고, 달라졌을 때만 다시 그린다.
- **119–122줄** 색을 다시 읽고 그리는 함수다.
- **123줄** 글꼴이 늦게 도착하면 글자 너비가 달라지므로 다시 그린다.
- **124–130줄** 차트가 사라질 때 할 일을 모아 둔다. 지켜보기를 멈추고, 시계를 멈추고, 예약을 거둔다. 화면의 밝기 설정이 바뀔 때 다시 그리는 부탁도 여기서 함께 한다.

#### 치우기 (133–137줄)

```ts
133    destroy() {
134      this.sync?.leave();
135      this.shapes?.leave();
136      this.cleanup.forEach((f) => f());
137    }
```

- **133–137줄** 차트가 화면에서 사라질 때 불린다. 다른 차트, 그린 선과의 연결을 끊고 모아 둔 함수를 모두 부른다.

#### update: 새 재료 받기 (139–162줄)

```ts
139    // ---- 밖에서 바꾸는 것 ----
140
141    update(next: EngineInput) {
142      const prev = this.input;
143      this.input = next;
144      const { symbol, bars, cursor } = next.model;
145      if (this.shapes?.symbol !== symbol) {
146        this.shapes?.leave();
147        this.shapes = { symbol, leave: shapeStore.subscribe(symbol, () => this.redraw(false)) };
148      }
149      const moved = !this.untouched && bars.length > 0; // 봉을 새로 읽느라 비어 있으면 지킬 자리가 없다
150      if (!prev || startsOver(sceneOf(prev), sceneOf(next), moved)) {
151        this.view = this.manual = this.glide = null;
152        this.untouched = true;
153        this.asked = { oldest: 0, at: 0 };
154        this.setCross(null);
155        this.pencil.cancel();
156      } else if (prev.model.bars !== bars) {
157        this.carry(prev.model);
158      }
159      if (prev?.tools && !next.tools) this.pencil.cancel();
160      if (cursor && cursor.t !== prev?.model.cursor?.t) this.showCursor();
161      this.redraw();
162    }
```

- **141–144줄** 앞의 재료를 따로 적어 두고 새 재료로 바꾼다. 둘을 견주어 무엇이 달라졌는지 본다.
- **145–148줄** 종목이 바뀌었으면, 그 종목에 사용자가 그려 둔 선을 새로 이어 받는다.
- **149줄** 사용자가 화면을 옮겨 놓았는지다. 봉이 비어 있으면 지킬 자리가 없으니 아니라고 본다.
- **150–155줄** 처음 받았거나 종목, 간격, `since` 가운데 하나가 바뀌었으면 처음부터 다시 맞춘다. 판단은 [파일 7](#f07)의 `startsOver`가 한다. `a = b = c = null`은 셋을 모두 `null`로 만드는 줄임이다.
- **156–158줄** 봉만 바뀌었으면 보던 자리를 지킨다.
- **159줄** 그리기 도구를 끈 차트가 됐으면 긋던 선을 취소한다.
- **160줄** 멈춘 시각이 바뀌었으면 그 봉이 보이게 옮긴다.
- **161줄** 다시 그리도록 예약한다.

#### carry: 봉이 바뀌어도 보던 자리 지키기 (164–172줄)

```ts
164    /** 봉이 늘거나 바뀌어도 보던 자리와 십자선이 가리키던 봉을 지킨다. */
165    private carry(before: Model) {
166      const { bars, cursor } = this.input!.model;
167      const paused = cursor !== null && cursor.index < bars.length - 1;
168      if (this.view) this.view = !bars.length || (this.untouched && !paused) ? null : carryView(this.view, this.plotWidth, before.bars, bars);
169      const t = this.cross && !this.pointer && before.bars[this.cross.index]?.[TIME];
170      if (t) this.cross = { index: Math.max(0, lastAtOrBefore(bars, t)), y: null };
171      this.ui.set({ index: this.crossIndex });
172    }
```

- **165–167줄** 재료가 바뀌었을 때 보던 자리를 지키는 함수다. 멈춘 봉 뒤에 봉이 더 있는지 본다.
- **168줄** 사용자가 손대지 않았고 멈춘 것도 아니면 `null`로 두어 새로 맞춘다. 아니면 [파일 7](#f07)의 `carryView`로 자리를 지킨다.
- **169–170줄** 마우스가 아니라 키보드나 다른 차트가 세운 십자선이면, 같은 시각의 봉을 새 목록에서 다시 찾아 놓는다.
- **171줄** 십자선이 가리키는 봉 번호를 범례에 알린다.

#### 다른 차트와 묶기, 되돌리기 (174–193줄)

```ts
174    setSync(name: string | undefined) {
175      if (this.sync?.name === name) return;
176      this.sync?.leave();
177      this.axis.shared = 0;
178      this.sync = name ? { name, ...joinSync(name, this) } : null;
179      this.redraw();
180    }
181
182    /** 그린 것을 한 단계 되돌린다. 그리기 도구가 없는 차트면 false */
183    undo(): boolean {
184      if (this.usesTools) shapeStore.undo(this.input!.model.symbol);
185      return this.usesTools;
186    }
187
188    get compact() {
189      return this.input?.compact ?? false;
190    }
191    get usesTools() {
192      return this.input?.tools ?? false;
193    }
```

- **174–180줄** 이름이 같은 차트끼리 십자선과 구간을 맞춘다. 이름이 바뀌었으면 앞의 묶음에서 나오고 새 묶음에 들어간다.
- **183–186줄** 사용자가 그린 선을 한 단계 되돌린다.
- **188–193줄** 작은 차트인지, 그리기 도구를 쓰는지 묻는 값이다. `get`이 붙은 것은 괄호 없이 `this.compact`처럼 쓴다.

#### 끌기와 확대 (195–215줄)

```ts
195    // ---- 보는 구간 ----
196
197    /** 차트를 오른쪽으로 dx, 아래로 dy 만큼 끈다. 위아래는 가격 축을 손으로 맞춰 둔 동안에만 움직인다. */
198    pan(dx: number, dy = 0) {
199      if (!this.view) return;
200      const box = this.frame?.boxes[0];
201      if (this.manual && box) {
202        const by = valueAt(box, 0) - valueAt(box, dy);
203        this.manual = { min: this.manual.min + by, max: this.manual.max + by };
204      }
205      this.look(panBy(this.view, this.plotWidth, this.count, dx));
206    }
207
208    /** x 에 있는 봉을 그 자리에 두고 확대한다. x 를 주지 않으면 십자선이 놓인 봉, 마지막 봉, 화면 가운데 순으로 있는 것을 기준으로 한다. */
209    zoom(factor: number, x?: number) {
210      if (!this.view) return;
211      const width = this.plotWidth;
212      const pin = this.cross?.index ?? (atLatest(this.view, this.count) ? this.count - 1 : null);
213      const anchor = x !== undefined ? x - this.left : pin === null ? width / 2 : xOf(this.view, width, pin);
214      this.look(zoomAt(this.view, width, this.count, clamp(anchor, 0, width), factor));
215    }
```

- **198–199줄** 차트를 끈다. 아직 보는 구간이 없으면 아무것도 하지 않는다.
- **200–204줄** 가격 축을 손으로 맞춰 둔 동안에는 위아래로도 끌 수 있다. 끈 픽셀이 몇 원인지 구해서 범위를 옮긴다.
- **205줄** 가로로 옮긴 구간을 정한다.
- **209–213줄** 확대의 기준이 될 자리를 고른다. 마우스 자리, 십자선이 놓인 봉, 마지막 봉, 화면 가운데 순서다.
- **214줄** 그 자리를 두고 확대한다.

#### 마지막 봉으로, 멈춘 봉으로, 첫 봉으로 (217–242줄)

```ts
217    jumpToLatest() {
218      if (this.view) this.jump(this.count - 1, latestView(this.plotWidth, this.count, this.view.barW).right);
219    }
220
221    /** 떠나온 자리로 돌아간다. 멈춰 있는 차트에서는 멈춘 봉이고, 아니면 마지막 봉이다. */
222    jumpBack() {
223      const cursor = this.input?.model.cursor;
224      if (!cursor) return this.jumpToLatest();
225      if (this.view) this.jump(cursor.index, reveal(this.view, this.plotWidth, this.count, cursor.index, CURSOR_AT).right);
226    }
227
228    /** 십자선을 지우고 봉 하나를 소리로 읽으면서, 오른쪽 끝이 to 가 될 때까지 미끄러진다. */
229    private jump(index: number, to: number) {
230      this.pointer = null;
231      this.setCross(null, null, describeBar(this.input!.model, index));
232      const { barW, right } = this.view!;
233      if (matchMedia('(prefers-reduced-motion: reduce)').matches) return this.look({ barW, right: to });
234      const screen = this.plotWidth / barW;
235      const from = clamp(right, to - screen, to + screen); // 멀리 있으면 마지막 한 화면만 움직인다
236      this.look({ barW, right: from });
237      this.glide = { from, to, start: performance.now() };
238    }
239
240    jumpToOldest() {
241      if (this.view && this.count) this.stand(0);
242    }
```

- **217–219줄** 마지막 봉으로 돌아간다. 봉의 너비는 그대로 둔다.
- **222–226줄** 멈춘 봉이 있으면 멈춘 봉으로, 없으면 마지막 봉으로 간다.
- **229–231줄** 십자선을 지우고, 그 봉을 설명하는 문장을 화면 읽기 프로그램이 읽게 한다.
- **232–233줄** 움직임을 줄여 달라고 컴퓨터에 설정한 사람에게는 미끄러지지 않고 바로 옮긴다.
- **234–237줄** 미끄러지기를 시작한다. 아주 멀리 있으면 마지막 한 화면만큼만 움직여 보인다.
- **240–242줄** 첫 봉으로 간다.

#### 가격 축 끌기, 구간 옮기기 (244–270줄)

```ts
244    /** 가격 축을 dy 만큼 끌어 늘이거나 줄인다. */
245    scalePrice(dy: number) {
246      const box = this.frame?.boxes[0];
247      if (!box || !this.count) return;
248      this.manual = stretch(this.manual ?? { min: box.min, max: box.max }, Math.exp(dy * 0.006));
249      this.redraw();
250    }
251
252    autoScale() {
253      this.manual = null;
254      this.redraw();
255    }
256
257    /** 사용자가 고른 구간으로 옮기고 함께 보는 차트에 알린다. */
258    private look(view: Viewport) {
259      this.view = clampView(view, this.plotWidth, this.count);
260      this.untouched = false;
261      this.glide = null;
262      this.shareRange();
263      this.redraw();
264    }
265
266    /** 멈춘 시각이 화면 밖에 있으면 보이게 옮긴다. */
267    private showCursor() {
268      const cursor = this.input!.model.cursor;
269      if (this.view && cursor) this.view = reveal(this.view, this.plotWidth, this.count, cursor.index, CURSOR_AT);
270    }
```

- **245–249줄** 가격 축을 아래로 끌면 범위가 넓어져 봉이 납작해지고, 위로 끌면 좁아진다. 이때부터 `manual`에 값이 생겨, 저절로 맞추는 계산을 쓰지 않는다.
- **252–255줄** 축을 두 번 누르거나 단추를 누르면 다시 저절로 맞춘다.
- **258–264줄** 사용자가 구간을 옮길 때 모두 여기를 지난다. 벗어나지 않게 막고, "손댔다"고 적고, 함께 보는 차트에 알리고, 다시 그리도록 예약한다.
- **267–270줄** 멈춘 봉이 화면 밖이면 70% 자리에 오게 옮긴다.

#### askOlder: 옛 봉 부르기 (272–282줄)

```ts
272    /** 왼쪽 끝에 가까워지거나, 보이는 지표의 값이 정해지는 데 봉이 모자라면 옛 봉을 부른다. */
273    private askOlder() {
274      const { model, onNeedOlder } = this.input!;
275      const oldest = model.bars[0]?.[TIME];
276      if (!this.view || oldest === undefined || !onNeedOlder) return;
277      const seen = this.plotWidth / this.view.barW;
278      if (this.view.right - seen - model.warmup > Math.max(20, seen * 0.5)) return;
279      if (this.asked.oldest === oldest && performance.now() - this.asked.at < ASK_AGAIN) return;
280      this.asked = { oldest, at: performance.now() };
281      onNeedOlder();
282    }
```

- **273–276줄** 가장 옛 봉의 시각을 본다. 보는 구간이나 봉이 없으면 그만둔다.
- **277–278줄** 화면 왼쪽에 남은 봉이 넉넉하면 부르지 않는다. "넉넉"은 20봉과 화면 절반 가운데 큰 쪽이고, 지표를 계산하는 데 필요한 봉(`warmup`)은 빼고 센다.
- **279줄** 같은 자리에서 부른 지 3초가 안 됐으면 또 부르지 않는다.
- **280–281줄** 부른 때를 적고 부른다.

#### 십자선 (284–324줄)

```ts
284    // ---- 십자선 ----
285
286    hover(p: Point) {
287      this.pointer = p;
288      this.followPointer();
289      if (this.usesTools) this.pencil.move(p);
290    }
291
292    leave() {
293      this.pointer = null;
294      this.setCross(null);
295    }
296
297    /** 십자선을 포인터 아래의 봉에 붙인다. 포인터가 가만히 있어도 차트가 움직이면 다시 붙여야 한다. */
298    private followPointer() {
299      const f = this.frame;
300      if (!this.pointer || !f) return;
301      const { x, y } = this.pointer;
302      if (x < f.left || x > f.right || y > f.bottom) return this.setCross(null);
303      const near = this.deals.filter((d) => Math.abs(d.x - x) <= Math.max(d.half, 14) && Math.abs(d.y - y) <= 16);
304      near.sort((a, b) => Math.abs(a.x - x) - Math.abs(b.x - x));
305      this.setCross({ index: Math.max(0, this.indexUnder(this.pointer)), y }, near[0]);
306    }
307
308    private setCross(cross: Cross | null, deal: DealBox | null = null, spoken = '') {
309      this.cross = cross;
310      this.ui.set({ index: this.crossIndex, deal, spoken });
311      this.sync?.group.crosshair(this, this.crossSpan);
312      this.redraw(!cross && this.legend.used !== this.legend.height);
313    }
314
315    private get crossIndex() {
316      return this.cross && this.cross.index < this.count ? this.cross.index : null;
317    }
318    private get crossSpan(): Span | null {
319      const index = this.crossIndex;
320      if (index === null) return null;
321      const { bars, tf } = this.input!.model;
322      const start = bars[index]![TIME];
323      return [start, endOf(bars[index]!, tf)];
324    }
```

- **286–290줄** 마우스가 움직이면 위치를 적고 십자선을 옮긴다. 그리기 도구가 있는 차트면 그 도구에도 알린다. 그래야 긋던 선이 마우스를 따라오고, 이미 그린 선 위에 왔는지도 안다.
- **292–295줄** 마우스가 나가면 십자선을 지운다.
- **298–302줄** 마우스가 봉을 그리는 곳을 벗어났으면 십자선을 지운다.
- **303–305줄** 가까이 있는 체결 표시를 찾고, 마우스 아래의 봉에 십자선을 붙인다.
- **308–313줄** 마우스나 키보드로 십자선을 옮기거나 지울 때 지나는 자리다. 봉이 바뀌었을 때(170줄)와 다른 차트가 알려 줬을 때(351줄)는 여기를 지나지 않는다. 범례와 말풍선에 알리고, 함께 보는 차트에 알리고, 위 장만 다시 그린다. 십자선을 지웠는데 범례의 높이가 달라져 있으면 아래 장도 그린다.
- **315–317줄** 십자선이 가리키는 봉 번호다. 그 봉이 없으면 `null`이다.
- **318–324줄** 그 봉의 시작과 끝 시각이다. 끝 시각은 `endOf`로 읽는다. 서버가 봉에 끝나는 시각을 적어 보냈으면 그것이고, 없으면 시작 시각과 봉의 길이로 계산한 것이다([파일 6](#f06)의 3줄). 간격이 다른 차트와는 봉 번호가 다르므로 시각으로 주고받는다.

#### 키보드로 움직이기, 봉 고르기 (326–342줄)

```ts
326    /** 키보드로 십자선을 봉 몇 개만큼 옮긴다. */
327    step(by: number) {
328      if (this.view && this.count) this.stand(clamp(this.cross ? this.cross.index + by : Math.floor(this.view.right), 0, this.count - 1));
329    }
330
331    /** 십자선을 봉 하나에 세우고 그 봉을 소리로 읽는다. */
332    private stand(index: number) {
333      this.pointer = null;
334      this.look(reveal(this.view!, this.plotWidth, this.count, index));
335      this.setCross({ index, y: null }, this.deals.find((d) => d.deal.index === index) ?? null, describeBar(this.input!.model, index));
336    }
337
338    /** 봉을 고른다. 번호를 주지 않으면 십자선이 놓인 봉이다. */
339    pick(index = this.cross?.index) {
340      const bar = index === undefined ? undefined : this.input?.model.bars[index];
341      if (bar) this.input!.onPick?.(bar[TIME]);
342    }
```

- **327–329줄** 화살표 키를 누르면 십자선을 봉 몇 개만큼 옮긴다. 십자선이 없었으면 화면의 오른쪽 끝에서 시작한다.
- **332–336줄** 그 봉이 보이게 옮기고, 십자선을 세우고, 봉을 말로 읽게 한다.
- **339–342줄** 봉을 고르면 그 봉의 시각을 `onPick`에 전한다. 디버거에서 봉을 눌러 멈추는 것이 이것이다.

#### 다른 차트가 십자선을 옮겼을 때 (344–365줄)

```ts
344    // ---- 다른 차트와 맞추기 ----
345
346    onCrosshair(span: Span | null) {
347      const model = this.input?.model;
348      if (!model) return;
349      const index = span === null ? -1 : barDuring(model.bars, model.tf, ...span);
350      this.pointer = null;
351      this.cross = this.shows(index) ? { index, y: null } : null;
352      this.ui.set({ index: this.crossIndex, deal: null, spoken: '' });
353      this.redraw(false);
354    }
355
356    /**
357     * 봉이 화면 안에 있는지. 단위가 다른 차트가 가리킨 때의 봉은 화면 밖에 있는 일이 많다. 선은 보이지 않는데 값만 바뀌면
358     * 보이는 봉의 값으로 읽힌다. 봉이 바뀌어 아직 다시 맞추지 않은 사이에는 마지막으로 그린 자리로 본다.
359     */
360    private shows(index: number): boolean {
361      const view = this.view ?? this.frame?.view;
362      if (!view) return false;
363      const { from, to } = visibleRange(view, this.plotWidth, this.count);
364      return index >= from && index <= to;
365    }
```

- **346–349줄** 다른 차트가 알려 준 시각에 해당하는 내 봉을 찾는다.
- **350–353줄** 그 봉이 화면에 보일 때만 십자선을 세운다. 위 장만 다시 그린다.
- **360–365줄** 봉이 화면 안에 있는지 본다.

#### 구간과 축의 너비 맞추기 (367–389줄)

```ts
367    onRange(range: SharedRange) {
368      const model = this.input?.model;
369      if (!model?.bars.length || !this.size.width || range.tf !== model.tf) return;
370      const right = Math.max(0, lastAtOrBefore(model.bars, range.t)) + range.extra;
371      this.view = clampView({ right, barW: this.plotWidth / range.count }, this.plotWidth, this.count);
372      this.untouched = false;
373      this.glide = null;
374      this.redraw();
375    }
376
377    onAxis(width: number) {
378      if (this.axis.shared === width) return;
379      this.axis.shared = width;
380      if (this.untouched) this.view = null; // 봉을 그리는 곳의 너비가 달라졌다. 다시 맞춰야 옆 차트와 같은 구간을 본다
381      this.redraw();
382    }
383
384    private shareRange() {
385      if (!this.sync || !this.view || !this.count) return;
386      const { bars, tf } = this.input!.model;
387      const at = clamp(Math.floor(this.view.right), 0, this.count - 1);
388      this.sync.group.range(this, { tf, t: bars[at]![TIME], extra: this.view.right - at, count: this.plotWidth / this.view.barW });
389    }
```

- **367–369줄** 다른 차트가 구간을 옮겼다. 간격이 다르면 따라가지 않는다.
- **370–374줄** 받은 시각의 봉을 내 목록에서 찾아 같은 구간을 만든다.
- **377–382줄** 가격 축의 너비를 가장 넓은 차트에 맞춘다. 그래야 위아래로 놓인 차트에서 같은 시각이 한 줄에 온다.
- **384–389줄** 내 구간을 시각으로 바꾸어 알린다.

#### 자리 묻기 (391–414줄)

```ts
391    // ---- 자리 ----
392
393    private get count() {
394      return this.input?.model.bars.length ?? 0;
395    }
396    private get left() {
397      return this.input?.model.compare && !this.compact ? COMPARE_AXIS : 0;
398    }
399    private get axisW() {
400      return Math.max(this.axis.own, this.axis.shared);
401    }
402    private get plotWidth() {
403      return Math.max(1, this.size.width - this.left - this.axisW);
404    }
405
406    areaAt(p: Point): 'plot' | 'price' | 'other' {
407      const f = this.frame;
408      if (!f || p.y > f.bottom || p.x < f.left) return 'other';
409      return p.x <= f.right ? 'plot' : boxAt(f, p.y) === 0 ? 'price' : 'other';
410    }
411
412    indexUnder(p: Point): number {
413      return this.view ? Math.round(indexAt(this.view, this.plotWidth, p.x - this.left)) : -1;
414    }
```

- **393–395줄** 봉의 수다.
- **396–398줄** 왼쪽 여백이다. 비교 선이 있을 때만 생긴다.
- **399–404줄** 가격 축의 너비와, 봉을 그리는 곳의 너비다.
- **406–410줄** 이 자리가 봉을 그리는 곳인지, 가격 축인지, 그 밖인지 알려 준다. 끌 때 무엇을 움직일지 정하는 데 쓴다.
- **412–414줄** 이 자리의 봉 번호다.

#### redraw와 크기 바뀜 (416–444줄)

```ts
416    // ---- 그리기 ----
417
418    /** 다음 화면 갱신 때 그린다. base 가 false 면 위 캔버스만 다시 그린다. */
419    redraw(base = true) {
420      this.baseStale ||= base;
421      if (!this.request) this.request = requestAnimationFrame(() => this.draw());
422    }
423
424    private resize(entry: ResizeObserverEntry) {
425      const dpr = window.devicePixelRatio;
426      const exact = entry.devicePixelContentBoxSize?.[0];
427      const w = devicePixels(entry.contentRect.width * dpr, exact?.inlineSize);
428      const h = devicePixels(entry.contentRect.height * dpr, exact?.blockSize);
429      if (w === this.base.width && h === this.base.height && dpr === this.size.dpr) return;
430      this.size = { width: w / dpr, height: h / dpr, dpr };
431      for (const canvas of [this.base, this.overlay]) {
432        canvas.width = w;
433        canvas.height = h;
434      }
435      this.ui.set({ small: Math.min(this.size.width, this.size.height) < SMALL });
436      if (this.untouched) this.view = null;
437      this.baseStale = true;
438      this.draw(); // 크기를 바꾸면 캔버스가 비워지므로 다음 갱신을 기다리지 않는다
439    }
440
441    private legendResized(height: number) {
442      this.legend.height = height;
443      this.redraw();
444    }
```

- **419–422줄** 다시 그리기를 예약한다. `||=`는 한 번 참이 되면 그릴 때까지 참으로 남긴다는 뜻이다. `requestAnimationFrame`은 "화면이 다음에 바뀔 때 불러 달라"는 부탁이고, 이미 예약이 있으면 또 하지 않는다. 그래서 1초에 체결이 1,000번 와도 그리는 것은 화면이 바뀌는 횟수(보통 60번)를 넘지 않는다.
- **424–429줄** 크기가 바뀌었을 때 실제 점 수로 센 크기를 구한다. 달라진 것이 없으면 끝낸다.
- **430–434줄** 캔버스 두 장의 크기를 바꾼다.
- **435–438줄** 너비나 높이가 420픽셀보다 작은지(44줄) 알리고, 손대지 않은 차트면 다시 맞추고, 바로 그린다. 크기를 바꾸면 캔버스가 지워지기 때문에 기다리지 않는다.
- **441–444줄** 범례의 높이가 바뀌면 적어 두고 다시 그린다.

#### 봉이 끝날 때까지 남은 시간 (446–454줄)

```ts
446    /** 분봉이 끝날 때까지 남은 시간. 더 긴 봉은 장이 닫히거나 해가 바뀌어야 끝나고, 틱은 끝을 기다릴 것이 없다. */
447    private countdown(): string | null {
448      if (!this.input?.live) return null;
449      const { bars, tf, cursor } = this.input.model;
450      const last = bars.at(-1);
451      if (!last || cursor || !isMinutes(tf)) return null;
452      const left = endOf(last, tf) - serverNow();
453      return left > -NEXT_BAR ? countdown(left) : null;
454    }
```

- **447–451줄** 실시간 차트이고, 봉이 있고, 멈추지 않았고, 분봉일 때만 보여 준다.
- **452–453줄** 마지막 봉이 끝나는 시각(`endOf`)에서 지금을 뺀다. 끝난 지 5초가 넘었으면 보여 주지 않는다.

#### draw: 실제로 그리기 (456–476줄)

```ts
456    private draw() {
457      const { input } = this;
458      cancelAnimationFrame(this.request);
459      this.request = -1; // 그리는 동안 바뀐 것은 이번에 함께 그리므로 다음 갱신을 또 부르지 않게 한다
460      try {
461        if (input && this.size.width && this.size.height) {
462          if (this.baseStale) {
463            this.drawBase(input);
464            this.followPointer();
465          }
466          paintOverlay({ ...this.frame!, pen: this.penFor(this.overlay) }, this.cross, input.tools ? this.pencil : null);
467        }
468      } finally {
469        this.request = 0; // 그리다 실패해도 다음에 바뀐 것은 다시 그린다
470      }
471      if (this.glide) this.redraw();
472    }
473
474    private penFor(canvas: HTMLCanvasElement) {
475      return new Pen(canvas.getContext('2d')!, this.size.dpr, this.theme, this.compact ? 11 : 12);
476    }
```

- **456–460줄** 예약을 거두고, 그리는 동안 또 예약하지 않게 표시해 둔다.
- **461–465줄** 아래 장을 다시 그려야 하면 그린다. 봉이 움직였을 수 있으니 십자선도 마우스 아래의 봉에 다시 붙인다.
- **466줄** 위 장은 언제나 다시 그린다.
- **468–470줄** `finally`는 도중에 고장이 나도 꼭 하는 일이다. 예약 표시를 지워 다음에 다시 그릴 수 있게 한다.
- **471줄** 미끄러지는 중이면 다음 화면 갱신도 예약한다. 이것이 되풀이되어 움직임이 된다.
- **474–476줄** 캔버스에 그릴 펜을 만든다. 작은 차트는 글자 크기가 11, 보통은 12다.

#### drawBase: 아래 장 그리기 (478–504줄)

```ts
478    private drawBase({ model, kind, compact }: EngineInput) {
479      const pen = this.penFor(this.base);
480      this.axis.own = Math.ceil(Math.max(compact ? 50 : 60, pen.measure(num(model.highest), { weight: 600 }) + 16));
481      this.sync?.group.axisWidth(this, this.axis.own);
482      // 십자선을 옮기는 동안에는 숫자의 길이 때문에 범례의 줄 수가 바뀌어도 봉이 들썩이지 않게 한다
483      if (!this.cross || !this.legend.used) this.legend.used = this.legend.height;
484      this.settleView();
485
486      const { left, axisW } = this;
487      const axisH = compact ? 20 : 24;
488      this.rest = this.countdown();
489      this.frame = makeFrame({
490        pen, model, kind, compact, width: this.size.width, height: this.size.height, left, axisW, axisH, legendH: this.legend.used,
491        legendW: compact ? 0 : Math.max(0, ...[...this.key.children].map((row) => (row as HTMLElement).offsetWidth)),
492        view: this.view ?? { right: 0, barW: 8 }, manual: this.manual,
493      });
494      this.deals = paintBase(this.frame, this.rest);
495      this.baseStale = false;
496
497      const tops = this.frame.boxes.map((b) => b.y0);
498      const known = this.ui.get().tops;
499      this.ui.set({
500        away: this.away(), scaled: this.manual !== null, left, axisW, axisH,
501        tops: tops.join() === known.join() ? known : tops,
502      });
503      this.askOlder();
504    }
```

- **478–481줄** 가장 긴 가격 글자를 재서 가격 축의 너비를 정하고, 함께 보는 차트에 알린다.
- **483줄** 범례의 높이만큼 봉을 내려 그린다. 다만 십자선이 있는 동안에는 높이를 바꾸지 않아 봉이 들썩이지 않는다.
- **484줄** 보는 구간을 확정한다.
- **486–488줄** 왼쪽 여백, 축의 너비와 높이, 남은 시간을 구한다.
- **489–493줄** [파일 8](#f08)의 `makeFrame`에 모두 넘겨 자리를 정한다.
- **494–495줄** `paintBase`가 실제로 그린다. 체결 표시를 놓은 자리를 돌려받아, 마우스가 가까이 왔을 때 쓴다.
- **497–502줄** 캔버스 바깥의 화면(범례, "최신 봉으로" 단추)에 필요한 것을 알린다. 칸의 위치가 그대로면 앞의 목록을 그대로 써서 화면을 또 그리지 않게 한다.
- **503줄** 옛 봉이 필요한지 본다.

#### 돌아갈 봉이 어느 쪽에 있는지 (506–513줄)

```ts
506    /** 돌아갈 봉이 화면 밖에 있으면 어느 쪽에 있는지 */
507    private away(): 'left' | 'right' | null {
508      if (!this.view) return null;
509      const { cursor } = this.input!.model;
510      if (!cursor) return this.view.right < this.count - 1.5 ? 'right' : null;
511      const { from, to } = this.frame!;
512      return cursor.index < 0 ? null : cursor.index < from ? 'left' : cursor.index > to ? 'right' : null;
513    }
```

- **507–510줄** 멈추지 않은 차트에서 마지막 봉이 화면의 오른쪽 밖에 있으면 `right`다. 이때 "최신 봉으로" 단추가 나온다.
- **511–512줄** 멈춘 차트에서는 멈춘 봉이 왼쪽 밖인지 오른쪽 밖인지 알려 준다. 이때 단추의 글자는 "멈춘 봉으로"다.

#### settleView: 보는 구간 확정하기 (515–534줄)

```ts
515    /** 그리기 직전에 보는 구간을 확정한다. */
516    private settleView() {
517      if (!this.count) return;
518      if (!this.view) {
519        const { model: { bars }, since } = this.input!;
520        this.view = since === null
521          ? latestView(this.plotWidth, this.count)
522          : sinceView(this.plotWidth, this.count, countBefore(bars, since));
523        this.showCursor();
524      }
525      if (this.glide) {
526        const { from, to, start } = this.glide;
527        const done = Math.min(1, (performance.now() - start) / GLIDE);
528        this.view = { ...this.view, right: from + (to - from) * (1 - (1 - done) ** 3) };
529        if (done === 1) this.glide = null;
530        this.shareRange();
531      }
532      this.view = clampView(this.view, this.plotWidth, this.count);
533    }
534  }
```

- **516–517줄** 보는 구간을 정하는 함수다. 봉이 없으면 할 일이 없다.
- **518–524줄** 처음부터 맞춰야 하면 마지막 봉을 보여 주거나(`latestView`), `since`부터 끝까지 보여 준다(`sinceView`). 멈춘 봉이 있으면 그 봉이 보이게 한다.
- **525–531줄** 미끄러지는 중이면 지금까지 지난 시간으로 자리를 구한다. `** 3`은 같은 수를 세 번 곱한다는 뜻이고, 이 셈 덕분에 처음에는 빠르고 끝에서 느려진다. 다 왔으면 멈춘다.
- **532줄** 마지막으로 벗어나지 않게 막는다.

<a id="part5"></a>

## 5부. 전략 편집과 AI 대화 (파일 10–14)

전략 화면의 중심은 **코드 한 벌**이다. 사람이 치든, 카드에서 숫자를 고치든, AI가 바꾸든 모두 같은 코드 하나를 고친다. 코드가 바뀌면 컴파일하고(파일 11), 저장하고(파일 12), 편집기에 보여 준다(파일 13). AI와의 대화(파일 14)도 결국 이 코드를 바꾸는 한 가지 방법이다.

컴파일은 "이 코드가 문법에 맞고 돌릴 수 있는지 서버가 검사해 주는 일"이다. 시세 서버의 `POST /strategy/check`가 검사한다. 서버는 통과했는지, 봉의 길이, 틀린 곳만 알려 준다. 화면이 쓰는 검사 결과에는 조건 카드와 실행 명령의 자리도 있지만, 서버가 주지 않아 비어 있다. 종목도 코드에 적혀 있지 않아서 차트에 띄운 종목을 쓴다.

관련 이슈: [#30 에디터](https://github.com/Team-FireAnt/Stock_Studio/issues/30), [#31 컴파일 오류](https://github.com/Team-FireAnt/Stock_Studio/issues/31), [#32 대화창](https://github.com/Team-FireAnt/Stock_Studio/issues/32)

<a id="f10"></a>

### 10. `pages/strategies/Workspace.tsx`: 전략 하나를 고치는 화면의 조립대

**한마디로:** 전략 하나를 열었을 때 보이는 차트, 규칙, 대화 칸을 놓고, 서로 필요한 값을 이어 준다. 스스로 계산하는 것은 거의 없고 "누구에게 무엇을 주는지"가 전부다.

**흐름:** 코드(`source`)가 바뀐다 → `useCompile`이 검사한다 → 통과하면 `usePreview`가 그 종목의 마지막 하루에 돌려 본다(`/strategy/run`) → 차트에 신호가 찍힌다. 대화에서 AI가 코드를 바꿔도 `source`가 바뀐 것이므로 똑같이 흘러간다.

#### 가져오기 (1–18줄)

```tsx
  1  import { useEffect, useRef, useState } from 'react';
  2  import { flushSync } from 'react-dom';
  3  import type { Strategy } from '../../api/types';
  4  import type { CodeEditorHandle } from '../../editor/CodeEditor';
  5  import { isBlank } from '../../editor/cards';
  6  import { useCompile } from '../../editor/useCompile';
  7  import { useStore } from '../../state/store';
  8  import { Splitter } from '../../ui';
  9  import { Chat } from './Chat';
 10  import { ask, chatOf, justChanged } from './talk';
 11  import { Charts } from './Charts';
 12  import type { StrategyFile } from './file';
 13  import { INITIAL, LIMITS, layout, setLayout, useLayout, useRoomForTwo, type Mode, type Tab } from './layout';
 14  import { Rules } from './Rules';
 15  import { Side } from './Side';
 16  import styles from './Strategies.module.css';
 17  import { usePreview } from './usePreview';
 18  import { useChartSymbol, useStocks } from './useStocks';
```

- **1–2줄** React의 훅과, 화면을 바로 바꾸게 하는 `flushSync`다.
- **3–6줄** 전략의 모양, 편집기의 손잡이, 빈 코드인지 묻는 함수, 컴파일 훅([파일 11](#f11))이다.
- **7–8줄** 값을 담은 상자([파일 4](#f04))를 화면에 잇는 훅과, 끌어서 칸의 크기를 바꾸는 막대다.
- **9–12줄** 대화 칸, 대화를 다루는 함수([파일 14](#f14)), 차트 칸, 고치고 있는 전략([파일 12](#f12))이다.
- **13–18줄** 칸의 배치, 규칙 칸, 옆 칸의 틀, 꾸밈, 미리 돌려 보기, 종목 고르기다.

#### 받는 값 (20–29줄)

```tsx
 20  export interface WorkspaceProps {
 21    file: StrategyFile;
 22    /** 목록에서 지워졌으면 없다 */
 23    row: Strategy | undefined;
 24    /** 전략 화면 전체의 너비(px) */
 25    width: number;
 26    mode: Mode;
 27    tab: Tab;
 28    onTab: (tab: Tab) => void;
 29  }
```

- **20–29줄** 위의 화면이 넘겨주는 것이다. 고치고 있는 전략(`file`), 목록의 줄(`row`), 화면의 너비, 화면이 넓은지, 중간인지, 좁은지(`mode`), 좁은 화면에서 지금 보는 칸(`tab`)과 그것을 바꾸는 함수(`onTab`)다.

#### 코드를 검사하고 돌려 보기 (31–40줄)

```tsx
 31  /** 전략 하나를 고치는 자리: 위에 차트, 아래에 규칙, 오른쪽에 AI 대화 */
 32  export function Workspace({ file, row, width, mode, tab, onTab }: WorkspaceProps) {
 33    const { now: source } = useStore(file.state);
 34    const [symbol, setSymbol] = useChartSymbol();
 35    const compile = useCompile(source, symbol);
 36    const { result, stale } = compile;
 37    const stocks = useStocks(result);
 38    const passes = result?.ok === true && !isBlank(source); // 고쳐서 다시 검사하는 동안에는 앞의 결과다
 39    const run = usePreview(passes && !stale ? source : null, symbol);
 40    const changed = justChanged(useStore(chatOf(file.key)), source);
```

이 열 줄이 이 화면의 뼈대다.

- **32줄** 화면 조각은 이렇게 값을 받는 함수다.
- **33줄** 지금 코드를 꺼낸다. `{ now: source }`는 "`now`라는 값을 `source`라는 이름으로 쓰겠다"는 뜻이다. 코드가 바뀔 때마다 이 화면이 다시 그려진다.
- **34줄** 차트에 띄운 종목과, 그것을 바꾸는 함수다.
- **35–36줄** 코드를 컴파일한다. `result`는 결과이고, `stale`은 "지금 부탁한 것의 답이 아직 오지 않아서, 이 결과는 앞의 것이다"라는 표시다.
- **37줄** 결과에서 코드가 쓰는 종목과 봉의 길이를 뽑는다.
- **38줄** 통과했는지다. 이름만 있는 빈 코드는 통과한 것으로 치지 않는다.
- **39줄** 통과했고 지금 코드의 결과일 때만 그 종목의 마지막 하루에 돌려 본다. `usePreview`가 `api/preview.ts`의 `previewSource`를 부르고, 그 함수가 시세 서버의 `/strategy/run`에 맡긴다. 기준 종목(`leader`)을 쓰는 코드는 여기서 돌리지 못한다. 아니면 `null`을 주어 쉬게 한다.
- **40줄** AI가 방금 바꾼 줄이 있으면 가져온다. 편집기와 카드에 표시한다.

#### 칸의 배치와 가리키는 줄 (42–52줄)

```tsx
 42    const showCharts = useLayout('charts');
 43    const showChat = useLayout('chat');
 44    const chartsH = useLayout('chartsH');
 45    const narrow = mode === 'narrow';
 46    const two = useRoomForTwo(width, mode);
 47
 48    /** 마우스가 가리키는 카드의 줄, 차트 이름표의 줄, 그리고 코드에서 커서가 있는 줄 */
 49    const [card, setCard] = useState<number | null>(null);
 50    const [drawn, setDrawn] = useState<number | null>(null);
 51    const [cursor, setCursor] = useState<number | null>(null);
 52    const editor = useRef<CodeEditorHandle>(null);
```

- **42–44줄** 차트 칸과 대화 칸을 켜 두었는지, 차트 칸의 높이가 몇 %인지다. 이 브라우저에 기억해 둔 값이다.
- **45–46줄** 좁은 화면인지, 차트 두 개를 나란히 놓을 자리가 있는지다.
- **49–51줄** `useState`는 화면이 기억하는 값 하나와 그것을 바꾸는 함수를 준다. 마우스가 올라간 카드의 줄, 차트 이름표의 줄, 커서가 있는 줄이다. 셋을 따로 두어서, 각 칸은 자기가 가리키는 것은 빼고 **다른 칸이** 가리키는 줄을 칠한다. 카드에 마우스를 올리면 코드의 그 줄이 칠해지고, 치우면 다시 커서가 있는 줄로 돌아간다.
- **52줄** 편집기를 바깥에서 움직이기 위한 손잡이다.

#### 코드의 그 줄로 가기, 대화로 보내기 (54–67줄)

```tsx
 54    /** 코드의 그 줄로 간다. 카드만 보고 있었으면 코드를 함께 편다 */
 55    function goTo(line: number) {
 56      flushSync(() => {
 57        onTab('strategy');
 58        if (layout.get().view === 'cards') setLayout({ view: narrow ? 'code' : 'both' });
 59      });
 60      editor.current?.goTo(line);
 61    }
 62    /** 카드 아래에서 고른 문장을 대화로 보낸다 */
 63    function send(text: string) {
 64      onTab('chat');
 65      setLayout({ chat: true });
 66      void ask(file, text, symbol);
 67    }
```

- **55–59줄** 먼저 전략 칸을 열고, 카드만 보고 있었으면 코드도 편다. 좁은 화면이면 카드 대신 코드를 보여 준다. `flushSync`는 "지금 바로 화면에 반영해라"다. 편집기가 화면에 나타나야 커서를 옮길 수 있기 때문이다.
- **60줄** 편집기의 커서를 그 줄로 옮긴다.
- **63–67줄** 카드 아래에서 고른 문장을 대화로 보낸다. 대화 칸을 열고, AI에게 묻는다.

#### 단축키 (69–81줄)

```tsx
 69    useEffect(() => {
 70      function key(e: KeyboardEvent) {
 71        if (e.defaultPrevented || !(e.metaKey || e.ctrlKey) || e.altKey) return;
 72        const letter = e.key.toLowerCase();
 73        if (letter === 's') void file.save();
 74        else if (letter !== 'z' || (e.target as Element).closest('input, textarea, [contenteditable], dialog')) return;
 75        else if (e.shiftKey) file.redo();
 76        else file.undo();
 77        e.preventDefault();
 78      }
 79      window.addEventListener('keydown', key);
 80      return () => window.removeEventListener('keydown', key);
 81    }, [file]);
```

- **69–70줄** 화면에 나타난 뒤에 키보드를 듣기 시작한다.
- **71줄** 다른 곳이 이미 처리한 키이거나, ⌘(윈도는 Ctrl)를 누르지 않았거나, Alt를 함께 눌렀으면 넘어간다.
- **72–73줄** ⌘S면 저장한다.
- **74줄** Z가 아니거나, 글자를 적는 칸 안에서 누른 것이면 건드리지 않는다. 편집기와 입력 칸은 자기 되돌리기가 있다.
- **75–76줄** ⇧⌘Z면 다시 하기, ⌘Z면 되돌리기다.
- **77줄** 브라우저가 원래 하던 일(⌘S를 누르면 뜨는 저장 창)을 막는다.
- **79–81줄** 듣기를 시작하고, 화면이 사라지거나 다른 전략을 열면 그만 듣는다.

#### 그리기: 차트 칸 (83–103줄)

```tsx
 83    return (
 84      <>
 85        <div className={styles.middle} hidden={narrow && tab !== 'strategy'}>
 86          {(showCharts || narrow) && (
 87            <>
 88              <section aria-label="차트" className={styles.panel} style={narrow ? undefined : { flex: `0 0 ${chartsH}%` }}>
 89                <Charts
 90                  {...{ source, compile, stocks, run, two }} small={width < 480} onChartSymbol={setSymbol}
 91                  onLine={goTo} onHoverLine={setDrawn} activeLine={card ?? cursor}
 92                />
 93              </section>
 94              {narrow ? (
 95                <i className={styles.gap} />
 96              ) : (
 97                <Splitter
 98                  label="차트 칸의 높이" axis="y" percent value={chartsH} limits={LIMITS.chartsH}
 99                  onChange={(next) => setLayout({ chartsH: next })} onReset={() => setLayout({ chartsH: INITIAL.chartsH })}
100                />
101              )}
102            </>
103          )}
```

- **83–85줄** 가운데 칸이다. 좁은 화면에서 다른 탭을 보고 있으면 숨긴다.
- **86–88줄** `조건 && 화면`은 "조건이 맞을 때만 그려라"다. 차트 칸의 높이를 정한다.
- **89–93줄** 차트에 코드, 컴파일 결과, 돌려 본 결과를 준다. `{...{ source, compile }}`는 이름이 같은 값을 한꺼번에 넘기는 줄임이다. 차트 이름표에 적힌 줄 번호("22행")를 누르면 `goTo`가 불려 코드의 그 줄로 간다.
- **94–101줄** 좁은 화면이면 빈 틈만, 아니면 끌어서 높이를 바꾸는 막대를 놓는다. 두 번 누르면 처음 높이로 돌아간다.

#### 그리기: 규칙과 대화 (104–117줄)

```tsx
104          <section aria-label="규칙" className={styles.panel}>
105            <Rules
106              {...{ file, row, source, compile, editor, changed }}
107              cardLine={drawn ?? cursor} codeLine={card ?? drawn} onCardLine={setCard} onCodeLine={setCursor}
108              onLine={goTo} onAsk={send}
109            />
110          </section>
111        </div>
112        <Side of="chatW" label="AI 대화" after narrow={narrow} shown={narrow ? tab === 'chat' : showChat}>
113          <Chat {...{ file, symbol, passes }} onLine={goTo} />
114        </Side>
115      </>
116    );
117  }
```

- **104–111줄** 규칙 칸이다. 카드와 코드 편집기가 이 안에 있다. 여러 곳에서 가리키는 줄을 모아 넘긴다. `card ?? drawn`은 "카드가 가리키는 줄이 있으면 그것, 없으면 차트가 가리키는 줄"이다.
- **112–114줄** 오른쪽의 대화 칸이다. 좁은 화면에서는 대화 탭일 때만, 넓은 화면에서는 켜 두었을 때 보인다.

<a id="f11"></a>

### 11. `editor/useCompile.ts`: 입력이 멈추면 코드를 검사하기

**한마디로:** 글자를 칠 때마다 서버에 물으면 요청이 너무 많다. 그래서 **0.25초 동안 더 치지 않으면** 그때 한 번 묻고, 답을 화면에 이어 준다.

**흐름:** 코드가 바뀐다 → 새 부탁(`job`)을 만들고 0.25초 시계를 맞춘다 → 그 사이에 또 치면 시계와 보낸 요청을 버리고 다시 맞춘다 → 시계가 울리면 `compileSource`로 시세 서버에 검사를 맡긴다 → 답이 오면 그 부탁의 결과로 적는다.

**누가 검사하나:** 코드 검사는 시세 서버의 `POST /strategy/check`가 한다(#89). 이 파일은 [`api/compile.ts`](../src/api/compile.ts)의 `compileSource`를 부르고, 그 함수가 [`api/strategyRequests.ts`](../src/api/strategyRequests.ts)의 `checkStrategy`로 코드를 보낸 뒤 답을 편집기가 쓰는 모양(`CompileOut`)으로 바꾼다. 서버의 답에는 통과했는지, 봉의 길이, 틀린 곳만 있다. 종목은 없어서(코드에 종목이 적혀 있지 않다) 화면이 고른 종목을 쓰고, 틀린 부분이 끝나는 자리도 없어서 밑줄은 그 줄 끝까지 긋는다. 조건 카드, 검사 목록, 실행 명령은 서버가 주지 않아 비어 있고, 검사 목록에는 "문법과 단위" 한 줄만 있다. `compileSource`를 부르는 곳은 네 곳이다. 이 파일의 39줄, [파일 14](#f14)의 156줄, `pages/strategies/ActDialog.tsx`, `pages/stock/analysis/make.ts`다.

#### 가져오기와 정해 둔 숫자 (1–13줄)

```ts
  1  import { useCallback, useEffect, useMemo, useState } from 'react';
  2  import { ApiError } from '../api/client';
  3  import { compileSource } from '../api/compile';
  4  import { onReconnect } from '../api/live';
  5  import type { CompileOut } from '../api/types';
  6
  7  /** 마지막으로 글자를 친 뒤 이만큼 기다렸다가 컴파일한다 */
  8  const WAIT_MS = 250;
  9
 10  /** 컴파일 결과와 그 결과를 낸 코드. 카드와 편집기는 이것으로 결과의 위치가 지금 코드에 맞는지 안다. */
 11  export interface Compiled extends CompileOut {
 12    source: string;
 13  }
```

- **1–5줄** React의 훅, 서버 오류의 모양, 코드를 검사해 달라고 보내는 함수, 다시 이어졌을 때의 부탁, 컴파일 결과의 모양이다.
- **8줄** 마지막으로 친 뒤 250밀리초(0.25초)를 기다린다.
- **11–13줄** 컴파일 결과에 "어느 코드의 결과인지"를 더한 모양이다. 오류의 위치는 그 코드에서만 맞기 때문에 함께 갖고 다닌다.

#### 돌려주는 것 (15–24줄)

```ts
 15  export interface CompileState {
 16    /** 새 결과를 기다리는 동안에는 바로 전 결과가 남아 있다 */
 17    result: Compiled | null;
 18    busy: boolean;
 19    /** result 가 지금 코드의 결과가 아닌지 */
 20    stale: boolean;
 21    /** 서버에 부탁하지 못한 까닭. 코드가 틀린 것은 result.diagnostics 에 있다 */
 22    error: string | null;
 23    retry: () => void;
 24  }
```

- **15–17줄** 화면이 받는 것이다. `result`는 마지막 결과다. 새 결과를 기다리는 동안에도 앞의 것을 남겨 두어 화면이 깜빡이지 않는다.
- **18–20줄** 검사하는 중인지(`busy`), 남아 있는 결과가 앞의 것인지(`stale`)다. 코드가 그대로여도 종목을 바꾸거나 "다시 시도"를 누르면 새 답이 올 때까지 `stale`이다.
- **22줄** 서버에서 검사 결과를 받지 못한 까닭이다. 코드가 틀린 것은 여기가 아니라 결과 안의 `diagnostics`에 들어 있다. 둘을 구별해야 "내 코드가 틀렸나, 서버가 죽었나"를 알 수 있다.
- **23줄** 다시 해 보게 하는 함수다.

#### 부탁 하나를 만들기 (26–33줄)

```ts
 26  /** 코드가 바뀔 때마다 시세 서버에 검사를 맡긴다. symbol 은 차트에 띄운 종목이고, 코드는 그 종목에 돌아간다 */
 27  export function useCompile(source: string, symbol?: string): CompileState {
 28    const [attempt, setAttempt] = useState(0);
 29    // 부탁 하나. 답이 왔을 때 이것과 견주어 늦게 온 답인지 안다
 30    const job = useMemo(() => ({ source, symbol, attempt }), [source, symbol, attempt]);
 31    const [done, setDone] = useState<{ job: typeof job; result: Compiled } | null>(null);
 32    const [failed, setFailed] = useState<{ job: typeof job; message: string } | null>(null);
 33    const [opened] = useState(job); // 처음 연 코드는 기다리지 않고 바로 컴파일한다
```

- **27줄** 코드와, 차트에 띄운 종목을 받는다. Alchemy 코드에는 종목이 적혀 있지 않아서, 코드는 이 종목에 돌아가는 것으로 본다.
- **28줄** 몇 번째 시도인지다. 다시 해 보기를 누르면 1이 는다.
- **30줄** 코드, 종목, 시도 번호를 묶어 부탁 하나로 만든다. 셋 가운데 하나라도 바뀔 때만 새 부탁이 된다.
- **31–32줄** 마지막으로 끝난 부탁과 그 결과, 마지막으로 실패한 부탁과 그 까닭이다.
- **33줄** `useState(job)`은 처음 값만 기억한다. 그래서 `opened`는 언제나 "화면을 열 때의 부탁"이다.

#### 기다렸다가 보내기 (35–50줄)

```ts
 35    useEffect(() => {
 36      const control = new AbortController();
 37      const run = async () => {
 38        try {
 39          const out = await compileSource(job.source, job.symbol, control.signal);
 40          if (!control.signal.aborted) setDone({ job, result: { ...out, source: job.source } });
 41        } catch (e) {
 42          if (!control.signal.aborted) setFailed({ job, message: e instanceof ApiError ? e.message : String(e) });
 43        }
 44      };
 45      const timer = setTimeout(run, job === opened ? 0 : WAIT_MS);
 46      return () => {
 47        clearTimeout(timer);
 48        control.abort();
 49      };
 50    }, [job, opened]);
```

- **35–36줄** 부탁이 바뀔 때마다 돈다. 요청을 그만두게 할 끈을 만든다.
- **37–40줄** `compileSource`에 코드, 종목, 그만두게 할 끈을 넘겨 시세 서버에 검사를 맡긴다. `await`는 답이 올 때까지 기다린다는 뜻이다. 그만둔 것이 아니면 결과를 부탁과 함께 적는다.
- **41–43줄** 실패했으면 까닭을 적는다. 우리가 그만둔 것은 실패로 치지 않는다.
- **45줄** 처음 연 코드면 바로, 아니면 0.25초 뒤에 보내도록 시계를 맞춘다.
- **46–50줄** 부탁이 또 바뀌면 먼저 여기가 불린다. 시계를 지우고, 이미 보냈으면 그 요청도 그만둔다. 그래서 치는 동안에는 요청이 나가지 않고, 늦게 온 옛 답이 새 답을 덮지도 않는다.

#### 다시 해 보기와 정리해서 돌려주기 (52–59줄)

```ts
 52    const retry = useCallback(() => setAttempt((n) => n + 1), []);
 53    // 서버와 다시 이어지면 다시 검사한다
 54    useEffect(() => onReconnect(retry), [retry]);
 55
 56    const stale = done?.job !== job;
 57    const error = failed?.job === job ? failed.message : null;
 58    return { result: done?.result ?? null, busy: stale && error === null, stale, error, retry };
 59  }
```

- **52줄** 시도 번호를 1 늘린다. 부탁이 새것이 되어 위의 과정이 다시 돈다.
- **54줄** 서버와 다시 이어졌을 때도 다시 검사한다.
- **56줄** 끝난 부탁이 지금 부탁과 다르면 남아 있는 결과는 옛것이다.
- **57줄** 오류도 지금 부탁의 것일 때만 보여 준다.
- **58줄** 묶어서 돌려준다. "옛 결과이고 오류도 없다"면 아직 기다리는 중이라는 뜻이다.

<a id="f12"></a>

### 12. `pages/strategies/file.ts`: 고치고 있는 코드를 잃어버리지 않게 지키는 곳

**한마디로:** 고치고 있는 전략 하나를 맡는다. 되돌리기, 1초 뒤 자동 저장, 화면을 갑자기 닫았을 때의 초안, 다른 탭에서 같은 전략을 고쳤을 때의 충돌이 모두 여기 있다.

**세 가지 코드를 구별하면 다 읽힌다.**

| 이름 | 뜻 |
|---|---|
| `now` | 지금 화면에 보이는 코드 |
| `saved` | 서버에 저장되어 있다고 아는 코드 |
| `theirs` | 다른 탭이나 다른 브라우저가 저장한 코드. 여기서 고친 것과 부딪쳤을 때만 있다 |

`now`와 `saved`가 다르면 저장할 것이 있는 것이고, `theirs`가 있으면 사용자가 고를 때까지 저장을 멈춘다.

**먼저 볼 것:** `pages/strategies/file.test.ts`에는 어떤 상황에서 어떻게 되는지가 한국어 문장으로 적혀 있다.

#### 가져오기와 상태의 모양 (1–14줄)

```ts
  1  import { ApiError } from '../../api/client';
  2  import type { Strategy } from '../../api/types';
  3  import { createStore, type Store } from '../../state/store';
  4  import { begin, change, redo, undo, type History } from './history';
  5
  6  export interface FileState extends History {
  7    /** 서버에 저장된 것으로 아는 코드. now 와 다르면 아직 저장하지 않은 것이 있다 */
  8    saved: string;
  9    saving: boolean;
 10    /** 마지막 저장이 실패한 까닭 */
 11    error: ApiError | null;
 12    /** 다른 곳에서 저장한 코드. 여기서 고친 것과 부딪쳐서, 고를 때까지 저장을 멈춘다 */
 13    theirs: string | null;
 14  }
```

- **1–3줄** 오류의 모양, 전략의 모양, 값을 담는 상자다.
- **4줄** 되돌리기 기록을 다루는 함수들이다. `history.ts`에 있고, 지난 코드들(`past`), 지금 코드(`now`), 되돌려서 앞에 남은 코드들(`future`)을 담는다.
- **6–14줄** 기록에 네 가지를 더한 모양이다. 저장된 코드, 저장하는 중인지, 마지막 저장이 실패한 까닭, 부딪친 코드다.

#### 초안과 서버의 모양 (16–30줄)

```ts
 16  /** 저장하지 못한 채 화면을 닫아도 남는 것. base 는 고치기 시작한 코드다 */
 17  export interface Draft {
 18    base: string;
 19    source: string;
 20  }
 21  export interface Drafts {
 22    read: (key: string) => Draft | null;
 23    /** null 이면 지운다 */
 24    write: (key: string, draft: Draft | null) => void;
 25  }
 26  export interface Remote {
 27    read: (id: number) => Promise<Strategy>;
 28    /** base 는 고치기 시작한 코드다. 서버의 코드가 그것과 다르면 쓰지 않고 409 로 거절한다 */
 29    write: (id: number, source: string, base: string) => Promise<Strategy>;
 30  }
```

- **17–20줄** 초안이다. 고치기 시작한 코드(`base`)와 고친 코드(`source`)를 함께 남긴다.
- **21–25줄** 초안을 읽고 쓰는 도구의 모양이다. 진짜는 이 브라우저의 저장 공간에 쓰고, 테스트에서는 가짜를 넣는다.
- **26–30줄** 서버에서 읽고 쓰는 도구의 모양이다. 쓸 때 `base`를 함께 보내는 것이 중요하다. 서버의 코드가 `base`와 다르면 그 사이에 누가 고친 것이므로, 서버가 409라는 번호로 거절한다.

#### 이름표와 저장 간격 (32–39줄)

```ts
 32  /**
 33   * 이 브라우저에 초안과 대화를 남기는 이름. 서버의 자료를 지우고 새로 시작하면 번호도 1부터 다시 매겨서, 번호만으로는
 34   * 예전 전략의 것이 새 전략에 나온다. 그래서 만든 때를 더한다.
 35   */
 36  export const keyOf = ({ id, created }: Pick<Strategy, 'id' | 'created'>) => `${id}-${created}`;
 37
 38  /** 마지막으로 고친 뒤 이만큼 지나면 저장한다 */
 39  const AUTOSAVE_MS = 1_000;
```

- **36줄** 초안과 대화를 구별하는 이름이다. 번호만 쓰면 서버의 자료를 지우고 새로 시작했을 때 옛 전략의 초안이 새 전략에 나타날 수 있어서, 만든 때를 붙인다.
- **39줄** 마지막으로 고친 뒤 1초가 지나면 저장한다.

#### 기억하는 것과 받는 것 (41–59줄)

```ts
 41  /**
 42   * 고치고 있는 전략 하나. 화면에서 사라져도 남아 있다가 저장을 마친다.
 43   *
 44   * 고칠 때마다 이 브라우저에 초안을 남기고, 1초 뒤에 서버에 저장한다. 서버의 코드가 고치기 시작한 때와 다르면 서버가
 45   * 거절한다. 다른 탭이나 다른 브라우저가 고친 것이므로 덮어쓰지 않고 theirs 에 두어 사용자에게 묻는다.
 46   */
 47  export class StrategyFile {
 48    readonly id: number;
 49    readonly key: string;
 50    readonly state: Store<FileState>;
 51    private timer: ReturnType<typeof setTimeout> | undefined;
 52    private queue: Promise<unknown> = Promise.resolve();
 53
 54    constructor(
 55      row: Pick<Strategy, 'id' | 'created' | 'source'>,
 56      private readonly remote: Remote,
 57      private readonly drafts: Drafts,
 58      private readonly onSaved: (row: Strategy) => void,
 59    ) {
```

- **47–50줄** 전략의 번호, 이름표, 상태를 담은 상자다.
- **51줄** 자동 저장을 예약해 둔 시계다.
- **52줄** 저장을 한 줄로 세우는 줄이다. `Promise.resolve()`는 "이미 끝난 일"이라서, 첫 저장은 기다리지 않는다.
- **54–59줄** 만들 때 받는 것이다. 서버에서 읽은 줄, 서버 도구, 초안 도구, 저장했을 때 부를 함수다.

#### 처음 열 때 (60–74줄)

```ts
 60      const { source } = row;
 61      this.id = row.id;
 62      this.key = keyOf(row);
 63      const draft = drafts.read(this.key);
 64      const left = draft && draft.source !== source ? draft : null;
 65      this.state = createStore<FileState>({
 66        ...begin(left?.source ?? source),
 67        saved: left?.base ?? source,
 68        saving: false,
 69        error: null,
 70        theirs: left && left.base !== source ? source : null,
 71      });
 72      if (left) this.schedule();
 73      else if (draft) drafts.write(this.key, null); // 저장은 됐는데 초안을 지우기 전에 화면이 닫혔다
 74    }
```

- **60–62줄** 서버의 코드와 번호와 이름표를 적는다.
- **63–64줄** 남아 있는 초안을 읽는다. 초안이 서버의 코드와 같으면 쓸모가 없으므로 없는 것으로 친다.
- **65–69줄** 상태를 만든다. 초안이 있으면 초안을 지금 코드로 연다.
- **70줄** 초안을 쓰기 시작한 코드(`base`)가 지금 서버의 코드와 다르면, 그 사이에 다른 곳에서 고친 것이다. 처음부터 부딪친 상태로 연다.
- **72줄** 초안이 있었으면 저장하도록 예약한다.
- **73줄** 초안이 서버와 같았으면 초안만 지운다.

#### 고치기, 되돌리기 (76–88줄)

```ts
 76    get source() {
 77      return this.state.get().now;
 78    }
 79    get dirty() {
 80      const { now, saved } = this.state.get();
 81      return now !== saved;
 82    }
 83
 84    edit(next: string, typing = false) {
 85      this.step((h) => change(h, next, typing, Date.now()));
 86    }
 87    readonly undo = () => this.step(undo);
 88    readonly redo = () => this.step(redo);
```

- **76–78줄** `file.source`라고 쓰면 지금 코드를 준다.
- **79–82줄** `file.dirty`는 저장하지 않은 것이 있는지다.
- **84–86줄** 코드를 바꾼다. 카드, 편집기, AI가 모두 이 함수를 부른다. `typing`이 참이면 1초 안에 이어 친 글자를 한 단계로 묶어서, 되돌리기가 한 글자씩 되지 않게 한다.
- **87–88줄** 되돌리기와 다시 하기다.

#### 서버에서 다른 코드를 읽었을 때 (90–103줄)

```ts
 90    /** 서버에서 읽은 코드. 다른 곳에서 고쳤으면 받아들이고, 여기서도 고치고 있었으면 묻는다 */
 91    receive(source: string) {
 92      const { now, saved, saving, theirs } = this.state.get();
 93      if (saving) return; // 저장을 마칠 때 스스로 견준다
 94      if (source === saved || source === now) {
 95        if (source !== saved || theirs !== null) this.patch({ saved: source, theirs: null });
 96        if (theirs !== null && this.dirty) this.schedule(); // 부딪치던 것이 없어졌으니 멈췄던 저장을 잇는다
 97      } else if (now === saved) {
 98        this.patch({ ...change(this.state.get(), source, false, 0), saved: source });
 99      } else {
100        this.patch({ theirs: source });
101      }
102      this.keep();
103    }
```

목록을 다시 읽을 때마다 불린다. 네 가지 경우로 나뉜다.

- **91–93줄** 저장하는 중이면 넘어간다. 저장이 끝날 때 스스로 견준다.
- **94–95줄** 서버의 코드가 내가 아는 저장본과 같거나 지금 코드와 같으면 부딪칠 것이 없다. 저장본을 새로 적는다.
- **96줄** 부딪쳤다가 풀린 것이면 멈춰 두었던 저장을 다시 예약한다.
- **97–98줄** 여기서 고친 것이 없으면 서버의 코드를 그대로 받아들인다. 되돌리기로 앞의 코드를 꺼낼 수 있게 기록에도 남긴다.
- **99–101줄** 양쪽에서 다 고쳤으면 `theirs`에 두고 사용자에게 묻는다.
- **102줄** 초안을 지금 상태에 맞춘다.

#### 바로 저장하기, 내 것으로 덮어쓰기 (105–118줄)

```ts
105    /** 지금 코드를 바로 저장한다. 저장하지 못했으면 false */
106    readonly save = (): Promise<boolean> => {
107      clearTimeout(this.timer);
108      const done = this.queue.then(() => this.send());
109      this.queue = done;
110      return done;
111    };
112
113    /** 부딪쳤을 때 여기 것으로 덮어쓴다 */
114    keepMine(): Promise<boolean> {
115      const { theirs } = this.state.get();
116      if (theirs !== null) this.patch({ saved: theirs, theirs: null });
117      return this.save();
118    }
```

- **106–107줄** 예약해 둔 자동 저장을 지우고 지금 저장한다.
- **108–110줄** 앞의 저장이 끝난 다음에 보내도록 줄을 세운다. 저장 두 개가 엇갈려 옛 코드가 나중에 저장되는 일을 막는다.
- **114–118줄** 부딪쳤을 때 "이 화면의 코드로 저장"을 누른 경우다. 저쪽 코드를 저장본으로 인정한 다음 덮어쓴다. 그래야 서버가 거절하지 않는다.

#### 저쪽 것을 열기, 닫기 (120–131줄)

```ts
120    /** 부딪쳤을 때 저쪽 것을 연다. 여기서 고친 것은 되돌리기로 다시 꺼낼 수 있다 */
121    takeTheirs() {
122      const { theirs } = this.state.get();
123      if (theirs === null) return;
124      this.patch({ ...change(this.state.get(), theirs, false, 0), saved: theirs, theirs: null, error: null });
125      this.keep();
126    }
127
128    /** 더 저장하지 않는다. 지운 전략을 되살리지 않게 한다 */
129    close() {
130      clearTimeout(this.timer);
131    }
```

- **121–123줄** 부딪친 것이 없으면 할 일이 없다.
- **124–126줄** 저쪽 코드를 지금 코드로 연다. 내가 고친 것은 되돌리기로 다시 꺼낼 수 있다.
- **129–131줄** 지운 전략이면 예약해 둔 저장을 없앤다. 그러지 않으면 지운 전략에 저장하려고 한다.

#### 안에서 쓰는 작은 함수들 (133–154줄)

```ts
133    private step(f: (h: History) => History) {
134      const before = this.state.get();
135      const after = f(before);
136      if (after === before) return;
137      this.patch(after);
138      this.keep();
139      if (this.dirty) this.schedule();
140    }
141
142    private patch(next: Partial<FileState>) {
143      this.state.set((prev) => ({ ...prev, ...next }));
144    }
145
146    private keep() {
147      const { now, saved } = this.state.get();
148      this.drafts.write(this.key, now === saved ? null : { base: saved, source: now });
149    }
150
151    private schedule() {
152      clearTimeout(this.timer);
153      this.timer = setTimeout(() => void this.save(), AUTOSAVE_MS);
154    }
```

- **133–140줄** 고치기, 되돌리기, 다시 하기가 모두 지나는 길이다. 달라진 것이 없으면 끝내고, 있으면 상태를 바꾸고, 초안을 남기고, 저장을 예약한다.
- **142–144줄** 상태의 일부만 바꾼다. 앞의 것을 펼치고 바꿀 것을 덮는다.
- **146–149줄** 저장본과 같으면 초안을 지우고, 다르면 초안을 남긴다.
- **151–154줄** 앞의 예약을 지우고 1초 뒤로 다시 예약한다. 계속 고치는 동안에는 저장이 미뤄지고, 손을 멈추면 저장된다.

#### 서버에 보내기 (156–171줄)

```ts
156    private async send(): Promise<boolean> {
157      const { now, saved, theirs } = this.state.get();
158      if (theirs !== null) return false;
159      if (now === saved) return true;
160      this.patch({ saving: true, error: null });
161      let row: Strategy;
162      try {
163        row = await this.remote.write(this.id, now, saved);
164      } catch (e) {
165        return this.refused(e instanceof ApiError ? e : new ApiError(String(e), 0));
166      }
167      this.patch({ saving: false, saved: now });
168      this.keep(); // 저장하는 동안 더 고쳤으면 초안이 남고, 그때 맞춰 둔 때에 다시 저장한다
169      this.onSaved(row);
170      return true;
171    }
```

- **156–159줄** 부딪친 채면 보내지 않고, 고친 것이 없으면 이미 저장된 것으로 본다.
- **160–161줄** 저장 중이라고 적고 앞의 오류를 지운다.
- **162–163줄** 지금 코드와, 고치기 시작한 코드(`saved`)를 함께 보낸다.
- **164–166줄** 실패하면 아래의 `refused`가 처리한다.
- **167줄** 보낸 코드를 저장본으로 적는다. 이 줄의 `now`는 157줄에서 꺼내 둔 것, 곧 보낸 코드다. 보내는 동안 더 고쳤으면 화면의 코드는 이것과 달라서 다시 저장할 것이 남는다.
- **168–170줄** 초안을 정리하고, 목록에 새 줄을 알리고, 성공했다고 답한다.

#### 저장이 거절당했을 때 (173–192줄)

```ts
173    /** 저장하지 못했다. 다른 곳에서 고쳐서 거절당했으면 그 코드를 읽어 와서 묻는다 */
174    private async refused(error: ApiError): Promise<boolean> {
175      if (error.status !== 409) {
176        this.patch({ saving: false, error });
177        return false;
178      }
179      let there: Strategy;
180      try {
181        there = await this.remote.read(this.id);
182      } catch (e) {
183        this.patch({ saving: false, error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
184        return false;
185      }
186      this.patch({ saving: false });
187      this.receive(there.source);
188      const { theirs } = this.state.get();
189      if (theirs === null && this.dirty) this.schedule(); // 그사이 본래대로 돌아와 있었다
190      return theirs === null && !this.dirty;
191    }
192  }
```

- **174–178줄** 409가 아닌 실패(서버가 꺼짐 등)면 까닭만 적는다. 고친 코드는 화면과 초안에 그대로 있다.
- **179–185줄** 409면 다른 곳에서 고친 것이다. 서버의 코드를 읽어 온다. 그것도 실패하면 까닭을 적는다.
- **186–187줄** 읽어 온 코드를 `receive`에 넣어 견준다. 정말 부딪쳤으면 `theirs`가 생기고, 화면이 사용자에게 묻는다.
- **188–190줄** 그 사이에 본래 코드로 돌아와 있었으면 다시 저장하도록 예약한다. 돌려주는 값은 "모두 저장되어 있는지"다.

<a id="f13"></a>

### 13. `editor/CodeEditor.tsx`: 코드를 치는 칸

**한마디로:** 줄 번호, 색, 되돌리기, 자동 완성이 되는 편집기를 직접 만들지 않고, CodeMirror라는 도구를 우리 화면에 끼운다. 이 파일은 그 이음매다.

**이음매에서 어려운 점은 하나다.** 글자가 양쪽으로 오간다. 사람이 치면 편집기가 밖에 알리고, AI나 카드가 바꾸면 밖에서 편집기에 넣는다. 그런데 내가 알린 글자가 밖을 한 바퀴 돌아 다시 들어온다. 그것을 "밖에서 바뀐 것"으로 잘못 알고 넣으면, 그 사이에 친 글자가 지워진다. 알린 글자를 적어 두는 124줄과, 돌아온 글자면 넣지 않는 146–148줄이 이 문제를 막는다. 122줄은 반대쪽을 맡아, 밖에서 넣은 글자를 밖에 다시 알리지 않게 한다.

#### 가져오기 (1–20줄)

```tsx
  1  import { acceptCompletion, closeBrackets, closeBracketsKeymap, completionKeymap } from '@codemirror/autocomplete';
  2  import { defaultKeymap, history, historyKeymap, indentWithTab, isolateHistory } from '@codemirror/commands';
  3  import { bracketMatching, indentOnInput, indentUnit, syntaxHighlighting } from '@codemirror/language';
  4  import { lintKeymap, setDiagnostics } from '@codemirror/lint';
  5  import { search, searchKeymap } from '@codemirror/search';
  6  import { Annotation, Compartment, EditorState } from '@codemirror/state';
  7  import {
  8    EditorView, highlightActiveLine, highlightActiveLineGutter, keymap, lineNumbers, placeholder,
  9  } from '@codemirror/view';
 10  import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from 'react';
 11  import type { CompileOut } from '../api/types';
 12  import styles from './CodeEditor.module.css';
 13  import { colors } from './dom';
 14  import { WORDS } from './words';
 15  import { diff } from './edits';
 16  import { wordHelp } from './help';
 17  import { alchemy } from './language';
 18  import { underlines } from './lint';
 19  import { lineMarks, setChanged, setPointed } from './marks';
 20  import type { Compiled } from './useCompile';
```

- **1–9줄** CodeMirror의 부품이다. 자동 완성, 되돌리기, 괄호 짝, 밑줄, 찾기, 줄 번호가 부품으로 나뉘어 있어서 필요한 것만 끼운다.
- **10–12줄** React의 훅, 컴파일 결과의 모양, 꾸밈이다.
- **13–20줄** 우리가 만든 부품이다. 색, 낱말 사전(`WORDS`), 두 코드의 차이 찾기(`diff`), 낱말 도움말, Alchemy 문법, 오류 밑줄, 줄 표시다. 낱말 사전은 서버에서 읽지 않는다. `editor/words.ts`에 `guard`, `on`, `close`, `buy` 같은 Alchemy의 낱말과 그 설명이 적혀 있다.

#### 밖에서 쓰는 모양 (22–41줄)

```tsx
 22  export interface CodeEditorHandle {
 23    /** 그 줄로 커서를 옮기고 바로 고칠 수 있게 한다 */
 24    goTo: (line: number) => void;
 25  }
 26
 27  export interface CodeEditorProps {
 28    source: string;
 29    onChange?: (source: string) => void;
 30    /** 밑줄로 보여 줄 오류와 경고 */
 31    result?: (CompileOut & Partial<Compiled>) | null;
 32    /** 대화로 바뀐 줄 번호. 새 배열을 주면 다시 표시하고, 고치기 시작하면 옅어진다 */
 33    changedLines?: readonly number[];
 34    /** 밖에서 가리키는 줄. 칠하고 보이게만 하고 커서는 옮기지 않는다 */
 35    cursorLine?: number | null;
 36    /** 커서가 놓인 줄이 바뀔 때. 편집기를 떠나면 null */
 37    onCursorLine?: (line: number | null) => void;
 38    onSave?: () => void;
 39    readOnly?: boolean;
 40    ref?: Ref<CodeEditorHandle>;
 41  }
```

- **22–25줄** 손잡이다. 밖에서 "그 줄로 가라"고 시킬 수 있다.
- **27–31줄** 코드, 코드가 바뀌면 부를 함수, 밑줄을 그을 컴파일 결과다.
- **33–35줄** 대화로 바뀐 줄과, 밖에서 가리키는 줄이다.
- **37–40줄** 커서의 줄이 바뀌거나 저장을 누르면 부를 함수, 읽기만 하는지, 손잡이를 걸 자리다.

#### 미리 만들어 둔 것 (43–50줄)

```tsx
 43  const HOW_TO_LEAVE = 'Tab 키는 들여쓰기예요. 밖으로 나가려면 Esc를 누르고 Tab을 누르세요.';
 44  /** 읽기만 할 때는 Tab 이 들여쓰기가 아니라 다음 칸으로 간다 */
 45  const access = (readOnly: boolean) => [
 46    EditorState.readOnly.of(readOnly),
 47    EditorView.contentAttributes.of({ 'aria-label': readOnly ? '전략 코드' : `전략 코드. ${HOW_TO_LEAVE}` }),
 48  ];
 49  /** 밖에서 바꿔 넣은 글자. 다시 밖으로 알리지 않는다 */
 50  const fromOutside = Annotation.define<boolean>();
```

- **43줄** Tab 키가 들여쓰기로 쓰인다는 안내다. 화면 읽기 프로그램이 읽는다.
- **45–48줄** 읽기만 할지 정하고, 편집기의 이름을 붙인다.
- **50줄** "밖에서 넣은 글자"라고 붙이는 딱지다.

#### 한국어로 바꾸기 (52–59줄)

```tsx
 52  /** 검색 창처럼 CodeMirror 가 그리는 부분의 글자 */
 53  const korean = EditorState.phrases.of({
 54    Find: '찾기', Replace: '바꾸기', next: '다음', previous: '이전', all: '모두', close: '닫기',
 55    'match case': '대소문자 구분', regexp: '정규식', 'by word': '낱말 단위', replace: '바꾸기', 'replace all': '모두 바꾸기',
 56    'current match': '지금 찾은 곳', 'on line': '줄', 'replaced match on line $': '$번째 줄을 바꿨어요',
 57    'replaced $ matches': '$곳을 바꿨어요', 'Go to line': '줄 번호로 가기', go: '가기',
 58    Completions: '이어 쓸 낱말', Diagnostics: '오류와 경고', 'No diagnostics': '오류가 없어요',
 59  });
```

- **53–59줄** 찾기 창처럼 CodeMirror가 스스로 그리는 부분의 영어를 한국어로 바꾼다. 왼쪽이 원래 글자, 오른쪽이 보여 줄 글자다.

#### 편집기를 만들기 전의 준비 (61–80줄)

```tsx
 61  /**
 62   * Alchemy 코드 편집기. 글자의 주인은 밖의 source 이고, 카드나 AI 가 고친 것도 되돌리기 기록에 남는다.
 63   * 다른 전략을 열 때는 key 를 바꿔 새로 만든다. 그래야 되돌리기로 앞 전략의 코드가 돌아오지 않는다.
 64   */
 65  export function CodeEditor({
 66    source, onChange, result, changedLines, cursorLine, onCursorLine, onSave, readOnly = false, ref,
 67  }: CodeEditorProps) {
 68    const holder = useRef<HTMLDivElement>(null);
 69    const [view, setView] = useState<EditorView | null>(null);
 70    const [slots] = useState(() => ({ help: new Compartment(), access: new Compartment() }));
 71    const words = WORDS;
 72
 73    // 편집기는 한 번만 만들고, 부를 함수는 그때그때 최신 것을 쓴다
 74    const latest = useRef({ onChange, onCursorLine, onSave });
 75    useLayoutEffect(() => {
 76      latest.current = { onChange, onCursorLine, onSave };
 77    });
 78    /** 밖으로 알렸지만 아직 source 로 돌아오지 않은 글자들 */
 79    const sent = useRef<string[]>([]);
 80    const cursorAt = useRef<number | null>(null);
```

- **65–67줄** 받은 값을 꺼낸다. `readOnly = false`는 주지 않았을 때 쓸 값이다.
- **68–69줄** 편집기를 넣을 빈 상자와, 만들어진 편집기다.
- **70줄** 나중에 갈아 끼울 자리 두 개다. 도움말은 편집기를 만든 뒤에 낱말 사전으로 끼우고, 읽기 전용은 도중에 바뀔 수 있다.
- **71줄** `editor/words.ts`에 적어 둔 Alchemy의 낱말 사전이다. 자동 완성과 설명에 쓴다. 서버에 묻지 않으므로 처음부터 들어 있다.
- **74–77줄** 부를 함수들을 주머니에 넣고 늘 최신으로 바꿔 둔다. 화면을 다시 그려도 편집기는 새로 만들지 않으므로, 그냥 두면 편집기가 처음 받은 옛 함수를 계속 부르기 때문이다.
- **79줄** 밖에 알렸지만 아직 되돌아오지 않은 글자들이다.
- **80줄** 마지막으로 알린 커서의 줄이다.

#### 편집기 만들기: 끼울 부품 (82–103줄)

```tsx
 82    useLayoutEffect(() => {
 83      const editor = new EditorView({
 84        parent: holder.current!,
 85        state: EditorState.create({
 86          doc: source,
 87          extensions: [
 88            lineMarks,
 89            lineNumbers(),
 90            highlightActiveLineGutter(),
 91            highlightActiveLine(),
 92            history(),
 93            alchemy,
 94            syntaxHighlighting(colors),
 95            indentUnit.of('    '),
 96            indentOnInput(),
 97            bracketMatching(),
 98            closeBrackets(),
 99            search({ top: true }),
100            korean,
101            placeholder('코드를 직접 쓰거나, 말로 부탁해 보세요.'),
102            slots.help.of([]),
103            slots.access.of(access(readOnly)),
```

- **82–86줄** 화면에 나타날 때 만든다. 실행 상황을 보고 돌아오면 다시 나타나는 것이므로 그때도 새로 만든다. 상자 안에 놓고, 받은 코드로 시작한다.
- **87–93줄** 줄 표시, 줄 번호, 지금 줄 강조, 되돌리기, Alchemy 문법이다.
- **94–98줄** 낱말의 색, 들여쓰기(빈칸 네 개), 괄호 짝을 끼운다.
- **99–101줄** 찾기 창, 한국어, 비어 있을 때 보이는 안내다.
- **102–103줄** 갈아 끼울 자리 두 개를 놓는다. 도움말은 아직 비어 있다.

#### 편집기 만들기: 키 (104–120줄)

```tsx
104            keymap.of([
105              {
106                key: 'Mod-s',
107                run: () => {
108                  latest.current.onSave?.();
109                  return latest.current.onSave !== undefined;
110                },
111              },
112              { key: 'Tab', run: acceptCompletion },
113              ...closeBracketsKeymap,
114              ...completionKeymap,
115              ...searchKeymap,
116              ...lintKeymap,
117              ...historyKeymap,
118              ...defaultKeymap,
119              indentWithTab,
120            ]),
```

- **104–111줄** 이 편집기에서만 쓰는 단축키다. ⌘S(윈도는 Ctrl+S)를 누르면 저장한다. `run`이 참을 돌려주면 "내가 처리했으니 다른 곳은 하지 마라"는 뜻이다.
- **112줄** 자동 완성 목록이 떠 있을 때 Tab을 누르면 고른 낱말을 넣는다.
- **113–119줄** 도구마다 정해진 키를 모두 펼쳐 넣는다. 앞에 있는 것이 먼저 처리한다. 맨 끝의 `indentWithTab`은 Tab으로 들여쓰기다.

#### 편집기 만들기: 바뀌면 알리기 (121–139줄)

```tsx
121            EditorView.updateListener.of((update) => {
122              if (update.docChanged && !update.transactions.every((tr) => tr.annotation(fromOutside))) {
123                const text = update.state.doc.toString();
124                sent.current.push(text);
125                latest.current.onChange?.(text);
126              }
127              const line = update.view.hasFocus ? update.state.doc.lineAt(update.state.selection.main.head).number : null;
128              if (line !== cursorAt.current) {
129                cursorAt.current = line;
130                latest.current.onCursorLine?.(line);
131              }
132            }),
133          ],
134        }),
135      });
136      setView(editor);
137      return () => editor.destroy();
138      // source 와 readOnly 는 처음 값만 쓰고, 그 뒤에 바뀐 것은 아래에서 넣는다
139    }, [slots]);
```

- **121–122줄** 편집기에서 무엇이든 바뀌면 불린다. 글자가 바뀌었고, 그것이 **밖에서 넣은 것이 아닐 때만** 밖에 알린다. 밖에서 온 글자는 밖이 이미 알고 있어서 다시 알릴 것이 없다.
- **123–125줄** 전체 글자를 꺼내, 알린 목록(`sent`)에 적고, `onChange`로 알린다.
- **127–131줄** 커서가 있는 줄이 달라졌으면 알린다. 편집기를 떠나면 `null`이다.
- **136–139줄** 만든 편집기를 적어 두고, 화면이 사라질 때 없앤다.

#### 밖에서 바뀐 코드 넣기 (141–157줄)

```tsx
141    useEffect(() => {
142      if (!view) return;
143      // CodeMirror 는 줄바꿈을 \n 하나로만 센다. 다른 줄바꿈이 섞여 있으면 모두가 같은 글자를 보게 먼저 고친다
144      const text = source.replace(/\r\n?/g, '\n');
145      const now = view.state.doc.toString();
146      const echo = sent.current.indexOf(source);
147      if (text === now) sent.current = [];
148      else if (echo >= 0) sent.current.splice(0, echo + 1); // 내가 알린 글자가 늦게 돌아왔을 뿐이다. 그 사이에 친 글자를 지우지 않는다
149      else {
150        view.dispatch({
151          changes: diff(now, text).map(({ start, end, text: insert }) => ({ from: start, to: end, insert })),
152          annotations: [fromOutside.of(true), isolateHistory.of('full')],
153        });
154        sent.current = [];
155      }
156      if (text !== source) latest.current.onChange?.(text);
157    }, [view, source]);
```

- **141–142줄** `source`가 바뀔 때마다 돈다.
- **144–145줄** 윈도의 줄바꿈을 하나로 맞추고, 지금 편집기의 글자를 꺼낸다.
- **146줄** 들어온 코드가 내가 알린 글자 가운데 있는지 찾는다. 없으면 -1이다.
- **147줄** 이미 같으면 넣을 것이 없다. 알린 글자를 적어 둔 목록만 비운다.
- **148줄** 내가 알린 글자가 늦게 돌아온 것이면 넣지 않는다. 그 사이에 친 글자를 지키는 줄이다.
- **149–155줄** 정말 밖에서 바뀐 것이면 달라진 부분만 찾아 넣는다. `view.dispatch({…})`는 편집기에 "이렇게 바꿔라"라고 시키는 말이다. 아래의 밑줄, 줄 표시, 커서 옮기기도 모두 이것으로 시킨다. 통째로 갈지 않으므로 커서가 제자리에 있다. 딱지를 붙여 다시 알리지 않게 하고, 되돌리기에서 한 단계로 남긴다.
- **156–157줄** 줄바꿈을 고쳤으면 밖에도 알려 모두가 같은 글자를 보게 한다.

#### 밑줄과 줄 표시 (159–170줄)

```tsx
159    useEffect(() => {
160      if (!view || !result) return;
161      // 지금 글자의 결과가 아니면 밑줄이 엉뚱한 곳에 그어진다. 곧 새 결과가 온다
162      if (result.source !== undefined && result.source !== view.state.doc.toString()) return;
163      view.dispatch(setDiagnostics(view.state, underlines(result, view.state)));
164    }, [view, result]);
165
166    useEffect(() => view?.dispatch({ effects: setChanged.of(changedLines ?? []) }), [view, changedLines]);
167    useEffect(() => view?.dispatch({ effects: slots.access.reconfigure(access(readOnly)) }), [view, slots, readOnly]);
168    useEffect(() => {
169      if (words) view?.dispatch({ effects: slots.help.reconfigure(wordHelp(words)) });
170    }, [view, slots, words]);
```

- **159–162줄** 컴파일 결과가 오면 돈다. 지금 글자의 결과가 아니면 밑줄이 엉뚱한 곳에 그어지므로 넘어간다.
- **163–164줄** 오류와 경고를 밑줄로 바꿔 긋는다. 고치는 방법이 함께 온 오류에는 누르면 고쳐 주는 단추도 붙는다. 단추의 이름은 컴파일러가 정해 준다.
- **166줄** 대화로 바뀐 줄을 칠한다.
- **167줄** 읽기 전용이 바뀌면 그 자리를 갈아 끼운다.
- **168–170줄** 편집기가 만들어지면 낱말 사전으로 도움말을 끼운다.

#### 밖에서 가리킨 줄, 손잡이 (172–190줄)

```tsx
172    useEffect(() => {
173      if (!view) return;
174      view.dispatch({ effects: setPointed.of(cursorLine ?? null) });
175      if (cursorLine) reveal(view, cursorLine);
176    }, [view, cursorLine]);
177
178    useImperativeHandle(
179      ref,
180      () => ({
181        goTo(line) {
182          if (!view) return;
183          const { from, text } = view.state.doc.line(Math.min(Math.max(1, line), view.state.doc.lines));
184          const at = from + (text.length - text.trimStart().length);
185          view.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: 'center' }) });
186          view.focus();
187        },
188      }),
189      [view],
190    );
```

- **172–176줄** 카드에 마우스를 올리면 그 줄을 칠하고, 보이지 않으면 보이게 한다. 커서는 옮기지 않는다.
- **178–182줄** 밖에서 쓸 손잡이를 만든다.
- **183–184줄** 줄 번호를 첫 줄과 마지막 줄 사이로 맞추고, 줄 앞의 빈칸을 건너뛴 자리를 구한다.
- **185–190줄** 커서를 그 자리로 옮기고, 화면 가운데에 오게 하고, 바로 칠 수 있게 한다.

#### 그리기, 보이게 하기 (192–208줄)

```tsx
192    return <div ref={holder} className={styles.editor} data-readonly={readOnly || undefined} />;
193  }
194
195  /** 줄이 안 보일 때만 편집기 안에서 스크롤한다. 카드에 마우스를 올렸다고 화면 전체가 움직이면 안 된다 */
196  function reveal(view: EditorView, line: number) {
197    if (line > view.state.doc.lines) return;
198    view.requestMeasure({
199      read: () => {
200        const block = view.lineBlockAt(view.state.doc.line(line).from);
201        const { scrollTop, clientHeight } = view.scrollDOM;
202        return block.top < scrollTop || block.bottom > scrollTop + clientHeight ? block.top - clientHeight / 2 : null;
203      },
204      write: (to) => {
205        if (to !== null) view.scrollDOM.scrollTop = to;
206      },
207    });
208  }
```

- **192–193줄** React가 그리는 것은 빈 상자 하나뿐이다. 그 안은 CodeMirror가 그린다.
- **196–197줄** 줄을 보이게 하는 함수다. 없는 줄이면 그만둔다.
- **198–203줄** 브라우저가 크기를 잴 때에 맞춰, 그 줄이 보이는지 잰다. 보이지 않으면 가운데에 오게 할 위치를 돌려준다.
- **204–208줄** 위치가 있으면 편집기 안에서만 옮긴다. 화면 전체는 움직이지 않는다.

<a id="f14"></a>

### 14. `pages/strategies/talk.ts`: AI에게 묻고, 받은 코드를 넣을지 정하기

**한마디로:** 사용자의 말을 서버에 보내고, AI가 준 코드를 **컴파일해 본 뒤에** 넣을지 정한다. AI가 "됐다"고 말해도 믿지 않고, 컴파일러의 결과만 믿는다.

**흐름** (`ask`, 144줄)**:**

1. 사용자의 말을 대화에 먼저 넣는다.
2. AI에게 묻는 것과, 지금 코드를 컴파일하는 것을 동시에 부탁한다.
3. AI가 준 코드의 컴파일 결과를 보고 판단한다(`judge`, 46줄).
4. 통과했고 그 사이에 코드가 바뀌지 않았으면 코드에 넣는다.
5. 답을 대화에 넣는다.

**팀 API를 붙일 때:** AI 팀이 줄 답의 모양은 `AiStrategyReply`다. 답의 글(`reply`), 고친 코드(`source`), 바뀐 줄(`changed`), 되묻는 질문(`questions`), 옮기지 못한 부분(`unsupported`), 누가 답했는지(`provider`)를 쓴다. 컴파일 결과(`compile`)는 함께 오면 그것을 쓰고, `null`이면 화면이 따로 부탁한다.

#### 가져오기 (1–6줄)

```ts
  1  import { api } from '../../api/client';
  2  import { compileSource } from '../../api/compile';
  3  import type { AiStrategyReply, AiStrategyRequest, ChatTurn, CompileOut } from '../../api/types';
  4  import { newCards } from '../../editor/cards';
  5  import { createSavedStore, createStore, useStore, type Store } from '../../state/store';
  6  import type { StrategyFile } from './file';
```

- **1–6줄** 요청 보내기, 코드를 검사해 달라고 보내는 함수(`api/compile.ts`), 주고받는 것의 모양, 달라진 카드를 찾는 함수, 값을 담는 상자, 고치고 있는 전략([파일 12](#f12))이다.

#### AI가 바꾼 것 (8–23줄)

```ts
  8  /** AI 가 준 코드로 바뀐 것 */
  9  export interface Change {
 10    /** 넣기 바로 전의 코드. 되돌리기에 쓴다 */
 11    before: string;
 12    after: string;
 13    /** 새로 생기거나 바뀐 줄 번호. after 를 기준으로 센다 */
 14    lines: number[];
 15    /** 새로 생기거나 달라진 조건 카드. newCards 의 결과다 */
 16    cards: string[];
 17    /** applied 코드에 넣었다. broken 오류가 있어서 넣지 않았다. late 답을 기다리는 동안 코드가 바뀌어서 넣지 않았다 */
 18    state: 'applied' | 'broken' | 'late';
 19    /** 손절이 빠져서 아직 돌릴 수 없는 초안 */
 20    draft: boolean;
 21    /** 넣지 못하게 막은 오류 */
 22    errors: { line: number; message: string }[];
 23  }
```

- **9–12줄** 넣기 전의 코드와 넣은 뒤의 코드다. 앞의 것은 되돌리는 데 쓴다.
- **14–16줄** 바뀐 줄의 번호와, 달라진 조건 카드다.
- **18줄** 셋 가운데 하나다. 넣었다(`applied`), 오류가 있어서 안 넣었다(`broken`), 기다리는 동안 코드가 바뀌어서 안 넣었다(`late`).
- **20–22줄** 손절이 빠진 초안인지와, 막은 오류의 목록이다.

#### 대화 한 마디 (25–37줄)

```ts
 25  export interface Question {
 26    role: 'user';
 27    text: string;
 28    /** 답을 받지 못한 까닭. 사용자가 그만 기다렸으면 null */
 29    failed?: string | null;
 30    change?: undefined;
 31  }
 32  export interface Answer extends Pick<AiStrategyReply, 'questions' | 'unsupported' | 'provider'> {
 33    role: 'assistant';
 34    text: string;
 35    change: Change | null;
 36  }
 37  export type Message = Question | Answer;
```

- **25–31줄** 사용자의 말이다. `failed`는 답을 받지 못한 까닭이고, 사용자가 스스로 그만 기다렸으면 `null`이다.
- **32–36줄** AI의 답이다. `Pick<…>`은 서버가 준 답의 모양에서 뒤에 적은 이름만 골라 온다는 뜻이다. 되묻는 질문, 옮기지 못한 부분, 누가 답했는지에 더해, 글과 바꾼 코드가 들어 있다.
- **37줄** 대화 한 마디는 둘 가운데 하나다.

#### judge: 넣을지 정하기 (39–59줄)

```ts
 39  // ---- 판단 --------------------------------------------------------------------
 40
 41  /**
 42   * AI 가 준 코드를 어떻게 할지. asked 는 물어볼 때의 코드, now 는 답이 온 때의 코드다.
 43   * was 는 물어볼 때의 코드를, compiled 는 AI 가 준 코드를 컴파일한 결과다.
 44   * 컴파일되지 않는 코드는 넣지 않는다. 다만 손절이 빠진 것은 대화로 채워 가는 중이므로 넣고, 편집기가 알린다.
 45   */
 46  export function judge(
 47    reply: Pick<AiStrategyReply, 'source' | 'changed'>, was: CompileOut, compiled: CompileOut | null,
 48    asked: string, now: string,
 49  ): Change | null {
 50    const { source } = reply;
 51    if (source === null || compiled === null || source === asked) return null;
 52    const wrong = compiled.diagnostics.filter((d) => d.severity === 'error');
 53    const errors = wrong.filter((d) => d.code !== 'E_STOP_LOSS').map((d) => ({ line: d.span.line, message: d.message }));
 54    const state = errors.length ? 'broken' : now === asked ? 'applied' : 'late';
 55    return {
 56      before: now, after: source, lines: reply.changed, cards: newCards(was, compiled),
 57      state, draft: wrong.length > errors.length, errors,
 58    };
 59  }
```

- **46–49줄** AI의 답, 물어볼 때 코드의 컴파일 결과, AI가 준 코드의 컴파일 결과, 물어볼 때의 코드, 답이 온 때의 코드를 받는다.
- **50–51줄** AI가 코드를 주지 않았거나 물어볼 때와 같은 코드면 바뀐 것이 없다.
- **52줄** 컴파일 결과에서 경고는 빼고 오류만 고른다.
- **53줄** 그 가운데 "손절이 없다"는 오류는 막지 않는다. 대화로 하나씩 채워 가는 중일 수 있기 때문이다. 남은 오류는 줄 번호와 문장만 남긴다.
- **54줄** 오류가 남았으면 `broken`, 그동안 코드가 그대로면 `applied`, 바뀌었으면 `late`다. `가 ? 나 : 다 ? 라 : 마`는 물음을 이어 붙인 것이다.
- **55–58줄** 묶어서 돌려준다. `draft`는 "빼 준 손절 오류가 있었다"는 뜻이다.

#### 함께 보낼 앞의 대화 (61–68줄)

```ts
 61  /** 앞의 대화를 이만큼만 함께 보낸다 */
 62  const TURNS = 12;
 63  /** 함께 보낼 앞의 대화. 답을 받지 못한 말은 뺀다 */
 64  export function turnsOf(messages: readonly Message[]): ChatTurn[] {
 65    const answered = messages.filter((m, i) => m.role === 'assistant' || messages[i + 1]?.role === 'assistant');
 66    const turns = answered.slice(-TURNS).map(({ role, text }) => ({ role, text }));
 67    return turns[0]?.role === 'assistant' ? turns.slice(1) : turns; // 물음 없이 답으로 시작하지 않는다
 68  }
```

- **62줄** 앞의 대화는 12마디까지만 함께 보낸다.
- **64–65줄** 답을 받지 못한 말은 뺀다. 사용자의 말은 바로 뒤에 답이 있을 때만 남는다.
- **66줄** 뒤에서 12개를 고르고, 누가 한 말인지와 글만 남긴다.
- **67줄** 잘린 자리가 답으로 시작하면 그 답을 뺀다.

#### 아직 답하지 않은 질문 (70–83줄)

```ts
 70  /** 이 말이 되물은 것 */
 71  const questionsIn = (message: Message | undefined) => (message?.role === 'assistant' ? message.questions : []);
 72
 73  /**
 74   * 새 답과 함께 보일 물음. 서버는 정할 것을 한꺼번에 묻고 같은 것을 다시 묻지 않는다. 보기를 골라 하나를 답했으면
 75   * 나머지를 이어서 보인다. before 는 앞의 답, text 는 사용자가 한 말, asked 는 새 답이 물은 것이다.
 76   */
 77  export function stillAsked(before: Message | undefined, text: string, asked: Answer['questions']): Answer['questions'] {
 78    const all = questionsIn(before);
 79    const picked = all.find((q) => q.options.some((o) => o.message === text));
 80    if (!picked) return asked;
 81    const known = (q: Answer['questions'][number]) => asked.some((a) => a.id === q.id || a.text === q.text);
 82    return [...asked, ...all.filter((q) => q !== picked && !known(q))];
 83  }
```

- **71줄** 그 답이 되물은 질문을 꺼낸다. 답이 아니면 빈 목록이다.
- **77–79줄** 앞의 답이 물은 것 가운데, 사용자가 보기를 골라 답한 질문을 찾는다.
- **80줄** 보기를 고른 것이 아니라 자유롭게 말했으면 새 답의 질문만 보인다.
- **81–82줄** 보기를 골랐으면, 새 질문 뒤에 아직 답하지 않은 앞의 질문을 이어 붙인다. 이미 다시 물은 것은 뺀다.

#### 방금 바뀐 것, 다시 부탁하는 말 (85–95줄)

```ts
 85  /** 이번에 화면을 연 뒤에 넣은 것. 다시 연 화면에서는 방금 바뀐 것이 아니다 */
 86  const fresh = new WeakSet<Change>();
 87  /** AI 가 방금 바꾼 것. 그 뒤에 코드를 고쳤으면 줄 번호가 맞지 않으므로 없다 */
 88  export function justChanged(messages: readonly Message[], source: string): Change | undefined {
 89    const change = messages.findLast((m) => m.role === 'assistant' && m.change?.state === 'applied')?.change;
 90    return change && fresh.has(change) && change.after === source ? change : undefined;
 91  }
 92
 93  /** 되지 않은 답을 다시 부탁하는 말 */
 94  export const askAgain = ({ errors }: Change) =>
 95    `방금 준 코드는 컴파일되지 않아서 넣지 않았어. ${errors.map((e) => `${e.line}행: ${e.message}`).join(' ')} 고쳐서 다시 해 줘.`;
```

- **86줄** 이번에 화면을 연 뒤에 넣은 것을 적어 두는 곳이다. 어제 바꾼 것을 "방금 바뀐 줄"로 칠하지 않게 한다.
- **88–91줄** 대화에서 마지막으로 넣은 것을 찾는다. 그 뒤에 코드를 고쳤으면 줄 번호가 맞지 않으므로 없는 것으로 친다.
- **94–95줄** 컴파일되지 않은 답을 고쳐 달라고 할 때 보낼 문장을 만든다. 오류의 줄과 문장을 이어 붙인다.

#### 대화 기억하기 (97–113줄)

```ts
 97  // ---- 기억하기 -----------------------------------------------------------------
 98
 99  /** 전략마다 이만큼의 말만 남긴다 */
100  const KEPT = 80;
101  const PREFIX = 'stock-studio.strategy-chat.';
102  const isMessage = (m: Partial<Message> | null) =>
103    typeof m?.text === 'string' && (m.role === 'user' || (m.role === 'assistant' && Array.isArray(m.questions)));
104  const isMessages = (v: unknown): v is Message[] => Array.isArray(v) && v.every(isMessage);
105
106  const chats = new Map<string, Store<Message[]>>();
107  /** 전략마다 따로 이 브라우저에 남는 대화. key 는 StrategyFile 의 key 다 */
108  export function chatOf(key: string): Store<Message[]> {
109    let chat = chats.get(key);
110    if (!chat) chats.set(key, (chat = createSavedStore<Message[]>(PREFIX + key, [], isMessages)));
111    return chat;
112  }
113  const add = (chat: Store<Message[]>, message: Message) => chat.set((list) => [...list, message].slice(-KEPT));
```

- **100–101줄** 전략마다 80마디까지 남긴다. `PREFIX`는 저장 공간에서 쓸 이름의 앞부분이다.
- **102–104줄** 저장 공간에서 읽은 것이 정말 대화의 모양인지 확인한다. 모양이 다르면 버리고 빈 대화로 시작한다.
- **106–112줄** 전략마다 대화를 담는 상자를 하나씩 만들어 둔다. 이 상자는 이 브라우저에 저장되어 다시 열어도 남는다.
- **113줄** 한 마디를 더하고, 80마디가 넘으면 오래된 것을 버린다.

#### 기다리는 중인지, 대화 지우고 옮기기 (115–133줄)

```ts
115  /** 답을 기다리는 전략들과, 그만 기다리게 하는 손잡이 */
116  const waiting = createStore<ReadonlyMap<string, AbortController>>(new Map());
117  export const useWaiting = (key: string) => useStore(waiting).has(key);
118  export const stopWaiting = (key: string) => waiting.get().get(key)?.abort();
119
120  export function clearChat(key: string) {
121    stopWaiting(key);
122    chatOf(key).set([]);
123  }
124  export function forgetChat(key: string) {
125    clearChat(key);
126    chats.delete(key);
127    localStorage.removeItem(PREFIX + key);
128  }
129  /** 다른 곳에서 지운 전략을 새로 저장하면 대화도 새 전략에서 이어 간다 */
130  export function moveChat(from: string, to: string) {
131    chatOf(to).set(chatOf(from).get());
132    forgetChat(from);
133  }
```

- **116–118줄** 답을 기다리는 전략의 목록이다. 기다리는 중인지 묻는 훅과, 그만 기다리게 하는 함수가 있다.
- **120–123줄** 대화를 비운다. 기다리던 것도 그만둔다.
- **124–128줄** 전략을 지웠을 때다. 저장 공간에서도 지운다.
- **130–133줄** 다른 곳에서 지운 전략을 새로 저장하면, 대화를 새 전략으로 옮긴다.

#### ask: 물을 준비 (135–154줄)

```ts
135  // ---- 묻고 답하기 ----------------------------------------------------------------
136
137  /** 코드에 넣는다. 줄 표시가 새 코드에 붙도록, 대화에 더하기 전에 부른다 */
138  function put(file: StrategyFile, change: Change) {
139    fresh.add(change);
140    file.edit(change.after);
141  }
142
143  /** 말로 부탁하고 답을 대화에 더한다. 화면을 옮겨도 답은 그 전략의 대화와 코드에 들어간다 */
144  export async function ask(file: StrategyFile, text: string, symbol: string): Promise<void> {
145    if (waiting.get().has(file.key)) return;
146    const chat = chatOf(file.key);
147    const control = new AbortController();
148    const asked = file.source;
149    const before = chat.get().at(-1);
150    const request: AiStrategyRequest = {
151      message: text, source: asked, symbol, history: turnsOf(chat.get()), asked: questionsIn(before),
152    };
153    add(chat, { role: 'user', text });
154    waiting.set((map) => new Map(map).set(file.key, control));
```

- **138–141줄** 코드에 넣는 함수다. "방금 넣은 것"으로 적고 `file.edit`를 부른다. 그 뒤로는 사람이 친 것과 똑같이 컴파일되고 저장된다.
- **144–145줄** 이미 답을 기다리는 중이면 또 묻지 않는다.
- **146–149줄** 대화를 담은 상자, 그만두게 할 끈, **물어볼 때의 코드**, 대화의 마지막 한 마디를 적어 둔다.
- **150–152줄** 보낼 내용을 만든다. 말, 코드, 종목, 앞의 대화, 앞에서 되물은 질문이다.
- **153–154줄** 사용자의 말을 대화에 먼저 넣고, 기다리는 중으로 적는다.

#### ask: 보내고 판단하기 (155–168줄)

```ts
155    try {
156      const compile = (source: string) => compileSource(source, symbol, control.signal);
157      const [reply, was] = await Promise.all([
158        api.post<AiStrategyReply>('/ai/strategy', request, control.signal),
159        compile(asked),
160      ]);
161      const { source } = reply;
162      // 무엇을 코드에 넣을지는 언제나 컴파일러의 결과로 정한다
163      const compiled = source === null ? null : (reply.compile ?? (await compile(source)));
164      const change = judge(reply, was, compiled, asked, file.source);
165      if (change?.state === 'applied') put(file, change);
166      const { unsupported, provider } = reply;
167      const questions = stillAsked(before, text, reply.questions);
168      add(chat, { role: 'assistant', text: reply.reply, questions, unsupported, provider, change });
```

- **155–156줄** 여기서부터는 실패할 수 있는 일이라 `try` 안에 둔다. 코드를 컴파일하는 작은 함수다. [파일 11](#f11)과 같은 `compileSource`를 불러 시세 서버의 `/strategy/check`에 검사를 맡긴다.
- **157–160줄** AI와 컴파일러에 동시에 부탁하고 둘 다 끝날 때까지 기다린다. 하나라도 실패하면 전체가 실패한 것으로 넘어간다.
- **161–163줄** AI가 준 코드의 컴파일 결과를 얻는다. 서버가 함께 보내 주었으면 그것을 쓰고, 아니면 새로 부탁한다.
- **164–165줄** `judge`로 정하고, 넣기로 했으면 넣는다. 마지막 값 `file.source`는 **지금** 코드라서, 기다리는 동안 사용자가 고쳤는지 알 수 있다.
- **166–168줄** 이어서 보일 질문을 정하고, 답을 대화에 넣는다.

#### ask: 실패했을 때 (169–175줄)

```ts
169    } catch (e) {
170      const failed = control.signal.aborted ? null : e instanceof Error ? e.message : String(e);
171      chat.set((list) => list.map((m, i) => (i === list.length - 1 && m.role === 'user' ? { ...m, failed } : m)));
172    } finally {
173      waiting.set((map) => new Map([...map].filter(([key]) => key !== file.key)));
174    }
175  }
```

- **169–171줄** 실패한 까닭을 마지막 말에 붙인다. 사용자가 그만둔 것이면 까닭이 없다.
- **172–174줄** 성공이든 실패든 기다리는 목록에서 뺀다.

#### 다시 보내기, 미뤄 둔 코드 넣기 (177–193줄)

```ts
177  /** 답을 받지 못한 마지막 말을 다시 보낸다 */
178  export function askLast(file: StrategyFile, symbol: string) {
179    const chat = chatOf(file.key);
180    const last = chat.get().at(-1);
181    if (last?.role !== 'user') return;
182    chat.set((list) => list.slice(0, -1));
183    void ask(file, last.text, symbol);
184  }
185
186  /** 미뤄 둔 답의 코드를 사용자가 골라서 넣는다 */
187  export function apply(file: StrategyFile, answer: Answer) {
188    const { change } = answer;
189    if (!change) return;
190    const applied: Change = { ...change, before: file.source, state: 'applied' };
191    put(file, applied);
192    chatOf(file.key).set((list) => list.map((m) => (m === answer ? { ...answer, change: applied } : m)));
193  }
```

- **178–184줄** 마지막 말이 답을 받지 못했으면, 그 말을 지우고 다시 묻는다.
- **187–189줄** `late`로 미뤄 둔 코드를 사용자가 넣기로 했다. 바꾼 것이 없으면 그만둔다.
- **190–192줄** 지금 코드를 "넣기 전의 코드"로 새로 적고 넣는다. 대화의 그 답도 "넣었다"로 바꾼다.

<a id="part6"></a>

## 6부. 백테스트와 디버거 (파일 15–19)

백테스트는 "이 전략을 지난 시세에 돌렸으면 어떻게 됐을까"를 보는 일이고, 디버거는 그 가운데 거래 하나를 골라 봉마다 따라가 보는 화면이다. 전략을 실제로 돌리는 계산은 모두 시세 서버가 한다(`POST /strategy/run`). 서버에는 결과를 저장할 곳이 없어서, 결과는 `api/localBacktests.ts`가 이 브라우저에 8개까지 저장한다. 화면은 시키고(파일 15), 받은 숫자를 그림으로 바꾸고(파일 16), 코드가 그린 선을 받아 오고(파일 17), 멈춘 시각에 맞춰 보여 줄 뿐이다(파일 18–19).

관련 이슈: [#36 백테스트 결과](https://github.com/Team-FireAnt/Stock_Studio/issues/36), [#37 거래 디버깅](https://github.com/Team-FireAnt/Stock_Studio/issues/37)

**결과 화면의 구성:** 위에는 자산 곡선(`pages/backtests/EquityChart.tsx`)이 있다. 계좌 전체의 수익률 선 위에 사고판 때를 세모로 찍고, 마우스를 올리면 그때의 평가 금액과 그 근처의 매매(종목, 수량, 가격, 판 거래의 수익률)를 상자로 보여 준다. 아래에는 종목별 차트와 거래 목록(`pages/backtests/TradesPanel.tsx`)이 있다. 거래한 종목이 둘 이상이면 오른쪽 위의 고르기 상자에서 종목을 골라, 그 종목의 차트와 그 종목을 사고판 때만 볼 수 있다. 종목을 고르는 계산은 `pages/backtests/filter.ts`의 `stocksIn`과 `pickTrades`다.

<a id="f15"></a>

### 15. `pages/Backtests.tsx`: 백테스트를 시키고, 끝날 때까지 지켜보기

**한마디로:** 전략, 종목, 기간을 골라 백테스트를 시키고, 끝날 때까지 0.5초마다 다시 물어보고, 결과를 연다.

**흐름:** 실행을 누른다 → `POST /backtests`가 "시작했다, 번호는 12번"이라고 답한다 → 주소가 `/backtests/12`로 바뀐다 → 0.5초마다 `GET /backtests/12`를 읽는다 → 상태가 `running`에서 `done`으로 바뀌면 그만 읽고 결과를 그린다.

**누가 돌리나:** 이 화면이 부르는 `/backtests`는 서버의 주소가 아니다. [파일 2](#f02)가 `api/localBacktests.ts`에 넘긴다. 그 파일은 "도는 중"이라고 적은 기록을 이 브라우저에 저장하고 번호를 곧바로 돌려준 뒤, 시세 서버의 `POST /strategy/run`에 코드를 보낸다(`api/strategyRequests.ts`의 `runStrategy`). 함께 보내는 것은 사고팔 종목(`codes`, 10개까지), 기준 종목(`leader`, 쓰지 않으면 `null`), 기간(`from`, `to`), 처음에 가진 돈(`cash`), 사용자가 적은 수수료와 세금(`fee_pct`, `tax_pct`)이다. 답이 오면 `api/backtestResult.ts`의 `backtestResultOf`가 화면이 쓰는 모양으로 바꾸고, 기록을 "끝남"으로 고친다. 결과는 이 브라우저에 가장 새것부터 8개까지 남는다. 그래서 화면은 예전처럼 0.5초마다 다시 읽기만 하면 된다. 도는 동안 화면을 새로 열면 그 실행은 멈춘 것이라 실패로 보여 준다. 서버가 받는 한도는 2026-12-11부터, 한 번에 31일까지, 종목 수 × 평일 수 60까지다(#89). 설정 칸(`pages/backtests/settings.ts`)이 보내기 전에 이것을 넘는지 보고, 서버가 거절하면 `api/market.ts`가 서버가 적은 까닭을 그대로 오류 문장으로 쓴다.

#### 가져오기 (1–16줄)

```tsx
  1  import { useEffect, useState } from 'react';
  2  import { useNavigate, useParams, useSearchParams } from 'react-router';
  3  import { api, useApi, type ApiState } from '../api/client';
  4  import type { Backtest, BacktestRequest, BacktestRow } from '../api/types';
  5  import { useFocusMain } from '../parts/useFocusMain';
  6  import { useStrategyList } from '../state/strategies';
  7  import { useTitle } from '../state/title';
  8  import { toastError } from '../state/toast';
  9  import { cx, Empty, Page, Panel } from '../ui';
 10  import s from './backtests/Backtests.module.css';
 11  import { endingOf, follow, NOTHING } from './backtests/ending';
 12  import { History } from './backtests/History';
 13  import { Missing, Result } from './backtests/Result';
 14  import { firstSettings, quickRange, settingsOf, type Settings } from './backtests/settings';
 15  import { SettingsPanel } from './backtests/SettingsPanel';
 16  import { useDays } from './backtests/useDays';
```

- **1–4줄** 훅, 주소를 다루는 도구, 서버에서 읽기, 백테스트의 모양이다.
- **5–9줄** 본문으로 초점 옮기기, 전략 목록, 탭 제목, 알림, 화면 부품이다.
- **10–16줄** 이 화면의 부품이다. 꾸밈, 끝났을 때의 안내, 지난 목록, 결과, 설정 칸, 거래일을 알아 오는 훅이다.

#### 되풀이해 묻기 (18–28줄)

```tsx
 18  /** 도는 동안 결과를 다시 읽는 간격 */
 19  const POLL_MS = 500;
 20
 21  /** 답이 온 뒤에 다음 것을 부탁한다. 서버가 바빠서 답이 늦어도 앞의 부탁을 스스로 끊지 않는다 */
 22  function usePolling<T>({ data, error, reload }: ApiState<T>, on: boolean) {
 23    useEffect(() => {
 24      if (!on) return;
 25      const timer = setTimeout(reload, POLL_MS);
 26      return () => clearTimeout(timer);
 27    }, [on, data, error, reload]);
 28  }
```

- **19줄** 0.5초마다 다시 읽는다.
- **22줄** `useApi`가 준 묶음과, 켤지 말지(`on`)를 받는다.
- **23–27줄** 답이 올 때마다(`data`나 `error`가 바뀔 때마다) 0.5초 뒤로 다음 읽기를 예약한다. 정해진 간격으로 무조건 묻는 것이 아니라 **답을 받은 뒤에** 다음을 묻기 때문에, 서버가 느려도 요청이 쌓이지 않는다.

#### 읽어 올 것 (30–41줄)

```tsx
 30  export default function Backtests() {
 31    const { id } = useParams();
 32    const [params] = useSearchParams();
 33    const navigate = useNavigate();
 34    const focusMain = useFocusMain();
 35    const days = useDays();
 36    const strategies = useStrategyList();
 37    const rows = useApi<BacktestRow[]>('/backtests');
 38    const opened = useApi<Backtest>(id ? `/backtests/${id}` : null);
 39    const backtest = opened.data;
 40    const running = backtest?.status === 'running';
 41    useTitle(backtest && `${backtest.name} 백테스트`);
```

- **30–32줄** 주소에서 번호(`/backtests/12`의 12)와, 물음표 뒤의 값(`?strategy=3`)을 꺼낸다.
- **33–36줄** 주소를 옮기는 함수, 본문으로 초점을 옮기는 함수, 시세가 있는 날들, 내 전략의 목록이다. 시세가 있는 날은 `useDays`(`pages/backtests/useDays.ts`)가 알아 온다. 서버가 거래일을 따로 알려 주지 않아서, 삼성전자(005930)의 일봉 30개를 읽고 봉이 있는 날을 거래일로 본다. 아직 읽는 중이면 `undefined`이고, 읽지 못했으면 빈 목록이다.
- **37–38줄** 지난 백테스트의 목록과, 주소에 번호가 있으면 그 백테스트를 읽는다. 번호가 없으면 `null`을 주어 읽지 않는다.
- **39–41줄** 읽은 값, 아직 도는 중인지, 탭의 제목이다.

#### 도는 동안 지켜보기 (43–56줄)

```tsx
 43    usePolling(opened, running);
 44    // 시작하거나 끝나면 지난 백테스트의 목록도 달라진다. 다른 것을 보는 동안 도는 것도 있다
 45    const { reload: reloadRows } = rows;
 46    const stage = backtest && `${backtest.id} ${backtest.status}`;
 47    useEffect(() => {
 48      if (stage) reloadRows();
 49    }, [stage, reloadRows]);
 50    usePolling(rows, rows.data?.some((r) => r.status === 'running') ?? false);
 51    // 열어 둔 백테스트는 결과 쪽과 같은 때의 값을 보여 준다
 52    const listed = rows.data?.map((row) => {
 53      if (row.id !== backtest?.id) return row;
 54      const { status, progress, result } = backtest;
 55      return { ...row, status, progress, summary: result?.summary ?? null };
 56    });
```

- **43줄** 열어 둔 백테스트가 도는 동안만 다시 읽는다.
- **45–49줄** 번호와 상태를 이어 붙인 글자(`12 running`)가 바뀌면 목록을 다시 읽는다. 시작했을 때와 끝났을 때, 그리고 다른 결과를 열었을 때다.
- **50줄** 목록에 도는 것이 하나라도 있으면 목록도 되풀이해 읽는다.
- **52–56줄** 목록의 줄 가운데 지금 열어 둔 것은 방금 읽은 값으로 바꿔 끼운다. 왼쪽 목록은 40%인데 오른쪽 결과는 60%라고 나오는 일을 막는다.

#### 설정 칸 채우기 (58–67줄)

```tsx
 58    // 결과를 열면 그 결과를 낸 설정을 칸에 채운다. 고쳐서 바로 다시 돌릴 수 있다
 59    const [typed, setTyped] = useState<{ of: number | undefined; settings: Settings } | null>(null);
 60    if (backtest && typed?.of !== backtest.id) setTyped({ of: backtest.id, settings: settingsOf(backtest.request) });
 61    const asked = Number(params.get('strategy')) || null;
 62    const settings = typed?.settings ?? firstSettings(strategies.data ?? [], days ?? [], asked);
 63    const change = (next: Settings) => setTyped({ of: backtest?.id, settings: next });
 64
 65    const [following, setFollowing] = useState(NOTHING);
 66    const followed = follow(following, id ? Number(id) : null, backtest);
 67    if (followed !== following) setFollowing(followed);
```

- **59줄** 사용자가 적은 설정이다. 어느 백테스트를 보며 적은 것인지(`of`)도 함께 둔다.
- **60줄** 다른 결과를 열면 그 결과를 낸 설정으로 칸을 채운다. 조금 고쳐 바로 다시 돌릴 수 있다.
- **61–62줄** 아직 적은 것이 없으면 첫 설정을 만든다. 다른 화면에서 전략을 고르고 왔으면(`?strategy=3`) 그 전략으로 채운다.
- **63줄** 칸을 고쳤을 때 부를 함수다.
- **65–67줄** 기다리던 백테스트가 방금 끝났는지 센다. 아래에서 화면 읽기 프로그램에 알려 주려는 것이다.

#### 실행하기 (69–75줄)

```tsx
 69    const show = (made: Backtest) => {
 70      setFollowing({ waiting: made.id, ended: null });
 71      navigate(`/backtests/${made.id}`);
 72    };
 73    const run = (request: BacktestRequest) => api.post<Backtest>('/backtests', request).then(show, toastError);
 74    const all = days && quickRange(days, 'all');
 75    const shorter = all && backtest && (backtest.request.from > all.from || backtest.request.to < all.to);
```

- **69–72줄** 새로 만든 백테스트를 연다. "이것을 기다리는 중"이라고 적고 주소를 옮긴다. 주소가 바뀌면 38줄이 새 번호를 읽기 시작한다.
- **73줄** 결과 칸에 있는 "같은 설정으로 다시 돌리기"와 "전체 기간으로 다시 돌리기" 단추가 부르는 함수다. 서버에 시키고, 되면 `show`를 부르고 안 되면 알림을 띄운다. 왼쪽 설정 칸의 "백테스트 실행"은 그 칸(`SettingsPanel`)이 직접 보내고, 되면 `show`만 부른다.
- **74–75줄** 열어 둔 결과가 저장된 전체 기간보다 짧은지 본다. 주문을 한 번도 내지 않은 결과라면, 전체 기간으로 다시 돌려 볼 단추를 보여 주는 데 쓴다.

#### 그리기: 왼쪽과 빈 화면 (77–91줄)

```tsx
 77    return (
 78      <Page title="백테스트" sub="지난 시세로 전략을 처음부터 다시 돌려요.">
 79        <div className={s.layout}>
 80          <div className={s.side}>
 81            <SettingsPanel {...{ strategies, days, settings, running }} onChange={change} onStarted={show} />
 82            <History rows={{ ...rows, data: listed }} current={backtest?.id ?? null} />
 83          </div>
 84          <div className={cx(s.main, id && s.opened)}>
 85            {!id ? (
 86              <Panel>
 87                <Empty
 88                  icon="chart" title="아직 연 결과가 없어요"
 89                  text="전략과 기간을 고르고 백테스트를 실행하거나, 지난 백테스트를 골라 다시 볼 수 있어요."
 90                />
 91              </Panel>
```

- **77–83줄** 제목, 왼쪽의 설정 칸과 지난 목록이다.
- **84–91줄** 오른쪽이다. 주소에 번호가 없으면 안내를 보여 준다.

#### 그리기: 결과 (92–112줄)

```tsx
 92            ) : opened.error && !backtest ? (
 93              <Missing error={opened.error} onRetry={opened.reload} />
 94            ) : (
 95              <Result
 96                backtest={backtest} rows={rows.data ?? []} strategies={strategies.data} onRun={run}
 97                whole={shorter ? all : undefined}
 98                onDeleted={() => {
 99                  rows.set((list) => list?.filter((r) => r.id !== backtest?.id));
100                  navigate('/backtests');
101                  focusMain();
102                }}
103              />
104            )}
105          </div>
106        </div>
107        <p role="status" className="sr-only">
108          {backtest && backtest.id === followed.ended && endingOf(backtest)}
109        </p>
110      </Page>
111    );
112  }
```

- **92–93줄** 읽지 못했으면 까닭과 "다시 시도" 단추를 보여 준다. 지웠거나 없는 번호(404)면 다시 물어도 같으므로 단추가 나오지 않는다.
- **94–97줄** 아니면 결과를 그린다. 아직 도는 중이면 `Result`가 결과 대신 진행 상황과 빈 뼈대를 보여 준다.
- **98–106줄** 지웠을 때다. 목록에서 빼고, 번호 없는 주소로 돌아간다.
- **107–110줄** 눈에는 보이지 않는 글이다. 기다리던 것이 끝나면 화면 읽기 프로그램이 "백테스트가 끝났어요"라고 읽는다.

<a id="f16"></a>

### 16. `pages/backtests/curve.ts`: 평가 금액을 수익률 곡선으로 바꾸는 계산

**한마디로:** 서버가 준 것은 `[시각, 평가 금액]`의 목록이다. 이것을 수익률 곡선, 낙폭, 사고판 표시, 날짜별 표로 바꾼다. 그리는 일은 하지 않고 숫자만 계산한다.

**낱말 두 개:**

- **수익률**은 시작한 돈과 견준 값이다. 1,000만 원으로 시작해 1,045만 원이 됐으면 4.5%다.
- **낙폭**은 그때까지 가장 많았던 돈에서 얼마나 내려왔는지다. 1,100만 원까지 갔다가 1,045만 원이 됐으면 −5%다. 수익률은 플러스여도 낙폭은 마이너스일 수 있다.

#### 가져오기와 정해 둔 숫자 (1–13줄)

```ts
  1  import type { BacktestResult, BacktestSummary, Epoch, Side, Trade } from '../../api/types';
  2  import { md } from '../../format';
  3
  4  /** 자산 곡선의 계산. 그리기와 섞지 않아 따로 시험할 수 있다 */
  5
  6  const KST = 9 * 3_600;
  7  const DAY = 86_400;
  8  const OPEN = 9 * 3_600;
  9  const SESSION = 6.5 * 3_600; // 09:00~15:30
 10  /** 서버가 평가 금액과 코스피를 적는 간격(초) */
 11  const EVERY = 300;
 12
 13  const dayOf = (t: Epoch) => Math.floor((t + KST) / DAY);
```

- **1–2줄** 쓰는 것들의 모양과, 날짜를 적는 함수다.
- **6–9줄** 초로 센 길이다. 한국은 세계 표준시보다 9시간 빠르고(`KST`), 하루는 86,400초, 장은 09:00에 열려(`OPEN`) 여섯 시간 반 동안(`SESSION`) 열린다.
- **11줄** 서버가 평가 금액을 적는 간격은 5분(300초)이다.
- **13줄** 시각을 "1970년부터 몇 번째 날인지"로 바꾼다. 같은 날인지 견줄 때 쓴다.

#### 가로축의 모양 (15–24줄)

```ts
 15  // ---- 가로축 ------------------------------------------------------------------
 16
 17  /** 거래일을 같은 폭으로 이어 붙인 가로축. 하루가 1이고, 밤과 쉬는 날은 자리를 차지하지 않는다 */
 18  export interface Axis {
 19    /** 거래일마다 장이 열리는 시각 */
 20    opens: Epoch[];
 21    /** 마지막 기록이 놓이는 자리 */
 22    end: number;
 23    at: (t: Epoch) => number;
 24  }
```

- **18–24줄** 거래일만 이어 붙인 가로축이다. 하루가 1이다. `opens`는 날마다 장이 열리는 시각, `end`는 마지막 자리, `at`은 시각을 자리로 바꾸는 함수다.

#### 가로축 만들기 (26–40줄)

```ts
 26  /** 기록에 나오는 날들로 만든다. 두 백테스트를 견줄 때는 둘 다 넣어 같은 축에 놓는다 */
 27  export function axisOf(...curves: readonly BacktestResult['equity'][]): Axis {
 28    const days = [...new Set(curves.flatMap((c) => c.map(([t]) => dayOf(t))))].sort((a, b) => a - b);
 29    const order = new Map(days.map((day, i) => [day, i]));
 30    const at = (t: Epoch) => {
 31      const day = dayOf(t);
 32      const part = (t + KST - day * DAY - OPEN) / SESSION;
 33      return (order.get(day) ?? 0) + Math.max(0, Math.min(1, part));
 34    };
 35    return {
 36      opens: days.map((day) => day * DAY - KST + OPEN), at,
 37      // 장이 막 열렸을 때 돌리면 기록이 09:00 하나뿐이다. 그래도 가로축에 길이가 있어야 그린다
 38      end: Math.max(EVERY / SESSION, ...curves.map((c) => at(c.at(-1)![0]))),
 39    };
 40  }
```

- **27줄** `...curves`는 곡선을 몇 개든 받겠다는 뜻이다. 두 백테스트를 견줄 때 같은 축에 놓으려고 둘 다 받는다.
- **28줄** 기록에 나오는 날짜를 모으고, 겹치는 것을 없애고(`Set`), 순서대로 놓는다.
- **29줄** 날짜마다 몇 번째 날인지 적어 둔다.
- **30–34줄** 시각을 자리로 바꾼다. 몇 번째 날인지에, 그날 장의 어디쯤인지(0에서 1 사이)를 더한다. 둘째 날 12:15이면 1 + 0.5 = 1.5다. 장이 열리기 전이나 닫힌 뒤는 0과 1로 막는다.
- **35–39줄** 묶어서 돌려준다. 기록이 하나뿐이어도 축에 길이가 있도록 적어도 5분만큼은 둔다.

#### 점 하나의 모양 (42–55줄)

```ts
 42  // ---- 값 --------------------------------------------------------------------
 43
 44  export interface Point {
 45    t: Epoch;
 46    x: number;
 47    /** 평가 금액 */
 48    value: number;
 49    /** 시작 금액과 견준 수익률(%) */
 50    pct: number;
 51    /** 같은 시각까지 코스피가 변한 정도(%) */
 52    index: number | null;
 53    /** 그때까지 가장 높았던 금액에서 내려온 폭(%). 0 이하 */
 54    fall: number;
 55  }
```

- **44–55줄** 시각, 가로 자리, 평가 금액, 수익률, 코스피의 등락률, 낙폭이다. 코스피는 없을 수 있어 `null`이 된다.

#### 점 만들기 (57–71줄)

```ts
 57  /** 평가 금액이나 코스피가 적힌 모든 때. 코스피는 5분마다 있고, 평가 금액이 빠진 때는 그대로였다는 뜻이다 */
 58  export function pointsOf(result: Pick<BacktestResult, 'equity' | 'index'>, cash: number, axis: Axis): Point[] {
 59    const [money, market] = [new Map(result.equity), new Map(result.index)];
 60    const times = [...new Set([...money.keys(), ...market.keys()])].sort((a, b) => a - b);
 61    let value = cash;
 62    let top = cash;
 63    return times.map((t) => {
 64      value = money.get(t) ?? value;
 65      top = Math.max(top, value);
 66      return {
 67        t, x: axis.at(t), value, pct: (value / cash - 1) * 100,
 68        index: market.get(t) ?? null, fall: (value / top - 1) * 100,
 69      };
 70    });
 71  }
```

- **58–59줄** 결과, 시작한 돈, 가로축을 받는다. `[시각, 값]` 목록을 `Map`으로 바꾸면 시각으로 값을 바로 찾을 수 있다.
- **60줄** 둘 가운데 하나라도 값이 있는 시각을 모두 모아 순서대로 놓는다.
- **61–62줄** 지금 금액과, 그때까지 가장 많았던 금액이다. 둘 다 시작한 돈에서 출발한다.
- **63–64줄** 시각마다 점을 만든다. 그 시각에 평가 금액이 없으면 앞의 금액을 그대로 쓴다. 서버는 바뀌지 않은 때를 보내지 않기 때문이다.
- **65줄** 가장 많았던 금액을 새로 적는다.
- **66–69줄** 수익률은 (금액 ÷ 시작한 돈 − 1) × 100이고, 낙폭은 (금액 ÷ 가장 많았던 금액 − 1) × 100이다.

#### 선으로 잇기 (73–84줄)

```ts
 73  /** 코스피를 함께 그릴 수 있는지. 몇 종목의 시세로만 돌렸으면 없다 */
 74  export const hasIndex = (points: readonly Point[]) => points.some((p) => p.index !== null);
 75
 76  /** 꺾인 선. [가로 자리, 값] */
 77  export type Line = [number, number][];
 78
 79  /** 모르는 값(null)이 있는 때는 건너뛰고 잇는다 */
 80  export const lineOf = (points: readonly Point[], value: (p: Point) => number | null): Line =>
 81    points.flatMap((p) => {
 82      const v = value(p);
 83      return v === null ? [] : [[p.x, v]];
 84    });
```

- **74줄** 코스피 값이 하나라도 있는지다. 없으면 코스피 선을 그리지 않는다.
- **77줄** 선은 `[가로 자리, 값]`의 목록이다.
- **80–84줄** 점들에서 원하는 값만 뽑아 선으로 만든다. 값을 모르는 때는 건너뛴다. 무엇을 뽑을지는 부르는 쪽이 함수로 준다.

#### 선 위의 높이와 가까운 기록 찾기 (86–105줄)

```ts
 86  /** 선 위의 높이. 선 밖이면 가까운 끝의 값 */
 87  export function heightAt(line: Line, x: number): number {
 88    const right = line.findIndex(([at]) => at >= x);
 89    if (right <= 0) return line.at(right)![1];
 90    const [x0, y0] = line[right - 1]!;
 91    const [x1, y1] = line[right]!;
 92    return x1 === x0 ? y1 : y0 + ((x - x0) / (x1 - x0)) * (y1 - y0);
 93  }
 94
 95  /** x 에 가장 가까운 기록의 번호 */
 96  export function nearest(points: readonly Point[], x: number): number {
 97    let best = 0;
 98    points.forEach((p, i) => {
 99      if (Math.abs(p.x - x) < Math.abs(points[best]!.x - x)) best = i;
100    });
101    return best;
102  }
103
104  /** t 까지의 마지막 기록. 그 앞이면 null */
105  export const lastBy = (points: readonly Point[], t: Epoch): Point | null => points.findLast((p) => p.t <= t) ?? null;
```

- **87–89줄** 선 위의 높이를 구한다. 사고판 표시를 선에 붙일 때 쓴다. 선의 밖이면 가까운 쪽 끝의 값이다.
- **90–92줄** 점과 점 사이면 거리에 비례해 구한다. 왼쪽 점이 2, 오른쪽 점이 4이고 딱 가운데면 3이다.
- **96–102줄** 마우스가 가리킨 자리에서 가장 가까운 기록의 번호를 찾는다. 하나씩 견주어 더 가까운 것이 나오면 바꾼다.
- **105줄** 그 시각까지의 마지막 기록이다. 견주는 다른 백테스트의 같은 때 값을 읽을 때 쓴다.

#### 최대 낙폭 (107–124줄)

```ts
107  // ---- 최대 낙폭 ----------------------------------------------------------------
108
109  /** 가장 많이 내려온 폭과 그때. 서버가 분마다, 그리고 체결될 때마다 잰다. 시각을 적기 전에 돌린 백테스트에는 때가 없다 */
110  export type Fall = Pick<BacktestSummary, 'mdd_pct' | 'mdd_t'>;
111
112  /** 낙폭의 선. 5분마다 적은 기록에는 가장 깊은 때가 빠져 있을 수 있어서, 그때를 알면 끼워 넣는다 */
113  export function fallLine(points: readonly Point[], axis: Axis, { mdd_pct, mdd_t }: Fall): Line {
114    const line = lineOf(points, (p) => p.fall);
115    if (mdd_t === null) return line;
116    const next = points.findIndex((p) => p.t >= mdd_t);
117    return line.toSpliced(next < 0 ? line.length : next, 0, [Math.min(axis.at(mdd_t), axis.end), mdd_pct]);
118  }
119
120  /** 최대 낙폭 아래에 적는 말. 언제인지 모르면 빈 말이다 */
121  export function fallText({ mdd_pct, mdd_t }: Fall): string {
122    if (mdd_pct === 0) return '내려온 적이 없어요';
123    return mdd_t === null ? '' : `${md(mdd_t)}에 가장 많이 내렸어요`;
124  }
```

- **110줄** 서버가 준 요약에서 최대 낙폭과 그때의 시각만 쓴다.
- **113–115줄** 낙폭의 선을 만든다. 언제였는지 모르면 그대로 돌려준다.
- **116–117줄** 5분마다 적은 기록 사이에 가장 깊은 때가 있었을 수 있다. 그때를 제자리에 끼워 넣는다. 그러지 않으면 "최대 −3.2%"라고 적혀 있는데 선은 −2.9%까지만 내려간다.
- **121–124줄** 아래에 적을 말을 고른다.

#### 사고판 표시 (126–151줄)

```ts
126  // ---- 사고판 자리 ---------------------------------------------------------------
127
128  export interface Mark {
129    side: Side;
130    x: number;
131    /** 한자리에 겹치는 거래들. 먼저 일어난 것부터 */
132    trades: Trade[];
133  }
134
135  /** 사고판 때의 표시. 같은 방향의 표시가 gap 보다 가까우면 하나로 모은다 */
136  export function marksOf(trades: readonly Trade[], axis: Axis, gap: number): Mark[] {
137    const gather = (side: Side, time: (t: Trade) => Epoch | null) => {
138      const marks: Mark[] = [];
139      const known = trades.flatMap((trade) => {
140        const t = time(trade);
141        return t === null ? [] : [{ trade, x: axis.at(t) }];
142      });
143      for (const { trade, x } of known.sort((a, b) => a.x - b.x)) {
144        const last = marks.at(-1);
145        if (last && x - last.x < gap) last.trades.push(trade);
146        else marks.push({ side, x, trades: [trade] });
147      }
148      return marks;
149    };
150    return [...gather('buy', (t) => t.buy_t), ...gather('sell', (t) => t.sell_t)];
151  }
```

- **128–133줄** 표시 하나의 모양이다. 자리가 겹치는 거래를 여럿 담을 수 있다.
- **136–137줄** `gather`는 한 방향의 표시를 모으는 함수다. 거래에서 시각을 꺼내는 방법을 함수로 받아서, 산 때와 판 때에 같은 코드를 쓴다.
- **138–142줄** 거래마다 가로 자리를 구한다. 아직 팔지 않은 거래는 판 시각이 없으므로 뺀다.
- **143–147줄** 왼쪽부터 보며, 앞의 표시와 `gap`보다 가까우면 거기에 넣고 아니면 새로 만든다.
- **148–150줄** 산 표시와 판 표시를 이어 붙여 돌려준다.

#### 날짜별 표 (153–180줄)

```ts
153  // ---- 날짜별 표 -----------------------------------------------------------------
154
155  export interface DayRow {
156    /** 장이 열린 시각 */
157    open: Epoch;
158    /** 하루가 끝났을 때의 평가 금액 */
159    value: number;
160    pct: number;
161    /** 그날 하루의 손익 */
162    gain: number;
163    index: number | null;
164    /** 그날 산 거래의 수 */
165    bought: number;
166  }
167
168  export function byDay(points: readonly Point[], trades: readonly Trade[], cash: number, axis: Axis): DayRow[] {
169    let before = cash;
170    return axis.opens.flatMap((open) => {
171      const last = points.findLast((p) => dayOf(p.t) === dayOf(open));
172      if (!last) return [];
173      const row = {
174        open, value: last.value, pct: last.pct, gain: last.value - before, index: last.index,
175        bought: trades.filter((t) => dayOf(t.buy_t) === dayOf(open)).length,
176      };
177      before = last.value;
178      return [row];
179    });
180  }
```

- **155–166줄** 표 한 줄의 모양이다. 그날 끝의 금액, 수익률, 하루의 손익, 코스피, 그날 산 횟수다.
- **168–170줄** 전날의 금액을 들고 날마다 한 줄씩 만든다.
- **171–172줄** 그날의 마지막 기록을 찾는다. 없으면 그날은 뺀다.
- **173–176줄** 하루의 손익은 그날 끝의 금액에서 전날 끝의 금액을 뺀 것이다.
- **177–178줄** 다음 날을 위해 그날의 금액을 적어 둔다.

<a id="f17"></a>

### 17. `pages/backtests/useDrawings.ts`: 지난 거래의 차트에 전략이 그린 선 얻기

**한마디로:** 백테스트 결과에는 거래와 금액만 있고, 전략 코드가 그린 지표 선은 들어 있지 않다. 그래서 시세 서버의 `/strategy/run`으로 **그 종목의 그 하루를 다시 돌려** 선만 받아 온다.

**흐름:** 디버거가 코드, 종목, 기준 종목, 거래가 있던 날을 넘긴다 → 코드에 그리기 명령이 없으면 아무것도 하지 않는다 → 있으면 `runStrategy`로 그 하루를 돌려 달라고 부탁한다 → 답을 `runOf`로 화면이 쓰는 모양으로 바꿔 그림만 꺼낸다 → 같은 부탁은 기억해 두었다가 다시 쓴다.

#### 가져오기와 정해 둔 것 (1–19줄)

```ts
  1  import { useEffect, useState } from 'react';
  2  import { ApiError } from '../../api/client';
  3  import { runStrategy } from '../../api/strategyRequests';
  4  import { runOf } from '../../api/strategyResult';
  5  import type { Drawings } from '../../api/types';
  6
  7  const DRAWS = /\b(plot|hline|marker)\s*\(/;
  8  /** 그림만 다시 얻을 때는 돈이 모자라 막히는 일이 없게 넉넉히 잡는다 */
  9  const PLENTY = 10_000_000_000;
 10
 11  export interface Drawn {
 12    drawings?: Drawings;
 13    /** 그리지 못한 까닭. 코드가 그리는 것이 없으면 빈 글자 */
 14    note: string;
 15  }
 16
 17  const NOTHING: Drawn = { note: '' };
 18  /** 거래를 오갈 때마다 다시 부탁하지 않게 기억한다 */
 19  const drawn = new Map<string, Promise<Drawn>>();
```

- **1–5줄** 훅, 서버 오류의 모양, 전략을 돌려 달라고 보내는 함수(`api/strategyRequests.ts`), 서버의 답을 화면이 쓰는 모양으로 바꾸는 함수(`api/strategyResult.ts`), 그림의 모양이다.
- **7줄** 코드에 그리기 명령(`plot`, `hline`, `marker`)이 있는지 찾는 무늬다. 이런 무늬를 정규식이라고 한다. `\b`는 낱말이 시작하는 자리, `\s*\(`는 띄어쓰기가 있든 없든 뒤에 여는 괄호가 온다는 뜻이다.
- **9줄** 다시 돌릴 때 처음에 가진 돈으로 보낼 값이다. 100억 원이다. 그림만 얻으려는 것이라, 돈이 모자라 주문이 막히는 일이 없게 넉넉히 잡는다. 숫자 사이의 `_`는 읽기 쉽게 끊어 적은 것이고 값에는 영향이 없다.
- **11–15줄** 돌려줄 것의 모양이다. 그림과, 그리지 못한 까닭이다.
- **17줄** 그릴 것이 없을 때의 답을 미리 만들어 둔다.
- **19줄** 한 번 받은 답을 기억하는 곳이다. 디버거에서 다음 거래로 넘어갈 때마다 코드를 다시 돌리지 않게 한다.

#### 서버에 부탁하기 (21–34줄)

```ts
 21  function draw(source: string, symbol: string, leader: string | null, day: string): Promise<Drawn> {
 22    const key = [symbol, leader ?? '', day, source].join('\n');
 23    let answer = drawn.get(key);
 24    if (!answer) {
 25      answer = runStrategy({ source, codes: [symbol], leader, from: day, to: day, cash: PLENTY, fee_pct: 0, tax_pct: 0 })
 26        .then((result) => ({ drawings: runOf({ ...result, code: result.code ?? symbol }, []).drawings, note: result.errors.map((e) => e.message).join(' ') }))
 27        .catch((e: unknown) => {
 28          drawn.delete(key);
 29          return { note: `코드가 그린 선을 불러오지 못했어요. ${e instanceof ApiError ? e.message : ''}`.trim() };
 30        });
 31      drawn.set(key, answer);
 32    }
 33    return answer;
 34  }
```

- **21–23줄** 종목, 기준 종목, 날짜, 코드를 줄바꿈으로 이어 붙인 글자를 이름표로 삼아, 기억해 둔 답이 있는지 본다. 기준 종목이 없으면(`null`) 빈 글자를 넣는다.
- **24–25줄** 없으면 시세 서버에 "이 코드를 이 종목의 이 하루에 돌려 달라"고 부탁한다. 사고팔 종목은 하나(`codes: [symbol]`)이고, 시작하는 날과 끝나는 날이 같다. 돈은 넉넉히, 수수료와 세금은 0으로 보낸다.
- **26줄** 답이 오면 `runOf`로 바꿔 그림(`drawings`)만 꺼낸다. 답에 종목 번호가 없으면 부탁한 종목을 넣는다. 서버가 알려 준 오류가 있으면 그 문장들을 띄어쓰기로 이어 `note`에 담는다.
- **27–30줄** 실패하면 기억을 지우고(다음에 다시 부탁할 수 있게) 까닭을 적는다.
- **31–33줄** 답이 오기 전의 **약속**을 기억해 둔다. 답을 기다리는 사이에 또 불려도 같은 약속을 돌려주므로 요청은 한 번만 나간다.

#### 화면에서 쓰는 훅 (36–48줄)

```ts
 36  /** 전략 코드가 day 에 그 종목의 차트에 그린 것. 결과에는 저장돼 있지 않아서 그 하루를 다시 돌려 얻는다 */
 37  export function useDrawings(source: string, symbol: string, leader: string | null, day: string): Drawn {
 38    const [got, setGot] = useState<{ key: string; drawn: Drawn } | null>(null);
 39    const draws = DRAWS.test(source);
 40    const key = [symbol, leader ?? '', day, source].join('\n');
 41    useEffect(() => {
 42      if (!draws) return;
 43      let left = false;
 44      void draw(source, symbol, leader, day).then((answer) => !left && setGot({ key, drawn: answer }));
 45      return () => void (left = true);
 46    }, [source, symbol, leader, day, draws, key]);
 47    return draws && got?.key === key ? got.drawn : NOTHING;
 48  }
```

- **37–38줄** 코드, 종목, 기준 종목, 볼 날짜를 받는다. 받은 답은 어느 부탁의 답인지(`key`)와 함께 둔다.
- **39–40줄** 코드에 그리기 명령이 있는지 보고, 21–22줄과 같은 방법으로 이름표를 만든다.
- **41–42줄** 그리기 명령이 없으면 부탁하지 않는다.
- **43–46줄** 부탁하고, 답이 오면 이름표와 함께 적는다. 그 사이에 이 화면이 사라졌거나 종목, 날짜, 코드가 바뀌었으면(`left`) 적지 않는다. 답은 19줄의 상자에 남아 있어서 다음에 바로 쓴다.
- **47줄** 그리기 명령이 있고, 받은 답이 지금 부탁의 것일 때만 그 답을 돌려준다. 아니면 빈 답(`NOTHING`)을 돌려준다.

<a id="f18"></a>

### 18. `pages/debug/Debugger.tsx`: 멈춘 봉 하나에 모든 칸을 맞추기

**한마디로:** 거래가 있던 하루를 봉마다 한 장씩 넘겨 보는 화면이다. "지금 몇 번째 장인지"(`at`) 하나만 정하면, 차트, 조건, 호가, 체결, 주문이 모두 그 순간의 것으로 바뀐다.

**꼭 지키는 규칙:** 화면에 보이는 값은 모두 **그 순간까지 알 수 있었던 것**이다. 결과를 이미 알고 있는 지난 일이라서, 조심하지 않으면 "아직 모르는 미래"가 화면에 새어 나온다. 차트만 조금 다르다. 멈춘 뒤의 봉과 매매 표시는 흐리게 남아 있고, "감추기"를 누르면 사라진다.

#### 가져오기 (1–19줄)

```tsx
  1  import { useEffect, useState } from 'react';
  2  import { useSearchParams } from 'react-router';
  3  import type { Backtest, DebugSession, Graph, Snapshot } from '../../api/types';
  4  import { hm, kst } from '../../format';
  5  import { Desk, useDesk } from '../../ui';
  6  import { useDrawings } from '../backtests/useDrawings';
  7  import { Book, Ticks } from './Book';
  8  import { Charts, type Later } from './Charts';
  9  import { Conditions } from './Conditions';
 10  import { DEBUG } from './desk';
 11  import { Details, type Tab } from './Details';
 12  import { ordersAt } from './frames';
 13  import { Top } from './Top';
 14  import { useFollowed } from './useFollowed';
 15  import { usePaused } from './usePaused';
 16  import { usePlayer } from './usePlayer';
 17
 18  /** 주소를 고치기 전에 기다리는 시간. 빨리 넘기는 동안 주소 표시줄이 깜빡이지 않게 한다 */
 19  const WRITE_MS = 300;
```

- **1–4줄** 훅, 주소의 물음표 뒤를 다루는 도구, 쓰는 것들의 모양, 시각을 적는 함수다.
- **5–6줄** 칸 사이를 끌어 크기를 바꿀 수 있는 책상(`Desk`)과, 전략이 그린 선([파일 17](#f17))이다.
- **7–13줄** 칸 하나하나와, 주문을 고르는 함수([파일 19](#f19))다.
- **14–16줄** 재생하는 동안에도 따라가는 자료, 멈춰 있을 때만 읽는 자료, 장을 넘기는 도구다.
- **19줄** 주소를 고치기 전에 0.3초 기다린다.

#### 받는 값 (21–26줄)

```tsx
 21  export interface DebuggerProps {
 22    session: DebugSession;
 23    backtest: Backtest | undefined;
 24    later: Later;
 25    onLater: (later: Later) => void;
 26  }
```

- **21–26줄** 거래 하나를 따라가는 데 필요한 모든 것(`session`), 이 거래가 나온 백테스트, 멈춘 봉 뒤의 봉을 흐리게 할지 숨길지(`later`)와 그것을 바꾸는 함수다.

#### 지금 몇 번째 장인지 (28–35줄)

```tsx
 28  /** 거래 하나를 봉마다 따라가는 화면. 보이는 모든 값은 멈춘 봉이 닫힌 때까지 알 수 있었던 것이다 */
 29  export function Debugger({ session, backtest, later, onLater }: DebuggerProps) {
 30    const { frames, trade, source } = session;
 31    const [params, setParams] = useSearchParams();
 32    const asked = Number(params.get('frame')); // 주소의 장 번호는 화면처럼 1부터 센다
 33    const player = usePlayer(frames.length, asked >= 1 ? asked - 1 : session.start);
 34    const { at, playing, go } = player;
 35    const frame = frames[at]!;
```

- **29–30줄** 하루의 장들(`frames`), 거래, 전략 코드를 꺼낸다. 장 하나는 봉 하나가 닫힌 순간이다.
- **31–32줄** 주소에 `?frame=12`가 있으면 그 장부터 연다. 그래서 주소를 복사해 보내면 상대도 같은 장을 본다.
- **33줄** 장을 넘기는 도구를 만든다. 화면의 번호는 1부터, 목록의 번호는 0부터 세므로 1을 뺀다. 주소에 없으면 사기 직전의 장에서 시작한다.
- **34–35줄** 지금 번호, 재생 중인지, 옮기는 함수를 꺼내고, 그 번호의 장을 고른다. **아래의 모든 칸이 이 `frame`을 본다.**

#### 주소에 적어 두기 (37–44줄)

```tsx
 37    const [number, time] = [String(at + 1), hm(frame.t)];
 38    const written = params.get('frame') === number && params.get('time') === time;
 39    useEffect(() => {
 40      if (written || playing) return;
 41      const write = () => setParams({ frame: number, time }, { replace: true, preventScrollReset: true });
 42      const timer = setTimeout(write, WRITE_MS);
 43      return () => clearTimeout(timer);
 44    }, [written, playing, number, time, setParams]);
```

- **37–38줄** 주소에 적을 번호와 시각을 만들고, 이미 그렇게 적혀 있는지 본다.
- **39–40줄** 이미 적혀 있거나 재생하는 중이면 적지 않는다.
- **41–44줄** 0.3초 동안 머물러 있으면 적는다. `replace: true`는 뒤로 가기 기록을 늘리지 않겠다는 뜻이다.

#### 그 순간의 자료 읽기 (46–48줄)

```tsx
 46    const snapshot = useFollowed<Snapshot>(`/stocks/${trade.symbol}/snapshot?at=${frame.at}`, frame.at, playing);
 47    const graph = usePaused<Graph>(`/graph/${trade.symbol}?at=${frame.at}`, frame.at, playing);
 48    const drawn = useDrawings(source, trade.symbol, backtest?.request.leader ?? null, kst(trade.buy_t).day);
```

- **46줄** 그 순간의 호가와 체결을 읽는다. 주소 끝의 `at=`이 "이 시각의 것을 달라"는 뜻이다. 재생하는 동안에도 따라간다.
- **47줄** 그때의 회사 관계를 읽는다. 오래 걸리는 것이라 멈춰 있을 때만 읽는다. 이 주소(`/graph/…`)는 아직 받을 곳이 없어서, 분석 탭과 달리 여기는 시세 서버의 `/relations`에 이어지지 않았다.
- **48줄** 전략이 그린 선을 받는다. 코드, 이 거래의 종목, 백테스트를 돌릴 때 고른 기준 종목(없으면 `null`), 산 날을 넘긴다. `??`는 앞의 값이 없을 때 뒤의 값을 쓴다는 뜻이다. [파일 17](#f17)이 그 종목의 그 하루를 다시 돌려 선을 얻는다.

#### 가리키는 코드 줄 (50–57줄)

```tsx
 50    const [tab, setTab] = useState<Tab>('orders');
 51    // 조건이나 주문의 이유를 누르면 그 줄을, 아니면 이 장에서 낸 주문의 줄을 가리킨다
 52    const [pointed, setPointed] = useState<{ at: number; line: number } | null>(null);
 53    const line = pointed?.at === at ? pointed.line : ordersAt(session.orders, frame).at(-1)?.line ?? null;
 54    function showLine(to: number) {
 55      setPointed({ at, line: to });
 56      setTab('code');
 57    }
```

- **50줄** 아래 칸에서 지금 보는 탭이다. 주문에서 시작한다.
- **52–53줄** 칠할 코드 줄이다. 조건이나 주문을 눌렀으면 그 줄이고, 아니면 이 장에서 무슨 일이 있던 마지막 주문의 줄이다. 누른 줄은 누른 그 장에서만 칠하고, 그 장으로 돌아오면 다시 칠한다.
- **54–57줄** 누르면 그 줄을 적고 코드 탭을 연다.

#### 그리기 (59–74줄)

```tsx
 59    return (
 60      <>
 61        <Top {...{ session, backtest, player }} />
 62        <Desk
 63          desk={useDesk(DEBUG)}
 64          panels={{
 65            charts: <Charts {...{ session, frame, drawn, later, onLater }} onGo={go} />,
 66            lights: <Conditions {...{ session, frame }} onLine={showLine} />,
 67            book: <Book from={snapshot} />,
 68            ticks: <Ticks trade={trade} from={snapshot} />,
 69            more: <Details {...{ session, at, tab, line, graph }} asked={pointed} onTab={setTab} onLine={showLine} />,
 70          }}
 71        />
 72      </>
 73    );
 74  }
```

- **59–61줄** 맨 위 줄이다. 거래의 이름, 재생 단추, 다음 주문까지 건너뛰는 단추, 하루의 다른 시각으로 옮기는 막대가 있다.
- **62–71줄** 칸 다섯 개를 이름을 붙여 책상에 놓는다. 차트, 조건, 호가, 체결, 자세히다. 크기는 사용자가 끌어서 바꾼 대로 기억된다. 이 화면에서는 자리를 옮기지 못한다. 모든 칸이 같은 `frame`이나 같은 시각의 자료를 받는 것을 볼 수 있다.

<a id="f19"></a>

### 19. `pages/debug/frames.ts`: 그때 몰랐던 것을 가리는 계산

**한마디로:** 디버거의 계산만 모은 파일이다. 핵심은 `ordersBy`(43줄)다. 서버가 준 주문에는 체결 결과와 손익까지 다 적혀 있는데, 멈춘 장에서 아직 몰랐던 것이면 지우고 보여 준다.

#### 가져오기 (1–5줄)

```ts
  1  import type { DebugFrame, DebugSession, Epoch, Fill, Market, Order, RunEvent, Trade } from '../../api/types';
  2  import { pct, won } from '../../format';
  3  import { averagePrice } from '../../parts/trades';
  4
  5  /** 디버거의 계산. 화면에는 멈춘 장까지 알 수 있었던 것만 나오므로, 뒤의 일을 덜어 내는 일도 여기서 한다 */
```

- **1–3줄** 쓰는 것들의 모양, 숫자를 적는 함수, 평균 가격을 적는 함수다.

#### 시각으로 장 찾기 (7–11줄)

```ts
  7  /** t 에 만들어지고 있던 봉이 닫힌 장. 마지막 봉보다 뒤면 마지막 장 */
  8  export function frameAt(frames: readonly DebugFrame[], t: Epoch): number {
  9    const at = frames.findIndex((f) => f.t > t);
 10    return at < 0 ? frames.length - 1 : at;
 11  }
```

- **8–9줄** 장마다 적힌 `t`는 봉이 **닫힌** 시각이다. 그래서 주어진 시각보다 뒤에 닫힌 첫 장을 찾으면, 그 시각에 만들어지고 있던 봉이다.
- **10줄** 그런 장이 없으면(-1) 마지막 장이다. 차트에서 봉을 눌러 멈출 때 쓴다.

#### 주문에 일이 있던 장 (13–23줄)

```ts
 13  /** 이 장에서 이 주문에 무슨 일이 있었는지 */
 14  const tells = ({ events }: DebugFrame, { id }: Order) => events.some((e) => e.order_id === id);
 15
 16  /** 이 장에서 무슨 일이 있던 주문들 */
 17  export const ordersAt = (orders: readonly Order[], frame: DebugFrame) => orders.filter((o) => tells(frame, o));
 18
 19  /** n 다음에 이 주문들에 무슨 일이 있는 장. 더 없으면 null */
 20  export function nextOrder(frames: readonly DebugFrame[], orders: readonly Order[], n: number): number | null {
 21    const at = frames.findIndex((f, i) => i > n && orders.some((o) => tells(f, o)));
 22    return at < 0 ? null : at;
 23  }
```

- **14줄** 이 장의 사건 가운데 이 주문의 것이 있는지 본다. `some`은 "하나라도 있는가"다.
- **17줄** 이 장에서 무슨 일이 있던 주문만 고른다.
- **20–23줄** 다음 주문으로 건너뛰는 단추가 쓴다. 지금보다 뒤이면서 주문에 일이 있는 첫 장을 찾는다.

#### 이 장에서 한 일 (25–37줄)

```ts
 25  export interface Done extends RunEvent {
 26    /** 이 거래보다 앞이나 뒤의 일이면 그렇다고 적는다. 같은 종목을 하루에 여러 번 사고팔 수 있다 */
 27    when: string;
 28  }
 29
 30  /** 이 장에서 거래하는 종목에 한 일 */
 31  export function doneAt(frame: DebugFrame, { trade, orders }: Pick<DebugSession, 'trade' | 'orders'>): Done[] {
 32    const first = Math.min(...orders.map((o) => o.t));
 33    const when = (t: Epoch) => (t < first ? '이 거래 전' : trade.sell_t !== null && t > trade.sell_t ? '이 거래 뒤' : '');
 34    return frame.events
 35      .filter((e) => e.symbol === trade.symbol || e.symbol === null)
 36      .map((e) => ({ ...e, when: e.symbol === null ? '' : when(e.t) }));
 37  }
```

- **25–28줄** 사건에 "언제의 일인지"를 더한 모양이다.
- **31–32줄** 이 거래의 첫 주문이 나간 때를 구한다.
- **33줄** 그보다 앞이면 "이 거래 전", 판 뒤면 "이 거래 뒤"라고 적는다. 같은 종목을 하루에 여러 번 사고팔 수 있어서 구별한다.
- **34–36줄** 이 종목의 사건과, 종목과 상관없는 사건만 골라 적는다.

#### ordersBy: 그때까지 알 수 있었던 주문 (39–51줄)

```ts
 39  /**
 40   * n번째 장까지 알 수 있었던 주문. 주문에는 끝난 뒤의 결과까지 적혀 있으므로, 아직 내지 않은 주문은 빼고
 41   * 결과가 나오지 않은 주문은 기다리는 중으로 되돌린다.
 42   */
 43  export function ordersBy(orders: readonly Order[], frames: readonly DebugFrame[], n: number): Order[] {
 44    return orders.flatMap((o): Order[] => {
 45      const made = frames.findIndex((f) => tells(f, o));
 46      if (made < 0 || made > n) return [];
 47      if (frames.findLastIndex((f) => tells(f, o)) <= n) return [o];
 48      const unknown = { filled: 0, avg_price: null, fills: [], fee: 0, tax: 0, pnl: null, pnl_pct: null, note: '' };
 49      return [{ ...o, status: 'open', ...unknown }];
 50    });
 51  }
```

- **43–44줄** 주문, 장들, 멈춘 장의 번호 `n`을 받아 주문을 하나씩 본다.
- **45줄** 이 주문이 처음 나오는 장을 찾는다.
- **46줄** 그 장이 아직 오지 않았으면 이 주문은 없는 것처럼 뺀다.
- **47줄** 이 주문에 관한 **마지막** 일까지 지났으면, 결과를 다 알 때이므로 있는 그대로 보여 준다.
- **48–49줄** 그 사이면 결과를 모르는 때다. 체결 수량, 평균 가격, 수수료, 손익을 모두 비우고 "기다리는 중"으로 바꾼다. `...o` 뒤에 적은 값이 앞의 값을 덮는다.

#### 시장 등락률의 선 (53–58줄)

```ts
 53  /** 시장 등락률의 선. 차트는 점을 봉이 시작한 시각에 맞춘다. interval 은 전략이 보는 봉의 길이(분) */
 54  export const marketLine = (frames: readonly DebugFrame[], market: Market, interval: number): [Epoch, number][] =>
 55    frames.flatMap(({ t, market_pct }): [Epoch, number][] => {
 56      const value = market_pct[market];
 57      return value === null ? [] : [[t - interval * 60, value]];
 58    });
```

- **54–57줄** 장마다 코스피나 코스닥의 등락률을 뽑아 선으로 만든다. 장의 시각은 봉이 닫힌 때이고 차트는 봉이 시작한 때를 쓰므로, 봉의 길이만큼 뺀다.

#### 산 가격을 설명하는 말 (60–74줄)

```ts
 60  const HOW: Record<Fill['basis'], string> = {
 61    book: '주문이 닿은 순간 팔겠다고 나와 있던 가격 가운데 싼 것부터 샀어요.',
 62    trade: '그 순간의 호가가 없어서, 직전 가격보다 한 호가 비싸게 산 것으로 셈했어요.',
 63    limit: '바로 사지 못한 수량은 한도 가격에 걸어 두었고, 그보다 싸게 거래된 때에 그 가격으로 산 것으로 셈했어요.',
 64  };
 65
 66  /** 신호가 난 가격과 실제로 산 가격의 차이, 그리고 산 가격을 어떻게 셈했는지 */
 67  export function boughtWords(trade: Pick<Trade, 'signal_price' | 'buy_price'>, fills: Pick<Fill, 'basis'>[]): string {
 68    const { signal_price: signal, buy_price: paid } = trade;
 69    const gap = paid - signal;
 70    const how = [...new Set(fills.map((f) => HOW[f.basis]))].join(' ');
 71    if (gap === 0) return `신호가 난 가격 그대로 ${won(paid)}에 샀어요. ${how}`;
 72    const far = `${averagePrice(Math.abs(gap))}(${size((gap / signal) * 100)}) ${gap > 0 ? '비싸게' : '싸게'}`;
 73    return `신호가 난 가격은 ${won(signal)}, 산 가격은 ${averagePrice(paid)}이라 한 주에 ${far} 샀어요. ${how}`;
 74  }
```

- **60–64줄** 산 가격을 어떻게 셈했는지 세 가지 방법을 말로 적어 둔 표다.
- **67–70줄** 신호가 난 가격과 실제로 산 가격의 차이를 구하고, 쓰인 방법의 설명을 겹치지 않게 모은다.
- **71–73줄** 차이가 없으면 짧게, 있으면 얼마나 비싸게 또는 싸게 샀는지 적는다.

#### 판 가격을 설명하는 말 (76–93줄)

```ts
 76  /** 판 가격과 산 가격의 차이에서 손익까지. signal 은 팔기로 한 순간의 가격이다 */
 77  export function soldWords({ buy_price, sell_price, cost, pnl, pnl_pct }: Trade, signal: number | null): string {
 78    if (sell_price === null) return '';
 79    const change = (sell_price / buy_price - 1) * 100;
 80    const where = change === 0 ? '산 가격과 같은' : `산 가격보다 ${size(change)} ${change > 0 ? '높은' : '낮은'}`;
 81    return `${where} ${averagePrice(sell_price)}에 팔았어요. ${signal === null ? '' : `${missedBy(signal, sell_price)} `}`
 82      + `수수료와 세금 ${won(cost)}을 빼면 ${pnl < 0 ? '손실' : '이익'}은 ${won(Math.abs(pnl))}(${pct(pnl_pct)})이에요.`;
 83  }
 84
 85  /** 팔기로 한 순간의 가격과 실제로 판 가격의 차이 */
 86  function missedBy(signal: number, got: number): string {
 87    if (got === signal) return '팔기로 한 순간의 가격 그대로예요.';
 88    const far = `${averagePrice(Math.abs(got - signal))}(${size((got / signal - 1) * 100)})`;
 89    return `팔기로 한 순간의 가격은 ${averagePrice(signal)}이라 한 주에 ${far} ${got < signal ? '싸게' : '비싸게'} 팔렸어요.`;
 90  }
 91
 92  /** 부호를 뗀 퍼센트. 방향은 "높은", "싸게" 같은 말로 적는다 */
 93  const size = (v: number) => `${Math.abs(v).toFixed(2)}%`;
```

- **77–78줄** 아직 팔지 않았으면 빈 글자다.
- **79–80줄** 산 가격보다 몇 % 높게 또는 낮게 팔았는지 적는다.
- **81–82줄** 팔기로 한 순간의 가격과의 차이, 수수료와 세금을 뺀 손익을 이어 적는다.
- **86–90줄** 팔기로 한 순간의 가격과 실제로 판 가격의 차이를 말로 바꾼다.
- **93줄** 부호를 뗀 퍼센트다. 오르고 내린 방향은 "높은", "싸게" 같은 말이 맡는다.

<a id="part7"></a>

## 7부. 실행 상황 (파일 22–24)

실행 상황은 켜 둔 전략(모의투자)이 지금 무엇을 하고 있는지 보는 화면이다. 차트, 조건별 신호등, 전략의 판단, 사고판 기록이 한 화면에 있고, 전략 화면 안에서 열린다.

**가장 중요한 점: 전략의 시계는 화면이 아니라 서버에 있다.** 전략을 돌리는 것은 서버다. 화면은 서버가 보내는 바뀐 부분을 받아(파일 22) 갖고 있던 것에 합치고(파일 23) 차트에 그린다(파일 24). 화면이 스스로 시간을 흘려 보내는 코드는 없다.

지난 하루를 다시 틀어 보던 하루 재생 화면은 없앴고, 그래서 번호 20과 21은 비어 있다. 저장해 둔 하루를 재생하는 것은 테스트에 해당해서 화면에는 만들지 않기로 했다. 지난 시세로 전략을 돌려 보는 일은 백테스트([6부](#part6))가 맡는다.

<a id="f22"></a>

### 22. `pages/runs/runFeed.ts`: 전부 한 번 읽고, 그 뒤로는 바뀐 부분만 받기

**한마디로:** 켜 둔 전략의 실행 하나를 따라간다. 처음에는 HTTP로 전부 읽고, 그 뒤로는 WebSocket으로 **바뀐 부분**(조각)만 받아 합친다. 조각을 놓쳤으면 전부 다시 읽는다.

**왜 이렇게 하나:** 실행 하나에는 주문, 거래, 사건, 그림이 모두 들어 있어서 크다. 바뀔 때마다 전부 보내면 낭비이고, 조각만 믿으면 하나를 놓쳤을 때 틀린 화면이 계속 남는다. 그래서 둘을 섞는다.

**흐름:** 먼저 듣기 시작한다 → 전부 읽는다 → 첫 조각이 오면 전부 한 번 더 읽는다 → 읽는 사이에 온 조각은 모아 둔다 → 다 읽으면 모아 둔 조각을 합친다 → 그 뒤로는 오는 대로 합친다.

[파일 5](#f05)의 봉 읽기와 뼈대가 같다. 그쪽을 읽었으면 금방 읽힌다.

#### 가져오기와 상태의 모양 (1–11줄)

```ts
  1  import { api, ApiError } from '../../api/client';
  2  import { listen, onReconnect } from '../../api/live';
  3  import type { Run, RunPatch } from '../../api/types';
  4  import { catchUp, missed, viewOf, type RunView } from './merge';
  5
  6  export interface RunState {
  7    /** 처음 읽기 전에는 null */
  8    view: RunView | null;
  9    /** 마지막 읽기가 실패했다. 보던 것은 그대로 있지만 다시 읽기 전까지 바뀌지 않는다 */
 10    error: ApiError | null;
 11  }
```

- **1–3줄** 요청 보내기, 채널 듣기, 실행과 조각의 모양이다.
- **4줄** 조각을 합치는 함수들이다. [파일 23](#f23)에 있다.
- **6–11줄** 화면이 받는 것이다. 합친 실행(`view`)과 마지막 읽기가 실패한 까닭이다.

#### 기억하는 것 (13–27줄)

```ts
 13  /**
 14   * 실행 하나를 따라간다. 먼저 채널을 듣고, 전부 읽고, 그 사이에 온 조각을 합친다.
 15   * 조각은 한 번만 오므로 놓쳤을 수 있을 때마다 전부 다시 읽는다. 되감았을 때, 다시 이어졌을 때, 사건의 번호를 건너뛰었을 때다.
 16   */
 17  export class RunFeed {
 18    private state: RunState = { view: null, error: null };
 19    private reading: AbortController | null = null;
 20    /** 읽는 사이에 온 조각 */
 21    private waiting: RunPatch[] = [];
 22    /** 채널로 조각이 하나라도 왔는지. 그 전에 읽은 것은 구독보다 먼저 닿아, 그 사이의 조각이 빠졌을 수 있다 */
 23    private heard = false;
 24    private stop: (() => void) | null = null;
 25    private readonly readers = new Set<() => void>();
 26
 27    constructor(readonly id: number) {}
```

- **17–19줄** 지금 상태와, 가 있는 요청을 그만두게 할 끈이다. 요청이 없으면 `null`이다.
- **21줄** 읽는 사이에 온 조각을 모아 두는 곳이다.
- **23줄** 채널로 조각이 하나라도 왔는지다. 왔다면 구독이 서버에 닿은 것이 확실하다.
- **24–27줄** 그만 들을 때 부를 함수, 바뀌면 불러 줄 함수들, 실행의 번호다.

#### 보기 시작하고 그만 보기 (29–47줄)

```ts
 29    readonly get = () => this.state;
 30
 31    readonly subscribe = (f: () => void) => {
 32      this.readers.add(f);
 33      this.stop ??= this.start();
 34      return () => {
 35        this.readers.delete(f);
 36        // 화면을 옮기면 곧바로 다시 듣는 일이 많아서, 조금 뒤에도 아무도 없을 때만 끊는다
 37        setTimeout(() => {
 38          if (this.readers.size) return;
 39          this.stop?.();
 40          this.stop = null;
 41        }, 1_000);
 42      };
 43    };
 44
 45    get idle() {
 46      return this.stop === null;
 47    }
```

- **29–33줄** 화면이 등록하면 시작한다. 이미 시작했으면 그대로 둔다.
- **34–43줄** 그만 볼 때다. 1초 뒤에도 아무도 없으면 끊는다.
- **45–47줄** 쉬는 중인지다.

#### 시작하기 (49–61줄)

```ts
 49    private start(): () => void {
 50      const again = () => {
 51        this.heard = false;
 52        this.reload();
 53      };
 54      const offs = [listen(`run:${this.id}`, this.onPatch), onReconnect(again)];
 55      again();
 56      return () => {
 57        offs.forEach((off) => off());
 58        this.reading?.abort();
 59        this.reading = null;
 60      };
 61    }
```

- **49–53줄** 처음부터 다시 읽는 함수다. "아직 조각을 받은 적 없다"로 되돌린다.
- **54–55줄** **듣기를 먼저** 시작하고 나서 읽는다. 거꾸로 하면 읽은 뒤 듣기 전에 지나간 조각을 영영 놓친다. 연결이 끊겼다 이어졌을 때도 처음부터 다시 한다.
- **56–60줄** 그만둘 때 듣기를 멈추고 가 있던 요청을 버린다.

#### 전부 읽기 (63–83줄)

```ts
 63    /** 전부 다시 읽는다. 보던 것은 새것이 올 때까지 그대로 둔다. */
 64    readonly reload = () => {
 65      this.reading?.abort();
 66      const turn = new AbortController();
 67      this.reading = turn;
 68      api.get<Run>(`/runs/${this.id}`, turn.signal).then(
 69        (run) => {
 70          if (this.reading !== turn) return;
 71          this.reading = null;
 72          const patches = this.waiting;
 73          this.waiting = [];
 74          this.publish({ view: catchUp(viewOf(run), patches), error: null });
 75        },
 76        (e: unknown) => {
 77          if (this.reading !== turn) return;
 78          this.reading = null;
 79          this.waiting = []; // 다음에 읽으면 그 안에 들어 있다
 80          this.publish({ view: this.state.view, error: e instanceof ApiError ? e : new ApiError(String(e), 0) });
 81        },
 82      );
 83    };
```

- **64–67줄** 앞의 요청이 있으면 버리고 새 끈을 만든다.
- **68–70줄** 전부 읽는다. 답이 왔을 때 더 새로운 요청이 있으면 이 답은 버린다.
- **71–74줄** 모아 둔 조각을 꺼내 읽은 것에 합치고 화면에 알린다. `viewOf(run)`이 읽은 실행을 화면이 들고 있을 모양으로 바꾸고, `catchUp`이 그 위에 조각을 합친다.
- **76–81줄** 실패했으면 모아 둔 조각을 버리고 까닭을 적는다. 보던 화면은 그대로 둔다.

#### 조각이 왔을 때 (85–102줄)

```ts
 85    private readonly onPatch = (patch: RunPatch) => {
 86      const { view, error } = this.state;
 87      // 처음 온 조각이면 구독이 이제야 닿은 것이고, 되감았으면 그 전에 읽은 것은 모두 낡았다. 읽던 것도 버리고 다시 읽는다
 88      const stale = !this.heard || patch.reload === true;
 89      this.heard = true;
 90      if (!stale && !this.reading && !error && view && !missed(view.run, patch)) {
 91        this.publish({ view: catchUp(view, [patch]), error: null });
 92        return;
 93      }
 94      this.waiting = patch.reload ? [patch] : [...this.waiting, patch];
 95      if (stale || !this.reading) this.reload();
 96    };
 97
 98    private publish(state: RunState) {
 99      this.state = state;
100      this.readers.forEach((f) => f());
101    }
102  }
```

- **85–86줄** 조각이 올 때마다 불린다.
- **88–89줄** 처음 온 조각이거나 서버가 "전부 다시 읽어라"고 했으면(`reload`), 갖고 있던 것을 믿을 수 없다. 서버가 실행을 처음부터 다시 채웠을 때 그렇게 온다.
- **90–93줄** 믿을 수 있고, 읽는 중도 아니고, 빠뜨린 것도 없으면 바로 합치고 끝낸다. **평소에는 늘 이 길로 간다.**
- **94줄** 아니면 조각을 모아 둔다. "전부 다시 읽어라"는 조각이면 앞의 조각은 쓸모없으므로 이것만 남긴다.
- **95줄** 갖고 있던 것을 믿을 수 없으면, 읽던 것도 버리고 전부 다시 읽는다. 그 밖에는 이미 읽는 중이면 그 답을 기다리고, 읽는 중이 아닐 때만 새로 읽는다.
- **98–101줄** 상태를 바꾸고 화면에 알린다.

<a id="f23"></a>

### 23. `pages/runs/merge.ts`: 조각을 합치는 규칙

**한마디로:** 갖고 있는 실행에 새로 온 조각을 어떻게 합칠지 적은 규칙집이다. 모두 "옛것과 조각을 넣으면 새것이 나오는" 계산이고, 같은 조각을 두 번 넣어도 결과가 같다.

**먼저 볼 것:** `pages/runs/merge.test.ts`에 상황마다 결과가 어떻게 되는지 한국어 문장으로 적혀 있다.

#### 화면이 들고 있는 것 (1–9줄)

```ts
  1  import type { Drawings, Epoch, Run, RunPatch } from '../../api/types';
  2
  3  /** 화면이 들고 있는 실행 하나. 서버의 Run 에 그 뒤로 온 조각을 합친 것이다. */
  4  export interface RunView {
  5    run: Run;
  6  }
  7
  8  /** 서버에서 전부 읽은 실행으로 바꾼다. */
  9  export const viewOf = (run: Run): RunView => ({ run });
```

- **1줄** 쓰는 것들의 모양이다. `Run`은 서버가 주는 실행 하나, `RunPatch`는 조각 하나다.
- **4–6줄** 화면이 들고 있는 것이다. 서버가 준 실행에 조각을 합친 것(`run`) 하나뿐이다. 봉은 여기에 없다. 차트가 [파일 5](#f05)의 방식으로 따로 읽는다.
- **9줄** 서버에서 전부 읽은 실행을 이 모양으로 감싼다. 다시 읽을 때마다 앞에 들고 있던 것은 버리고 새로 읽은 것으로 바꾼다.

#### 조각 하나 합치기 (11–28줄)

```ts
 11  /** 실행 중에 온 조각 하나를 합친다. 같은 조각을 두 번 합쳐도 결과가 같다. */
 12  export function apply(view: RunView, patch: RunPatch): RunView {
 13    const { run } = view;
 14    const next: Run = {
 15      ...run,
 16      clock: patch.clock, status: patch.status, status_note: patch.status_note, speed: patch.speed,
 17      lights: put(run.lights, patch.lights, (l) => l.id),
 18      met: patch.met === undefined ? run.met : patch.met, // null 도 값이다. 사지 않는 전략이라는 뜻이다
 19      events: put(run.events, patch.events, (e) => e.seq),
 20      orders: put(run.orders, patch.orders, (o) => o.id),
 21      trades: put(run.trades, patch.trades, (t) => t.no),
 22      drawings: patch.drawings ? addDrawings(run.drawings, patch.drawings) : run.drawings,
 23      account: patch.account ?? run.account,
 24      market_pct: patch.market_pct ?? run.market_pct,
 25      market: patch.market_pct ? addMarket(run.market, patch.clock, patch.market_pct.KOSPI) : run.market,
 26    };
 27    return { ...view, run: next };
 28  }
```

- **12–15줄** 갖고 있던 실행을 그대로 베낀 다음, 조각에 있는 것만 덮어쓴다.
- **16줄** 시계, 상태, 빠르기는 조각에 언제나 있으므로 그대로 바꾼다.
- **17줄** 조건별 신호등은 `id`가 같은 것을 바꾼다.
- **18줄** 마지막으로 판단한 봉에서 사는 조건이 모두 맞은 종목(`met`)이다. 조각에 아예 없으면 앞의 것을 쓴다. `null`은 "사지 않는 전략"이라는 뜻이 있는 값이므로 없는 것과 구별한다.
- **19–21줄** 사건, 주문, 거래는 번호가 같은 것을 바꾸고 새것은 뒤에 붙인다.
- **22–24줄** 그림, 계좌, 시장 등락률은 조각에 있을 때만 바꾼다.
- **25줄** 조각에 시장 등락률이 있으면 코스피 선의 뒤에 값 하나를 잇는다.
- **27줄** 바뀐 실행을 넣은 새 묶음을 돌려준다. 받은 묶음은 고치지 않는다.

#### 읽는 사이에 온 조각, 빠뜨린 조각 (30–40줄)

```ts
 30  /** 전부 읽는 사이에 온 조각을 합친다. 그보다 먼저 만들어진 조각은 이미 들어 있으므로 버린다. */
 31  export function catchUp(view: RunView, patches: readonly RunPatch[]): RunView {
 32    const from = view.run.clock;
 33    return patches.reduce((v, p) => (p.clock >= from ? apply(v, p) : v), view);
 34  }
 35
 36  /** 조각을 놓쳤는지. 사건의 번호는 하나씩 커지므로 건너뛰었으면 그 사이의 것을 받지 못한 것이다. */
 37  export function missed(run: Run, patch: RunPatch): boolean {
 38    const next = patch.events?.[0];
 39    return next !== undefined && next.seq > (run.events.at(-1)?.seq ?? 0) + 1;
 40  }
```

- **31–34줄** 모아 둔 조각을 차례로 합친다. 조각의 시계가 읽은 때와 같거나 뒤면 합치고, 앞이면 이미 들어 있는 것이므로 버린다. `reduce`는 앞의 결과에 다음 조각을 합치기를 되풀이한다.
- **37–40줄** 빠뜨린 조각이 있는지 본다. 사건의 번호는 1씩 커지므로, 마지막 번호가 7인데 9가 왔으면 8을 놓친 것이다.

#### 차트에 넣을 것 (42–52줄)

```ts
 42  // ---- 차트에 넣을 것 ---------------------------------------------------------------
 43
 44  /**
 45   * 차트에 겹칠 코스피 선. 서버는 분이 끝난 시각에 적고 차트는 봉이 시작한 시각에 놓으므로 1분을 당긴다.
 46   * 지금 만들어지는 봉의 값은 봉이 끝나야 알 수 있어서, 마지막으로 아는 값을 둔다. 전략의 시계는 몇 초 늦어서
 47   * 새 봉이 먼저 생기므로 그다음 봉까지 둔다.
 48   */
 49  export function marketLine(points: Run['market']): [Epoch, number][] {
 50    const last = points.at(-1);
 51    return last ? [...points.map(([t, v]): [Epoch, number] => [t - 60, v]), last, [last[0] + 60, last[1]]] : [];
 52  }
```

- **49–52줄** 코스피 선을 만든다. 서버는 분이 **끝난** 시각에 적고 차트는 봉이 **시작한** 시각에 놓으므로 60초를 뺀다. 지금 만들어지는 봉의 값은 그 봉이 끝나야 알 수 있어서, 마지막으로 아는 값을 뒤에 두 번 이어 둔다. 전략의 시계가 몇 초 늦어 새 봉이 먼저 생기기 때문에 그다음 봉의 자리까지 둔다. 값이 하나도 없으면 빈 목록이다.

#### 목록 합치기 (54–72줄)

```ts
 54  // ---- 조각 합치기 ----------------------------------------------------------------
 55
 56  /** 같은 열쇠의 것은 바꾸고 새것은 뒤에 붙인다. 새것이 없으면 받은 목록을 그대로 돌려줘서 다시 그리지 않게 한다. */
 57  function put<T>(
 58    list: T[],
 59    fresh: readonly T[] | undefined,
 60    key: (x: T) => string | number,
 61    merge: (old: T, now: T) => T = (_, now) => now,
 62  ): T[] {
 63    if (!fresh?.length) return list;
 64    const out = [...list];
 65    const places = new Map(out.map((x, i) => [key(x), i]));
 66    for (const now of fresh) {
 67      const i = places.get(key(now));
 68      if (i === undefined) places.set(key(now), out.push(now) - 1);
 69      else out[i] = merge(out[i]!, now);
 70    }
 71    return out;
 72  }
```

이 파일의 도구다. 위와 아래에서 거듭 쓴다.

- **57–62줄** 갖고 있던 목록, 새로 온 것들, 같은 것인지 알아볼 열쇠, 합치는 방법을 받는다. 방법을 주지 않으면 새것으로 바꾼다.
- **63줄** 새로 온 것이 없으면 받은 목록을 그대로 돌려준다. 같은 목록이면 차트를 다시 계산하지 않는다.
- **64–65줄** 목록을 베끼고, 열쇠마다 몇 번째에 있는지 적어 둔다.
- **66–70줄** 새것을 하나씩 본다. 열쇠가 없으면 뒤에 붙이고, 있으면 그 자리의 것과 합친다.
- **71줄** 새 목록을 돌려준다.

#### 그림 합치기 (74–90줄)

```ts
 74  /** 새로 그린 것을 있던 그림에 잇는다. 이어지는 배경은 같은 시작 봉에 새 끝 봉으로 온다. */
 75  function addDrawings(all: Drawings, fresh: Drawings): Drawings {
 76    const owner = (d: { id: string; symbol: string }) => `${d.id} ${d.symbol}`;
 77    return {
 78      interval: fresh.interval,
 79      plots: put(all.plots, fresh.plots, owner, (old, now) => ({
 80        ...now, points: put(old.points, now.points, ([t]) => t),
 81      })),
 82      hlines: put(all.hlines, fresh.hlines, (h) => h.id),
 83      highlights: put(all.highlights, fresh.highlights, owner, (old, now) => ({
 84        ...now, ranges: put(old.ranges, now.ranges, ([from]) => from),
 85      })),
 86      marks: put(all.marks, fresh.marks, owner, (old, now) => ({
 87        ...now, times: put(old.times, now.times, (t) => t),
 88      })),
 89    };
 90  }
```

- **75–76줄** 그림은 구별하는 글자(`id`)와 종목이 모두 같아야 같은 것이다. 차트에 적히는 이름(`name`)으로 보지 않는다.
- **78줄** 값 하나가 몇 분짜리인지는 새로 온 것을 쓴다.
- **79–81줄** 선은 점의 시각을 열쇠로 이어 붙인다.
- **82줄** 가로선은 `id`만으로 구별한다.
- **83–88줄** 배경은 시작한 시각을, 표시는 찍힌 시각을 열쇠로 이어 붙인다. 이어지는 배경은 시작이 같고 끝만 늘어난 것으로 오므로, 같은 자리의 것이 바뀐다.

#### 코스피 잇기 (92–99줄)

```ts
 92  /** 분이 끝나고 이만큼(초) 뒤에 그 분의 값이 정해진다 */
 93  const GRACE_S = 2;
 94
 95  /** 조각에는 막 끝난 분의 코스피 하나만 온다. 서버가 처음에 준 선의 뒤에 잇는다. */
 96  function addMarket(line: Run['market'], clock: Epoch, value: number | null): Run['market'] {
 97    const t = Math.floor((clock - GRACE_S) / 60) * 60;
 98    return value === null || t <= (line.at(-1)?.[0] ?? -Infinity) ? line : [...line, [t, value]];
 99  }
```

- **93줄** 분이 끝나고 2초 뒤에 그 분의 값이 정해진다.
- **96–99줄** 시계에서 2초를 빼고 분 단위로 내려, 어느 분의 값인지 구한다. 값이 없거나 이미 있는 분이면 받은 선을 그대로 돌려주고, 아니면 뒤에 붙인다.

<a id="f24"></a>

### 24. `pages/runs/RunCharts.tsx`: 실행의 종목을 차트 두 개로 보여 주기

**한마디로:** 조건을 보는 종목과 사고파는 종목의 차트를 위아래로 놓는다. 봉은 [파일 5](#f05)의 방식으로 읽는다. 도는 실행이면 실시간으로 받고, 끝난 실행이면 멈춘 시각까지의 봉만 쓴다. 그 위에 전략이 그린 것과 주문, 코스피 선을 얹는다.

**먼저 볼 것:** 58줄의 `OneChart`에서 63–64줄이다. 봉을 어디서 얻는지가 그 두 줄에 있고, 나머지는 이름과 가격을 적는 일이다.

#### 가져오기 (1–10줄)

```tsx
  1  import { useEffect, useRef, useState, type ReactNode } from 'react';
  2  import type { Epoch, Position, StrategySymbol } from '../../api/types';
  3  import { Chart, newStudy, useCandles, type Compare } from '../../chart';
  4  import { kstEpoch, num } from '../../format';
  5  import { dealtOn, drawnOn } from '../../parts/drawn';
  6  import { DrawingLegend } from '../../parts/DrawingLegend';
  7  import { Button, Change, Panel, Price, Select, StockLink } from '../../ui';
  8  import type { RunView } from './merge';
  9  import styles from './RunCharts.module.css';
 10  import { isOver, pricedAt } from './words';
```

- **1–3줄** 훅, 쓰는 것들의 모양, 차트와 봉 읽기([파일 5](#f05)를 쓰는 훅)다.
- **4–7줄** 시각과 숫자, 그린 것을 고르는 함수, 범례, 화면 부품이다.
- **8–10줄** 화면이 들고 있는 실행의 모양([파일 23](#f23)), 꾸밈, 끝난 실행인지 보는 함수(`isOver`)와 가격 옆에 적을 말을 정하는 함수(`pricedAt`)다.

#### 받는 값과 정해 둔 것 (12–25줄)

```tsx
 12  export interface RunChartsProps {
 13    view: RunView;
 14    market: Compare | undefined;
 15    /** 고른 주문의 시각. 그 봉으로 옮기고, 없으면 끝난 실행은 그날 하루를 모두 보여 준다 */
 16    focus: Epoch | null;
 17    /** 고른 주문에서 하루 전체로 돌아간다 */
 18    onWhole: () => void;
 19    /** 차트에 그린 것을 누르면 코드의 그 줄을 보여 준다 */
 20    onLine: (line: number) => void;
 21  }
 22
 23  const VOLUME = [newStudy('volume')];
 24  /** 차트가 이보다 낮으면(px) 글자와 여백을 줄인 모양으로 그린다 */
 25  const ROOMY = 240;
```

- **12–21줄** 합친 실행, 코스피 선, 고른 주문의 시각, 하루 전체로 돌아가는 함수, 코드의 줄을 보여 주는 함수다.
- **23줄** 거래량 칸 하나를 켠 지표 목록이다.
- **25줄** 차트가 240픽셀보다 낮으면 글자와 여백을 줄인다.

#### 차트 두 개 놓기 (27–45줄)

```tsx
 27  /** 조건을 보는 종목과 사고파는 종목의 차트를 위아래로 놓는다. 시각이 맞물려 있어 무엇이 먼저였는지 보인다. */
 28  export function RunCharts({ view, market, focus, onWhole, onLine }: RunChartsProps) {
 29    const { symbols, orders } = view.run;
 30    const watch = symbols.filter((s) => s.role === 'watch');
 31    const trade = symbols.filter((s) => s.role === 'trade');
 32    const lately = orders.at(-1)?.symbol; // 고르지 않았으면 마지막으로 주문한 종목을 따라간다
 33    const common = { view, market, focus, onLine, lately };
 34    const back = focus !== null && (
 35      <Button size="s" className={styles.whole} onClick={onWhole}>하루 전체 보기</Button>
 36    );
 37    return (
 38      <Panel flush aria-label="차트" className={styles.charts}>
 39        {watch.length > 0 && <OneChart {...common} stocks={watch} volume>{back}</OneChart>}
 40        {trade.length > 0 && (
 41          <OneChart {...common} stocks={trade} volume={watch.length === 0}>{watch.length === 0 && back}</OneChart>
 42        )}
 43      </Panel>
 44    );
 45  }
```

- **28–31줄** 종목을 조건을 보는 것(`watch`)과 사고파는 것(`trade`)으로 나눈다.
- **32줄** 마지막으로 주문한 종목이다. 사용자가 고르지 않았으면 이 종목을 따라간다.
- **33–36줄** 두 차트에 함께 줄 값과, 주문을 고른 동안에만 나오는 "하루 전체 보기" 단추다.
- **37–44줄** 위에 보는 종목, 아래에 사고파는 종목을 놓는다. 거래량은 위에만 두어, 아래 차트의 봉을 크게 그린다.

#### 차트 하나가 받는 값 (47–56줄)

```tsx
 47  interface OneChartProps extends Omit<RunChartsProps, 'onWhole'> {
 48    /** 하나를 골라 볼 종목들 */
 49    stocks: StrategySymbol[];
 50    /** 마지막으로 주문한 종목 */
 51    lately: string | undefined;
 52    /** 거래량 칸을 둘지. 두 차트를 쌓을 때는 위에만 두어 사고파는 종목의 봉을 크게 그린다 */
 53    volume: boolean;
 54    /** 차트 위에 띄울 버튼 */
 55    children: ReactNode;
 56  }
```

- **47–56줄** 위의 값에 네 가지를 더한다. 고를 수 있는 종목들, 마지막으로 주문한 종목, 거래량 칸을 둘지, 차트 위에 띄울 단추다.

#### 봉 읽기와 가격 (58–73줄)

```tsx
 58  function OneChart({ view, market, focus, onLine, stocks, lately, volume, children }: OneChartProps) {
 59    const { run } = view;
 60    const [picked, setPicked] = useState<string | null>(null);
 61    const [box, roomy] = useRoomy();
 62    const stock = stocks.find((s) => s.symbol === (picked ?? lately)) ?? stocks[0]!;
 63    const candles = useCandles(stock.symbol, '1m', { at: isOver(run) ? run.clock : null });
 64    const { bars } = candles;
 65    const last = bars.at(-1);
 66    const open = kstEpoch(run.day, '09:00');
 67    // 전일 종가를 받지 못했으면 어제의 마지막 가격이 전일 종가다
 68    const prevClose = candles.prevClose ?? candles.bars.findLast((b) => b[0] < open)?.[4] ?? null;
 69    const opened = candles.prevClose !== null || (last !== undefined && last[0] >= open);
 70    const change = last && opened && prevClose ? (last[4] / prevClose - 1) * 100 : null;
 71    const held = run.account.positions.find((p) => p.symbol === stock.symbol && p.run_id === run.id);
 72    const when = pricedAt(run, last?.[0]);
 73    const drawn = drawnOn(run.drawings, stock.symbol).length + dealtOn(run.orders, stock.symbol).length > 0;
```

- **58–62줄** 볼 종목을 정한다. 사용자가 고른 것, 마지막으로 주문한 것, 첫 번째 것 순서다.
- **63줄** 1분봉을 읽는다. 끝난 실행이면(`isOver`) 멈춘 시각(`run.clock`)을 `at`으로 준다. 그러면 그 시각까지 끝난 봉만 오고 실시간으로 바뀌지 않는다. 도는 실행이면 `null`을 주어 실시간으로 받는다.
- **64줄** 읽은 봉을 그대로 쓴다. 조각으로 받은 봉을 뒤에 붙이는 일은 이제 없다.
- **65–66줄** 마지막 봉과, 그날 장이 열린 시각이다.
- **68줄** 전일 종가를 구한다. 받지 못했으면 어제의 마지막 봉에서 읽는다.
- **69–70줄** 그날(`run.day`) 장이 열린 뒤에만 등락률을 셈한다. (지금 가격 ÷ 전일 종가 − 1) × 100이다.
- **71–73줄** 이 실행이 갖고 있는 주식, 가격 옆에 적을 말, 차트에 그린 것이 있는지다. 가격 옆의 말은 끝난 실행에서만 나온다. "전일 종가", "15:30 종가", "14:20 가격"처럼 그 가격이 언제 것인지 적는다.

#### 그리기: 이름과 가격 (75–95줄)

```tsx
 75    return (
 76      <section aria-label={`${stock.name} 차트`} className={styles.one}>
 77        <header className={styles.head}>
 78          {stocks.length > 1 ? (
 79            <Select
 80              label="차트에 볼 종목" hideLabel size="s" value={stock.symbol} onChange={setPicked}
 81              options={stocks.map((s) => ({ value: s.symbol, label: s.name }))}
 82            />
 83          ) : (
 84            <StockLink stock={stock} mark={0} className={styles.name} />
 85          )}
 86          <Price value={last?.[4]} by={change} unit className={styles.price} />
 87          <Change pct={change} className={styles.change} />
 88          {when && <span className={styles.when}>{when}</span>}
 89          {held && <Held position={held} />}
 90          {drawn && (
 91            <div className={styles.legend}>
 92              <DrawingLegend drawings={run.drawings} symbol={stock.symbol} orders={run.orders} onLine={onLine} />
 93            </div>
 94          )}
 95        </header>
```

- **75–85줄** 종목이 여럿이면 고르는 칸을, 하나면 이름을 적는다.
- **86–89줄** 가격, 등락률, 언제의 가격인지, 갖고 있는 주식을 적는다.
- **90–95줄** 전략이 그린 것이나 체결이 있으면 범례를 보여 준다.

#### 그리기: 차트 (96–108줄)

```tsx
 96        <div ref={box} className={styles.canvas}>
 97          <Chart
 98            symbol={stock.symbol} name={stock.name} tf="1m" bars={bars} prevClose={prevClose} live={candles.live} regular
 99            since={isOver(run) && focus === null ? open : null}
100            cursor={focus && Math.floor(focus / 60) * 60 + 60} sync="run" compact={!roomy} hideName
101            studies={volume ? VOLUME : undefined} drawings={run.drawings} orders={run.orders} compare={market}
102            loading={candles.loading} error={candles.error} onRetry={candles.reload} onNeedOlder={candles.loadOlder}
103          />
104          {children}
105        </div>
106      </section>
107    );
108  }
```

- **96–98줄** 읽은 봉과 전일 종가를 차트에 준다.
- **99줄** 끝난 실행이고 고른 주문이 없으면, 장이 열린 때부터 끝까지 한눈에 보이게 한다.
- **100줄** 고른 주문이 있으면 그 주문이 나온 분이 끝나는 시각에 멈춘다. `sync="run"`은 위아래 차트의 십자선과 구간을 묶는 이름이다.
- **101줄** 거래량, 전략이 그린 것, 주문, 코스피 선을 준다.
- **102–106줄** 읽는 중인지, 실패했는지, 다시 읽기, 옛 봉 부르기를 준다. 그 위에 "하루 전체 보기" 단추를 띄운다.

#### 상자의 높이, 보유 수량 (110–128줄)

```tsx
110  /** 상자가 큰 차트를 그릴 만큼 높은지. 창의 크기를 따라 바뀐다 */
111  function useRoomy() {
112    const box = useRef<HTMLDivElement>(null);
113    const [roomy, setRoomy] = useState(false);
114    useEffect(() => {
115      const watcher = new ResizeObserver(([entry]) => setRoomy(entry!.contentRect.height >= ROOMY));
116      watcher.observe(box.current!);
117      return () => watcher.disconnect();
118    }, []);
119    return [box, roomy] as const;
120  }
121
122  function Held({ position: { quantity, pnl, pnl_pct } }: { position: Position }) {
123    return (
124      <p className={styles.held}>
125        {num(quantity)}주 보유 <Change pct={pnl_pct} amount={pnl} />
126      </p>
127    );
128  }
```

- **111–120줄** 상자의 높이를 지켜보다가, 넉넉한지 아닌지가 바뀌면 알린다.
- **122–127줄** "10주 보유"와 손익을 적는 작은 조각이다.

<a id="part8"></a>

## 8부. 관계 그래프 (파일 25–26)

관계 그래프는 점과 선으로 되어 있다. **점**은 종목, 테마, 시장, 공시나 뉴스이고, **선**은 그 사이의 관계(납품한다, 테마에 속한다, 이 종목의 공시다)다. 서버가 한 종목을 가운데 두고 그 둘레의 점과 선을 보내 주면, 파일 25가 읽어서 화면에 나누어 주고 파일 26이 뜻대로 묶는다. 지금 시세 서버가 주는 것은 종목과 납품 관계뿐이라, 테마, 시장, 공시와 뉴스의 점은 오지 않는다. 납품 관계의 선에서 앞 회사(`from`)는 파는 쪽이고 뒤 회사(`to`)는 사는 쪽이다.

점을 화면의 어디에 놓을지는 `pages/stock/analysis/layout.ts`가, 실제로 그리는 것은 `pages/stock/analysis/Map.tsx`가 맡는다. 이 둘은 모양을 다듬는 일이라 풀이하는 파일에 넣지 않았다.

관련 이슈: [#34 관계 그래프](https://github.com/Team-FireAnt/Stock_Studio/issues/34), [#88 화면용 시세·관계](https://github.com/Team-FireAnt/Stock_Studio/issues/88)의 5번

<a id="f25"></a>

### 25. `pages/stock/Analysis.tsx`: 관계를 읽어 그림과 목록에 나누어 주기

**한마디로:** 종목 화면의 분석 탭이다. 관계를 읽어 그림과 목록에 주고, 하나를 고르면 그 관계가 무엇인지 보여 준다. 고른 것이 종목이면 과거에 함께 움직인 기록도 나온다.

**팀 API에 붙인 것:** 관계는 시세 서버의 `/relations`(#88의 5번)에서 읽는다. `state/relations.ts`의 `graphOf`가 그 답을 `Graph`의 모양으로 바꾼다. 서버는 납품 관계만 주므로 테마, 시장, 공시와 뉴스의 점은 없다. 등락률도 답에 없어서 `useChanges`가 종목 정보(`/stocks`)를 한 번 더 읽고, 한 번에 20종목까지만 읽으므로 그보다 뒤의 회사는 "시세 없음"으로 나온다. 서버가 주는 `since`(알려진 날)는 화면이 쓰지 않는다. 그림에는 서버가 준 순서대로 9곳을 그리고 나머지는 목록에서 보여 준다. 해지된 계약은 지식 그래프에 아직 반영되지 않아서, 그림 아래에 그 안내를 적는다. 과거에 함께 움직인 기록은 받을 곳이 없어 "아직 연결되지 않았어요"가 나온다.

**모양이 바뀔 때:** 지금은 **가운데 종목과 바로 이어진 종목만** 온다고 보고 만들었다. 납품사의 납품사처럼 두 단계 떨어진 종목이 오면, 그림을 보고 있을 때는 놓을 자리가 없어서 화면이 오류로 바뀌고 목록을 보고 있을 때는 그 종목이 말없이 빠진다. 그런 종목까지 보여 주기로 하면 자리를 정하는 코드부터 고쳐야 한다.

#### 가져오기 (1–19줄)

```tsx
  1  import { useEffect, useMemo, useRef, useState } from 'react';
  2  import { flushSync } from 'react-dom';
  3  import { useSearchParams } from 'react-router';
  4  import type { Graph } from '../../api/types';
  5  import { hm } from '../../format';
  6  import { useRelations } from '../../state/relations';
  7  import { useStock } from '../../state/stock';
  8  import { IconButton, Loaded, Panel, Segmented, Skeleton } from '../../ui';
  9  import { Ask } from './analysis/Ask';
 10  import { Facts } from './analysis/Facts';
 11  import { MIN_WIDTH } from './analysis/layout';
 12  import { List } from './analysis/List';
 13  import { Key, Map } from './analysis/Map';
 14  import { drawable, firstPick, partsOf, type Parts } from './analysis/parts';
 15  import { Relation, RelationBones } from './analysis/Relation';
 16  import { useChanges } from './analysis/useChanges';
 17  import { useSize } from './analysis/useSize';
 18  import { readView, writeView, type View } from './analysis/view';
 19  import styles from './Analysis.module.css';
```

- **1–8줄** 훅, 주소의 물음표 뒤를 다루는 도구, 그래프의 모양, 시각, 관계 읽기, 종목의 시세, 화면 부품이다.
- **9–19줄** 이 탭의 부품이다. 물어보기, 오늘의 사실, 그림을 그릴 수 있는 가장 좁은 너비, 목록, 그림, 나누는 함수들([파일 26](#f26)), 고른 관계, 등락률, 주소 읽고 쓰기다.

#### 읽어 오기 (21–29줄)

```tsx
 21  /** 분석 탭: 이 종목과 이어진 것들의 그림, 고른 관계의 과거 기록, 오늘의 사실과 물어보기 */
 22  export default function Analysis({ symbol }: { symbol: string }) {
 23    const graph = useRelations(symbol);
 24    const stock = useStock(symbol).data;
 25    const [params, setParams] = useSearchParams();
 26    const view = readView(params);
 27    const show = (next: Partial<View>) =>
 28      setParams(writeView({ ...view, ...next }), { replace: true, preventScrollReset: true });
 29    const changeOf = useChanges(graph.data, stock);
```

- **22–24줄** 종목 번호를 받아 관계를 읽고, 그 종목의 시세도 읽는다. 관계는 `state/relations.ts`의 `useRelations`가 시세 서버의 `/relations`에서 읽어 `Graph`의 모양으로 바꿔 준다.
- **25–28줄** 무엇을 골랐는지를 주소에 적는다. 그래서 새로 고쳐도 고른 것이 남는다. `replace: true`는 뒤로 가기 기록을 늘리지 않겠다는 뜻이다.
- **29줄** 점마다(종목, 테마, 시장) 지금 등락률을 알려 주는 함수다. 공시와 뉴스에는 등락률이 없다.

#### 고르면 그 관계로 내려가기 (30–36줄)

```tsx
 30    const relation = useRef<HTMLDivElement>(null);
 31    const [asked, setAsked] = useState(0);
 32    // 한 줄로 쌓인 화면에서는 고른 관계가 목록 아래에 있다
 33    useEffect(() => {
 34      const box = relation.current;
 35      if (asked && box && box.getBoundingClientRect().top > innerHeight * 0.6) box.scrollIntoView({ behavior: 'smooth' });
 36    }, [asked]);
```

- **30–31줄** 고른 관계가 놓인 상자와, 몇 번 골랐는지다.
- **33–36줄** 좁은 화면에서는 고른 관계가 목록 아래에 있어 보이지 않는다. 화면의 60%보다 아래에 있으면 그쪽으로 옮긴다.

#### 무엇을 고르고 그릴지 (38–46줄)

```tsx
 38    const parts = useMemo(() => graph.data && partsOf(graph.data), [graph.data]); // 가격이 바뀔 때마다 자리를 다시 정하지 않는다
 39    const node = parts && (parts.nodes.find((n) => n.id === view.see && n !== parts.center) ?? firstPick(parts));
 40    // 그림에서 뺀 종목을 골랐을 때만 그림이 바뀐다. 다른 것을 고를 때는 자리를 다시 정하지 않는다
 41    const unfolded = graph.data?.folded.find((id) => id === node?.id);
 42    const drawn = useMemo(() => graph.data && partsOf(drawable(graph.data, unfolded)), [graph.data, unfolded]);
 43    function pick(id: string) {
 44      show({ see: id, swap: false });
 45      setAsked((n) => n + 1);
 46    }
```

- **38줄** 관계를 뜻대로 나눈다. 가격이 바뀌어도 다시 하지 않고, 관계를 새로 읽었을 때만 다시 한다.
- **39줄** 고른 점을 찾는다. 주소에 적힌 것이 없거나 틀리면 처음에 골라 둘 것을 쓴다.
- **41줄** 고른 것이 "자리가 없어 그림에서 뺀 종목"인지 본다.
- **42줄** 그림에 그릴 것을 고른다. 뺀 종목을 고르거나, 골라 둔 뺀 종목에서 다른 것으로 옮길 때만 다시 계산한다. 그 밖에는 무엇을 골라도 그림이 움직이지 않는다.
- **43–46줄** 점을 고르면 주소에 적고, 고른 횟수를 늘린다.

#### 그리기 (48–69줄)

```tsx
 48    return (
 49      <div className={styles.board}>
 50        <Loaded from={graph} skeleton={<><GraphBones /><RelationBones /></>}>
 51          {({ at, note }) => parts && drawn && (
 52            <>
 53              <GraphPanel {...{ parts, drawn, changeOf, at, note }} picked={node?.id} onPick={pick} onReload={graph.reload} />
 54              <div ref={relation} className={styles.relation}>
 55                {node && <Relation {...{ parts, node, changeOf, view }} onView={show} />}
 56              </div>
 57            </>
 58          )}
 59        </Loaded>
 60        <div className={styles.side}>
 61          <Facts stock={stock} />
 62          <Ask
 63            key={symbol} symbol={symbol} name={stock?.name ?? '이 종목'}
 64            other={node?.kind === 'stock' ? node.name : undefined}
 65          />
 66        </div>
 67      </div>
 68    );
 69  }
```

- **48–51줄** `Loaded`는 읽는 동안 뼈대를, 실패하면 까닭을 보여 주고, 다 읽으면 안의 함수를 부른다.
- **52–59줄** 왼쪽에 그림이나 목록을, 그 옆에 고른 관계의 설명을 놓는다. 종목이면 과거 기록도 함께 나온다.
- **60–67줄** 오늘의 사실과 물어보기다. 종목을 고른 상태면 그 이름도 물어보기에 건넨다. `key`가 바뀌면 React가 그 조각을 새로 만든다. 그래서 종목을 옮기면 앞 종목에서 치던 글이 남지 않는다. 주고받은 물음과 답은 종목마다 따로 기억해서, 그 종목으로 돌아오면 다시 보인다.

#### 그림 칸이 받는 값 (71–80줄)

```tsx
 71  interface GraphPanelProps extends Pick<Graph, 'at' | 'note'> {
 72    /** 모든 관계. 목록에 나온다 */
 73    parts: Parts;
 74    /** 그 가운데 그림에 그릴 것 */
 75    drawn: Parts;
 76    changeOf: ReturnType<typeof useChanges>;
 77    picked: string | undefined;
 78    onPick: (id: string) => void;
 79    onReload: () => void;
 80  }
```

- **71–80줄** 모든 관계(`parts`)와 그 가운데 그릴 것(`drawn`)을 따로 받는다. 목록에는 모두 나오고, 그림에는 자리가 되는 만큼만 나온다. `Pick<Graph, 'at' | 'note'>`는 `Graph`의 모양에서 `at`과 `note`만 고른 것이다.

#### 그림과 목록 고르기 (82–93줄)

```tsx
 82  function GraphPanel({ parts, drawn, changeOf, at, note, picked, onPick, onReload }: GraphPanelProps) {
 83    const [box, size] = useSize<HTMLDivElement>();
 84    const [wanted, setWanted] = useState<'map' | 'list'>('map');
 85    const room = size !== null && size.width >= MIN_WIDTH;
 86    const map = room && wanted === 'map';
 87    const shown = { changeOf, picked, onPick };
 88    /** 누른 버튼이 그림과 함께 사라지므로, 초점을 목록의 첫 줄로 옮긴다 */
 89    function showAll() {
 90      flushSync(() => setWanted('list'));
 91      box.current?.querySelector('button')?.focus();
 92    }
 93    const [partners, inMap] = [parts, drawn].map((p) => p.suppliers.nodes.length + p.customers.nodes.length);
```

- **82–84줄** 상자의 크기와, 사용자가 고른 모양(그림 또는 목록)이다.
- **85–86줄** 너비가 460픽셀(`MIN_WIDTH`)보다 좁으면 그림을 고르지 못하고 목록만 보인다.
- **87줄** 그림과 목록에 똑같이 줄 값이다.
- **89–92줄** "모두 보기"를 누르면 목록으로 바꾸고, 키보드의 초점을 목록의 첫 줄로 옮긴다. `flushSync`는 "지금 바로 화면에 반영해라"다. 목록이 화면에 있어야 초점을 옮길 수 있기 때문이다.
- **93줄** 납품으로 이어진 종목이 모두 몇 곳이고 그림에 몇 곳이 있는지 센다.

#### 그리기: 머리와 그림 (94–111줄)

```tsx
 94    return (
 95      <Panel
 96        title="지식 그래프" sub={`${hm(at)}까지 알려진 관계`} className={styles.graph}
 97        actions={
 98          <>
 99            <IconButton icon="refresh" size="s" label="관계 다시 읽기" onClick={onReload} />
100            {room && (
101              <Segmented
102                label="보는 모양" size="s" value={wanted} onChange={setWanted}
103                options={[{ value: 'map', label: '그림' }, { value: 'list', label: '목록' }]}
104              />
105            )}
106          </>
107        }
108      >
109        <div ref={box} className={styles.canvas}>
110          {size && (map ? <Map parts={drawn} {...shown} {...size} /> : <List parts={parts} {...shown} />)}
111        </div>
```

- **94–107줄** 제목, 언제까지 알려진 관계인지, 다시 읽기 단추, 그림과 목록을 바꾸는 단추다.
- **109–111줄** 크기를 잰 뒤에 그림이나 목록을 그린다.

#### 그리기: 아랫줄 (112–130줄)

```tsx
112        <footer className={styles.foot}>
113          {map && <Key edges={drawn.edges} />}
114          {map && inMap !== partners && (
115            <p>
116              납품 관계가 있는 {partners}곳 가운데 {inMap}곳만 그렸어요.{' '}
117              <button type="button" className={styles.all} onClick={showAll}>모두 보기</button>
118            </p>
119          )}
120          <p>{note}</p>
121        </footer>
122      </Panel>
123    );
124  }
125
126  const GraphBones = () => (
127    <Panel title="지식 그래프" className={styles.graph}>
128      <Skeleton height="100%" className={styles.bone} />
129    </Panel>
130  );
```

- **112–113줄** 선의 뜻을 알려 주는 설명이다.
- **114–119줄** 그림에 다 그리지 못했으면 몇 곳만 그렸는지 숨기지 않고 적는다.
- **120–122줄** 서버가 덧붙인 말이다.
- **126–130줄** 읽는 동안 보일 뼈대다.

<a id="f26"></a>

### 26. `pages/stock/analysis/parts.ts`: 관계를 뜻대로 나누기

**한마디로:** 서버가 준 점과 선을 "납품하는 회사", "납품받는 회사", "같은 테마"로 나눈다. 그림과 목록이 이 결과를 함께 쓴다.

#### 나눈 결과의 모양 (1–23줄)

```ts
  1  import type { Graph, GraphEdge, GraphNode } from '../../../api/types';
  2
  3  /** 같은 뜻으로 가운데 종목과 이어진 종목들 */
  4  export interface Group {
  5    title: string;
  6    nodes: GraphNode[];
  7  }
  8
  9  /** 그래프를 뜻이 같은 것끼리 나눈 것. 그림과 목록이 함께 쓴다 */
 10  export interface Parts {
 11    center: GraphNode;
 12    /** 가운데 종목에 납품하는 회사. 없으면 nodes 가 비어 있다 */
 13    suppliers: Group;
 14    customers: Group;
 15    /** 납품 관계는 없고 테마만 같은 종목. 테마가 여럿이면 앞의 테마에 넣는다 */
 16    peers: Group[];
 17    themes: GraphNode[];
 18    markets: GraphNode[];
 19    /** 종목마다 이어진 오늘의 공시와 뉴스 */
 20    events: Map<string, GraphNode[]>;
 21    nodes: GraphNode[];
 22    edges: GraphEdge[];
 23  }
```

- **1–7줄** 제목이 붙은 종목 묶음 하나의 모양이다.
- **10–16줄** 가운데 종목, 납품하는 회사, 납품받는 회사, 테마가 같은 종목들이다.
- **17–22줄** 테마, 시장, 종목마다 딸린 공시와 뉴스, 그리고 원래의 점과 선이다.

#### 종목 나누기 (25–33줄)

```ts
 25  export function partsOf({ center, nodes, edges }: Graph): Parts {
 26    const has = (from: string, to: string, kind: GraphEdge['kind']) =>
 27      edges.some((e) => e.kind === kind && e.from === from && e.to === to);
 28    const stocks = nodes.filter((n) => n.kind === 'stock' && n.id !== center);
 29    const themes = nodes.filter((n) => n.kind === 'theme');
 30    const suppliers = stocks.filter((n) => has(n.id, center, 'supplies'));
 31    const customers = stocks.filter((n) => has(center, n.id, 'supplies') && !suppliers.includes(n));
 32    const others = stocks.filter((n) => !suppliers.includes(n) && !customers.includes(n));
 33    const themeOf = (n: GraphNode) => themes.find((t) => has(n.id, t.id, 'theme'));
```

- **25–27줄** `has`는 "이 점에서 저 점으로 가는 이런 선이 있는가"를 묻는 작은 함수다.
- **28–29줄** 가운데 종목을 뺀 종목들과, 테마들이다.
- **30–31줄** 가운데 종목으로 들어오는 납품 선이 있으면 납품하는 회사, 가운데 종목에서 나가는 납품 선이 있으면 납품받는 회사다. 둘 다면 납품하는 회사에만 넣는다.
- **32–33줄** 나머지 종목과, 그 종목이 속한 첫 테마를 찾는 함수다.

#### 공시와 뉴스, 묶어서 돌려주기 (35–50줄)

```ts
 35    const events = new Map<string, GraphNode[]>();
 36    for (const n of nodes) {
 37      const about = n.kind === 'event' && edges.find((e) => e.from === n.id)?.to;
 38      if (about) events.set(about, [...(events.get(about) ?? []), n]);
 39    }
 40    return {
 41      center: nodes.find((n) => n.id === center)!,
 42      suppliers: { title: '납품하는 회사', nodes: suppliers },
 43      customers: { title: '납품받는 회사', nodes: customers },
 44      peers: themes
 45        .map((t) => ({ title: `같은 테마 ${t.name}`, nodes: others.filter((n) => themeOf(n) === t) }))
 46        .filter((g) => g.nodes.length > 0),
 47      themes, events, nodes, edges,
 48      markets: nodes.filter((n) => n.kind === 'market'),
 49    };
 50  }
```

- **35–39줄** 공시와 뉴스마다 어느 종목의 이야기인지 선을 따라가 찾고, 종목별로 모은다.
- **40–43줄** 가운데 종목을 찾아 넣고, 납품하는 회사와 납품받는 회사 두 묶음에 제목을 붙인다.
- **44–46줄** 나머지 종목을 테마마다 묶는다. 종목이 없는 테마는 뺀다.
- **47–49줄** 테마, 시장, 원래의 점과 선을 함께 넣어 돌려준다.

#### 그림에 그릴 것 고르기 (52–68줄)

```ts
 52  /**
 53   * 그림에 그릴 것. 자리가 없어서 뺀 납품사(folded)는 덜어 낸다.
 54   * 그 가운데 하나를 골랐으면 그리고, 그 자리만큼 맨 뒤에 있던 납품사를 뺀다.
 55   */
 56  export function drawable(graph: Graph, picked: string | undefined): Graph {
 57    const { center, nodes, edges, folded } = graph;
 58    const out = new Set(folded);
 59    if (picked && out.delete(picked)) {
 60      const partners = new Set(edges.flatMap((e) => (e.kind === 'supplies' && [e.from, e.to].includes(center) ? [e.from, e.to] : [])));
 61      const last = nodes.findLast((n) => partners.has(n.id) && !out.has(n.id) && n.id !== center && n.id !== picked);
 62      if (last) out.add(last.id);
 63    }
 64    const kept = edges.filter((e) => !out.has(e.from) && !out.has(e.to));
 65    // 공시와 뉴스는 이야기하는 종목의 상자에 딸려 있다. 그 종목이 빠지면 그릴 자리가 없으므로 함께 뺀다
 66    const lost = (n: GraphNode) => n.kind === 'event' && !kept.some((e) => e.from === n.id);
 67    return { ...graph, folded: [...out], nodes: nodes.filter((n) => !out.has(n.id) && !lost(n)), edges: kept };
 68  }
```

납품하거나 납품받는 회사가 많으면 그림에 다 놓을 자리가 없어서, 서버가 몇 곳을 `folded`에 적어 "그림에서는 빼라"고 알려 준다.

- **56–58줄** 뺄 종목의 목록을 만든다.
- **59줄** 사용자가 뺀 종목을 골랐으면, 뺄 목록에서 지워 그리게 한다. `delete`는 지웠으면 참을 돌려준다.
- **60–62줄** 대신 그 자리만큼 다른 하나를 뺀다. 가운데 종목과 납품으로 이어진 종목 가운데, 지금 그리고 있는 맨 뒤의 것이다.
- **64줄** 뺀 종목에 닿은 선도 뺀다.
- **66줄** 이어진 선이 모두 없어진 공시나 뉴스를 찾는다. 이야기하는 종목이 빠졌으므로 붙일 상자가 없다.
- **67줄** 남은 점과 선으로 새 그래프를 만들어 돌려준다.

#### 두 종목 사이의 관계 (70–88줄)

```ts
 70  /** 두 종목 사이의 관계 하나 */
 71  export interface Tie {
 72    edge: GraphEdge;
 73    /** 둘 다 든 테마. 납품이면 없다 */
 74    theme?: GraphNode;
 75  }
 76
 77  /** 가운데 종목과 다른 종목 사이의 관계. 납품이 먼저다 */
 78  export function tiesWith({ center, themes, edges }: Parts, other: string): Tie[] {
 79    const between = (e: GraphEdge) =>
 80      (e.from === other && e.to === center.id) || (e.from === center.id && e.to === other);
 81    return [
 82      ...edges.filter((e) => e.kind === 'supplies' && between(e)).map((edge) => ({ edge })),
 83      ...themes.flatMap((theme) => {
 84        const edge = edges.find((e) => e.kind === 'theme' && e.from === other && e.to === theme.id);
 85        return edge ? [{ edge, theme }] : [];
 86      }),
 87    ];
 88  }
```

- **71–75줄** 관계 하나의 모양이다. 납품이면 선만, 테마면 어느 테마인지도 적는다.
- **78–80줄** 두 종목을 바로 잇는 선인지 묻는 함수다. 방향은 가리지 않는다.
- **81–87줄** 납품 관계를 먼저, 함께 든 테마를 나중에 놓는다.

#### 누가 먼저 올랐는지 볼 순서 (90–99줄)

```ts
 90  /**
 91   * 과거 기록에서 [먼저 오른 종목, 뒤따랐는지 볼 종목].
 92   * 납품이면 사는 회사가 앞이고, 테마만 같으면 보고 있는 종목이 앞이다. swap 이면 거꾸로 본다.
 93   */
 94  export function orderOf(
 95    { center }: Parts, other: GraphNode, ties: readonly Tie[], swap: boolean,
 96  ): [GraphNode, GraphNode] {
 97    const buyer = ties.find((t) => t.edge.kind === 'supplies')?.edge.to ?? center.id;
 98    return (buyer === center.id) !== swap ? [center, other] : [other, center];
 99  }
```

- **94–97줄** 과거 기록에서 "앞에서 오른 종목"을 정한다. 납품 관계면 사는 회사가 앞이고, 테마만 같으면 보고 있는 종목이 앞이다.
- **98줄** 사용자가 순서를 뒤집었으면(`swap`) 거꾸로 돌려준다. `[center, other]`는 두 종목을 순서대로 담은 것이다.

이 순서는 "먼저 움직였다"는 과거의 기록을 셀 때와, 그 기록을 전략으로 옮기는 단추("이 관계로 전략 만들기")에 쓴다. 한쪽이 올라서 다른 쪽이 올랐다는 뜻으로 읽으면 안 된다.

#### 이어진 것 찾기 (101–107줄)

```ts
101  /** 점이나 선 하나와 이어진 것의 id. 테마로 이어진 종목은 그 테마를 지나 가운데 종목까지 따라간다 */
102  export function near({ center, edges }: Parts, id: string): Set<string> {
103    const touching = edges.filter((e) => e.id === id || e.from === id || e.to === id);
104    const through = edges.filter((e) =>
105      e.kind === 'theme' && e.from === center.id && touching.some((t) => t.kind === 'theme' && t.to === e.to));
106    return new Set([id, ...[...touching, ...through].flatMap((e) => [e.id, e.from, e.to])]);
107  }
```

- **102–103줄** 점이나 선 하나에 닿은 선을 모두 찾는다. 마우스를 올린 것, 올리지 않았으면 고른 것과 이어져 진하게 보일 것들이다.
- **104–105줄** 테마로 이어진 종목이면, 그 테마에서 가운데 종목까지 가는 선도 넣는다.
- **106줄** 선과 그 양쪽 점의 `id`를 겹치지 않게 모아 돌려준다.

#### 선을 눌렀을 때, 처음에 골라 둘 것 (109–122줄)

```ts
109  /**
110   * 선을 누르면 보여 줄 점. 어느 선이든 한쪽 끝을 고른 것과 같다.
111   * 가운데 종목에서 나간 선이면 반대쪽 끝이고, 다른 종목의 선이면 그 종목이다.
112   */
113  export function nodeOf(edge: GraphEdge, center: string): string {
114    if (edge.kind === 'event') return edge.from;
115    return edge.from === center ? edge.to : edge.from;
116  }
117
118  /** 처음에 골라 둘 것. 납품 관계가 있으면 그 가운데 가장 먼저 온 종목이다(확인했고 많이 움직인 순서) */
119  export function firstPick({ suppliers, customers, peers, themes, markets }: Parts): GraphNode | undefined {
120    const stocks = [...customers.nodes, ...suppliers.nodes, ...peers.flatMap((g) => g.nodes)];
121    return stocks.find((n) => n.change_pct !== null) ?? stocks[0] ?? themes[0] ?? markets[0];
122  }
```

- **113–116줄** 선을 누르면 어느 점을 고른 것으로 볼지 정한다. 공시의 선이면 공시, 가운데 종목에서 나간 선이면 반대쪽, 아니면 그 종목이다.
- **119–122줄** 화면을 처음 열 때 고를 것을 정한다. 납품받는 회사, 납품하는 회사, 테마가 같은 종목 순서로 보고, 등락률을 아는 첫 종목을 고른다. 종목이 하나도 없으면 테마나 시장이다.
