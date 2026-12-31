# Alchemy

투자 언어의 컴파일러와 VM이다. 만들고 돌리는 법, 고칠 파일의 자리, 명세의 사례와 시험의 짝은 `README.md`에 있다.

## 필요할 때만 읽을 문서

| 할 일 | 읽을 것 |
|---|---|
| 문법, 실행 규칙 | `Alchemy-Compiler-VM-Spec-수정본.md`. 1,800줄이 넘으니 `grep -n '^#'`로 제목을 보고 필요한 절만 읽는다. 7.5 바로 뒤에는 옛 글이 한 번 더 있다. **결정**이라고 적힌 쪽을 따른다 |
| 서버, 화면과 주고받는 모양 | `docs/interfaces.md` 5장, `browser/alchemy.d.ts` |
| 왜 이렇게 만들었는지 | `결정-기록.md` |

## 돌리기

```bash
cargo test --locked && ./build.sh && node --test browser/alchemy.test.js
cargo clippy --workspace --all-targets && cargo fmt --all --check
```

Rust 코드를 고쳤으면 `./build.sh`까지 돌리고 `browser/alchemy.wasm`을 함께 올린다. 서버와 화면은 만들어 둔 파일을 쓴다.

## 꼭 지킬 것

- 명세의 기준 숫자와 시험을 고쳐서 통과시키지 않는다. 숫자가 이상하면 손으로 계산해 보고 팀에 알린다.
- 명세에서 "제안"이나 "미정"인 것은 만들기 전에 묻는다. `max_buys`, `buy(100만원)`, `buy_max()`, `on tick`, 계약 사건은 일부러 만들지 않았고, 쓰면 까닭을 알려 준다.
- 모름은 0이나 거짓이 아니다. 모르는 값으로 사지 않는다.
- 같은 입력이면 결과 JSON이 글자 하나까지 같아야 한다. 지금 시각, 난수, 순서가 정해지지 않은 `HashMap` 훑기를 결과에 섞지 않는다.
- 봉이 끝난 때까지 알려진 것만 쓴다. 뒤의 봉이나 나중에 알려진 관계가 앞의 결과를 바꾸면 안 된다.
- 주문, 체결, 손절의 규칙은 `vm/src/turn.rs`에만 둔다. 파일, 장중, 브라우저마다 따로 만들지 않는다.
- 바깥으로 나가는 JSON은 `vm/src/browser.rs`, `vm/src/report.rs`, `compiler/src/report.rs`에서만 만든다. 칸을 바꾸거나 더하려면 그것을 읽는 쪽과 먼저 정한다.
- `vm`의 라이브러리는 브라우저에서도 돈다. 파일, 네트워크, 시계는 `vm/src/cli/`에서만 쓴다.
- 문법을 바꾸면 `guide/ai-guide.md`, `browser/alchemy.d.ts`, 예제도 함께 고친다. 설명서는 서버의 AI에게 그대로 간다.
- 사용자가 보는 진단은 무엇을 어떻게 고칠지까지 적은 우리말 문장이다.
- 종목, 가격, 관계는 지어낸 것만 쓴다. 시험의 종목은 `990010`처럼 `99`로 시작한다.
