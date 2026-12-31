# 코드 지도와 실행 방법

## 시험하고 실행하기

- 시험: 저장소 맨 위 폴더에서 `python -m pytest` (pytest가 없으면 `python -m pip install pytest`)
- PostgreSQL까지 시험하려면 `TEST_DATABASE_URL`을 넣고 돌린다. 없으면 그 시험 29건은 건너뛴다. `python -m pip install -r knowledge_graph/requirements.txt`도 필요하다.
- 실행: 서버에서 `sh export.sh`로 공시를 꺼내고 `sudo docker compose run --rm extract`로 뽑아 저장한다. `data/disclosure_times.tsv`(공시가 나온 시각)가 없으면 멈춘다. 옛 `export.sh`로 꺼낸 파일에는 받은 시각(`received_at`)이 없어서 못 읽으니 다시 꺼낸다. 저장하지 않고 보려면 뒤에 `/data/disclosures.jsonl /data/companies.jsonl --dry-run`을 붙인다.
- 새 공시 바로 더하기: `extract`를 한 번 돌린 뒤 서버에서 `sudo docker compose up -d graph-watch`. `.env`에 `CLICKHOUSE_USER`와 `CLICKHOUSE_PASSWORD`가 있어야 한다. 잘 도는지는 `sudo docker logs --tail 20 graph-watch`로 본다.
- 그래프 서버(Rust) 시험: `graph_server/`에서 `cargo test`. DB까지 시험하려면 `TEST_DATABASE_URL`을 넣는다. 없으면 그 시험 14건은 건너뛴다.
- 모든 종목의 답을 파이썬과 그래프 서버로 구해 비교: 서버에서 `extract`를 돌린 뒤 `sh compare.sh` (`print_answers.py`와 `graph-server --all`을 쓴다)
- 그래프 서버 실행: `GRAPH_DATABASE_URL`을 넣고 `graph-server 종목코드 [Unix 초]`. 관계를 메모리에 올리고 그 종목의 공급사와 고객사를 보여 준다.
- 거래가 끊긴 회사 다시 확인하기: 서버에서 `sh check_trading.sh`. 저장하지 않고 보려면 뒤에 `--dry-run`을 붙인다. 평일 9시 10분과 15시 40분에 저절로 돈다. 서버의 `/etc/cron.d/knowledge-graph-trading`에 등록했고, 결과는 `/var/log/knowledge-graph-trading.log`에 쌓인다.
- **처음 넣을 때의 순서:** `trading_gaps` 표가 없으면 새 그래프 서버가 켜지지 않는다. `extract` 이미지를 새로 빌드하고 `sh check_trading.sh`로 표를 만든 뒤에 그래프 서버를 바꾼다.
- 켜 두고 다른 프로그램의 질문에 답하기: `graph-server --serve 주소:포트`. 관계를 다시 저장하면 DB의 신호를 받아 바로 새 관계로 바뀐다.
- AWS에서 켜 두기: `sudo docker compose up -d --build graph-server`. 꺼지면 자동으로 다시 켜진다.
- 개인 PC에서 지어낸 데이터로 켜기: `graph_server/test_server/README.md`

- 공시 뒤 주가 세기: 서버에서 `sh price_reaction/export_prices.sh`로 가격을 꺼내고 `extract` 이미지로 `python -m knowledge_graph.price_reaction /data`를 돌린다. 한 종목만 보려면 `--stock 종목코드`, 조건마다 나눠 세려면 `--conditions`(2021년 말까지만 읽는다), 공시마다 한 줄로 저장하려면 `--save 파일`을 붙인다. 지수와 KRX만의 일봉은 따로 받아 둔 것이다(#121). 공시가 나온 시각도 따로 받았다(#133).
- 같이 움직임 재기: 서버에서 `sh co_movement/export_relations.sh`로 관계를 꺼내고 `extract` 이미지로 `python -m knowledge_graph.co_movement /data --from 2025-01-01 --to 2026-06-30`을 돌린다. 가격은 공시 뒤 주가와 같은 파일을 쓴다. 값을 바꿔 보려면 `--window`, `--threshold`를 붙인다.
- 같이 움직임을 DB에 저장하기: 위와 같이 자료를 꺼내고 `GRAPH_DATABASE_URL`을 넣어 `python -m knowledge_graph.co_movement.save /data --from 2018-01-01`을 돌린다. 2017년까지는 쓸 값이 없어 저장하지 않는다. 매달 첫 거래일의 장이 끝난 뒤에 돌리고, 저장한 달은 건너뛴다. 서버의 DB에는 아직 저장하지 않았다.
- 해마다 어떤 기간이 뽑히는지 보기: 같은 자료로 `python -m knowledge_graph.co_movement.choose /data --last-year 2025`를 돌린다. 저장하지 않는다.
- 공시 키워드 보기: 관계를 꺼낸 뒤 `python -m knowledge_graph.supply.keyword_groups data/relations.jsonl 000660`을 돌린다. 저장하지 않는다.

## 고칠 때 볼 파일

코드는 `supply/`, `trading/`, `price_reaction/`, `co_movement/`, 테스트는 `tests/`의 `test_파일이름.py`에 있다. 필요한 것만 연다.

| 할 일 | 파일 |
|---|---|
| 이름 표기 맞추기 | `name_cleaning.py` |
| 이름으로 상장사 찾기, 못 찾은 이유 | `company_lookup.py` |
| 계약상대가 여러 곳일 때 나누기 | `counterparty.py` |
| 별명 더하기 | `company_aliases.tsv` (읽는 코드는 `alias_file.py`) |
| 못 바꾼 이름을 파일로 남기기 | `unmatched_file.py` |
| 언제부터 언제까지 보여 줄지 | `contract_period.py` |
| 관계 한 줄의 칸 | `relation.py` |
| 공시 하나의 칸 | `disclosure.py` |
| 공시 하나를 관계 줄로 바꾸는 순서 | `relation_builder.py` |
| 정정이나 해지가 어느 계약 것인지 찾기 | `contract_matching.py` |
| 두 공시의 값이 같은지 비교하기, 계약을 못 찾은 이유 | `contract_comparison.py` |
| 처리한 계약 기억하기 | `contract_history.py` |
| 새 줄에 적는 값과 근거 문장 | `relation_lines.py` |
| 관계로 못 만든 이유 | `build_result.py` |
| 여러 공시를 날짜 순서로 처리하기 | `disclosure_batch.py` |
| 어느 시각에 보이는 관계 고르기 | `relation_view.py` |
| ClickHouse에 바로 묻기 | `clickhouse.py`, `disclosures.sql`, `companies.sql` |
| 새 공시만 처리하고 저장하기 | `live_updater.py` |
| 켜 두고 1분마다 찾기 | `watch.py` |
| 서버에서 꺼낸 파일 읽기 | `input_files.py` (꺼내는 명령은 `export.sh`) |
| 공시 전체를 처리하기 | `supply_graph.py` |
| PostgreSQL 표와 저장 | `schema.sql`, `postgres_store.py` |
| 화면에 보여 주는 요약 | `summary.py` |
| 관계로 못 만든 이유를 자세히 세기 | `check_failures.py` |
| 종목마다 공급사 목록이 바뀌는 시각 | `supplier_timeline.py` |
| 그래프 서버의 답과 비교할 파일 | `leader_file.py`, `relation_store.py` |
| 거래가 끊긴 날과 다시 열린 날 찾기 | `trading/trading_gap.py` (꺼내는 명령은 `check_trading.sh`) |
| 이미 폐지된 회사와 코넥스 회사 | `trading/closed_companies.tsv` |
| 끊긴 기간을 PostgreSQL에 저장 | `trading/gap_store.py` |
| 물어본 때에 거래 중이었는지 보기 | `graph_server/src/trading.rs` |
| 메모리에서 공급사, 고객사, 근거 찾기 | `graph_server/src/graph.rs` |
| PostgreSQL에서 읽어 메모리에 올리기 | `graph_server/src/store.rs` (표를 바꾸면 여기도 고친다) |
| VM의 질문에 답하기, 새 명령 더하기 | `graph_server/src/commands.rs` (모양은 `vm-guide.md`) |
| 화면이 그림을 그릴 때 쓰는 JSON (`RELATIONS`) | `graph_server/src/network.rs` (모양은 #88의 5번) |
| 그 JSON에 덧붙인 계약 목록, 키워드와 함께 움직인 점수 | `graph_server/src/network_details.rs`, `co_movement.rs` (모양은 `data.md`) |
| 계약 하나에서 그때 맞는 줄 고르기 | `graph_server/src/contract.rs` |
| Redis와 같은 글자 모양으로 읽고 쓰기 | `graph_server/src/resp.rs` |
| DB의 신호를 받아 관계 바꾸기, 끊기면 다시 연결하기 | `graph_server/src/watcher.rs`, `live_graph.rs` (신호는 `postgres_store.py`가 보낸다) |
| 언어 팀에 준 테스트 데이터와 정답 표 | `graph_server/test_server/` |
| 연결을 받고 스레드에 맡기기 | `graph_server/src/server.rs` |
| 파이썬 규칙을 바꾼 뒤 Rust와 비교 | `graph_server/tests/create_python_answers.py`를 다시 돌리고 `cargo test` |
| 가격 꺼내기, 꺼낸 파일 읽기 | `price_reaction/export_prices.sh`, `price_files.py`, `contract_facts.py` |
| 3시 30분 종가 하나로 잇기 | `price_reaction/regular_close.py` |
| 시장 등락률 빼기, 다음 거래일 찾기 | `price_reaction/excess_return.py` |
| 공시가 어느 하루에 들어가는지, 장이 끝나는 시각 | `price_reaction/disclosure_time.py` |
| 셀 공시와 뺄 날 고르기 | `price_reaction/disclosure_days.py` |
| 평소보다 크게 움직였는지 정하기 | `price_reaction/usual_range.py` |
| 경향을 계산할 때 쓸 값 | `price_reaction/event_features.py` |
| 공시마다 한 줄 만들고 저장하기 | `price_reaction/event_builder.py`, `event_file.py` |
| 계약 크기 같은 조건으로 나눠 세기 | `price_reaction/condition_groups.py`, `condition_text.py` |
| 횟수 세기, 결과 문장 | `price_reaction/reaction_count.py`, `reaction_text.py` |
| 하루 등락률에서 시장 평균 빼기 | `co_movement/stock_moves.py` |
| 두 회사의 점수 | `co_movement/link_score.py` |
| 해마다 쓴 기간과 기준값의 기록 | `co_movement/parameter_history.py` |
| 앞선 해의 자료만으로 기간 고르기 | `co_movement/window_choice.py`, `choose.py` |
| 저장할 달 고르기, 저장해도 되는지 확인하기 | `co_movement/saved_month.py` |
| 선과 성적의 표, 저장하고 읽기 | `co_movement/schema.sql`, `link_store.py`, `save.py` |
| 받아 둔 가격에서 거래일과 등락률 읽기 | `co_movement/price_history.py` |
| 선이 그 뒤에 맞았는지 세기 | `co_movement/link_check.py`, `monthly_links.py`, `link_text.py` |
| 공시에서 찾을 키워드 더하기 | `contract_keywords.tsv` (읽는 코드는 `keyword_finder.py`) |
| 한 회사의 계약을 키워드로 묶어 보기 | `keyword_groups.py` |
| 헷갈리는 이름 시험 더하기 | `tests/data/confusing_names.tsv` |

파이썬 코드나 테스트를 쓰거나 고칠 때는 첫 줄을 쓰기 전에 `docs/clean-code.md`를 읽는다.
