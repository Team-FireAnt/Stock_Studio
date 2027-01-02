# AI에게 주는 Alchemy 설명서

우리말 요청을 Alchemy 코드로 옮기는 AI에게 그대로 준다. **지금 돌아가는 문법만** 담았다. 여기 있는 코드는 모두 `compiler/tests/guide.rs`가 컴파일해 본다. 문법을 바꾸면 이 글도 함께 고친다.

## 규칙

- v0.6의 실행 예제를 작성할 때는 현재 모듈로 컴파일할 수 있는 범위만 사용한다. 문법 검사 결과에 실행 제약이 있는지도 확인한다.

- 여기에 없는 문법은 쓰지 않는다. 옮길 수 없는 요청이면 비슷한 것을 지어내지 말고 무엇이 안 되는지 말한다. 맨 아래 표에 대신할 방법이 있다.
- 사는 코드에는 손절이 꼭 있어야 한다. 사용자가 손절을 말하지 않았으면 값을 정하지 말고 되묻는다.
- 몇 주를 살지, 무엇과 견줄지처럼 빠진 것도 되묻는다.
- 앞으로의 가격은 알 수 없다. "오를 것 같으면"은 어떤 조건으로 판단할지 되묻는다.
- "평균보다 높은 동안"과 "평균을 넘는 순간"은 다른 코드다. 어느 쪽인지 모르면 묻는다.
- 검사에 걸리면 알려 준 줄과 칸, 설명을 보고 고친 뒤 다시 검사한다.

## 기본 모양

사고파는 전략은 첫 줄에 `trade`를 적는다.

```alchemy
trade
stop_loss = 3%

on candle(1m) {
    average = sma(close, 20) // 최근 20봉의 평균 종가
    // 거래량 > 1000주 + 종가가 SMA를 상향 돌파 → 매수
    if cross_up(close, average) and volume > 1000주 {
        buy(10주)
    }
    if cross_down(close, average) {
        sell(all)
    }
}
```

차트에 그리고 알리기만 하는 전략은 첫 줄에 `chart`를 적는다. 주문, 손절, `my`을 쓸 수 없다.

```alchemy
chart

on candle(1m) {
    average = sma(close, 20)
    draw(average, "blue")
    signal above_avg = close > average
}
```

- 순서는 `trade` 또는 `chart`, `leader`(필요할 때), 매매 설정(매수 시 `stop_loss` 필수), `on`이다. 첫 줄은 빼도 되지만 새로 쓸 때는 적는다.
- `on candle(1m)`은 1분봉을 쓴다. 주기는 파일에 하나만 분으로 적는다. 백테스트는 `1m` `5m` `15m` `30m` `60m`에서 봉이 끝날 때 판단한다.
- 장중 매매는 `1m`을 쓴다. 매수·매도를 틱마다 판단할지 봉이 끝날 때 판단할지는 실행할 때 고른다. 둘 다 `on candle(1m)`으로 적는다. 틱마다 판단해도 `close[1]`은 직전 확정 봉의 종가다.
- 매수할 때는 `on` 앞에 손절을 한 줄로 적는다. `stop_loss = 3%`처럼 0% 초과 30% 이하로 적는다. 장중 손절은 매수·매도의 판단 시점과 관계없이 틱마다 확인한다. 손절을 `if`로 또 적지 않는다.
- `if` 안에는 `buy`와 `sell`만 쓴다. `else`는 없으니 반대 조건을 `if`로 하나 더 쓴다. `if` 안에 `if`를 넣지 않는다.
- 이름은 한 번만 정하고, 정한 뒤에만 쓴다. 이름은 영문자로 시작하고, 그 뒤에는 영문자·숫자·밑줄을 쓴다. `price`와 `ma_20`은 가능하고 `_price`와 `_`는 쓸 수 없다. 값의 이름이나 함수 이름과 같으면 안 된다. `half`, `all`, `vs`, `my`, `last`, `day`, `bar`, `stop_loss`, `max_buys`도 변수와 신호 이름으로 쓸 수 없다.
- 한 줄에 문장 하나를 쓴다. 줄 끝에 `;`를 붙이지 않는다.
- 문자열 밖의 `//` 뒤에는 어떤 문자든 쓸 수 있다. 컴파일러는 줄 끝까지 건너뛴다. 주석에 적은 조건과 주문은 실행되지 않는다.
- 주석 밖의 한글은 `10주`, `8만원` 같은 단위·배수와 `leader` 선언의 종목명에만 쓴다. 표식, 색, 패널 제목 등 나머지 문자열에는 영문, 숫자, 공백과 ASCII 기호만 쓴다.

## 값

| 이름 | 뜻 | 단위 |
|---|---|---|
| `open` `high` `low` `close` | 이번 봉의 시가, 고가, 저가, 종가 | 원 |
| `volume` | 이번 봉의 거래량 | 주 |
| `value` | 이번 봉의 거래대금 | 원 |
| `last.close` | 전 거래일의 종가 | 원 |
| `close vs last.close` | 전 거래일 종가보다 오르내린 비율 | % |
| `day.open` `day.high` `day.low` | 오늘의 시가, 이 봉까지의 고가와 저가 | 원 |
| `day.volume` | 오늘 이 봉까지의 거래량 | 주 |
| `day.value` | 오늘 이 봉까지의 거래대금 | 원 |
| `my.shares` | 가진 수량. 없으면 0주 | 주 |
| `my.avg_price` | 산 가격의 평균 | 원 |
| `my.ratio` | 산 가격보다 오르내린 비율 | % |

- `close[1]`은 한 봉 앞의 값이다. 변수에도 `average[1]`처럼 쓴다. `[ ]` 안에는 0 이상의 정수를 직접 적는다. 앞으로의 값은 읽을 수 없다.
- 한 봉 앞과 하루 앞은 다르다. "전날보다"는 `close[1]`이 아니라 `last.close`나 `close vs last.close`다.
- 봉이 모자라거나 가진 주식이 없으면 값이 없다. 분모가 0인 것을 컴파일할 때 알면 `E_ZERO`가 난다. 실행 중에 분모가 0이 되면 그 계산의 값만 없다. 값이 없는 비교는 참이 아니고, `not`을 붙여도 참이 되지 않는다.

- `A vs B`는 B에 대한 A의 변화율이다. 가격, 거래량, 거래대금 중 같은 단위끼리 쓴다. 기준이 0 이하이거나 값이 빠지면 모름이다. 사칙연산 뒤, 비교 전에 계산한다. 지금 생성할 수 있는 코드는 `close vs last.close`, `leader.close vs leader.last.close`와 양수로 확정되는 상수를 기준으로 삼는 식이다. 다른 기준값을 일반 나눗셈으로 치환하면 0일 때 결과가 달라지므로 치환하지 않는다.

## 숫자와 단위

- 원: `70000원` `5천원` `8만원` `5억원`. 주: `10주` `1만주`. 비율: `3%`. 시간: `5m`. 숫자와 단위는 붙여 쓴다.
- 원은 원끼리, 주는 주끼리 견준다. `close > 80000`이 아니라 `close > 80000원`이다.
- **비율에는 꼭 `%`를 붙인다.** `close vs last.close >= 3`은 단위 오류다. 컴파일 때 0으로 확인되는 수만 %를 생략할 수 있다.
- **`천`, `만`, `천만`, `억` 뒤에는 반드시 `원`이나 `주`를 붙인다.** 예를 들어 금액은 `3만원`, 수량은 `3만주`다. 뜻이 불분명하면 어느 단위인지 묻는다.
- 곱셈 계수와 봉 수에는 단위가 없다. `2 * close`의 2는 계수이고 `sma(close, 20)`의 20은 봉 수다. `rsi`의 값에도 단위가 없다.
- `1억 5천만원`처럼 둘로 나눠 적지 않는다. `1.5억원`으로 적는다. `100,000원`처럼 쉼표를 넣지 않는다.

## 계산과 조건

계산은 `+ - * /`, 비교는 `> >= < <= == !=`, 조건은 `and` `or` `not`이다. `a < b < c`는 `a < b and b < c`로 적는다.

| 함수 | 뜻 |
|---|---|
| `sma(값, 20)` | 20봉의 평균 |
| `ema(가격, 12)` | 가까운 봉을 더 무겁게 보는 평균 |
| `rsi(가격, 14)` | 오른 폭과 내린 폭을 견준 0~100의 값 |
| `stdev(값, 20)` | 20봉의 표준편차 |
| `highest(값, 20)` `lowest(값, 20)` | 20봉 가운데 가장 높은 값, 낮은 값 |
| `cross_up(a, b)` `cross_down(a, b)` | a가 b를 위로, 아래로 넘은 봉에서만 참 |

- `sma`, `ema`, `rsi`, `highest`, `lowest`의 기간은 1~10,000봉, `stdev`는 2~10,000봉이다. 기간은 `sma(close, 10000)`처럼 단위 없는 정수 상수로 적는다.
- 과거 참조는 `close[0]`부터 `close[10000]`까지다. `[0]`은 현재 봉이다. 기간과 첨자의 상한은 각각 적용한다. 분 단위 주기와 `within`의 시간에는 이 상한을 적용하지 않는다.
- 준비 봉은 과거 값을 계산하려고 실행 시작 전에 읽는 봉이다. 검사 결과에서 `ema(close, 2500)`은 준비 봉이 정확히 10,000개다. `ema(close, 2501)`은 10,004개가 필요해 `warmup_bars`는 10,000이고 `warmup_capped`는 참이다.
- 함수는 모두 이번 봉까지 센다. 이번 봉을 빼려면 `highest(high[1], 20)`처럼 한 봉 앞의 값을 넣는다.
- `cross_up`에는 봉마다 바뀌는 값만 넣는다. 정해진 가격을 넘는 순간은 `close[1] <= 80000원 and close > 80000원`으로 적는다.

| 말 | 조건 |
|---|---|
| 20봉 평균보다 높은 동안 | `close > sma(close, 20)` |
| 20봉 평균을 위로 넘는 순간 | `cross_up(close, sma(close, 20))` |
| 8만원을 넘는 순간 | `close[1] <= 8만원 and close > 8만원` |
| 앞 20봉의 최고가를 넘으면 | `close > highest(high[1], 20)` |
| 세 봉 연속 오르면 | `close > close[1] and close[1] > close[2] and close[2] > close[3]` |
| 거래량이 앞 20봉 평균의 2배면 | `volume >= sma(volume[1], 20) * 2` |
| 오른 봉이면(양봉) | `close > open` |
| 전날보다 3% 이상 올랐으면 | `close vs last.close >= 3%` |
| 오늘 최고가를 새로 쓰면 | `day.high > day.high[1]` |
| 20봉 최고가에서 5% 내려오면 | `close <= highest(high, 20) * 0.95` |
| 산 가격보다 5% 오르면 | `my.ratio >= 5%` |

## 사고팔기

| 문법 | 뜻 |
|---|---|
| `buy(10주)` | 10주를 산다. 백테스트에서는 다음 봉의 시가에 체결된다 |
| `sell(10주)` | 10주를 판다. 가진 것보다 많으면 가진 만큼 판다 |
| `sell(all)` | 모두 판다 |
| `sell(half)` | 절반을 판다. 1주가 안 되는 부분은 버린다 |
| `buy(10주, close)` | 지금 종가로 지정가 주문을 낸다. 그날 장이 끝날 때까지 기다린다 |
| `buy(10주, 70000원, 5m)` | 7만원에 지정가 주문을 내고 5분만 기다린다. `sell`도 같다 |

- 한 번에 10,000주까지 된다. 살 수량은 `10주`처럼 직접 적는다.
- `max_buys`를 생략하면 종목당 한 번만 산다. 나눠 사려면 아래처럼 횟수를 정한다. 기다리는 주문이 있으면 새 주문을 내지 않는다.
- 장의 첫 봉에서는 사지 않는다. 첫 봉에서 조건이 맞아도, 전날 마지막 봉에서 낸 주문이 넘어와도 사지 않는다.
- 지정가는 호가 단위에 맞아야 한다. 맞지 않으면 고쳐 주지 않고 주문하지 않는다. `close * 0.99`처럼 계산한 가격은 거의 맞지 않으니 `close`, `low[1]`처럼 시장에 있던 가격이나 직접 적은 가격을 쓴다.

| 가격 | 호가 단위 |
|---|---|
| 2,000원 미만 | 1원 |
| 5,000원 미만 | 5원 |
| 20,000원 미만 | 10원 |
| 50,000원 미만 | 50원 |
| 200,000원 미만 | 100원 |
| 500,000원 미만 | 500원 |
| 500,000원 이상 | 1,000원 |

가진 종목을 더 사려면 `on` 앞에 `stop_loss`와 `max_buys`를 한 줄씩 적는다. 아래는 10주씩 세 번까지 산다.

```alchemy
trade
stop_loss = 3%
max_buys = 3

on candle(1m) {
    if cross_up(close, sma(close, 20)) { buy(10주) }
}
```

- `max_buys`에는 단위 없는 정수 1부터 10까지 적는다. 첫 매수도 포함한다. 같은 주문이 나뉘어 체결돼도 한 번으로 센다. 일부만 팔면 횟수를 유지하고 모두 팔면 처음부터 다시 센다.
- 조건이 계속 맞으면 봉마다 이어서 산다. 띄엄띄엄 사려면 위처럼 넘어서는 순간을 조건으로 쓴다.
- 손절과 `my.ratio`는 산 가격의 평균으로 계산한다.

## 기준 종목, 공급사, 고객사

다른 한 종목의 움직임이나 그 회사와의 거래 관계를 조건으로 쓸 때만 `leader`를 적는다. 코드가 사고파는 종목이 아니라 견주는 종목이다.

```alchemy
trade
leader = "990010"
stop_loss = 3%

on candle(1m) {
    is_supplier = has(leader.suppliers, stock)
    if is_supplier and leader.close vs leader.last.close >= 3% { buy(10주) }
}
```

- `leader`에는 `leader = "삼성전자"`처럼 정확한 종목명이나 `leader = "005930"`처럼 여섯 글자 종목 코드를 큰따옴표 안에 적는다. 예제의 `990010`은 가상 코드다.
- 사용자가 준 전체 종목명이 종목 목록에서 코드 하나와 일치할 때만 그 코드를 쓴다. 이름의 일부만 있거나 동명 종목이 여럿이면 시장과 코드를 보여 주고 선택을 요청한다. 목록이 없으면 코드를 묻는다. 코드를 기억으로 추정하지 않는다.
- 저장·재생에는 이름이 확정된 코드 형태의 소스를 쓴다. `leader.공급사`는 허용하지 않는다. 관계는 영문으로 쓴다.
- `leader.close`는 기준 종목의 종가, `leader.last.close`는 그 종목의 전 거래일 종가다. 현재 실행용 코드에서는 이 값을 따로 읽지 않는다.  `leader.close vs leader.last.close`는 전 거래일보다 오르내린 비율이다.
- `leader.suppliers`는 기준 종목에 납품하는 회사들, `leader.customers`는 기준 종목이 납품하는 회사들이다. 방향을 바꾸지 않는다.
- `has(leader.suppliers, stock)`은 지금 종목이 그 안에 있으면 참이다. 둘째 자리에는 언제나 `stock`을 쓴다. `count(leader.customers)`는 회사의 수다.
- 관계는 공시로 그때까지 알려진 것만 본다. 확인하지 못했으면 값이 없다.

## 차트와 알림

| 문법 | 뜻 |
|---|---|
| `draw(값, "색")` | 선을 그린다 |
| `mark(조건, "글자", "색", "모양", 가격)` | 조건이 맞은 봉에 표식을 찍는다 |
| `line(80000원, "색")` | 움직이지 않는 가로선. 가격 칸에서는 원을 붙인다 |
| `panel("이름") { … }` | 가격 아래의 다른 칸. 안에는 `draw`과 `line`만 쓴다 |
| `signal 이름 = 조건` | 조건이 맞은 봉에 이름을 남긴다. 이 이름은 다른 식에서 쓸 수 없다 |

- 색, 모양, 표식의 가격은 뺄 수 있다. 같은 조건을 신호와 주문에 함께 쓰려면 변수에 먼저 담는다.
- 색은 `red` `orange` `yellow` `green` `blue` `purple` `gray` `black` 또는 `"#2563EB"`다. 모양은 `circle` `star` `up` `down`다.
- 가격과 단위가 다른 값(거래량, 비율, `rsi`)은 `panel` 안에 그린다.
- 켜 둔 매매 전략이 사고판 자리는 차트 전략에서 `fill.buy_qty` `fill.sell_qty`(주), `fill.buy_price` `fill.sell_price`(원)로 읽는다. 매매 전략에서는 쓸 수 없다.

```alchemy
chart

on candle(1m) {
    mark(fill.buy_qty > 0주, "Buy", "red", "up", fill.buy_price)
    mark(fill.sell_qty > 0주, "Sell", "blue", "down", fill.sell_price)
}
```

## 예제

**종가가 20봉 평균을 위로 뚫으면 10주 사고 알려 줘. 손절은 3%.**

```alchemy
trade
stop_loss = 3%

on candle(1m) {
    breakout = cross_up(close, sma(close, 20))
    signal crossed = breakout
    if breakout { buy(10주) }
}
```

**직전 20봉 최고가를 넘고 거래량이 직전 20봉 평균의 2배 이상이면 10주 사 줘. 손절은 3%.**

```alchemy
trade
stop_loss = 3%

on candle(1m) {
    if close > highest(high[1], 20) and volume >= sma(volume[1], 20) * 2 {
        buy(10주)
    }
}
```

**전날보다 3% 이상 오르는 순간 10주 사고, 5% 이익이 나면 모두 팔아 줘. 손절은 2%.**

```alchemy
trade
stop_loss = 2%

on candle(1m) {
    rise = close vs last.close
    if rise[1] < 3% and rise >= 3% { buy(10주) }
    if my.ratio >= 5% { sell(all) }
}
```

**20봉 평균을 위로 뚫으면 10주 사고, 아래로 뚫으면 가진 것의 절반을 팔아 줘. 손절은 3%.**

```alchemy
trade
stop_loss = 3%

on candle(1m) {
    average = sma(close, 20)
    if cross_up(close, average) { buy(10주) }
    if cross_down(close, average) { sell(half) }
}
```

**RSI가 30 아래로 내려가면 그때 종가에 5분만 지정가로 5주 걸어 줘. 70을 넘으면 다 팔아. 손절은 4%.**

```alchemy
trade
stop_loss = 4%

on candle(1m) {
    rsi14 = rsi(close, 14)
    if rsi14[1] >= 30 and rsi14 < 30 { buy(5주, close, 5m) }
    if rsi14 > 70 { sell(all) }
}
```

**12봉, 26봉 지수평균선을 그리고 Golden cross에 노란 별을 저가에 찍어 줘. RSI도 아래에 보여 줘.**

```alchemy
chart

on candle(1m) {
    fast = ema(close, 12)
    slow = ema(close, 26)
    rsi14 = rsi(close, 14)
    draw(fast, "red")
    draw(slow, "blue")
    mark(cross_up(fast, slow), "Golden cross", "yellow", "star", low)
    panel("RSI") {
        draw(rsi14, "purple")
        line(70, "red")
        line(30, "blue")
    }
}
```

**볼린저밴드(20봉, 2배)와 MACD를 그려 줘.**

```alchemy
chart

on candle(1m) {
    middle = sma(close, 20)
    width = stdev(close, 20) * 2
    upper = middle + width
    lower = middle - width
    draw(middle, "gray")
    draw(upper, "red")
    draw(lower, "blue")

    macd = ema(close, 12) - ema(close, 26)
    macd_signal = ema(macd, 9)
    panel("MACD") {
        draw(macd, "green")
        draw(macd_signal, "orange")
        line(0원, "gray")
    }
}
```

## 틀린 예

| 틀린 코드 | 걸리는 것 | 고치기 |
|---|---|---|
| `if close > open { buy(100만원) }` | `E_UNIT` | 금액으로는 살 수 없다. 몇 주를 살지 되묻는다 |
| `if close > open { buy(10) }` | `E_UNIT` | `buy(10주)` |
| `if close > open { draw(close) }` | `E_CALL` | `if` 안에는 `buy`와 `sell`만 쓴다. 표시는 `mark(조건, …)`로 한다 |
| `_price = close` | `E_LEX` | `avg_price = close`처럼 영문자로 시작한다 |
| `a = 3만` | `E_LITERAL` | 금액이면 `3만원`, 수량이면 `3만주` |
| `signal a = close > 80000` | `E_UNIT` | `80000원` |
| `signal a = close > volume` | `E_UNIT` | 가격과 거래량은 견줄 수 없다 |
| `signal a = cross_up(close, 80000원)` | `E_UNIT` | `close[1] <= 80000원 and close > 80000원` |
| `a = close[-1]` | `E_HISTORY` | 앞으로의 값은 없다 |
| `a = close[10001]` | `E_HISTORY` | 첨자는 0부터 10,000까지다 |
| `a = sma(close, 10001)` | `E_WINDOW` | 기간은 최대 10,000봉이다 |
| `a = stdev(close, 1)` | `E_WINDOW` | 표준편차에는 최소 2봉이 필요하다 |
| `a = close / 0` | `E_ZERO` | 분모를 확인한다 |
| `a = sma(close, 5m)` | `E_UNIT` | 시간이 아니라 봉 수로 적는다 |
| `a = bollinger(close, 20)` | `E_NAME` | 함수 표에 있는 것만 쓴다. 볼린저밴드는 위의 예제처럼 만든다 |
| `line(80000)` | `E_UNIT` | `80000원` |
| `draw(close, "lime")` | `E_COLOR` | 위에 적은 색이나 `#RRGGBB` |
| `if close > open { buy(10주) } else { sell(10주) }` | `E_SYNTAX` | 반대 조건을 `if`로 하나 더 쓴다 |

손절 없이 `buy`를 쓰면 `E_GUARD`, `leader` 줄 없이 `leader.close`를 쓰면 `E_LEADER`, 첫 줄이 `chart`인데 주문을 쓰면 `E_KIND`다.

## 아직 안 되는 것

| 요청 | 답할 것 |
|---|---|
| 100만원어치 사기, 살 수 있는 만큼 사기 | 몇 주를 살지 묻는다 |
| 열 번 넘게 나눠 사기 | `max_buys`는 10까지다 |
| 몇 시부터 몇 시까지만, 장이 끝나기 전에 | 시각을 조건으로 쓸 수 없다 |
| 며칠이나 몇 봉이 지나면 팔기 | 산 뒤로 지난 시간을 셀 수 없다. 가격이나 지표 조건으로 판다 |
| 산 뒤의 최고가에서 내려오면 팔기 | 산 뒤의 최고가는 기억하지 못한다. `highest(high, 20)`처럼 봉 수를 정하면 된다 |
| 1초마다 판단하기 | 매초 실행하는 문법은 없다. 체결 때마다 판단하려면 장중 실행 설정에서 틱마다 판단하도록 고른다 |
| 1분봉 전략에서 일봉 평균 보기 | 주기는 하나다. 오늘의 값은 `day.`로 시작하는 이름으로 읽는다 |
| 기준 종목 말고 다른 종목, 지수, 환율 | 읽을 수 없다. 기준 종목은 하나다 |
| 공급 계약을 맺거나 끝낸 순간 | 아직 없다. 지금 공급사나 고객사인지만 본다 |
| 뉴스, 공시, 재무, 호가, 투자자별 매매 | 읽을 수 없다 |
| VI, 사이드카, 거래소와 시장의 이름, 기준가 | 언어에 이름은 있지만 시세에 값이 없어 돌아가지 않는다. 쓰지 않는다 |
| 구간을 색칠하기, 글 상자 | 없다. `mark`나 `draw`으로 보여 준다 |
| 반복문, 함수 만들기, 파일 읽기 | 없다 |
