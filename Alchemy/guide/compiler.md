# Alchemy v0.5 컴파일러 읽기

문법은 [명세 3장](../Alchemy-Spec.md#s03), 소스 검사와 실행 가능 여부는 [4.10과 4.11](../Alchemy-Spec.md#compatibility), 사용 예문은 [작성 가이드](ai-guide.md)에서 확인한다.

## 예제 하나 따라가기

`Alchemy` 폴더에서 [공급사 예제](../examples/10-supplier-of-leader.alc)를 검사한다.

```sh
cargo run --locked -p alchemy-compiler -- check --json examples/10-supplier-of-leader.alc
cargo run --locked -p alchemy-compiler -- disasm examples/10-supplier-of-leader.alc
```

1. [lexer.rs](../compiler/src/lexer.rs)가 글자를 나누고 위치를 기록한다. 예를 들어 `10주`의 단위와 한글 식별자를 구분한다.
2. [parser.rs](../compiler/src/parser.rs)가 선언과 블록을 읽는다. `rise = leader.close vs leader.last.close`에서 `vs`는 사칙연산 뒤, 비교 앞에 묶인다.
3. [checker.rs](../compiler/src/checker.rs)에서 `rise`의 단위는 비율로 정해진다. [statements.rs](../compiler/src/statements.rs)가 주문과 출력 위치를 검사한다. `rise >= 3%`는 통과하고 `rise >= 3`은 단위 오류다.
4. [source_fields.rs](../compiler/src/source_fields.rs)는 소스 이름과 기존 모듈 필드를 연결한다. 예제의 기준 종목 변화율은 기존 전일 대비 계산으로 변환한다. JSON의 `required_fields`에는 `leader.close`와 `leader.prev_day_close`가 들어간다.
5. [report.rs](../compiler/src/report.rs)는 진단, 전략 종류, 필요한 입력, 준비 봉 수, 실행 제약을 JSON에 적는다. `disasm`은 실행 가능한 모듈을 텍스트로 출력한다.

## 검사와 모듈 생성

`check`의 성공은 문법과 타입이 맞다는 뜻이다. 경로별 실행 가능 여부는 `check --json`의 `unsupported_modes`에서 확인한다.

| 식 | 문법·타입 검사 | 현재 모듈로 변환 |
|---|---|---|
| `close vs last.close` | 통과 | 기존 전일 대비 계산 |
| `leader.close vs leader.last.close` | 기준 종목 선언 시 통과 | 기존 기준 종목 전일 대비 계산 |
| `close vs 100원` | 통과 | 양수인 기준값을 확인한 뒤 뺄셈과 나눗셈으로 변환 |
| `volume vs volume[1]` | 통과 | 기준값이 0 이하일 때 모름을 반환하는 명령이 필요하다 |
| `leader.last.close` 단독 참조 | 기준 종목 선언 시 통과 | 해당 입력을 단독으로 읽는 모듈 필드가 필요하다 |
| `close vs volume` | `E_UNIT` | 생성하지 않음 |

동적 기준값과 기준 종목 전일 종가의 단독 참조는 검사 결과에서 세 경로에 `field_unavailable`로 표시한다. 현재 모듈에서 표현할 수 없는 식을 `compile` 또는 `disasm`에 넣으면 `E_UNSUPPORTED`와 원문 위치를 돌려준다. 기존 출력 파일은 유지한다.

## 검증

```sh
cargo test --locked -p alchemy-compiler
cargo clippy --locked -p alchemy-compiler --all-targets --no-deps -- -D warnings
cargo fmt -p alchemy-compiler --check
```

[문법 사례](../compiler/tests/v05.rs), [검사 결과와 예제 11개](../compiler/tests/check.rs), [작성 가이드 예문](../compiler/tests/guide.rs)을 따로 확인할 수 있다.
