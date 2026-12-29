# 거래량 전략 두 개를 같은 8개 봉으로 재생하기

[VM 작업 #42](https://github.com/Team-FireAnt/Stock_Studio/issues/42)에서 준비한 [거래량 전략](../examples/expected/volume.alc)과 [모의 1분봉 8개](../examples/expected/volume-bars.tsv)를 사용한다. [컴파일러 작업 #41](https://github.com/Team-FireAnt/Stock_Studio/issues/41)에서는 컴파일러와 VM을 그대로 두고 [변형 전략](../examples/composition/volume_trend.alc)을 추가했다.

## 한 번에 검증하기

[설치 요구사항](../REQUIREMENTS.md)을 갖춘 뒤 저장소의 `alchemy` 폴더에서 실행한다. 별도 시세 서버는 필요 없다.

```powershell
cargo test --locked --manifest-path vm/Cargo.toml --test regression volume_
```

세 테스트가 통과하면 다음을 확인한 것이다.

1. 변형 전략에서 `sell(close / 2)`로 가격을 매도 수량에 넣으면 `E_UNIT`이 발생한다. 오류가 가리킨 줄과 칸에서 `sell(position.shares / 2)`로 고치면 다시 컴파일된다.
2. 기존 전략을 소스와 저장 모듈로 각각 재생하면 둘 다 [기존 전략의 예상 출력](../examples/expected/volume.expected.tsv)과 일치한다.
3. 변형 전략도 두 실행 결과가 [변형 전략의 예상 출력](../examples/expected/volume_trend.expected.tsv)과 일치한다. 두 전략 모두 저장 전후의 JSON 전체를 비교해 주문 시각과 조건 설명, 단위까지 확인한다.

## 직접 검사하고 저장하기

```powershell
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- check examples/composition/volume_trend.alc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- compile examples/composition/volume_trend.alc -o examples/composition/volume_trend.albc
cargo run --locked --manifest-path vm/Cargo.toml -- examples/composition/volume_trend.alc examples/expected/volume-bars.tsv
cargo run --locked --manifest-path vm/Cargo.toml -- examples/composition/volume_trend.albc examples/expected/volume-bars.tsv
```

마지막 두 명령의 출력은 각각 17행이다. 화면에 표시할 내용을 보려면 두 명령 끝에 `--json`을 붙인다.

## 두 전략의 차이

| 항목 | 기존 전략 | 변형 전략 |
| --- | --- | --- |
| 거래량 조건 | `burst`는 직전 2봉 평균의 2배 이상 | `typical`은 현재 봉을 포함한 3봉 평균. 거래량이 그 값의 1.5배 이상이어야 한다. |
| 매수 | 거래량 조건을 만족하고 종가가 직전 종가보다 높으면 3주 | 거래량 조건을 만족하고 종가가 시가보다 높으면 `active`가 참이 되어 5주 |
| 매도 | 종가가 직전 3봉의 최저가보다 낮으면 3주 | 종가가 3봉 평균선 아래이고 2주 이상 보유하면 `weak`가 참이 되어 보유량의 절반 |
| 화면 출력 | 주문과 체결 | 주문과 체결에 더해 진입 신호 `entry`와 종가 평균선 `trend` |

두 전략 모두 5% 손절 규칙을 둔다. 기존 전략은 3번 봉에서 3주 매수를 주문하고 4번 봉에서 103원에 체결된다. 7번 봉에서 3주 매도를 주문하고 8번 봉에서 100원에 전량 체결된다.

### 변형 전략의 봉별 결과

직전 봉에서 낸 주문을 다음 봉 시가에 체결한 뒤, 갱신된 보유량으로 현재 봉 마감 시점의 조건을 평가한다.

| 봉 | 시가 체결 | 보유량 | 종가 | 평균선 `trend` | 마감 시 신호와 주문 |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | — | 0주 | 100 | `null` | — |
| 2 | — | 0주 | 101 | `null` | — |
| 3 | — | 0주 | 102 | 101 | `entry`, 5주 매수 |
| 4 | 5주 매수 @ 103원 | 5주 | 104 | 102.333333 | — |
| 5 | — | 5주 | 105 | 103.666667 | — |
| 6 | — | 5주 | 103 | 104 | 2주 매도 |
| 7 | 2주 매도 @ 103원 | 3주 | 101 | 103 | 1주 매도 |
| 8 | 1주 매도 @ 100원 | 2주 | 99 | 101 | 1주 매도, 다음 봉이 없어 미체결 |

3번 봉의 거래량은 30이다. 기준값은 `(10 + 10 + 30) / 3 × 1.5 = 25`이고 종가도 시가 101원보다 높아 진입한다. 6번 봉에서는 5주의 절반에서 소수점을 버려 2주를 주문한다. 마지막 주문은 `end_of_data`로 기록되고 2주가 남는다.

## 현재 지원 범위

- **지원** — 변수로 조건을 조합하고 과거 봉을 참조할 수 있다. `plot`과 `signal`로 출력하고, 고정 수량 매수와 보유량을 이용한 매도 수량식을 쓸 수 있다. 매수에는 `guard`의 손절 규칙이 필요하다.
- **미지원** — 실행 중 계산한 수량으로 매수하거나 원화 금액으로 매수할 수 없다. 신호 이름은 출력용이므로 `if entry`처럼 다시 참조할 수 없다. 예제에서는 `active`를 신호와 주문에 함께 쓴다.

수량과 조건식의 세부 규칙은 [전략 조합 규칙](strategy-composition.md)에 정리했다.
