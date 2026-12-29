# Stock Studio 화면

Stock Studio의 웹 화면이다. 차트, 전략 편집, 백테스트, 전략 디버거를 그린다. 차트는 라이브러리 없이 캔버스에 직접 그린다.

## 준비

- Node.js 22.22 이상 (`package.json`의 `engines`와 같다)
- 이 폴더에서 한 번 실행한다.

```bash
npm install
```

## 서버 주소와 열쇠

시세 서버의 주소와 열쇠는 저장소에 올리지 않는다. `.env.example`을 `.env`로 복사해 값을 채운다. 값은 팀에서 따로 받는다(#75).

```bash
cp .env.example .env
```

| 이름 | 뜻 |
|---|---|
| `MARKET_SERVER` | 시세 서버의 주소 |
| `MARKET_KEY` | 시세 서버의 열쇠 |

화면은 `/market`으로 시작하는 주소로 묻고, 개발 서버(`vite.config.ts`)가 그 요청을 시세 서버로 넘기면서 열쇠를 붙인다. 그래서 주소와 열쇠는 화면 코드에 들어가지 않는다.

## 실행

```bash
npm run dev
```

브라우저에서 `http://127.0.0.1:5180`을 연다. 포트는 5180으로 고정되어 있다.

## 검사

```bash
npm run typecheck
```

```bash
npm test
```

```bash
npm run build
```

## 서버와 주고받는 것

| 받는 것 | 코드 | 정한 곳 |
|---|---|---|
| 지난 봉 | `src/api/candles.ts` | #57, #88 |
| 종목 정보와 검색 | `src/api/stocks.ts` | #88 |
| 그때의 호가 | `src/api/orderbook.ts` | #88 |
| 장중 봉과 호가 | `src/api/liveCandles.ts` | #73, #88 |
| 전략 실행 결과 | `src/api/strategyResult.ts` | #72 |
| 전략 검사·실행 요청 | `src/api/strategyRequests.ts` | #89, #139. 브라우저의 VM(`alchemy.wasm`)이 검사하고 돌린다. 공급사·고객사를 쓰는 전략만 시세 서버의 `/strategy/run`. 정리: `docs/browser-vm.md` |
| 브라우저의 VM | `src/api/vm.ts`, `src/api/vmWorker.ts`, `src/api/vmCandles.ts`, `src/api/vmLines.ts` | #139. 저장소의 `alchemy/browser`를 Web Worker에서 부르고, 넣을 봉을 `/candles`로 모은다 |
| 한국어를 코드로 | `src/api/strategyRequests.ts`(모양만) | #89 (받을 곳이 정해지지 않았다) |
| 공급 관계 | `src/api/relations.ts`, `src/state/relations.ts` | #88의 5번. 지식 그래프 팀이 덧붙인 `keywords`(공시에 적힌 키워드)와 `co_movement`(함께 움직인 기록)도 읽는다. 두 칸은 `knowledge_graph/guide/data.md`에 아직 "제안"으로 적혀 있다 |

지금 연결된 것과 비어 있는 것은 아래와 같다.

| 화면에 나오는 것 | 지금 |
|---|---|
| 차트의 봉(1분~1시간, 일), 종목 이름과 가격, 종목 검색, 호가창 | 시세 서버에서 읽는다. `.env`에 주소와 열쇠가 없으면 "시세 서버에 연결하지 못했어요"가 나온다 |
| 주·월·년 봉, 틱 차트, 체결 목록 | 시세 서버가 주지 않아 비어 있다 |
| 코드 검사 | 브라우저의 VM이 한다(#139, `src/api/compile.ts`). 서버에 묻지 않는다. 틀린 줄에 밑줄이 그어진다. 조건 카드와 실행 명령은 VM이 주지 않아 비어 있다 |
| 전략 화면의 차트 | 그 종목의 마지막 하루의 봉을 `/candles`로 읽어 브라우저의 VM으로 돌려 그린다(`src/api/preview.ts`). 기준 종목(`leader`)을 쓰는 코드는 여기서 돌리지 못한다 |
| 백테스트 | 그 기간의 봉을 `/candles`로 읽어 브라우저의 VM으로 돌린다(#139). 공급사·고객사를 쓰는 전략만 `POST /strategy/run`으로 돌린다(#89). 사고팔 종목을 20개까지, 기준 종목, 시작 금액, 수수료, 세금을 화면에서 골라 보낸다. 1분봉이 있는 2026-01-02부터 달력에서 날을 고르고, 한 번에 31일까지, 종목 수 × 평일 수는 60까지 돌린다. 결과는 서버에 저장할 곳이 없어 이 브라우저에 8개까지 둔다(`src/api/localBacktests.ts`, `src/api/backtestResult.ts`). 같은 기간의 코스피 선은 받을 곳이 없어 없다 |
| 전략 디버거 | 저장된 백테스트를 `trace`를 붙여 브라우저의 VM으로 다시 돌려, 거래한 종목의 봉마다 조건 값과 가진 주식을 백테스트 기간 전체로 받는다(#117, `src/pages/debug/session.ts`). 고른 거래의 매수 직전에서 시작해 기간의 어느 봉으로든 넘겨 본다. 호가는 `/orderbook?at=`, 공급 관계는 `/relations?at=`에서 그 시각의 것을 읽는다. 그때의 체결, 지수, 뉴스는 받는 곳이 없어 비어 있다. 답에 `trace`가 없으면 그렇다고 적는다 |
| 편집기의 문법 | 색 입히기와 자동완성은 언어 팀의 컴파일러가 아는 낱말을 따른다(`src/editor/language.ts`, `src/editor/words.ts`) |
| 전략 저장 | 서버 대신 이 브라우저에 저장한다(`src/api/localStrategies.ts`). 다른 기기에서는 보이지 않고, 로그인이 생기면 서버로 옮긴다(#98) |
| 새 전략의 예제 | 언어 팀이 저장소의 `alchemy/examples`에 써 둔 `.alc` 전략 11개를 빌드할 때 묶어 보여 준다(`src/api/alchemyExamples.ts`). 시험용 `expected` 폴더는 뺀다 |
| AI 대화 | "아직 연결되지 않았어요". 받을 곳이 정해지지 않았다 |
| 전략 켜기(모의투자) | 시세 서버의 `/strategy/live`에 켜 두고 3초마다 새 결과만 받아 잇는다(#115, `src/api/liveStrategy.ts`, `src/state/liveStrategies.ts`). 켤 때 종목, 기준 종목, 시작 금액, 수수료, 세금을 적는다. 매매 전략 하나와 차트 전략 하나까지 켤 수 있다. 결과는 서버 메모리에만 있어 서버가 다시 켜지면 사라지고, 그때는 "다시 켜기"를 보여 준다. 조건별 신호등, 보유 종목의 지금 가격은 서버가 주지 않아 비어 있다. 서버에 그 주소가 없으면 "아직 연결되지 않았어요" |
| 관계 그래프(납품 관계) | 시세 서버의 `/relations`에서 읽는다. 살아 있는 계약 전부(`contracts`)를 고른 회사 옆에 보여 준다. 기간이 끝나거나 해지된 계약은 답에 없다 |
| 관계의 테마·공시·뉴스, 함께 움직인 과거 기록 | 받을 곳이 없어 비어 있거나 "아직 연결되지 않았어요" |
| 지수 | 시세 서버의 `/indices`에서 코스피와 코스닥의 값과 등락률을 10초마다 읽는다(#97). 서버에 그 주소가 없으면 자리를 두지 않는다. 하루의 선, 거래대금, 오르고 내린 종목 수는 받는 곳이 없어 그리지 않는다 |
| 홈의 순위, 종목 뉴스, 커뮤니티 | "아직 연결되지 않았어요". #97에서 요청했다 |
| 관심 종목, 내 투자, 알림 | "아직 연결되지 않았어요". 로그인 기능이 생긴 뒤에 넣는다(#98) |

받을 곳이 없는 요청은 `src/api/client.ts`가 보내지 않고 곧바로 "아직 연결되지 않았어요"로 답한다. 기능을 연결할 때 그 화면의 요청을 팀 서버의 주소로 바꾼다.

## 폴더

| 폴더 | 들어 있는 것 |
|---|---|
| `src/api` | 서버와 주고받는 모양, 요청을 보내는 코드 |
| `src/chart` | 캔버스 차트. 좌표 계산, 그리기, 확대와 이동 |
| `src/editor` | Alchemy 코드 편집기 |
| `src/pages` | 주소마다의 화면 |
| `src/parts` | 여러 화면이 함께 쓰는 조각 (호가창, 체결 목록 등) |
| `src/shell` | 상단 메뉴와 화면의 틀 |
| `src/state` | 여러 화면이 함께 보는 값 |
| `src/ui` | 버튼, 표 같은 기본 부품 |
| `docs` | 요구 사항(`requirements.md`)과 코드 풀이(`code-logic.md`) |

## 문서

- `docs/requirements.md`: 화면이 지킬 요구 사항
- `docs/code-logic.md`: 뼈대가 되는 파일 24개를 줄 단위로 풀어 쓴 문서
