# 브라우저에서 VM을 쓰는 방법

코드 검사와 백테스트를 서버에 부탁하지 않고 브라우저 안에서 한다. VM을 웹어셈블리로 만든 파일을 쓰며, 결과는 서버 VM과 글자 하나까지 같다.

모의투자는 브라우저를 닫으면 멈추므로 지금처럼 [서버 VM](stream.md)이 맡는다.

## 파일

| `alchemy/browser`의 파일 | 하는 일 |
| --- | --- |
| `alchemy.wasm` | VM. Rust 없이도 쓸 수 있게 만들어 둔 것 |
| `alchemy.js`, `alchemy.d.ts` | 화면이 부르는 함수와 타입 |
| `build.sh` | VM 코드를 고친 뒤 `alchemy.wasm`을 다시 만든다 |

## 부르기

```js
import { loadAlchemy } from './alchemy.js';

const alchemy = await loadAlchemy(new URL('./alchemy.wasm', import.meta.url));
const checked = await alchemy.check(source);
const result = await alchemy.run({ source, codes, leader, cash, fee_pct, tax_pct, trace, drawings, candles, relations });
```

- `check`의 답은 `/strategy/check`와, `run`의 답은 `/strategy/run`과 같은 모양이다(이슈 #89, #72). 전략이 틀려도 예외를 내지 않고 `ok`가 `false`인 답을 준다.
- 돌리는 동안 화면이 멈추므로, `run`은 Web Worker 안에서 부르는 것이 좋다.

## 화면이 넣어 줄 것

`/strategy/run`에 보내던 값에 두 칸을 더한다. `from`과 `to`는 읽지 않는다. 넣은 봉을 모두 돌린다.

| 칸 | 넣을 것 |
| --- | --- |
| `candles` | 사고팔 종목과 기준 종목의 끝난 봉. 시세 서버의 `/candles`가 준 것을 합쳐서 그대로 넣는다. 순서는 상관없다 |
| `relations` | 기준 종목의 관계가 바뀔 때마다 한 줄. `leader.suppliers`나 `leader.customers`를 쓰는 전략에만 필요하다 |

```json
"relations": [
  { "known_at": 1796050800, "suppliers": ["042700"], "customers": [] },
  { "known_at": 1798038000, "suppliers": ["042700", "095610"], "customers": null }
]
```

- 모양은 이슈 #21의 `suppliers.jsonl`과 같고 `customers`를 더했다. 봉마다 `known_at`이 봉의 마감 시각과 같거나 앞선 마지막 줄을 쓴다.
- `[]`는 찾아봤는데 없음, `null`은 모름이다. 계약이 끝나 목록에서 빠질 때도 한 줄이 있어야 한다.
- **기간을 통째로 주는 주소가 아직 없다.** `/relations`는 한 시각의 답만 준다. 생기기 전까지 관계를 쓰는 전략은 서버의 `/strategy/run`으로 돌린다.
- 관계를 쓰는 전략에 `relations`를 넣지 않으면 에러다. 살 때가 없었던 것처럼 보이지 않게 하기 위해서다.

## VM을 고쳤을 때

```text
rustup target add wasm32-unknown-unknown   # 처음 한 번
alchemy/browser/build.sh
node --test alchemy/browser/alchemy.test.js
```

`alchemy.wasm`을 다시 만들지 않으면 브라우저와 서버의 결과가 달라진다. VM 코드와 함께 커밋한다.
