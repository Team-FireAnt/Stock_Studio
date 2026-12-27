# Alchemy 데모 문법

팀의 [v0 명세](https://github.com/Team-FireAnt/Stock_Studio/blob/Alchemy/alchemy/spec/language.md)(`origin/Alchemy` 브랜치의 `alchemy/spec/language.md`)를 바탕으로 하고(다른 곳은 바로 아래에 적는다), 주문·여러 종목·지식 그래프·차트 문법을 더했다. **더한 부분은 데모의 제안이고 팀이 정한 것이 아니다.**

- v0 프로그램은 데모에서도 똑같이 컴파일되고, 같은 봉을 주면 똑같은 봉에서 신호를 낸다. 지금의 팀 명세와 다른 곳은 이렇다.
  - 시세: 팀 명세는 KRX의 체결만 쓰고, 데모는 KRX와 NXT를 합친 체결을 쓴다(9절).
  - 전일 종가: 권리락이나 분할이 있는 날 팀 명세의 `prev_day_close`는 전날 종가 그대로이고, 데모는 거래소가 고친 기준가를 준다(4절).
  - 차트: 팀 명세가 제안한 `marker`와 `panel`은 데모에 없다. `plot(ma, "파랑")`의 두 번째 값은 팀 명세에서는 색이고 데모에서는 이름이다. 데모에서는 `mark`와 `plot(ma, color=blue)`를 쓴다.
  - 아직 받지 않는 것: 팀이 검토하는 `on candle(1m)`, `10주`, `guard { stop_loss = 3% }`, 종목을 적지 않는 `buy(10주)`, 비율과 숫자를 바로 견주는 `volume / avg > 2`.
  - v0가 정하지 않은 `day_high[1]`의 뜻은 데모가 정했다(4절).
- 새로 생긴 단어(`strategy guard fn if where`)는 자리로 구별한다. v0에서 `if`나 `top`을 변수 이름으로 쓴 코드도 깨지지 않는다.
- 이 문서에 없는 것은 v0 명세를 따른다. 그 가운데 전략을 쓸 때 자주 걸리는 규칙은 여기에도 적는다.
  - 단위가 같은 두 값을 나누면 비율이고, 비율은 `%`로 견준다. 거래량이 평소의 두 배를 넘는 조건은 `volume / sma(volume[1], 20) > 200%`나 `volume > sma(volume[1], 20) * 2`로 쓴다. `> 2`는 `E_UNIT`이다. 등락률도 `> 3%`로 쓴다. `rsi`는 숫자라서 `< 30`으로 쓴다.
  - `30000KRW`는 가격과도, 거래대금 같은 총액과도 견줄 수 있다. `threshold = 30000KRW`처럼 이름을 붙여도 같다.
  - 이름은 정한 줄 아래에서만 쓸 수 있고, `if` 안에서 정한 이름은 그 `if` 안에서만 쓸 수 있다.
  - `signal`의 이름은 다른 식이나 `if`에서 쓸 수 없다(`E_NAME`). 조건에 먼저 이름을 붙이고, `signal`과 `if`에서 그 이름을 쓴다. `highlight`, `mark`, `alert`에는 `signal`의 이름을 넣어도 된다.
  - 종목마다 보는 조건(`where`의 조건과 `by`) 안에는 `where`를 또 쓸 수 없다(`E_UNSUPPORTED`). 안쪽 묶음에 먼저 이름을 붙인다.

## 1. 한눈에 보기

```text
strategy "하이닉스 따라 사기"                       // 확장: 전략 이름

leader = stock("SK하이닉스")                        // 확장: 조건을 보는 종목
target = stock("한미반도체")                        // 확장: 사고파는 종목
guard daily_loss_limit = 30000KRW                   // 확장: 가드레일

on bar_close(1m) {                                  // v0: 1분봉이 닫힐 때마다
    trigger = leader.change_from_prev_close_pct >= 3%
              and leader.volume > sma(leader.volume[1], 20) * 3
    entry = within(trigger, 10m)                    // 확장: 10분 안에 있었던 일
            and crosses_above(target.close, highest(target.high[1], 20))
            and kospi.change_from_prev_close_pct > 0%

    if entry and not holding(target) {              // 확장: 조건이 맞을 때만
        buy(target, 10shares, max_slip=0.5%)        // 확장: 주문
    }
    take_profit(target, 3%)
    stop_loss(target, 1.5%)

    highlight(trigger, color=yellow)                // 확장: 차트
}
```

지식 그래프를 쓰는 전략:

```text
strategy "하이닉스 공급사 따라 사기"

leader  = stock("SK하이닉스")
targets = leader.suppliers                          // 확장: 납품하는 회사들

on bar_close(1m) {
    trigger = leader.change_from_prev_close_pct >= 3%
    picks   = targets where volume > sma(volume[1], 20) * 3
                        and crosses_above(close, highest(high[1], 20))

    if within(trigger, 10m) {
        buy(top(picks, 2, by=volume), 10shares)     // 거래량이 많은 순서로 최대 2종목
    }
    take_profit(targets, 3%)
    stop_loss(targets, 1.5%)
}
```

데모에 넣어 둔 같은 이름의 예제 둘은 `sample_data`의 하루에서 신호가 나오도록 숫자를 낮췄고, 지수를 보지 않는다.

## 2. 문법 (EBNF, v0에 더한 부분)

```ebnf
program    = { NL }, [ "strategy", STRING, line_sep ], { top, line_sep }, handler, { NL }, EOF ;
top        = name, "=", expr                                   (* 종목, 종목 묶음, 상수 *)
           | "guard", name, "=", literal
           | "fn", name, "(", [ name, { ",", name } ], ")", "=", expr ;
handler    = "on", "bar_close", "(", DURATION, ")", block ;
statement  = name, "=", expr | "signal", name, "=", expr        (* 여기까지 v0 *)
           | "if", expr, block
           | name, "(", [ arg, { ",", arg } ], ")" ;            (* 주문·청산·차트 문장 *)
arg        = [ name, "=" ], expr ;
expr       = or_expr, [ "where", or_expr ] ;
primary    = (* v0 *) | "[", expr, { ",", expr }, "]" ;         (* 종목 목록 *)
```

줄바꿈은 v0처럼 문장을 끝낸다. 한 가지만 더한다. **다음 줄이 `and`, `or`, `where`로 시작하면 앞줄에 이어진다.** 다만 `where = …`로 시작하는 줄은 `where`라는 변수를 정하는 새 문장이다. 그래서 v0 코드의 뜻은 바뀌지 않는다.

## 3. 종목과 관계

| 쓰는 법 | 결과 | 규칙 |
| --- | --- | --- |
| `stock("한미반도체")`, `stock("042700")` | 종목 하나 | 종목명이나 종목코드. 없으면 `E_STOCK`과 비슷한 이름을 알려 준다 |
| `[stock("SK하이닉스"), stock("한미반도체")]` | 종목 묶음 | 1~30개. 같은 종목을 두 번 쓰면 오류 |
| `leader.suppliers` | 종목 묶음 | 지식 그래프에서 이 회사에 납품하는 회사들. 없으면 `E_GRAPH` |
| `theme("HBM").members` | 종목 묶음 | 없는 테마면 `E_GRAPH`와 있는 테마 목록 |
| `kospi`, `kosdaq` | 시장 | 필드는 `change_from_prev_close_pct` 하나. 수집한 보통주의 시가총액 가중 평균이다. 지수가 없는 시세(`sample_data`)에서는 언제나 값없음이고, 경고 `W_NO_INDEX`로 알린다 |
| `targets where 조건` | 조건에 맞는 종목 묶음 | 조건 안의 `close`, `volume`은 종목마다 그 종목의 값이고, 그 종목 자체는 `stock`이라고 쓴다(`targets where not holding(stock)`) |
| `top(묶음, 2, by=volume)` | 많아야 2종목 | `by`가 큰 순서. 같으면 종목코드 순. 이번 시각에 새 봉이 없거나 `by`가 값없음인 종목은 뺀다 |
| `count(묶음)` | 종목 수 | 새 봉이 없는 종목도 센다. `where`나 `top`으로 고른 묶음이면 고른 종목만 센다 |

- 관계는 **컴파일할 때 표로 뽑아 두고** 실행 중에는 그래프를 찾지 않는다. 표에는 그 관계가 알려진 날짜가 있고, 백테스트는 **그 날짜에 이미 알려진 관계만** 쓴다. 사지 않고 세거나 그리기만 하는 묶음도 같다. 같은 종목을 이름으로도 적었다면 이름으로는 언제나, 관계로는 알려진 날부터 쓴다.
- 출처를 확인하지 못한 관계는 화면의 그래프에 끊어진 선(- - -)으로만 나오고 코드에서는 쓰지 않는다.
- 관계로 찾은 종목 가운데 시세가 없는 것은 묶음에서 빼고 경고 `W_NO_DATA`로 알린다. 남는 종목이 없으면 `E_GRAPH`다.
- 종목을 하나도 선언하지 않은 프로그램은 v0처럼 **차트에 띄운 종목**에 묶인다. 이때 `close`는 그 종목의 종가이고, 그 종목 자체는 `stock`이라고 쓴다(`buy(stock, 10shares)`).
- 종목을 하나라도 선언한 프로그램에서 `where`·`by` 밖에 `close`라고만 쓰면 어느 종목인지 알 수 없으므로 `E_NAME`이다. `target.close`라고 쓴다.

## 4. 값 사전

모든 값은 **그 봉이 닫힌 순간에 알 수 있던 값**이다. `v0` 열에 ✓가 있는 이름은 팀 명세에 있던 것이라 변수 이름으로 다시 쓸 수 없고, 빈 것은 데모에서 더한 확장이다.

| 이름 | 뜻 | 타입 | v0 |
| --- | --- | --- | --- |
| `open` `high` `low` `close` | 이 봉의 시가·고가·저가·종가 | Price | ✓ |
| `volume` | 이 봉의 거래량 | Quantity | ✓ |
| `traded_value` | 이 봉의 거래대금(체결가 × 수량의 합) | Money | ✓ |
| `bar_open_time` `bar_close_time` | 봉의 시작·종료 시각 | Timestamp | ✓ |
| `prev_day_close` | 직전 거래일 정규장 종가. 권리락이나 분할이 있는 날은 거래소가 고친 기준가 | Price | ✓ |
| `reference_price` | 거래소가 등락률을 재는 그날의 기준가. 데모에서는 `prev_day_close`와 같은 값이다 | Price | ✓ |
| `change_from_prev_close_pct` | 전 거래일 종가 대비 등락률 | Ratio | ✓ |
| `stock.ticker` `stock.exchange` `market.name` | 종목코드, `"KRX"`, `"KOSPI"`/`"KOSDAQ"`. 종목을 선언한 코드에서는 `target.ticker`, `target.exchange`라고 쓰고, `market.name`은 `where` 안에서만 쓴다 | String | ✓ |
| `day_open` `day_high` `day_low` | 오늘 정규장의 시가와 지금까지의 고가·저가 | Price | ✓ |
| `day_volume` `day_traded_value` | 오늘 지금까지의 누적 거래량·거래대금 | Quantity, Money | ✓ |
| `vwap` | 오늘 지금까지의 거래량가중평균 가격 | Price | |
| `upper_limit_price` `lower_limit_price` | 그날의 상한가, 하한가. 폭을 모르는 날은 값없음 | Price | |

`day_…`와 `vwap`은 거래일이 바뀌면 새로 시작한다. 그래서 `day_high[1]`은 **오늘의 봉만** 센다. 한 봉 앞이 어제의 봉이면 어제 고가가 아니라 값없음이다. `close[1]`이나 `sma(close, 5)[1]`은 날짜를 넘어 이어지고, `(day_high - day_low)[1]`처럼 계산한 식 전체에 붙인 `[1]`도 한 봉 앞에서 계산한 값을 그대로 쓰므로 날짜를 넘는다.

## 5. 함수

| 함수 | 뜻 | v0 |
| --- | --- | --- |
| `sma(x, n)` `highest(x, n)` `lowest(x, n)` | 최근 n봉의 평균·최댓값·최솟값. `x`에는 가격과 수량만 넣을 수 있다. 등락률, 거래대금, RSI를 넣으면 `E_UNIT`이다. 그런 값의 평균은 `ema`로 본다 | ✓ |
| `crosses_above(a, b)` `crosses_below(a, b)` | 직전에는 `a <= b`였고 지금 `a > b` / 반대 | ✓ |
| `ema(x, n)` | 지수이동평균. 처음 n개의 평균에서 시작하고 가중치는 `2/(n+1)` | |
| `rsi(x, n)` | Wilder 방식 RSI, 0~100의 Number. 처음 n개의 변화 평균에서 시작한다 | |
| `stdev(x, n)` | 최근 n봉의 표준편차(모집단) | |
| `abs(x)` `min(a, b)` `max(a, b)` | 절댓값, 작은 값, 큰 값 | |
| `tick_size(가격)` | 그 가격의 호가 단위 | |
| `within(조건, 10m)` | `(지금−10분, 지금]` 사이의 봉에서 조건이 참인 적이 있었는지. 참인 봉은 없고 값없음인 봉이 있으면 값없음 | |
| `between_time("09:05", "14:50")` | 봉이 닫힌 시각이 이 사이인지(양끝 포함) | |
| `holding(종목)` | 이 전략이 그 종목을 갖고 있는지. 주문이 나가 있는 동안도 참 | |
| `position(종목).quantity` `.avg_price` `.return_pct` `.held` | 보유 수량, 평균 매입가, 수익률, 보유한 시간. `held`는 `held >= 30m`처럼 시간과 견준다. 안 갖고 있으면 값없음(`quantity`는 0) | |

`fn gap(a, b) = (a - b) / b`처럼 함수를 만들 수 있다. 부른 자리에 펼쳐 넣으므로 재귀는 안 된다.

`sma(leader.close - target.close, 5)`처럼 두 종목을 함께 읽는 지표는 둘 가운데 하나라도 새 봉이 생긴 시각마다 한 번 갱신한다. 새 봉이 없는 종목은 가장 최근 값을 쓴다. `where` 안에서 다른 종목을 함께 읽을 때도 같다. `crosses_*`는 읽는 종목 모두에 새 봉이 있는 시각끼리만 견준다.

## 6. 주문과 청산

| 문장 | 뜻 | 규칙 |
| --- | --- | --- |
| `buy(대상, 10shares, max_slip=0.5%)` | 신호가 난 봉의 종가보다 0.5% 넘게 비싸면 사지 않는다 | **`if` 안에만** 쓴다. 수량은 `10shares`나 금액(`1000000KRW`, 살 수 있는 만큼). 둘 다 정해진 수여야 하고, `volume * 0.01`처럼 봉마다 달라지는 값은 `E_ARGUMENT`다. `max_slip`을 안 쓰면 0.5% |
| `sell(대상)`, `sell(대상, 5shares)`, `sell(대상, 50%)` | 갖고 있는 것을 판다. 비율로 정하면 한 주가 안 되는 부분은 버리고, 적어도 1주는 판다 | `if` 안에만 쓴다. 갖고 있지 않은 종목에는 아무 일도 하지 않는다 |
| `take_profit(대상, 3%)` | 산 가격보다 3% 오르면 모두 판다 | 핸들러 바로 아래에만 쓴다 |
| `stop_loss(대상, 1.5%)` | 산 가격보다 1.5% 내리면 모두 판다 | 같음. 100%보다 작아야 한다. **사는 종목에는 반드시 있어야 한다** |
| `max_hold(대상, 60m)` | 산 지 60분이 지나면 모두 판다 | 같음 |

- `buy`의 대상이 묶음이면 **최대 종목 수를 정해야** 한다. `buy(top(picks, 2, by=volume), …)`. 종목 하나나 원소가 하나인 목록은 괜찮다. `sell`, `take_profit`, `stop_loss`, `max_hold`에는 묶음을 그대로 쓴다.
- `take_profit`, `stop_loss`, `max_hold`, `sell`에 `if_unfilled=alert`(기본) 또는 `if_unfilled=reprice`를 붙일 수 있다. 팔리지 않으면 알리기만 할지, 가격을 고쳐 다시 낼지다. `max_slip`도 붙일 수 있다. 팔기로 한 순간의 가격보다 그만큼 넘게 싸게는 팔지 않으며, 안 쓰면 1%다. `max_slip`은 살 때도 팔 때도 0%에서 30% 사이로만 쓸 수 있다.
- 익절과 손절은 봉이 닫힐 때가 아니라 **체결마다** 본다. 체결이 없고 1분봉만 있는 시세(`sample_data`)에서는 1분봉이 끝날 때마다 보고, 그 봉에서 정한 가격에 닿았으면 그때의 가격에 판다. 그래서 손익이 정한 비율과 조금 다를 수 있다([자세히](engine.md#1분봉만-있을-때)).

`guard`로 전략에 더 엄격한 한도를 둘 수 있다. `daily_loss_limit`(하루 손실), `daily_buy_limit`(하루 매수 금액), `max_order_amount`(주문 한 건). [거래 헌법](engine.md)의 한도와 같거나 더 엄격해야 하고, 느슨하면 `E_CONSTITUTION`이다.

## 7. 차트

| 문장 | 그리는 것 |
| --- | --- |
| `plot(식, name="20봉 평균", color=orange)` | 선. 가격이면 봉 위에, 다른 단위면 아래 칸에 그린다 |
| `hline(70000KRW, color=gray)` | 가로선. 상수만 |
| `highlight(조건, color=yellow)` | 조건이 참인 봉의 배경 |
| `mark(조건, text="돌파", color=red)` | 조건이 참인 봉에 표시 |
| `alert(조건, "하이닉스 급등")` | 조건이 거짓에서 참으로 바뀔 때 알림 |

색 이름: `red blue green orange yellow purple pink teal gray`. 그림은 그 식이 읽는 종목의 차트에 그린다. 여러 종목을 읽으면 가장 먼저 나온 종목이고, 종목을 읽지 않는 식이면 코드에 가장 먼저 나온 종목이다.

- 그림은 그 차트의 종목에 새 봉이 있을 때만 그린다. `signal`과 `alert`는 읽는 종목 가운데 하나라도 새 봉이 있으면 본다.
- `alert`는 거짓이던 조건이 참이 된 봉에서만 울린다. 처음 본 봉부터 참이면 울리지 않고, 값없음은 거짓으로 치지 않는다.
- `if` 안의 그림은 `if`를 통과한 봉에만 그린다. 통과하지 못한 봉에서 선은 끊긴다. `if`의 조건이 거짓이었으면 알림의 조건도 거짓이 된 것으로 보고, 값없음이었으면 그렇게 보지 않는다.
- `plot`, `hline`, `highlight`에 `name="…"`을 쓰면 차트의 범례와 조건 카드에 그 이름이 나온다.
- 차트를 공유하면 매매 규칙과 `guard`가 빠지고, 그런 코드였으면 주석도 모두 빠진다. `holding`이나 `position`을 읽는 그림도, 매매 규칙이 있는 코드든 없는 코드든 빠진다.

## 8. 컴파일러의 검사

하나라도 통과하지 못하면 실행할 프로그램을 만들지 않는다.

| 검사 | 오류 코드 | 막는 것 |
| --- | --- | --- |
| 문법 | `E_DELIMITER` | 짝이 안 맞는 괄호 |
| | `E_SYNTAX` | 틀린 문장, 잘못된 자리에 쓴 줄 |
| | `E_LITERAL` | 잘못 쓴 숫자, 단위, 문자열 |
| | `E_UNSUPPORTED` | 이 언어에 없는 문법과 값 |
| 종목 코드 | `E_STOCK` | 없는 종목, 쓸 수 있는 시세가 없는 종목, 목록에 두 번 쓴 종목 |
| | `E_GRAPH` | 그래프에 없는 관계·테마 |
| 타입 | `E_UNIT` | 가격과 수량처럼 단위가 다른 값의 비교와 계산 |
| | `E_TYPE` | 조건 자리에 쓴 숫자처럼 종류가 다른 값 |
| | `E_NAME` | 정의 안 된 이름, 두 번 정한 이름, 모르는 `guard` |
| | `E_WINDOW` | 1~65,535의 정수가 아닌 창 크기 |
| | `E_ARGUMENT` | 인자의 수와 값, 없는 색 이름과 옵션, 30개가 넘는 종목 목록 |
| 미래 데이터 참조 | `E_HISTORY` | `close[-1]`, `close[volume]`, 65,535보다 큰 `[n]` |
| 주문 수량 제한 | `E_ORDER_LIMIT` | 종목 수 제한이 없는 묶음 매수, 0주, 지금 가격으로 계산해 한도를 넘는 주문 |
| 중복 주문 방지 | `E_DUPLICATE_ORDER` | `if` 밖의 `buy`와 `sell`, 같은 종목을 두 번 사는 코드 |
| 손절 조건 | `E_STOP_LOSS` | 사는 종목에 `stop_loss`가 없는 코드 |
| 거래 헌법 한도 | `E_CONSTITUTION` | 헌법보다 느슨한 `guard` |

- 주문의 한도는 거래 헌법과 `guard` 가운데 더 엄격한 쪽이다. 묶음을 사는 주문은 **모든 종목이** 한도를 넘을 때만 오류이고, 일부만 넘으면 경고 `W_ORDER_LIMIT`로 알린다.
- 경고는 실행을 막지 않는다. `W_ORDER_LIMIT`(막힐 수 있는 주문), `W_NO_DATA`(시세가 없어 묶음에서 뺀 종목), `W_NEVER_TRUE`(참이 될 수 없는 조건), `W_ALWAYS_TRUE`(언제나 참인 조건), `W_NO_ENTRY`(언제 살지 정한 조건이 없는 매수), `W_NO_INDEX`(지수가 없는 시세에서 지수를 보는 조건) 여섯이다.
- 함께 맞을 수 없는 조건은 `and`로 이은 것과 겹친 `if`, `where`에서, 같은 값을 정해진 수와 견준 것만 찾는다. 이름을 붙인 조건도 본다. 확실한 것만 알리므로 경고가 없다고 해서 언젠가 참이 된다는 뜻은 아니다.

기획서의 예시 문법처럼 이 언어에 없는 것을 쓰면 `E_UNSUPPORTED`와 고칠 코드를 알려 준다.

| 이렇게 쓰면 | 이렇게 고치라고 알려 준다 |
| --- | --- |
| `on candle(1m):` | `on bar_close(1m) {` … `}` |
| `10주`, `3만원` | `10shares`, `30000KRW` |
| `close crosses_above highest(high, 20)` | `crosses_above(close, highest(high[1], 20))` |
| `leader.change_from_prev_close` | `leader.change_from_prev_close_pct` |
| `highest(high, 20)`을 종가가 넘는 조건 | 지금 봉의 고가가 들어가 있어 절대 참이 될 수 없다. `high[1]` (경고 `W_NEVER_TRUE`) |
| `change_from_prev_close_pct > 3%`이면서 `< 1%`인 조건 | 함께 맞을 수 없는 두 조건을 짚어 준다 (경고 `W_NEVER_TRUE`) |
| `between_time("16:00", "18:00")` | 이 시각에는 닫히는 봉이 없다. 앞뒤로 봉이 닫히는 시각을 알려 준다 (경고 `W_NEVER_TRUE`) |
| `close > open * 3%` | 시가의 3%는 아주 낮은 가격이라 언제나 참이다. `open * 103%` (경고 `W_ALWAYS_TRUE`) |
| `if not holding(stock) { buy(…) }` | 갖고 있지 않으면 봉이 닫히자마자 산다. 가격이나 거래량, 시각처럼 살 때를 정하는 조건을 `and`로 잇는다 (경고 `W_NO_ENTRY`) |
| `on tick`, `stock.vi.*`, `leader.reason` | 아직 지원하지 않는 까닭과 대신 쓸 수 있는 것 |

## 9. 실행 규칙

- **언제:** 1분봉은 09:00부터 `[시작, 끝)`으로 자르고, 끝나고 2초 뒤에 한 번 평가한다. 그때까지 도착한 체결만 봉에 들어가고, 더 늦게 온 체결은 이미 낸 신호를 바꾸지 않는다. 15:20부터 15:30까지는 체결이 없어 봉도 없고, 종가 단일가는 15:30에 시작해 15:31에 닫히는 봉 하나다. 1분봉으로 온 시세(`sample_data`)는 그 봉을 그대로 쓰고, 2분봉부터 묶어서 만든다.
- **무엇을:** KRX와 NXT를 합친 정규장 체결(09:00~15:30). 체결이 없던 분에는 봉이 없다. `close[1]`은 바로 앞에 있던 봉이고 날짜를 넘어 이어진다. `day_high[1]`처럼 오늘 쌓은 값만 오늘 안에서 멈춘다. 그래서 `crosses_above(close, day_high[1])`은 견줄 두 봉이 모두 있는 오늘의 세 번째 봉부터 참이 될 수 있다.
- **여러 종목:** 종목마다 자기 봉의 이력을 따로 갖는다. 다른 종목의 값은 그 종목의 가장 최근 봉에서 읽는다. 그 시각에 새 봉이 없는 종목은 `crosses_*`, `where`, `top`을 통과하지 못하고 주문도 나가지 않는다.
- **값없음:** 이력이 모자라거나 모르는 값은 0이나 거짓으로 바꾸지 않는다. `false and 값없음`은 거짓, `true or 값없음`은 참이고(순서를 바꿔 써도 같다) 나머지는 값없음이다. `min`과 `max`도 하나라도 값없음이면 값없음이다. 값없음인 조건은 `if`를 통과하지 못한다.
- **지표:** 조건을 평가하든 말든 봉마다 한 번씩 갱신한다. 이름을 붙인 식도 그 이름을 읽든 말든 이름을 정한 줄에서 계산한다. 돌리기 전에 지난 봉을 먼저 넣는다. `ema`와 `rsi`는 앞의 값을 이어받으므로 기간의 6배와 12배를 넣어, 언제 시작했든 같은 값이 나오게 한다. 저장된 봉이 그보다 적으면 있는 만큼 넣는다. 값없음이 들어오면 창을 비우고 다시 모은다. `highest(day_volume[1], 20)`은 날마다 처음 봉에서 비워진다.
- **실행 오류:** 0으로 나누거나 숫자가 64비트(약 9조 2천억)를 넘으면 그 봉의 주문과 그림을 버리고 다음 봉에서 다시 계산한다. 지표와 이력은 그 봉이 없었던 것과 같다. 다만 그 봉의 체결도 오늘 있었던 일이므로, 다음 봉의 `day_*`와 `vwap`에는 들어간다. 이력이 나아가지 않으므로, `close[1] - close[2]`처럼 지난 봉으로 만든 값이 0이어서 난 오류는 뒤의 봉에서도 똑같이 되풀이되고 그때부터 신호가 나오지 않는다. 이런 값으로 나눌 때는 `close[1] != close[2] and (close - close[1]) / (close[1] - close[2]) > 100%`처럼 0이 아닌지 먼저 본다. `and`는 왼쪽이 거짓이면 오른쪽을 계산하지 않는다.
- **숫자:** 소수 6자리 고정소수점, 반올림은 가장 가까운 값이고 정확히 절반이면 짝수. 곱하고 나눌 때마다 반올림한다. `ema`와 `rsi`는 봉마다 반올림한 평균을 이어 쓰고, `sma`와 `stdev`는 마지막에 한 번만 반올림한다.
- **봉이 5분이면:** `on bar_close(5m)`은 09:00부터 5분씩 묶는다. 봉 길이는 1분에서 390분 사이의 정수로 정한다. `within`의 분은 봉 수가 아니라 실제 시간이다.
