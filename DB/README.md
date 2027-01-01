# 저장소

시험할 때 쓰는 Redis, ClickHouse, PostgreSQL을 이 컴퓨터에서 켠다. **운영 서버의 DB와는 상관이 없다.** 어떤 자료를 어디에 두는지는 `docs/interfaces.md` 7장에 있다.

## 켜고 끄기

저장소 맨 위에 `.env`가 있어야 한다(`.env.example`을 복사해 채운다). `./dev.sh setup`이 둘 다 해 준다. 직접 하려면 이 폴더에서 돌린다.

```bash
docker compose --env-file ../.env up -d --wait
docker compose --env-file ../.env stop
```

`docker compose down -v`는 쓰지 않는다. 넣은 자료가 모두 지워진다.

| 저장소 | 이 컴퓨터의 포트 | 두는 것 |
|---|---|---|
| Redis 7.4 | 16379 | 체결의 큐. 메모리 512MB까지 |
| ClickHouse 25.8 | 18123 | 체결, 호가, 지수, 봉, 뉴스, 공시 |
| PostgreSQL 17 | 15432 | 회원과 전략(`stockstudio_app`), 회사 관계(`stockstudio_kg`) |

포트는 모두 이 컴퓨터에서만 열린다. 운영 서버와 겹치지 않는 번호를 쓴다.

## 표

| 폴더 | 누가 고치나 | 언제 만들어지나 |
|---|---|---|
| `clickhouse/` | `Backend/market_data` | `python -m market_data.load_sample`이나 `python -m market_data.schema`를 돌릴 때 |
| `postgres/app/` | `Backend/app` | 서비스 서버를 켤 때 |
| `postgres/kg/` | `KG` | `python -m knowledge_graph.load_sample`을 돌릴 때 |
| `postgres/create-databases.sql` | 함께 | PostgreSQL을 처음 켤 때 한 번 |

무엇을 얼마나 자주 받아 어느 표에 넣는지는 [collected-data.md](../Backend/market_data/collected-data.md)에 있다.

파일은 이름 순서대로 돌고, 여러 번 돌려도 같은 결과가 나온다. 표를 바꿀 때는 있던 칸을 지우거나 고치지 않고 더하기만 한다.

### ClickHouse

| 파일 | 내용 |
|---|---|
| `001_existing_tables.sql` | 운영 서버에 이미 있는 표. `인프라 명세/schema.sql`과 같다 |
| `002_tick_queue.sql` | 틱 큐 명세 2번에서 더하는 칸과 `candles_minute`, `candles_minute_days` |
| `003_product.sql` | 화면과 백테스트에 필요해 더한 `candles_day`, `share_changes`(액면분할), `stock_info`, `news_press`, `tick_gaps`, `market_state`. **팀이 확인하기 전이다** |

- `{db}`는 돌리는 쪽이 데이터베이스 이름으로 바꾼다.
- `candles_*`, `share_changes`, `stock_info`, `news_press`, `tick_gaps`, `market_state`는 같은 줄이 여러 번 들어갈 수 있다. 읽을 때 `FINAL`을 붙인다.
- 자동 시험은 `market_test_*`를 만들어 쓰고, 켜 둔 시험 시세가 든 `market`은 건드리지 않는다.

## 운영 서버에 넣을 때

프로그램은 운영 서버의 표를 만들거나 바꾸지 않는다. 사람이 `002`, `003` 파일을 읽고, `{db}`를 바꿔 직접 돌린다. 칸을 더하기만 해서 지금 도는 수집기는 그대로 돈다. 채워야 하는 표는 `Backend/market_data/README.md`의 "진짜 LS와 운영 서버에 붙이기 전에"에 있다.
