# 서버

파이썬 서버 프로그램이 모두 여기 있다. 일을 나누기 쉽게 폴더 둘로 갈랐고, 둘은 `docs/interfaces.md`에 적은 것만 주고받는다.

| 폴더 | 하는 일 | 먼저 읽을 것 |
|---|---|---|
| `market_data/` | 체결을 받아 큐와 ClickHouse에 넣고, 빠진 체결을 채우고, 1분봉을 만들고, 화면에 실시간으로 보낸다 | `market_data/README.md` |
| `app/` | 회원, 전략, 백테스트, 켜 둔 매매 전략, 모의 주문, 알림, 공유 | `app/README.md` |
| `shared/` | 둘이 함께 쓰는 시각, 쉬는 날, 호가 단위, 지어낸 회사 목록. 고치면 양쪽 시험을 모두 돌린다 | |
| `tests/` | `tests/market_data`, `tests/app` | |
| `var/` | 돌면서 만드는 파일. 저장소에 올리지 않는다 | |

모두 켜고 끄는 것은 맨 위의 `./dev.sh`가 한다.

## 시험

저장소(Redis, ClickHouse, PostgreSQL)만 켜져 있으면 된다. 시험은 따로 만든 데이터베이스를 쓰고, 켜 둔 서비스의 자료는 건드리지 않는다.

```bash
./.venv/bin/python -m pytest -q -n 4 --dist loadgroup
```

한쪽만 고쳤으면 `tests/app`이나 `tests/market_data`를 붙여 돌린다. 파일 하나만 볼 때는 `-n 4 --dist loadgroup`을 뺀다.

## 지킬 것

- 지금 시각은 `shared/clock.py`의 `now()`로만 읽는다. 시험 날을 흉내 낼 때 이 시계를 옮긴다.
- 시세 서버와 서비스 서버는 서로의 표를 고치지 않는다. ClickHouse는 `market_data`, PostgreSQL `stockstudio_app`은 `app`의 것이다.
- 밖으로 나가는 모양은 폴더마다 `shapes.py` 하나에서만 만든다.
- 모르는 값은 0이 아니라 `null`로 준다.
