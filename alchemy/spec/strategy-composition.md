# Alchemy에서 조건을 조합하고 주문 수량을 정하는 규칙

[컴파일러 작업 #33](https://github.com/Team-FireAnt/Stock_Studio/issues/33)과 [VM 작업 #38](https://github.com/Team-FireAnt/Stock_Studio/issues/38)의 공통 기준이다. 실행 기준은 `Alchemy`의 `4034310`이다. 아래 세 프로그램은 이 버전에서 그대로 실행된다. 절반 매도를 **주문으로 전달하는 기능**은 [컴파일러 #39](https://github.com/Team-FireAnt/Stock_Studio/issues/39)와 [VM #40](https://github.com/Team-FireAnt/Stock_Studio/issues/40)에서 구현할 규칙이다.

## 같은 시세로 세 전략 비교하기

[모의 1분봉 9개](../examples/expected/bars.tsv)를 각 전략에 처음부터 입력한다. 첫 봉의 보유량은 0주다. 세 예제는 [기준 전략과 출력](../examples/expected/)을 그대로 두고 같은 계산을 변수와 과거 참조로 풀어 쓴다.

### 1. 직전 세 봉의 최고 종가 돌파 알림

[alert.alc](../examples/composition/alert.alc) · [예상 출력](../examples/expected/alert.expected.tsv)

```text
on candle(1m) {
    peak = highest(close, 3)
    breakout_now = close > peak[1]
    signal breakout = breakout_now
}
```

`peak[1]`은 직전 봉까지의 최고 종가다. 현재 종가를 포함한 `peak`와 비교하면 자신의 최댓값을 넘을 수 없다. 4번 봉에서는 직전 종가 100·102·101 중 최고인 102를 현재 종가 103이 넘는다. 이 조건은 참인 봉마다 알림을 낸다.

| 봉 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 종가 | 100 | 102 | 101 | 103 | 104 | 105 | 103 | 99 | 98 |
| 직전 세 봉 최고 종가 | null | null | null | 102 | 103 | 104 | 105 | 105 | 105 |
| 돌파 알림 | — | — | — | 발생 | 발생 | 발생 | — | — | — |

### 2. 현재 봉을 포함한 3봉 이동평균선

[chart.alc](../examples/composition/chart.alc) · [예상 출력](../examples/expected/chart.expected.tsv)

```text
on candle(1m) {
    period = 3
    average = sma(close, period)
    plot(average)
}
```

기간은 컴파일 시 확인할 수 있는 양의 정수다. 첫 두 봉에도 `plot` 이벤트가 나오며 값은 `null`이다. 3번 봉에서 처음으로 (100 + 102 + 101) / 3 = 101이 나온다.

| 봉 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| average | null | null | 101 | 102 | 102.666667 | 104 | 104 | 102.333333 | 100 |

### 3. 직전 이동평균을 기준으로 매매하기

[trade.alc](../examples/composition/trade.alc) · [예상 출력](../examples/expected/trade.expected.tsv)

```text
guard { stop_loss = 3% }
on candle(1m) {
    moving = sma(close, 3)
    average = moving[1]
    above = close > average
    below = close < average
    plot(average)
    if above { buy(5주) }
    if below { sell(2주) }
}
```

한 봉에서 직전 예약을 시가로 체결하고, 확정된 종가로 다음 주문을 정한다. 표의 보유량은 시가 체결을 반영한 값이다. `average`는 위 차트의 값을 한 봉 뒤로 옮긴 결과다.

| 봉 | 시가 체결 | 보유량 | 종가 | average | 마감 시 주문 판단 |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | — | 0주 | 100 | null | 이력 부족 |
| 2 | — | 0주 | 102 | null | 이력 부족 |
| 3 | — | 0주 | 101 | null | 이력 부족 |
| 4 | — | 0주 | 103 | 101 | 5주 매수 예약 |
| 5 | 103원에 5주 매수 | 5주 | 104 | 102 | 보유 중이므로 추가 매수 생략 |
| 6 | — | 5주 | 105 | 102.666667 | 추가 매수 생략 |
| 7 | — | 5주 | 103 | 104 | 2주 매도 예약 |
| 8 | 102원에 2주 매도 | 3주 | 99 | 104 | 손절 우선, 남은 3주 매도 예약 |
| 9 | 98원에 3주 매도 | 0주 | 98 | 102.333333 | 보유량이 없어 매도 생략 |

8번 봉 종가 99원은 매입가 103원에서 3% 이상 하락했다. 일반 매도 조건도 참이지만 손절 주문 한 건만 예약한다. 두 매도의 모의 손익은 각각 −2원과 −15원이다. 이 예제는 수수료와 세금을 반영하지 않는다.

## 변수와 조건 재사용

| 표현 | 의미 |
| --- | --- |
| `period = 3` | 값을 선언한 뒤 같은 블록에서 사용한다. 선언 전 참조와 중복 선언은 오류다. |
| `moving = sma(close, period)` | 매 봉 하나의 값을 계산한다. 필요한 과거 값이 모일 때까지 `null`이다. |
| `moving[1]` | 계산한 지표의 한 봉 전 값이다. `[0]`은 현재 값이고 음수 인덱스는 허용하지 않는다. |
| `above = close > moving[1]` | 이름을 붙인 논리 조건이다. 비교할 값이 없으면 알림과 주문을 내지 않는다. |
| `signal rising = above` | 조건이 참인 봉에 `rising` 알림을 낸다. 현재 구현에서 `rising`은 출력 이름이다. |
| `if above { buy(1주) }` | 앞서 선언한 조건을 재사용한다. 매수가 있으면 `guard`의 손절 규칙이 필요하다. |

알림과 주문이 같은 조건을 써야 한다면 다음처럼 작성한다. 현재 버전에서 `if rising`은 `E_NAME`이다.

```text
guard { stop_loss = 3% }
on candle(1m) {
    up = close > close[1]
    signal rising = up
    if up { buy(1주) }
}
```

## 절반 매도와 손절

[현주의 제안](https://github.com/Team-FireAnt/Stock_Studio/issues/38#issuecomment-8056043569)에 따라 주문 판단 봉의 보유량으로 수량을 확정한다. 이전에 예약한 주문은 이 봉 시가에 이미 체결된 상태다. 다음 봉 시가에는 확정된 수량을 사용한다.

| 판단 시 보유량 | 수식 `position.shares / 2` | 소수점 버림 후 | 일반 매도 예약 | 일반 매도 체결 후 잔량 | 같은 판단 봉에 손절도 발생하면 |
| ---: | ---: | ---: | --- | ---: | --- |
| 0주 | 0주 | 0주 | 생략 | 0주 | 생략 |
| 1주 | 0.5주 | 0주 | 생략 | 1주 | 1주 전량 매도 |
| 5주 | 2.5주 | 2주 | 2주 | 3주 | 5주 전량 매도 |

- 일반 수식과 차트는 소수 부분을 유지한다. 양의 수량을 **주문으로 바꿀 때만** 소수점 아래를 버린다. 0주가 되면 주문을 만들지 않는다.
- 손절이 발생하면 판단 시 보유량 전부를 매도한다. 5주 중 2주를 이미 체결했다면 남은 3주가 대상이다.
- 위 매매 예제의 `sell(2주)`는 고정 주문이다. 5주의 절반과 결과가 같아도 다른 보유량에 맞춰 바뀌지 않는다. `plot(position.shares / 2)`는 소수 부분까지 표시한다.

[절반 매도 예제](../examples/composition/half_sell.alc)는 직전 이동평균을 밑돌면 같은 조건으로 알림과 매도 주문을 낸다. #39에서는 전량·절반 매도를 컴파일하고 저장할 수 있다. #40이 연결되기 전에는 수량식이 있는 전략을 첫 봉에서 중단한다. 매수만 처리한 결과가 정상으로 보이는 것을 막기 위해서다.

## 컴파일러가 VM에 넘기는 수량

기존 `.albc`의 `BUY`와 `SELL`은 유지한다. 수량식은 별도 명령 `SELL_EXPR`로 구분한다. 식의 값과 노드 번호가 모두 정수일 수 있어 서로 다른 명령 이름이 필요하다.

| 단계 | 명령 | 마지막 피연산자 |
| --- | --- | --- |
| 현재 | `BUY 7 5` | 조건 노드 7이 참이면 5주 매수 |
| 현재 | `SELL 9 2` | 조건 노드 9가 참이면 2주 매도 |
| 컴파일·저장 지원 | `SELL_EXPR 5 2` | 조건 노드 5가 참이면 수량 노드 2를 평가해 매도 |

다음은 `half = position.shares / 2`와 `if close < open { sell(half) }`의 **설계 예시**다. 노드는 헤더 다음부터 0으로 센다.

```text
ALCHEMY 1 1 0
FIELD position.shares
NUM 2000000
DIV 0 1
FIELD close
FIELD open
LT 3 4
OUTPUTS
EVAL 2
SELL_EXPR 5 2
```

- 컴파일러는 조건이 논리값이고 수량식이 주 단위인지 확인한다. `NUM 2000000`은 고정소수점으로 표현한 숫자 2다. `DIV 0 1`이 현재 보유량을 2로 나눈다.
- 로더는 참조할 노드가 있는지 검사한다. 기존 `SELL 5 2`를 수량식으로 해석하지 않는다. 이전 로더는 새 명령을 모르면 거절한다.
- VM은 손절을 먼저 확인하고 일반 매도라면 조건이 참일 때 수량식을 평가한다. 양의 값이 없으면 주문을 생략한다. 정수 변환 후 기존 주문 한도와 보유량 제한을 적용해 수량만 예약한다. 다음 봉에서 식을 다시 계산하지 않는다.

## 공급사 목록 입력 예시

[#21](https://github.com/Team-FireAnt/Stock_Studio/issues/21)의 [언어 팀 전달 형식](https://github.com/Team-FireAnt/Stock_Studio/blob/feat/knowledge-graph/knowledge_graph/CLAUDE.md#언어-팀에-주는-파일)에 따라 [모의 입력](../examples/composition/suppliers.jsonl)을 작성했다. 실제 공시 내역은 아니다. `leader`는 앞자리 0을 유지한 기준 종목 코드이고 `known_at`은 정보를 알게 된 시각(Unix 초)이다. 같은 종목에서 판단 시각 이하의 가장 최근 행만 사용한다.

| 조회 시각 | `suppliers` | 의미 |
| --- | --- | --- |
| 1798075799 | `null` | 아직 모른다. 다음 행을 미리 쓰지 않는다. |
| 1798075800 | `["042700"]` | 공급사 한 곳이 확인됐다. |
| 1798075860 | `[]` | 확인했으나 공급사가 없다. 앞서 확인한 목록을 그대로 쓰지 않는다. |

해당 시점까지 행이 한 건도 없으면 목록을 모르는 상태다. [입력 테스트](../vm/tests/supplier_input.rs)는 예제와 조회 기준을 검증한다. 현재 VM은 이 파일을 직접 읽지 않는다.

## 검증

저장소의 `alchemy` 폴더에서 실행한다.

```powershell
cargo test --locked --manifest-path vm/Cargo.toml --test composition
cargo run --locked --manifest-path vm/Cargo.toml -- examples/composition/trade.alc examples/expected/bars.tsv
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- disasm examples/composition/trade.alc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- disasm examples/composition/half_sell.alc
cargo test --locked --manifest-path vm/Cargo.toml --test sell_expr --test regression
```

[통합 테스트](../vm/tests/composition.rs)는 기준 전략과 조합한 전략을 같은 시세에 실행해 알림 3행, 차트 9행, 매매 15행을 각각 대조한다. [수량식 테스트](../vm/tests/sell_expr.rs)는 저장 전후의 조건·수량 노드와 단위를 확인한다. 오류 09번의 전량 매도는 정상 사례로 옮겼고, 그 자리에는 가격을 수량으로 쓰는 오류를 넣었다(#79). 실제 수량 확정과 체결은 #40에서 검증한다(#80).
