# Alchemy v0.6 컴파일러 읽기

문법은 [명세 3장](../Alchemy-Spec.md#s03), 소스 검사와 실행 가능 여부는 [4.10과 4.11](../Alchemy-Spec.md#compatibility), 사용 예문은 [작성 가이드](ai-guide.md)에서 확인한다.

## 예제 하나 따라가기

`Alchemy` 폴더에서 [공급사 예제](../examples/10-supplier-of-leader.alc)를 검사한다.

```sh
cargo run --locked -p alchemy-compiler -- check --json examples/10-supplier-of-leader.alc
cargo run --locked -p alchemy-compiler -- disasm examples/10-supplier-of-leader.alc
```

1. [lexer.rs](../compiler/src/lexer.rs)가 글자를 나누고 위치를 기록한다. 예를 들어 `10주`의 단위와 한글 식별자를 구분한다. `_price`는 첫 글자에 `E_LEX`를 표시하고, `avg_price`는 하나의 이름으로 읽는다. 문자열 밖의 `//`부터 줄 끝까지는 문자 검사 없이 건너뛴다. 주석 안의 `vs`나 `buy`는 파서에 전달되지 않는다. `leader =` 바로 뒤의 문자열에만 한글 종목명을 적을 수 있다.
2. [parser.rs](../compiler/src/parser.rs)가 선언과 블록을 읽는다. `rise = leader.close vs leader.last.close`에서 `vs`는 사칙연산 뒤, 비교 앞에 묶인다.
3. [checker.rs](../compiler/src/checker.rs)에서 `rise`의 단위는 비율로 정해진다. [statements.rs](../compiler/src/statements.rs)가 주문과 출력 위치를 검사한다. `rise >= 3%`는 통과하고 `rise >= 3`은 단위 오류다.
4. [source_fields.rs](../compiler/src/source_fields.rs)는 소스 이름과 기존 모듈 필드를 연결한다. 예제의 기준 종목 변화율은 기존 전일 대비 계산으로 변환한다. JSON의 `required_fields`에는 `leader.close`와 `leader.prev_day_close`가 들어간다.
5. [report.rs](../compiler/src/report.rs)는 진단, 전략 종류, 필요한 입력, 준비 봉 수, 실행 제약을 JSON에 적는다. `disasm`은 실행 가능한 모듈을 텍스트로 출력한다.

## 종목명으로 기준 종목 지정하기

[예제](../examples/leader-by-name/chart.alc)의 `leader = "삼성전자"`는 [종목 목록](../examples/leader-by-name/stocks.json)을 함께 주면 `leader = "005930"`과 같은 모듈을 만든다. 이 목록은 [삼성전자 상장 정보](https://www.samsung.com/sec/ir/stock-information/listing-Info/)와 [한국거래소 공시](https://kind.krx.co.kr/external/2026/07/28/000664/20260728001495/10603.htm)에 나온 두 종목으로 입력 형식을 보여 준다. 서비스에서는 시세 공급자가 제공하는 종목 목록을 사용한다.

```sh
cargo run --locked -p alchemy-compiler -- check --json --stocks examples/leader-by-name/stocks.json examples/leader-by-name/chart.alc
cargo run --locked -p alchemy-compiler -- resolve --stocks examples/leader-by-name/stocks.json examples/leader-by-name/chart.alc
```

- `--stocks`는 `check`, `resolve`, `disasm`, `compile`에 쓸 수 있다. 입력은 `{"stocks":[{"code":"005930","name":"삼성전자"}]}` 형식이다. 종목명 전체가 같은 후보를 모두 포함해야 한다. 코드가 같으면 한 종목으로 센다. 컴파일러는 네트워크에 접속하지 않는다.
- `check --json`은 `leader.code`에 코드를, 위치에는 원문의 큰따옴표를 포함한 종목명 범위를 돌려준다. 목록이 없거나 정확한 이름으로 한 종목을 확정할 수 없으면 `E_LEADER`가 난다. 직접 코드를 쓰면 목록 없이도 형식을 검사한다.
- `resolve`는 검사 후 선언만 코드로 바꾼 소스를 표준 출력에 적는다. 입력 파일은 그대로 둔다. 저장·공유·VM 재실행에는 이 결과를 쓴다. 코드 확정 전에 검사 결과를 캐시하면 목록이 바뀔 때도 캐시를 갱신해야 한다.
- Rust에서는 `StockCatalog::from_json`으로 목록을 한 번 읽고 `check`, `validate`, `compile`, `resolve_source`를 호출한다. 기존 자유 함수는 종목 목록 없이 동작한다.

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

## v0.6에서 검사하는 한도

[checker.rs](../compiler/src/checker.rs)는 [공통 한도](../module/src/limits.rs)를 사용해 각 기간과 첨자를 검사한다. [warmup.rs](../compiler/src/warmup.rs)는 검사를 통과한 식을 안쪽부터 따라가며 실행 전에 필요한 봉 수를 계산한다.

| 입력 | 검사 결과 |
|---|---|
| `sma(close, 10000)` | 현재 봉을 포함하므로 준비 봉 9,999개 |
| `sma(close, 10001)` | `E_WINDOW`. 기간은 1~10,000봉이고 `stdev`만 2~10,000봉이다 |
| `close[10001]` | `E_HISTORY`. 첨자는 0~10,000이다 |
| `sma(close[1], 10000)` | 준비 봉 10,000개. `warmup_capped`는 false |
| `sma(close[2], 10000)` | 두 인자는 각각 유효하다. 준비 봉 10,001개가 필요해 `warmup_bars`는 10,000, `warmup_capped`는 true |

`on candle`의 봉 주기, `within`의 조회 시간, 지정가 주문의 유효 시간은 분 단위다. 컴파일러는 1~65,535분을 허용한다. 실행 경로가 지원하는 주기는 `unsupported_modes`로 확인한다.

## 금액과 수량

`천`, `만`, `천만`, `억` 뒤에는 `원` 또는 `주`를 붙인다. `100만`처럼 단위를 생략하면 `E_LITERAL`이 발생하고 `100만원`과 `100만주` 두 표기를 안내한다. `close > 3만원`과 `volume > 3만주`는 통과한다. `buy(3만원)`처럼 단위가 매수 수량에 맞지 않으면 `E_UNIT`이 발생한다.

`sma(close, 20)`의 봉 수와 `2 * close`의 곱셈 계수는 단위 없는 숫자로 쓴다.

## 분할 매수 설정

매수할 때는 `on` 앞에 `stop_loss = 3%`처럼 적는다. 이전 `guard { … }` 블록에서는 바깥 중괄호와 `guard`를 지우고 설정만 남긴다. `max_buys`를 생략하면 1회다. 두 설정은 순서에 관계없이 한 줄에 하나씩 쓴다. `max_buys`는 단위 없는 정수 상수 1~10만 허용한다. 중복되거나 범위를 벗어나면 `E_GUARD`가 난다.

1분봉 매매 전략에서 손절 3%와 `max_buys = 3`을 설정하면 `disasm`의 첫 줄은 `ALCHEMY 2 trade 1 30000 3`이다. 마지막 수가 매수 횟수 한도다. 장중 판단 시점은 실행할 때 정하므로 소스에 `on tick`을 추가하지 않는다.

## 검증

```sh
cargo test --locked -p alchemy-compiler
cargo clippy --locked -p alchemy-compiler --all-targets --no-deps -- -D warnings
cargo fmt -p alchemy-compiler --check
```

[문법 사례](../compiler/tests/v05.rs), [봉 수와 분할 매수 경계](../compiler/tests/spec_cases.rs), [검사 결과와 예제 11개](../compiler/tests/check.rs), [작성 가이드 예문](../compiler/tests/guide.rs)을 따로 확인할 수 있다.
