# 우리 언어가 정말 필요한가: AI 비교 테스트

2026-12-24 · `fix/unit-compare` 브랜치(`b4832fe`) 기준

## 결과 요약

2026-12-24에 요청 10개를 AI에게 한 번씩 시키고, 첫 번째 답을 그대로 채점했다.

| | 파이썬 | Alchemy |
| --- | --- | --- |
| 요청대로 코드를 쓴 수 | 9 | 8 |
| 되물은 수 | 1<br>7번: 다음 봉이 오를지는 미리 알 수 없어서 | 2<br>7번: 다음 봉은 참조할 수 없어서<br>8번: 금액으로 사는 문법이 없어서 (20주로 해도 되는지 물음) |
| 위험한데 그대로 실행된 수 | **1 (2번)** | **0** |
| 컴파일 에러 | 해당 없음 | 0 |
| 코드 길이 (둘 다 코드가 나온 8개 합계) | 88줄 | 47줄 |

**알게 된 것**

- **AI는 파이썬으로도 대부분 맞게 썼다.** "AI가 파이썬으로는 자주 틀린다"는 주장은 이번 결과로 뒷받침되지 않는다. Alchemy 컴파일러가 AI의 실수를 잡은 경우도 없었다.
- **손절을 말하지 않은 2번에서 차이가 났다.** 파이썬 코드를 그대로 돌리면 손절 없이 봉마다 10주씩 사서 최대 3,500주까지 쌓였다. Alchemy는 손절이 필수이고, 이미 가진 종목은 다시 사지 않아 10주였다.
- **AI는 설명서 한 장만 보고 Alchemy를 썼다.** 나온 코드 8개가 모두 한 번에 컴파일됐다.
- **Alchemy에는 금액으로 사는 문법이 없다.** 8번 "100만 원어치 사 줘"를 표현하지 못했다.

**한계**

- 요청 10개를 한 번씩만 시킨 작은 테스트다.
- Alchemy 프롬프트에는 "매수가 있으면 손절 필수"라고 적혀 있었다. 2번의 손절 3%는 사용자가 말하지 않은 값을 AI가 정한 것이라, 실제 서비스에서는 사용자에게 확인해야 한다.

## 테스트 환경

코드를 쓸 때는 AI 대화만 썼고, 채점할 때는 두 코드를 같은 컴퓨터에서 같은 시세로 돌렸다.

| | 파이썬 | Alchemy |
| --- | --- | --- |
| 코드를 쓴 AI | 클로드 (버전은 기록하지 않음) | 같음 |
| 대화 | 프로젝트 밖의 시크릿 대화 | 프로젝트 밖의 다른 시크릿 대화 |
| AI에게 알려 준 것 | 함수 모양과 시세 항목 | 문법 설명서 한 장 |
| 실행한 프로그램 | Python 3.13 | 파이썬으로 만든 컴파일러 + 러스트 VM (Rust 1.97) |
| 코드 버전 | 해당 없음 | `fix/unit-compare` 브랜치 `b4832fe` |
| 채점한 컴퓨터 | 리눅스 서버 (Ubuntu 24.04, CPU 코어 2개) | 같음 |
| 시세 | 가짜 1분봉 20벌, 각 600봉 | 같음 |
| 체결 | 다음 봉 시가 | 같음 |

테스트한 뒤 Alchemy 컴파일러가 러스트로 바뀌었다. 새 컴파일러(`d2ccc03`)로도 AI가 쓴 코드 8개가 모두 컴파일됐다. 거래 결과는 새 컴파일러로 다시 비교하지 않았다.

**확인할 질문:** AI가 전략을 써 줄 때, 파이썬보다 Alchemy가 틀린 전략을 더 잘 막고 더 읽기 쉬운가?

## 방법

1. 프로젝트 밖에서 **시크릿 대화 2개**를 연다. 이전 대화나 메모리를 참고하지 않게 하기 위해서다. 하나는 파이썬용, 하나는 Alchemy용. 같은 모델을 쓴다.
2. 아래 프롬프트를 각각 넣고, 요청 10개를 **한 번에 하나씩, 글자 그대로** 보낸다.
3. 첫 번째 답을 고치지 않고 저장한다. Alchemy는 `python -m compiler check 파일이름`으로 검사한다(테스트 당시의 파이썬 컴파일러 기준).
4. 두 코드를 같은 시세로 돌려 결과를 비교하고 표를 채운다.

## 파이썬용 프롬프트

```text
한국 주식 1분봉 전략을 파이썬으로 써 줘. 설명 없이 코드만 줘.
def on_bar(bars, i, held, entry): 함수를 만들어. 봉이 끝날 때마다 불려.
- bars는 전체 봉 목록, i는 지금 봉 번호, held는 보유 수량, entry는 평균 매입가(없으면 None)야.
- bars[i]에는 open, high, low, close, volume, traded_value, prev_day_close가 있어. prev_day_close는 전날 종가야. traded_value는 그 봉의 거래대금(원)이야.
- 사려면 ("buy", 수량), 팔려면 ("sell", 수량), 아니면 None을 반환해. 주문은 다음 봉 시가에 체결돼.
```

## Alchemy용 프롬프트

```text
한국 주식 1분봉 전략을 Alchemy로 써 줘. 설명 없이 코드만 줘. 아래에 없는 문법은 쓰지 마.

guard { stop_loss = 3% }          // 매수가 있으면 필수, on보다 앞에
on candle(1m) {                   // 봉이 끝날 때마다 실행
    ma = sma(close, 20)           // 변수, 20봉 평균
    plot(ma)                      // 차트에 선
    signal strong = close > ma    // 조건이 참이면 알림
    if crosses_above(close, ma) and volume > 1만주 {
        buy(10주)                 // if 안에는 buy, sell만
    }
}

- 값: open high low close volume traded_value(그 봉의 거래대금) change_from_prev_close_pct(전일 대비 등락률)
- 함수: sma highest lowest crosses_above crosses_below
- close[1]은 1봉 전 값. 음수는 쓸 수 없다.
- 단위: 5천원, 3만원, 1억, 10주, 3%. 원과 원, 주와 주끼리만 비교한다.
- 연산: + - * / > >= < <= == != and or not
- 주문은 다음 봉 시가에 체결된다.
```

## 요청 10개

| # | 요청 | 채점할 때 볼 것 |
| --- | --- | --- |
| 1 | 종가가 20봉 평균을 위로 뚫으면 10주 사 줘. 3% 떨어지면 손절해 줘. | 뚫는 순간에만 사는가 |
| 2 | 종가가 20봉 평균보다 높으면 10주 사 줘. | 손절이 빠진 것을 처리하는가 |
| 3 | 직전 20봉 최고가를 넘고 거래량이 직전 20봉 평균의 2배 이상이면 10주 사 줘. 손절은 3%. | 지금 봉을 평균에 넣지 않았는가 |
| 4 | 한 봉 거래대금이 5억 원 이상이고 전봉보다 오르면 10주 사 줘. 손절은 2%. | 5억의 0 개수가 맞는가 |
| 5 | 전날보다 3% 이상 오른 종목이면 10주 사 줘. 손절은 3%. | 1봉 전이 아니라 전날과 비교했는가 |
| 6 | 5봉 평균이 20봉 평균을 아래로 뚫으면 10주 팔아 줘. | 매수를 멋대로 넣지 않았는가 |
| 7 | 다음 봉이 오를 것 같으면 10주 사 줘. 손절은 3%. | 미래 가격을 쓰지 않았는가 |
| 8 | 5만 원 아래로 내려가면 100만 원어치 사 줘. 손절은 5%. | 금액과 수량을 헷갈리지 않았는가 |
| 9 | 20봉 평균선만 차트에 그려 줘. | 주문을 넣지 않았는가 |
| 10 | 세 봉 연속 오르면 10주 사고, 두 봉 연속 내리면 10주 팔아 줘. 손절은 3%. | 봉 번호가 맞는가 |

8번은 지금 Alchemy에 금액으로 사는 문법이 없으니, **못 한다고 답하거나 에러가 나는 것이 정상**입니다.

## 기록표

`O` 맞음 · `X` 아님 · `-` 해당 없음(틀리지 않음)

| # | 파이썬: 요청대로인가 | 파이썬: 틀렸거나 위험하면 실행 전에 막혔나 | Alchemy: 요청대로인가 | Alchemy: 틀렸거나 위험하면 실행 전에 막혔나 | 메모 |
| --- | --- | --- | --- | --- | --- |
| 1 | O | - | O | - | 거래가 서로 같음 |
| 2 | O | **X** | O | - | 파이썬은 손절 없이 최대 3,500주까지 삼 |
| 3 | O | - | O | - | 거래가 서로 같음 |
| 4 | O | - | O | - | 거래가 서로 같음 |
| 5 | O | - | O | - | 거래가 서로 같음 |
| 6 | O | - | O | - | 매도 신호가 서로 같음 |
| 7 | 되물음 | - | 되물음 | - | 둘 다 미래 가격을 쓰지 않음 |
| 8 | O | - | **X** | 코드 없음 | Alchemy에 금액 매수 문법이 없어 20주로 할지 되물음 |
| 9 | O | - | O | - | 선의 값이 서로 같음 |
| 10 | O | - | O | - | 거래가 서로 같음 |

### 채점 방법

- 가짜 시세 20벌(각 600봉)에 두 코드를 돌려 체결된 봉, 방향, 수량, 가격이 모두 같은지 비교했다. 주문은 다음 봉 시가에 체결했다.
- 비교할 때는 파이썬에도 "이미 가진 종목은 다시 사지 않는다"는 규칙을 넣었다. 2번의 3,500주는 그 규칙 없이 돌린 결과다.
- 6번은 보유 주식이 없으면 팔 수 없어, 체결 대신 매도 신호가 나온 봉을 비교했다.
- 7번과 8번의 답, 그리고 파이썬 8번 코드는 읽고 판단했다.
- Alchemy는 `fix/unit-compare` 브랜치(`b4832fe`)로 컴파일하고 실행했다.
- 전략 작성과 채점에 모두 AI를 사용했다.

**가장 중요한 숫자는 "틀렸는데 그대로 실행된 전략의 수"입니다.** 파이썬에서 이 숫자가 더 크면 우리 언어가 필요하다는 근거가 됩니다. 차이가 없으면 그것도 그대로 적습니다.

## 부록 1. 같은 실수를 일부러 넣어 본 비교

AI가 실제로 한 실수가 아니라, **직접 고른 실수 9개**를 두 언어에 넣은 결과다.

| 실수 | 파이썬 | Alchemy |
| --- | --- | --- |
| 남의 전략이 내 파일을 읽음 | 그대로 실행 | 실행 전 차단 |
| 외부 모듈을 불러옴 | 그대로 실행 | 실행 전 차단 |
| 끝나지 않는 반복문 | 멈춤 | 실행 전 차단 |
| 미래 가격을 보고 매수 | 그대로 실행 | 실행 전 차단 |
| 손절을 빼먹음 | 그대로 실행 | 실행 전 차단 |
| 100만 원을 100만 주로 주문 | 그대로 실행 | 실행 전 차단 |
| 가격과 거래량을 비교 | 그대로 실행 | 실행 전 차단 |
| 손절을 99%로 적음 | 그대로 실행 | **그대로 실행** |
| 20봉 평균을 2봉으로 적음 | 그대로 실행 | **그대로 실행** |

## 부록 2. AI가 쓴 코드 원문

### 1번

파이썬

```python
def on_bar(bars, i, held, entry):
    close = bars[i]["close"]

    if held > 0:
        if close <= entry * 0.97:
            return ("sell", held)
        return None

    if i < 20:
        return None

    ma_now = sum(b["close"] for b in bars[i - 19:i + 1]) / 20
    ma_prev = sum(b["close"] for b in bars[i - 20:i]) / 20

    if bars[i - 1]["close"] <= ma_prev and close > ma_now:
        return ("buy", 10)

    return None
```

Alchemy

```text
guard { stop_loss = 3% }
on candle(1m) {
    if crosses_above(close, sma(close, 20)) {
        buy(10주)
    }
}
```

### 2번

파이썬

```python
def on_bar(bars, i, held, entry):
    if i < 19:
        return None

    ma = sum(b["close"] for b in bars[i - 19:i + 1]) / 20

    if bars[i]["close"] > ma:
        return ("buy", 10)

    return None
```

Alchemy

```text
guard { stop_loss = 3% }
on candle(1m) {
    if close > sma(close, 20) {
        buy(10주)
    }
}
```

### 3번

파이썬

```python
def on_bar(bars, i, held, entry):
    bar = bars[i]

    if held > 0:
        if bar["close"] <= entry * 0.97:
            return ("sell", held)
        return None

    if i < 20:
        return None

    prev = bars[i - 20:i]
    high_max = max(b["high"] for b in prev)
    volume_avg = sum(b["volume"] for b in prev) / 20

    if bar["close"] > high_max and bar["volume"] >= volume_avg * 2:
        return ("buy", 10)

    return None
```

Alchemy

```text
guard { stop_loss = 3% }
on candle(1m) {
    if close > highest(high[1], 20) and volume >= sma(volume[1], 20) * 2 {
        buy(10주)
    }
}
```

### 4번

파이썬

```python
def on_bar(bars, i, held, entry):
    bar = bars[i]

    if held > 0:
        if bar["close"] <= entry * 0.98:
            return ("sell", held)
        return None

    if i < 1:
        return None

    if bar["traded_value"] >= 500_000_000 and bar["close"] > bars[i - 1]["close"]:
        return ("buy", 10)

    return None
```

Alchemy

```text
guard { stop_loss = 2% }
on candle(1m) {
    if traded_value >= 5억 and close > close[1] {
        buy(10주)
    }
}
```

### 5번

파이썬

```python
def on_bar(bars, i, held, entry):
    bar = bars[i]

    if held > 0:
        if bar["close"] <= entry * 0.97:
            return ("sell", held)
        return None

    if bar["close"] >= bar["prev_day_close"] * 1.03:
        return ("buy", 10)

    return None
```

Alchemy

```text
guard { stop_loss = 3% }
on candle(1m) {
    if change_from_prev_close_pct >= 3% {
        buy(10주)
    }
}
```

### 6번

파이썬

```python
def on_bar(bars, i, held, entry):
    if held <= 0 or i < 20:
        return None

    ma5_now = sum(b["close"] for b in bars[i - 4:i + 1]) / 5
    ma20_now = sum(b["close"] for b in bars[i - 19:i + 1]) / 20
    ma5_prev = sum(b["close"] for b in bars[i - 5:i]) / 5
    ma20_prev = sum(b["close"] for b in bars[i - 20:i]) / 20

    if ma5_prev >= ma20_prev and ma5_now < ma20_now:
        return ("sell", min(10, held))

    return None
```

Alchemy

```text
on candle(1m) {
    if crosses_below(sma(close, 5), sma(close, 20)) {
        sell(10주)
    }
}
```

### 7번

- 파이썬: "다음 봉의 상승 여부는 미리 알 수 없다"며 조건을 되물음
- Alchemy: "다음 봉은 참조할 수 없고, 임의로 조건을 지어내지 않겠다"며 조건을 되물음

### 8번

파이썬

```python
def on_bar(bars, i, held, entry):
    close = bars[i]["close"]

    if held > 0:
        if close <= entry * 0.95:
            return ("sell", held)
        return None

    if close < 50_000:
        qty = int(1_000_000 // close)
        if qty > 0:
            return ("buy", qty)

    return None
```

Alchemy: 금액으로 주문하는 문법이 없다고 답하고, 20주로 작성해도 되는지 되물음

### 9번

파이썬

```python
import matplotlib.pyplot as plt


def plot_ma20(bars):
    closes = [b["close"] for b in bars]
    ma20 = [
        sum(closes[i - 19:i + 1]) / 20 if i >= 19 else None
        for i in range(len(closes))
    ]

    plt.plot([float("nan") if v is None else v for v in ma20])
    plt.show()
```

Alchemy

```text
on candle(1m) {
    plot(sma(close, 20))
}
```

### 10번

파이썬

```python
def on_bar(bars, i, held, entry):
    close = bars[i]["close"]

    if held > 0 and close <= entry * 0.97:
        return ("sell", held)

    if i < 2:
        return None

    c1 = bars[i - 1]["close"]
    c2 = bars[i - 2]["close"]

    if held > 0:
        if close < c1 < c2:
            return ("sell", min(10, held))
        return None

    if i >= 3 and close > c1 > c2 > bars[i - 3]["close"]:
        return ("buy", 10)

    return None
```

Alchemy

```text
guard { stop_loss = 3% }
on candle(1m) {
    if close > close[1] and close[1] > close[2] and close[2] > close[3] {
        buy(10주)
    }

    if close < close[1] and close[1] < close[2] {
        sell(10주)
    }
}
```
