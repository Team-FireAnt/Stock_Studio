# Alchemy 첫 실행

Python 3.10 이상과 Rust/Cargo가 필요하다. 저장소의 `alchemy` 폴더에서 실행한다. Python 패키지나 Rust 외부 크레이트를 설치할 필요가 없다.

```powershell
python -m compiler check examples/first_signal.alc
python -m compiler disasm examples/first_signal.alc
python -m compiler compile examples/first_signal.alc -o examples/first_signal.albc
cargo run --offline --manifest-path vm/Cargo.toml -- examples/first_signal.albc examples/five-bars.tsv
```

네 번째 봉에서만 `above_avg_close` 신호가 나온다. 출력 열은 봉 번호, 마감 Unix 초, 출력 종류, 이름 또는 주문 방향, 그리고 해당 출력의 값이다. 첫 세 봉의 이동평균은 `null`이다.

```powershell
python -m compiler compile examples/stop_loss.alc -o examples/stop_loss.albc
cargo run --offline --manifest-path vm/Cargo.toml -- examples/stop_loss.albc examples/seven-bars.tsv
python -m unittest discover -s tests -v
```

모의 주문 예제는 다섯 번째 봉 시가 103원에 10주를 사고, 일곱 번째 봉 시가 98원에 10주를 손절한다. 수수료를 제외한 손익은 -50원이다.

## 시세를 바꿔 시험하기

- 입력은 하나의 종목에서 이미 확정된 봉을 담은 UTF-8 TSV다. `bar_close_time`은 필수이고 중복 없이 증가하는 Unix 초를 쓴다. `bar_open_time`을 넣으면 핸들러 주기와 일치하는지 검사한다.
- 전략에 쓰는 시세 이름을 열 헤더로 넣는다. 예를 들어 `high`, `volume`, `traded_value`다. 빈 칸은 값없음이다. 파일 전체에 필수 열이 없으면 재생 전에 오류를 낸다. 전일 대비 등락률은 `close`와 `prev_day_close`로 계산한다. `day_` 값과 거래소 기준가격은 입력에서 공급한다.
- `lexer.py`의 토큰과 `parser.py`의 연산자 우선순위를 바꾼 뒤 `check` 또는 `disasm`으로 확인한다. 타입과 코드는 `compiler/codegen.py`, 연산과 봉 상태는 `vm/src/engine.rs`에 있다. `ALCHEMY 1` 모듈은 수정·검증이 쉬운 텍스트 명령열이고 Rust 로더가 버전, 피연산자, 이전 명령 참조를 검사한다.

## 첫 구현의 범위

[언어 명세](spec/language.md)의 단일 종목 확정 봉을 기반으로 사칙연산·단위 검사·과거 참조·결측·단락 평가·고정소수점·이동창·교차·신호를 제공한다. 검토안의 `plot(value)`와 `if` / `buy` / `sell` / `guard`도 실행한다. 기존 예제 호환을 위해 `bar_close`와 `candle`, 영문·한국어 단위 표기를 모두 받는다. 가격과 총액의 타입 구분, 소수 6자리 고정소수점은 원래 명세를 따른다.

다음 봉 시가 체결은 단일 종목 모의 모델이다. 색상·표식, EMA·RSI, 계좌 한도·실제 주문, 기업 관계, VI·사이드카 이벤트와 발동 접근도는 명세 확장으로 남아 있다. 데이터 유실·정정 구간을 재생하는 입력 규약도 후속 작업이다.
