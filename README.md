# Stock Studio

투자 아이디어를 우리가 만든 언어 **Alchemy**로 쓰고, 지난 시세로 검증하고, 가짜 돈으로 실행하는 주식 플랫폼이다. 회사 사이의 납품 관계와 테마(지식 그래프)를 전략의 조건으로 쓸 수 있다.

**지금 나오는 회사, 가격, 뉴스, 관계는 모두 지어낸 것이다.** 진짜 LS증권에도, 운영 서버에도 붙지 않는다. 화면에는 늘 "시험 시세"라고 적힌다.

## 켜 보기

Docker, Python 3.14 이상, Node.js 22 이상이 필요하다. Alchemy를 처음 만들 때는 Rust도 필요하다.

```bash
./dev.sh setup    # 처음 한 번. 비밀번호를 만들어 .env에 적고, 꾸러미와 저장소를 준비한다
```

```bash
./dev.sh up       # 모두 켠다. 시계를 시험 날(2026-12-30) 09:30으로 맞춘다
```

**윈도우에서는 WSL 안에서 켠다.** 저장소도 WSL의 홈 폴더에 새로 받는다. 수집기와 저장 프로그램이 윈도우에 없는 기능을 쓴다.

<http://localhost:5273>을 열고 회원 가입을 한다. 확인 메일은 진짜로 보내지 않고 파일에 적는다. `./dev.sh mail`로 읽는다. 가입 없이 바로 쓰려면 `./dev.sh user 메일 별명`으로 만든다.

```bash
./dev.sh down     # 프로그램만 끈다. DB와 큐까지 끄려면 down --all
```

켜져 있는 것은 `./dev.sh status`, 기록은 `./dev.sh log 이름`, 시험은 `./dev.sh test`다.

## 폴더

업무를 나누기 쉽게 명세마다 폴더 하나다. 폴더끼리는 `docs/interfaces.md`에 적은 것만 주고받는다.

| 폴더 | 하는 일 | 명세 |
|---|---|---|
| `Alchemy/` | 언어의 검사기와 VM(Rust). 서버용 프로그램과 브라우저용 WebAssembly | `Alchemy/Alchemy-Compiler-VM-Spec-수정본.md` |
| `Frontend/` | 화면(React) | `Frontend/requirements.md` |
| `KG/` | 회사 관계와 사건을 모아 그래프로 만들고, 메모리에서 답하는 서버 | `knowledge-graph-spec.md` |
| `Backend/market_data/` | 체결을 받아 큐와 DB에 넣고, 1분봉을 만들고, 화면에 실시간으로 보낸다 | `인프라 명세/` |
| `Backend/app/` | 회원, 전략, 백테스트, 모의 주문, 알림, 공유 | `Frontend/requirements.md`의 서버 쪽 |
| `Backend/shared/` | 시각, 호가 단위, 쉬는 날처럼 서버들이 함께 쓰는 것 | |
| `DB/` | 표를 만드는 SQL과 시험용 저장소의 Docker 설정 | `인프라 명세/`, `knowledge-graph-spec.md` |

폴더마다 `README.md`(켜는 법과 구조), `CLAUDE.md`(고칠 때 꼭 지킬 것), `결정-기록.md`(명세가 정하지 않아 스스로 정한 것)가 있다. `DB/`에는 `README.md`만 있고, 나머지는 표를 고치는 폴더의 것을 따른다. 폴더 사이의 결정은 맨 위의 `결정-기록.md`에 있다.

## 프로그램이 이어지는 모양

```text
가짜 LS ─> 수집기 ─> Redis ─┬─> DB 저장 ─> ClickHouse ─> 1분봉 ─> 백테스트
                            ├─> 시세 서버 ────────────────────┐
                            └─> 전략 실행(Alchemy VM) ─> 모의 체결  │
                                        │                      ├─> 화면(브라우저의 Alchemy VM)
기사, 공시 ─> 지식 그래프 ─> 그래프 서버 ─┴─> 서비스 서버 ────────┘
```
