# 화면

Stock Studio의 웹 화면이다. 해야 할 일은 `requirements.md`, 서버와 주고받는 모양은 `../docs/interfaces.md`에 있다. 명세가 정하지 않아 스스로 정한 것은 `결정-기록.md`에 있다.

React 19, TypeScript, Vite로 만들었다. 차트는 라이브러리 없이 캔버스에 직접 그린다. Alchemy 코드는 서버에 보내지 않고 브라우저 안의 VM(`../Alchemy/browser`)이 검사하고 계산한다.

## 켜 보기

모두 한꺼번에 켜려면 저장소 맨 위에서 `./dev.sh up`을 돌린다. 화면만 따로 켤 때는 시세 서버(18100)와 서비스 서버(18200)가 켜져 있어야 한다.

```bash
npm ci
npm run dev      # http://localhost:5273
```

서버 주소는 화면 코드에 없다. `vite.config.ts`가 맨 위의 `.env`에서 읽어 `/api`와 `/ws`를 나눠 보낸다. 운영에서는 앞단 서버가 같은 일을 한다. 나누는 표는 `../docs/interfaces.md` 3장과 4장에 있다.

```bash
npm run check    # 타입
npm test         # 단위 시험
npm run build    # dist/
```

## 폴더

| 폴더 | 하는 일 |
|---|---|
| `src/pages/` | 주소 하나에 폴더 하나. 그 화면의 배치와 CSS |
| `src/shell/` | 모든 화면에 있는 것. 위아래 줄, 옆 칸, 종목 검색, 알림, 전략 켜고 끄기 |
| `src/chart/` | 차트. `engine.ts`가 캔버스에 그리고 `scale.ts`가 좌표를 계산한다. `MarketChart.tsx`가 봉, 지표, 전략, 겹친 종목을 모아 엔진에 준다 |
| `src/vm/` | Alchemy VM을 웹 워커에서 돌린다. 끝난 봉은 한 번만 계산하고, 만들어지는 봉만 틱마다 다시 계산한다 |
| `src/alchemy/` | 코드 편집기, 낱말 설명, 조건을 우리말 문장으로 바꾸기, 바뀐 곳 비교 |
| `src/strategy/` | 여러 화면이 함께 쓰는 전략의 조각. 코드 검사(`useCheck.ts`), 켜고 끄는 단추(`OnOff.tsx`)와 창, 거래 표, 켜 둔 전략의 결과 |
| `src/stock/` | 호가, 체결, 주문, 뉴스, 커뮤니티. 함께 있던 뉴스와 공시를 모으는 `together.tsx`는 홈, 종목, 디버거가 쓴다 |
| `src/graph/` | 지식 그래프 그림. 받는 모양은 `../knowledge-graph-spec.md` 10절이다. `KnowledgeGraph`는 종목 화면, `PastGraph`는 디버거가 쓴다 |
| `src/components/` | 단추, 창, 표, 패널 배치처럼 뜻이 없는 조각 |
| `src/lib/` | 서버와 이야기하기, 시각과 숫자 적기, 봉과 틱 모으기, 브라우저에 저장하기 |

## 시세가 화면에 오는 길

```text
/api/bars ──끝난 봉──┐
                     ├─> lib/feed.ts ──> chart/engine.ts
/ws/market ──틱──────┘        └──> vm/run.ts ──> 지표와 신호
```

- 끝난 봉은 서버의 것이고, **만들어지는 봉 하나만** 틱으로 만든다. 1분이 끝나면 서버가 확정한 봉으로 바꾼다.
- 틱의 누적 거래량으로 빠진 틱을 찾는다. 빠졌으면 그 봉만 서버에서 다시 읽는다.
- 창 하나에 시세 연결은 하나다. `lib/market-socket.ts`가 화면마다 보는 종목을 모아 한 번에 알린다.
- 시각은 이 컴퓨터의 것을 쓰지 않고 서버의 `t`에 맞춘다(`lib/clock.ts`).

## 자주 하는 일

| 하고 싶은 것 | 고칠 곳 |
|---|---|
| 지표 더하기 | `src/vm/indicators.ts`에 Alchemy 식으로 적는다. 계산은 VM이 한다 |
| 색, 글자 크기 | `src/styles/tokens.css`. 차트의 색은 `src/chart/colors.ts`. 밝은 값과 어두운 값을 함께 바꾼다 |
| 서버가 주는 모양이 바뀜 | `../docs/interfaces.md`를 먼저 고치고 `src/lib/types.ts`를 맞춘다 |
| Alchemy에 낱말이 늘어남 | `src/alchemy/words.ts`(색과 설명), `src/alchemy/sentence.ts`(조건 카드의 문장) |
| 종목 화면의 패널 | `src/pages/stock/StockPage.tsx`의 `PANEL_IDS`와 `DEFAULTS` |

## 브라우저에 두는 것

`localStorage`에 `ss:`로 시작하는 이름으로 둔다. 목록은 `requirements.md` 9장이다. 비밀번호, 증권사 열쇠, 전략의 결과는 두지 않는다. 저장이 막힌 브라우저에서도 화면은 돈다. 다시 열면 처음 설정으로 돌아갈 뿐이다.
