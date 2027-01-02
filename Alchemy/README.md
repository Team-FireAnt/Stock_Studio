# Alchemy

투자 조건을 적는 언어 Alchemy의 컴파일러와 VM이다. 언어와 실행 규칙은 [Alchemy 명세](Alchemy-Spec.md)(아래에서 "명세"), 서버·화면과 주고받는 모양은 `docs/interfaces.md` 5장을 따른다. 명세에 없어 스스로 정한 것은 `결정-기록.md`에 있다.

| 만들어지는 것 | 쓰는 곳 |
|---|---|
| `target/release/alchemy-compiler` | 서비스 서버가 코드를 검사한다 |
| `target/release/alchemy-vm` | 백테스트와 켜 둔 매매 전략 |
| `browser/alchemy.js`, `browser/alchemy.wasm` | 화면의 편집기, 차트, 디버거. 위의 둘과 같은 Rust 코드다 |

[실행 가능한 문법](guide/ai-guide.md)과 [구현 예정인 v0.3 변경 사항](Alchemy-Spec.md#versions)을 구분해 읽는다.

## 만들기

Rust와 wasm 타깃이 있어야 한다. 처음 한 번만 준비한다.

```bash
# https://rustup.rs 에서 Rust를 설치한 뒤
rustup target add wasm32-unknown-unknown
```

```bash
./build.sh          # 위의 세 가지를 모두 만든다. 20초쯤 걸린다. 동시에 도는 수는 JOBS=8 ./build.sh처럼 정한다
```

`browser/alchemy.wasm`은 저장소에 함께 올린다. Rust가 없는 사람도 화면을 켤 수 있다. 그래서 **Rust 코드를 고치면 `./build.sh`까지 돌려 wasm을 함께 올린다.** 빠뜨리면 서버와 화면이 서로 다른 답을 낸다. 소스와 Rust 버전이 같으면 wasm은 바이트까지 같게 나온다.

## 돌려 보기

```bash
target/release/alchemy-compiler check examples/06-buy-with-stop-loss.alc
```

봉은 마감 시각(Unix 초)이 있는 TSV다. 아래를 `bars.tsv`로 저장한다. 칸은 탭으로 나눈다.

```text
bar_close_time	open	close
1798416060	10000	10000
1798416120	10000	10010
1798416180	10010	10000
1798416240	10000	10010
1798416300	10010	10040
1798416360	10050	10030
1798416420	10030	9700
1798416480	9690	9700
```

```bash
target/release/alchemy-vm examples/06-buy-with-stop-loss.alc bars.tsv
```

```text
4	1798416240	intent	buy	10	strategy
5	1798416300	fill	buy	10	10010
7	1798416420	intent	sell	10	stop_loss
8	1798416480	fill	sell	10	9690	-3200
```

4번 봉의 종가가 앞 3봉의 평균을 넘어 주문했고, 5번 봉의 시가에 샀다. 7번 봉에서 3% 넘게 내려 손절을 냈고, 8번 봉의 시가에 팔았다.

`--json`을 붙이면 결과가 JSON 하나로 나온다. 필요한 열은 코드마다 다르고 `check --json`의 `required_fields`에 있다. 옵션은 `alchemy-vm --help`에 있다. 끝날 때의 값은 0 성공, 1 실패, 2 사용법 오류다.

### 신호가 맞은 뒤 얼마나 움직였는지 보기

```bash
target/release/alchemy-vm STRATEGY BARS --json --no-drawings --no-signals --after 10
```

`signal`마다 맞은 횟수와 10분 뒤의 평균, 가운데값, 오른 비율을 `after_signals`에 적고, 아무 때나 샀을 때(`baseline`)와 함께 보여 준다. 여러 종목의 봉을 섞어 넣을 수 있다. 세는 규칙은 명세 10.11에 있다.

### 장중에 켜 두기

`--stream --external-fills`로 켜면 VM은 체결을 흉내 내지 않고 하려는 주문(`intents`)만 낸다. 체결, 시장 체결가, 보유는 봉 사이에 JSON 줄로 넣는다. 줄의 모양은 `docs/interfaces.md` 5장에 있고, 거기에 없는 칸은 `결정-기록.md` 4번에 있다.

봉이 끝나기 전에도 사고팔게 하려면 체결이 올 때마다 만들어지는 봉을 넣는다. 넣지 않으면 봉이 끝날 때만 판단한다. 이 줄의 모양은 서버와 아직 정하지 않았다.

```jsonc
// row는 첫 줄의 열 이름에 맞춘 봉 한 줄이다. 마감 시각은 그 봉이 끝날 때이고, t는 마지막 체결의 시각이다
{"type": "forming", "row": "1798416120\t990010\t9900\t10010\t9900\t10010", "t": 1798416072}
```

- 지표에는 끝난 봉만 쌓는다. 한 봉에서 한 번 사고 한 번 판다. 거절된 주문도 그 봉에서는 다시 내지 않는다.
- 손절은 이것으로 하지 않는다. 같은 체결을 `tick`으로 먼저 넣는다.
- 그 봉보다 앞의 끝난 봉을 먼저 넣는다. 빠졌으면 지표가 한 봉 늦은 값으로 계산된다.
- 답에 `intents`도 `unfilled`도 없으면 VM의 상태가 그대로다. 되살릴 때 쓸 기록에는 그런 줄을 빼도 된다.

### 브라우저에서

```js
import { loadAlchemy } from "./browser/alchemy.js";
const alchemy = await loadAlchemy(await (await fetch(wasmUrl)).arrayBuffer());
alchemy.check(source);                  // 검사
alchemy.evaluate({ source, code, bars: [bars] });   // 선, 표식, 마지막 봉의 조건
```

받고 주는 모양은 `browser/alchemy.d.ts`에 모두 적었다. 코드나 봉이 틀려도 던지지 않고 `ok: false`와 까닭을 준다.

## 시험

```bash
cargo test --locked                       # Rust 시험 193개
node --test browser/alchemy.test.js       # 브라우저 시험 26개. ./build.sh 다음에 돌린다
cargo clippy --workspace --all-targets    # 경고가 없어야 한다
cargo fmt --all --check
```

처음에는 만드는 데 25초쯤 걸리고, 그다음부터는 둘을 더해 3초쯤 걸린다. `cargo test --release`도 되지만 만드는 데 세 배쯤 걸리고 넘침 검사가 꺼지므로 위의 것을 쓴다.

시험에 나오는 종목, 가격, 관계는 모두 지어낸 것이다.

| 명세의 사례 | 시험 |
|---|---|
| 4.2의 모듈, L01~L06, V05, X01의 앞부분, X11, X20, S-01, S-05 | `compiler/tests/spec_cases.rs` |
| 진단 42개의 코드와 줄, 칸 | `compiler/tests/diagnostics.rs` |
| 4.10의 검사 결과, 카드의 자리, X22, 예제 11개 | `compiler/tests/check.rs` |
| S-06(임의의 글자, 깊은 입력) | `compiler/tests/hostile.rs`, `module/src/text.rs` |
| AI 설명서의 코드가 모두 맞는지 | `compiler/tests/guide.rs` |
| 5.1, 5.7, 6.2, 13.9의 표, V01·V03·V04·V06, E01\~E07, X01, X13의 정량 주문, A-01, A-04\~A-07 | `vm/tests/execution.rs` |
| 지정가: X04, X14, X23, T-08 | `vm/tests/limits.rs` |
| 손절과 장중 실행: 8.3의 표, X06, X12, X15, X19의 마지막, S-04, T-02, T-03 | `vm/tests/stops.rs` |
| 나눠 사기: 7.3의 표, X03 | `vm/tests/buys.rs` |
| 만들어지는 봉으로 사고팔기: 명세 8.5, X27, X28 | `vm/tests/forming.rs` |
| 신호가 맞은 뒤의 수익률: 명세 10.11, X29, X30 | `vm/tests/outcomes.rs` |
| 차트 전략과 매매 기록: X19, X21, I02 | `vm/tests/chart.rs` |
| 회사 관계: G01, G03, X05의 관계 부분, S-02 | `vm/tests/relations.rs` |
| G02 | `vm/src/assemble.rs` |
| 거래정지: 5.6의 `halted` | `vm/tests/halts.rs` |
| 명령줄: V02, I01, I03, A-02, 메모리 상한(X07의 자원 초과) | `vm/tests/command.rs` |
| 네이티브와 wasm의 답이 같은지(A-03, I04), 요청의 `leader`(X20), 실행끼리의 격리(X07의 VM 부분), 1만 번 `peek` | `browser/alchemy.test.js` |

명세의 기준 숫자는 모두 그대로 나왔다. 어긋난 것은 없었다.

### 뺀 사례

| 사례 | 까닭 |
|---|---|
| X02, X13의 `buy_max` | 금액이나 남은 현금으로 사는 것(R15)은 제안이다. 쓰면 `E_UNIT`, `E_NAME`으로 알린다 |
| X05의 계약 부분, X18 | 계약 체결·해지(R07)는 문법과 데이터 모양이 협의 전이다. 쓰면 `E_NAME`으로 알린다 |
| X09 | 장중에 기록을 켜고 끄는 것(R05)은 제안이다 |
| X10의 컴파일러 진단 | 컴파일러는 아직 65,535봉까지 통과시킨다. VM이 10,000봉을 넘는 전략을 실행하지 않는 것은 `vm/src/plan.rs`에서 시험한다 |
| X23의 호가 모형 | 체결은 계좌가 가린다. VM은 `--external-fills`일 때 `fill_model`을 `null`로 적는다 |
| X07의 조회·중지, S-03 | 누구의 실행인지는 서비스 서버가 가린다 |
| X08, X16, X17, T-01, T-04~T-07 | 되살리기, 늦은 봉과 장 시간, 주문 중복, 전체 중지는 서비스 서버와 계좌가 맡는다 |
| V02에서 버전 1 모듈이 줄 사이에서 잘린 것 | 명세 4.2가 정한 모양에는 끝 표시가 없어 가려낼 수 없다. 줄 가운데서 잘린 것과 버전 2는 가려낸다 |

## 속도

`node bench.mjs`로 잰다. 종목과 가격은 지어낸 것이고 언제나 같은 봉이 나온다. 아래는 2026-12-31에 Apple M1(코어 8개, 메모리 16GB), macOS 15.3, Rust 1.101, node 26.7에서 7번씩 잰 값이다. **다른 프로그램이 함께 돌고 있었다**(부하 5쯤). 봉은 하루 390개다.

프로그램을 켜서 파일을 읽고 JSON을 다 쓸 때까지의 시간이다.

| 입력 | 가운데값 | 메모리 |
|---|---:|---:|
| 1년 × 10종목(245일, 955,500봉), 지표 3개, 현금 있음, 체결 17,459건 | 0.31초 | 15MB |
| 위와 같고 서버의 백테스트 옵션(`--hits --progress --trade-from`)을 더함 | 0.31초 | 15MB |
| 10종목 975,000봉, 지표 5개, 체결 없음(명세 P-02의 후보는 3초) | 0.31초 | 5MB |
| 1종목 97,500봉, 지표 5개, 체결 없음(P-01의 후보는 0.3초) | 0.03초 | 2MB |
| 1종목 97,500봉, `highest(high, 5000)` 하나(P-04의 후보는 0.13초) | 0.02초 | 2MB |

켜 둔 VM에 열 종목의 새 봉을 한꺼번에 넣고 답 열 줄이 모두 올 때까지의 시간과, 그때 프로그램이 쓰는 메모리다. 켜기만 했을 때는 1.5MB다.

| 입력 | 가운데값 | 느린 1% | 메모리 |
|---|---:|---:|---:|
| 지표 5개(P-03의 후보는 1ms) | 0.08ms | 0.10ms | 1.8MB |
| 5,000봉 지표 4개. R12의 후보가 5,000봉이던 때 쟀다(P-05의 후보는 10MB) | 0.07ms | 0.13ms | 9.3MB |

한도인 10,000봉 지표를 서로 다르게 96개 쓰면 열 종목에 146MB다(1월 2일에 다른 컴퓨터에서 잰 값, #181). 그래서 서버는 `--memory-limit`으로 막는다.

명세가 "현행"이라고 부르는 앞선 구현을 같은 컴퓨터에서 만들어 첫째 줄과 같은 파일을 넣으면 1.48초가 걸린다. 체결 17,459건과 평가액 95,550개는 모두 같다.

브라우저용 wasm을 node에서 부른 시간이다. 실제 브라우저에서는 재지 않았다.

| 부른 것 | 가운데값 | 느린 1% |
|---|---:|---:|
| `check`, 지표 11개 | 0.017ms | 0.031ms |
| `evaluate`, 1,000봉, 지표 11개, 선 11개 | 1.4ms | 2.5ms |
| `peek`, 틱마다 봉 하나 | 0.008ms | 0.010ms |
| `push`, 끝난 봉 하나 | 0.009ms | 0.010ms |

컴퓨터가 더 바쁠 때(부하 6) 한 번 더 재니 `evaluate`의 느린 1%가 11ms, 10종목 975,000봉이 0.40초였다. 나머지는 거의 같았다.

서버(리눅스)와 여러 전략을 함께 켠 때는 재지 않았다.

## 폴더

```text
module/     실행 계획의 모양과 글자 형식, 고정소수점, 시각, JSON, 한도. 컴파일러와 VM이 함께 쓴다
compiler/   소스를 실행 계획으로 바꾼다
vm/         실행 계획을 봉에 돌린다
browser/    화면이 불러 쓰는 파일과 그 시험
examples/   화면에 보여 주는 예제 11개와 목록
guide/      AI에게 그대로 주는 설명서
```

컴파일러가 만든 실행 계획(`module`의 `Module`)을 VM이 받는다. 둘이 나누는 것은 이것과 진단뿐이라, 한쪽을 고칠 때 다른 쪽의 속을 몰라도 된다.

| 고칠 것 | 파일 |
|---|---|
| 읽을 수 있는 이름과 필요한 열 | `module/src/field.rs` |
| 한도의 숫자 | `module/src/limits.rs` |
| 저장하는 모듈의 모양 | `module/src/text.rs` |
| 낱말, 문법 | `compiler/src/lexer.rs`, `literal.rs`, `parser.rs` |
| 단위 규칙, 함수, 색 | `compiler/src/types.rs`, `checker.rs`, `names.rs` |
| 첫 줄, 손절, 주문, 그림의 규칙 | `compiler/src/statements.rs` |
| 준비 봉 수, 조건 카드, 검사 결과 | `compiler/src/warmup.rs`, `cards.rs`, `report.rs` |
| 지표의 계산 | `vm/src/indicators.rs` |
| **주문, 체결, 손절의 순서** | `vm/src/turn.rs`. 파일, 장중, 브라우저가 모두 이것을 쓴다 |
| 지정가, 호가 단위, 장의 구분 | `vm/src/orders.rs` |
| 현금, 비용, 수익률 | `vm/src/account.rs` |
| 결과 JSON | `vm/src/report.rs` |
| 화면과 주고받는 JSON | `vm/src/browser.rs`. 여기에서만 바꾼다 |
| 명령줄, TSV, 관계 서버 | `vm/src/cli/` |

## 예제

`examples/`의 11개는 문법을 보여 주는 보기다. **따라 하라고 권하는 매매가 아니다.** 기준 종목 `990010`은 없는 종목이다. 이름과 설명은 파일 맨 앞의 주석과 `index.json`에 똑같이 적는다. 서버는 주석을 읽는다.

## 지금 안 되는 것

- 계약을 맺거나 끝낸 순간(R07)은 **필수인데 아직 없다.** 문법과 데이터 모양을 팀이 정해야 만들 수 있다.
- VI, 사이드카, 거래소와 시장의 이름, 기준가는 언어가 알지만 우리 시세에 값이 없다. 이것을 쓰는 코드는 검사 결과의 `unsupported_modes`에 `field_unavailable`로 나온다. 직접 만든 TSV로는 돌릴 수 있다.
- 실행하다 0으로 나누면 그 값만 모름이 된다(R18). 몇 번 있었는지는 결과에 적지 않는다.
- 하루 거래대금이 약 9조 2천억 원을 넘으면 `day_traded_value`는 모름이 된다. 수를 담는 칸의 한계다.
