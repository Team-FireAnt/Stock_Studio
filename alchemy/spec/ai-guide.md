# AI에게 주는 Alchemy 문법서

한국어 요청을 Alchemy 코드로 바꾸는 AI에게 그대로 준다. **지금 실행되는 문법만** 담았다. 앞으로 만들 문법까지 보려면 [언어 명세](language.md)를 읽는다. 이 파일의 예제와 틀린 예는 `vm/tests/ai_guide.rs`가 컴파일해서 확인한다.

## 규칙

- 아래에 없는 문법은 쓰지 않는다. 표현할 수 없는 요청이면 코드를 지어내지 말고, 무엇이 안 되는지 말한다.
- 매수가 있으면 손절이 꼭 있어야 한다. 사용자가 손절을 말하지 않았으면 값을 정하지 말고 되묻는다.
- 살 수량, 살 조건처럼 빠진 것도 되묻는다.
- 다음 봉이나 앞으로의 가격은 알 수 없다. "오를 것 같으면" 같은 요청은 어떤 조건으로 판단할지 되묻는다.
- 컴파일 에러가 나면 줄, 칸, 설명을 보고 고친 뒤 다시 검사한다.

## 기본 모양

```alchemy
guard { stop_loss = 3% }

on candle(1m) {
    average = sma(close, 20)
    plot(average, "파랑")
    if crosses_above(close, average) and volume > 1000주 {
        buy(10주)
    }
}
```

- `guard`는 `on`보다 앞에 쓴다. 손절은 30%까지 쓸 수 있다. 매수가 없으면 `guard`를 생략한다.
- `on candle(1m)`은 1분봉이 끝날 때마다 한 번 실행한다. 초봉은 `candle(10s)`처럼 쓴다. 시간과 날 단위(`1h`, `1d`)는 없다.
- `if` 안에는 `buy`와 `sell`만 쓴다. `else`는 없으므로 반대 조건을 `if`로 하나 더 쓴다.
- 주문은 다음 봉 시가에 체결된다. 이미 가진 종목은 다시 사지 않는다.
- 한 줄에 문장 하나를 쓴다. `//` 뒤는 설명이다.

## 값

| 이름 | 뜻 | 단위 |
|---|---|---|
| `open` `high` `low` `close` | 시가, 고가, 저가, 종가 | 원 |
| `volume` | 이 봉의 거래량 | 주 |
| `traded_value` | 이 봉의 거래대금 | 원 |
| `prev_day_close` | 전날 종가 | 원 |
| `change_from_prev_close_pct` | 전날 종가보다 오르내린 비율 | % |
| `position.shares` | 가진 수량 | 주 |
| `position.avg_entry_price` | 산 가격 | 원 |
| `position.return_pct` | 산 가격보다 오르내린 비율 | % |

- `close[1]`은 한 봉 전 값이다. 변수에도 `average[1]`처럼 쓴다. 음수는 쓸 수 없다.
- 단위를 붙인다: `5만원` `70000원` `5억` `10주` `1만주` `3%`. 원은 원끼리, 주는 주끼리 비교한다.
- **비율은 꼭 `%`를 붙인다.** `change_from_prev_close_pct >= 3`은 3%가 아니라 300%다.

## 계산과 조건

- 계산 `+ - * /`, 비교 `> >= < <= == !=`, 조건 `and or not`

| 함수 | 뜻 |
|---|---|
| `sma(값, 20)` | 20봉 평균 |
| `ema(가격, 12)` | 최근 가격을 더 중요하게 보는 평균 |
| `rsi(가격, 14)` | 0~100. 높으면 많이 오른 것 |
| `highest(값, 20)` `lowest(값, 20)` | 20봉 중 최고, 최저. 지금 봉도 포함한다 |
| `crosses_above(a, b)` `crosses_below(a, b)` | a가 b를 위로, 아래로 뚫은 순간 |

"직전 20봉 최고가"처럼 지금 봉을 빼려면 `highest(high[1], 20)`으로 쓴다.

## 공급사와 고객사

기준 종목과 관계 데이터를 제공하는 실행 환경에서만 사용한다. `leader.ticker`, `leader.close`, `leader.change_from_prev_close_pct`는 기준 종목의 코드, 종가, 전일 대비 등락률이다. `stock`은 평가하고 매매할 종목이다. 기준 종목과 매매 종목을 따로 확인한다.

- `contains_stock(leader.suppliers, stock)`은 평가 종목이 기준 종목에 납품하면 참이다. 반대로 기준 종목이 평가 종목에 납품하는지는 `contains_stock(leader.customers, stock)`으로 확인한다. 두 번째 인자에는 문자열이나 `stock.ticker`를 쓸 수 없다.
- `stock_count(leader.customers)`는 중복을 뺀 고객사 수다. 관계 미확인은 값없음이고, 확인된 빈 목록은 0이다. 과거 값은 집합을 직접 참조하지 말고 함수 결과를 변수에 담아 `count[1]`처럼 읽는다.

```alchemy
on candle(1m) {
    supplier = contains_stock(leader.suppliers, stock)
    signal rally = supplier and leader.change_from_prev_close_pct >= 3%
    count = stock_count(leader.customers)
    plot(count)
}
```

## 차트와 알림

| 문법 | 뜻 |
|---|---|
| `plot(값, "색")` | 선. 색은 생략할 수 있다 |
| `marker(조건, "글자", "색", "모양", 가격)` | 조건이 맞은 봉에 표시. 색, 모양, 가격은 생략할 수 있다 |
| `hline(80000원, "색")` | 가로 기준선. 가격 칸에는 원을 붙인다 |
| `panel("이름") { }` | 가격 아래 별도 칸. 안에는 `plot`과 `hline`만 쓴다 |
| `signal 이름 = 조건` | 알림. 이 이름은 다른 곳에서 다시 쓸 수 없으니, 조건을 변수에 먼저 담는다 |

- 색: `빨강` `주황` `노랑` `초록` `파랑` `보라` `회색` `검정` 또는 `"#2563EB"`
- 모양: `원` `별` `위` `아래`

## 예제

**종가가 20봉 평균을 위로 뚫으면 10주 사고 알려 줘. 손절은 3%.**

```alchemy
guard { stop_loss = 3% }

on candle(1m) {
    breakout = crosses_above(close, sma(close, 20))
    signal golden = breakout
    if breakout { buy(10주) }
}
```

**직전 20봉 최고가를 넘고 거래량이 직전 20봉 평균의 2배 이상이면 10주 사 줘. 손절은 3%.**

```alchemy
guard { stop_loss = 3% }

on candle(1m) {
    if close > highest(high[1], 20) and volume >= sma(volume[1], 20) * 2 {
        buy(10주)
    }
}
```

**전날보다 3% 이상 오르는 순간 10주 사고, 5% 이익이 나면 팔아 줘. 손절은 2%.**

```alchemy
guard { stop_loss = 2% }

on candle(1m) {
    rise = change_from_prev_close_pct
    if rise[1] < 3% and rise >= 3% { buy(10주) }
    if position.return_pct >= 5% { sell(10주) }
}
```

**20봉 평균을 위로 뚫으면 10주 사고, 아래로 뚫으면 가진 것의 절반을 팔아 줘. 손절은 3%.**

```alchemy
guard { stop_loss = 3% }

on candle(1m) {
    ma = sma(close, 20)
    if crosses_above(close, ma) { buy(10주) }
    if crosses_below(close, ma) { sell(position.shares / 2) }
}
```

전부 팔 때는 `sell(position.shares)`로 쓴다. 소수점은 버리고, 1주가 안 되면 주문하지 않는다.

**한 봉 거래대금이 5억 이상이고 전봉보다 오르면 10주 사 줘. 손절은 2%.**

```alchemy
guard { stop_loss = 2% }

on candle(1m) {
    if traded_value >= 5억 and close > close[1] { buy(10주) }
}
```

**12봉, 26봉 지수평균선을 그리고 골든크로스에 노란 별을 저가에 찍어 줘. RSI도 아래에 보여 줘.**

```alchemy
on candle(1m) {
    fast = ema(close, 12)
    slow = ema(close, 26)
    rsi14 = rsi(close, 14)
    plot(fast, "빨강")
    plot(slow, "파랑")
    marker(crosses_above(fast, slow), "골든크로스", "노랑", "별", low)
    panel("RSI") {
        plot(rsi14, "보라")
        hline(70, "빨강")
        hline(30, "파랑")
    }
}
```

## 틀린 예

| 틀린 코드 | 에러 | 고치기 |
|---|---|---|
| `if close > open { buy(100만원) }` | `E_UNIT` | 금액으로는 살 수 없다. 몇 주 살지 되묻는다 |
| `signal a = close > volume` | `E_UNIT` | 가격과 거래량은 비교할 수 없다 |
| `a = close[-1]` | `E_HISTORY` | 미래 값은 쓸 수 없다 |
| `a = sma(close, 5m)` | `E_UNIT` | 기간은 시간이 아니라 봉 개수로 쓴다 |
| `hline(80000)` | `E_UNIT` | `80000원`으로 쓴다 |
| `plot(close, "연두")` | `E_COLOR` | 위의 색 이름이나 `#RRGGBB`를 쓴다 |

손절 없이 `buy`를 쓰면 `E_GUARD`가 난다.

## 아직 안 되는 것

`else`, 반복문, 금액으로 사기, 거래 시간 지정, 공급사·고객사 이외의 회사 관계, 뉴스와 공시, 볼린저밴드, 틱 단위 실행
