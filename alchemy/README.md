# Alchemy 첫 실행

처음 설치할 도구와 Windows 빌드 요구사항은 [설치 요구사항](REQUIREMENTS.md)에 있다. 아래 예제는 저장소의 `alchemy` 폴더에서 실행한다.

`.alc` 소스가 컴파일되고 VM에서 봉 단위로 실행되는 과정은 [Alchemy 구현 내부 구조](ARCHITECTURE.md)에 정리했다.

전략을 바꾼 뒤 저장 전후의 결과를 확인하려면 [거래량 전략 두 개를 같은 8개 봉으로 재생하기](spec/strategy-replay.md)를 따라 한다.

컴파일러, VM과 회귀 테스트는 **Rust와 Cargo**로 실행한다. [9가지 조합의 성능·메모리 비교와 Rust 선택 근거](benchmarks/README.md)

## 소스에서 바로 실행하기

```powershell
cargo run --locked --manifest-path vm/Cargo.toml -- examples/first_signal.alc examples/five-bars.tsv
cargo run --locked --manifest-path vm/Cargo.toml -- examples/stop_loss.alc examples/seven-bars.tsv
cargo test --locked --manifest-path vm/Cargo.toml
```

기본 실행 파일은 `alchemy-vm`이다. `.alc` 소스를 지정하면 Rust 컴파일러가 모듈을 한 번 만들고 VM이 그 모듈로 전체 시세를 재생한다. 중간 파일은 만들지 않는다.

화면에 줄 JSON이 필요하면 끝에 `--json`을 붙인다. 모양은 이슈 #72에 있다. 실패하면 `ok`가 `false`이고 `errors`에 이유가 있다. 실행하다가 난 에러는 줄과 칸이 `null`이고 종류가 `E_RUN`이다.

```powershell
cargo run --locked --manifest-path vm/Cargo.toml -- examples/stop_loss.alc examples/seven-bars.tsv --json
```

서버에서 봉을 하나씩 넣고 결과를 바로 받으려면 `--stream`을 쓴다. 쓰는 법은 [서버에서 VM을 실시간으로 쓰는 방법](spec/stream.md)에 있다. 공급사와 고객사를 그래프 서버에 물으려면 `--graph 주소`를 붙인다.

처음 가진 돈으로 백테스트하려면 `--cash`를 붙인다. 여러 종목을 한 계좌로 함께 돌릴 수 있다. 쓰는 법은 [처음 가진 돈으로 백테스트하기](spec/backtest.md)에 있다.

브라우저 안에서 코드 검사와 백테스트를 하려면 웹어셈블리로 만들어 둔 VM을 쓴다. 쓰는 법은 [브라우저에서 VM을 쓰는 방법](spec/browser.md)에 있다.

거래정지로 체결되지 않은 주문을 가리려면 `--halts 파일`을 붙인다. 그런 주문은 취소되고 이유가 `halted`로 나온다. 파일은 수집기의 `market_events`에서 아래처럼 뽑는다. 이때 시세 파일에는 `stock.ticker` 열이 있어야 하고 값이 비어 있으면 안 된다. 주문하기 전에 풀린 정지(`off`)는 주문을 막지 않는다. 파일을 주지 않으면 정지된 동안의 주문도 다시 거래된 첫 봉에서 체결된다.

```sql
SELECT symbol AS `stock.ticker`, toUnixTimestamp(ts) AS ts, state
FROM market_events WHERE kind = 'halt' ORDER BY ts
FORMAT TabSeparatedWithNames
```

## 명령을 확인하거나 모듈을 저장하기

한 전략을 여러 시세 파일로 반복 검증할 때는 `compile`로 한 번 저장해 두고 `.albc`를 재사용할 수 있다.

```powershell
cargo build --locked --manifest-path vm/Cargo.toml --bins
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- check examples/first_signal.alc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- disasm examples/first_signal.alc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- compile examples/first_signal.alc -o examples/first_signal.albc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-vm -- examples/first_signal.albc examples/five-bars.tsv
```

`LABEL` 줄이 없는 예전 `.albc`도 똑같이 사고팔지만, `--json`에 단위와 조건 글자가 비어 있고 3%가 `0.03`으로 나온다. 화면에 보여 주려면 원본 `.alc`를 다시 컴파일한다.

네 번째 봉에서만 `above_avg_close` 신호가 나온다. 출력 열은 봉 번호, 마감 Unix 초, 출력 종류, 이름 또는 주문 방향, 그리고 해당 출력의 값이다. 첫 세 봉의 이동평균은 `null`이다.

```powershell
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- compile examples/stop_loss.alc -o examples/stop_loss.albc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-vm -- examples/stop_loss.albc examples/seven-bars.tsv
```

모의 주문 예제는 다섯 번째 봉 시가 103원에 10주를 사고, 일곱 번째 봉 시가 98원에 10주를 손절한다. 수수료를 제외한 손익은 -50원이다.

[회귀 테스트](vm/tests/regression.rs)는 최종 명령 파일과 VM 출력을 고정한 데이터와 비교한다. [오류 42개](vm/tests/fixtures/diagnostics.txt)의 코드, 줄·열과 메시지도 함께 검사한다.

## 시세를 바꿔 시험하기

- 입력은 하나의 종목(`--cash`를 쓰면 여러 종목)에서 이미 확정된 봉을 담은 UTF-8 TSV다. `bar_close_time`은 필수이고 중복 없이 증가하는 Unix 초를 쓴다. `bar_open_time`을 넣으면 핸들러 주기와 일치하는지 검사한다.
- 전략에 쓰는 시세 이름을 열 헤더로 넣는다. 예를 들어 `high`, `volume`, `traded_value`다. 빈 칸은 값없음이다. 파일 전체에 필수 열이 없으면 재생 전에 오류를 낸다. 전일 대비 등락률은 `close`와 `prev_day_close`로 계산한다. `day_` 값과 거래소 기준가격은 입력에서 공급한다.
- 어휘와 문법은 `vm/src/compiler/lexer.rs`와 `parser.rs`, 타입 검사와 명령 생성은 `vm/src/compiler/mod.rs`에 있다. 봉 상태와 주문 실행은 `vm/src/engine.rs`에서 처리한다. 두 CLI가 공유하는 `Module`을 파일로 저장할 때는 `ALCHEMY 1` 텍스트 형식을 사용한다.

## 첫 구현의 범위

[언어 명세](spec/language.md)의 단일 종목 확정 봉을 기반으로 사칙연산·단위 검사·과거 참조·결측·단락 평가·고정소수점·이동창·교차·신호를 제공한다. 검토안의 `plot(value)`와 `if` / `buy` / `sell` / `guard`도 실행한다. 기존 예제 호환을 위해 `bar_close`와 `candle`, 영문·한국어 단위 표기를 모두 받는다. 소수 6자리 고정소수점은 원래 명세를 따른다. 지표는 `sma`, `ema`, `rsi`, `highest`, `lowest`, 차트는 `plot`의 색, `marker`, `panel`을 지원한다. VI와 사이드카는 입력 열이 있을 때 `within`과 상태값으로 읽는다. 자세한 문법과 한도는 [언어 명세 7장](spec/language.md#builtin-functions)에 있다.

체결은 다음 봉 시가에 전부 된다고 보는 모의 모델이다. 1회 최대 금액 같은 계좌 한도·실제 주문, 기업 관계, VI 발동 접근도는 명세 확장으로 남아 있다. 데이터 유실·정정 구간을 재생하는 입력 규약도 후속 작업이다.
