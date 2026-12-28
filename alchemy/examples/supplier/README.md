# 공급사 전략의 입력과 예상 결과

"SK하이닉스가 전날보다 3% 이상 오르는 순간 그 공급사를 10주 산다. 산 가격보다 1.5% 이상 떨어지면 전부 판다."

두 전략 모두 컴파일되고 저장 모듈로 재생할 수 있다. 이 예제는 각 봉에서 이미 조회한 관계를 입력해 검사한다. 실제 그래프 서버 접속과 공시 근거 조회는 별도 VM 연동 작업이다.

| 파일 | 내용 |
|---|---|
| `supplier.alc` | 전략 |
| `000660.tsv` | 기준 종목(SK하이닉스)의 1분봉 |
| `042700.tsv` | 사고팔 종목(한미반도체)의 1분봉 |
| `relations.jsonl` | 지식 그래프팀이 준 관계 예시 |
| `042700.expected.tsv` | 한미반도체의 예상 주문과 체결 |
| `customer.alc`, `customer-bars.tsv` | 고객사 방향을 확인하는 가상 전략과 5개 봉 |

**시세는 모두 지어낸 것이다.** 관계는 한미반도체가 SK하이닉스의 공급사라는 것만 실제 공시이고, 나머지는 지어냈다. 시세는 `Backend` 브랜치의 `samples/`에서 가져왔다.

## 실행하기

저장소의 `alchemy`에서 실행한다. 첫 테스트는 두 종목의 모의 시세와 관계 예시를 합쳐 공급사 전략의 소스와 저장 모듈을 각각 예상 결과와 비교한다.

```powershell
cargo test --locked --manifest-path vm/Cargo.toml --test regression supplier_source
cargo test --locked --manifest-path vm/Cargo.toml --test relations --test stock_module --test stream
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- disasm examples/supplier/supplier.alc
cargo run --locked --manifest-path vm/Cargo.toml --bin alchemy-compiler -- compile examples/supplier/customer.alc -o examples/supplier/customer.albc
cargo run --locked --manifest-path vm/Cargo.toml -- examples/supplier/customer.albc examples/supplier/customer-bars.tsv --json
```

고객사 예제는 `042700`을 기준으로 `000660`을 평가한다. 처음 세 봉은 미확인, 빈 목록, 다른 종목만 포함한 목록 순서다. 4번 봉에서 `000660`이 두 번 있어도 고객사는 한 곳이다. 기준 종목이 전일 대비 3% 이상 올랐으므로 2주 매수를 주문한다. 5번 봉에서 고객사 목록은 비어 있지만 전 봉의 주문은 시가 105원에 체결된다.

## 컴파일러와 VM이 주고받는 값

| 전략 코드 | 저장 모듈 명령 | 봉마다 필요한 값 |
| --- | --- | --- |
| `stock` | `FIELD stock` | 현재 시장의 `stock.ticker` |
| `leader.ticker`, `leader.close` | 각각 같은 이름의 `FIELD` | 기준 종목의 코드와 종가 |
| `leader.change_from_prev_close_pct` | `FIELD leader.change_from_prev_close_pct` | 기준 종목의 `leader.close`, `leader.prev_day_close` |
| `leader.suppliers`, `leader.customers` | 각각 같은 이름의 `FIELD` | 해당 시각에 알려진 관계 목록 |
| `contains_stock(목록, stock)` | `CONTAINS_STOCK 집합노드 종목노드` | 포함 여부 |
| `stock_count(목록)` | `STOCK_COUNT 집합노드` | 중복을 뺀 종목 수 |

모듈에는 조회할 필드와 노드 번호만 저장한다. 연결할 때는 기준 종목과 봉 마감 시각(`bar_close_time`, Unix 초)으로 `SUPPLIERS` 또는 `CUSTOMERS`를 요청한다. VM은 해당 봉의 `Bar`에 `Value::stock_set(응답)`을 필드 이름으로 넣을 수 있다. `None`이면 두 함수 모두 값없음이다. `Some(vec![])`이면 각각 거짓과 0이다. 서버가 응답하지 않으면 모름으로 처리하며 직전 목록을 재사용하지 않는다.

근거를 요청할 때는 `EVIDENCE 공급사 고객사 주문판단시각` 순서를 지킨다. 공급사를 매매하면 평가 종목이 앞이고, 고객사를 매매하면 기준 종목이 앞이다. 두 예제 모두 `042700 000660` 순서다. 계약 식별자와 근거는 실행 시점의 정보이므로 컴파일된 전략에 넣지 않는다.

지금은 파일과 `--stream` 모두 관계 전략을 실행할 때 `customer-bars.tsv`처럼 요청한 관계 필드의 열을 준비한다. 각 셀에 해당 봉에서 조회한 종목코드의 JSON 배열 또는 `null`을 넣는다. 이는 오프라인 검증용이며 지식그래프팀의 JSONL 형식은 그대로다.

서버 연동 시에는 `find_required_fields`에서 서버가 채울 관계 필드를 시세의 필수 열에서 분리한다. 예를 들어 기준 종목이 `000660`이면 `SUPPLIERS 000660 1768402800` 응답을 `bar.insert("leader.suppliers".into(), Value::stock_set(response))`로 넣고 `Engine::step`을 호출한다. 기준 종목의 시세도 평가 시각까지 끝난 최근 봉을 연결한다.

## 공급사 테스트의 관계 파일 읽기

봉이 끝난 시각이 `t`면, 기준 종목의 줄 중 `known_at <= t`인 가장 늦은 줄 하나만 본다. `[]`는 찾았지만 없음, `null`은 아직 모름이다. 맞는 줄이 없으면 `null`과 같다.

| 기준 종목 | 시각(한국) | 무엇을 | 답 | 확인하는 것 |
|---|---|---|---|---|
| `000660` | 2026-11-30 10:00 | `suppliers` | `null` | 첫 줄보다 앞이면 모름 |
| `000660` | 2026-12-05 10:00 | `holdings` | `null` | 관계 하나만 모를 수도 있음 |
| `000660` | 2026-12-24 10:29 | `suppliers` | `["042700"]` | 아직 공시 전 |
| `000660` | 2026-12-24 10:30 | `suppliers` | `["042700", "900002"]` | 장중 공시가 그 시각부터 들어옴 |
| `042700` | 2026-12-24 10:30 | `suppliers` | `[]` | 봤는데 없음 |
| `005930` | 2026-12-24 10:30 | `suppliers` | `null` | 파일에 없는 종목 |

## 예상 매매

| 판단한 봉 | 이유 | 주문 | 체결된 봉 | 체결 |
|---|---|---|---|---|
| 09:42 | 하이닉스가 직전 봉은 3% 아래, 이번 봉은 3% 이상 | 10주 매수 | 09:43 | 80,400원 |
| 13:49 | 1.5% 이상 하락 | 10주 손절 | 13:50 | 79,100원 |

- 표의 시각은 봉이 시작한 시각이고, 파일의 두 번째 칸은 봉이 끝난 시각이다.
- 같은 분에 기준 종목의 봉이 없으면 그때까지 끝난 가장 최근 봉을 쓴다.
- `rise >= 3%`만 쓰면 하이닉스가 계속 3% 이상인 동안 손절하자마자 다시 산다. 그래서 3%를 넘는 순간에만 산다.
- 공급사 목록에 없는 종목은 한 번도 사지 않아야 한다. 예를 들어 `900004`는 경쟁사로만 적혀 있다.

예상값은 독립적으로 계산했다. [회귀 테스트](../../vm/tests/regression.rs)에서 638개 봉의 주문과 체결을 위 파일과 대조한다.
