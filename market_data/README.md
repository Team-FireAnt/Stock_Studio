# 시세 서버 인수인계

시세 서버는 수집기가 저장한 체결로 1분봉을 만들어 화면에 보내고, Alchemy 전략을 돌린다. 이 문서는 서버를 고치고, 올리고, 매일 돌보는 방법이다. 주고받는 데이터의 모양과 정한 이유는 [market-data.md](market-data.md)에 있다.

## 전체 흐름

```
LS증권 → 수집기 → ClickHouse → 시세 서버(이 폴더) → 화면
                                  ├ VM(alchemy-vm): 전략 실행
                                  └ 그래프 서버: 공급사, 고객사
```

모두 AWS의 `stock-main` 한 대에서 Docker로 돈다.

| 컨테이너 | 하는 일 | 코드 |
|---|---|---|
| `stock-replay` | 시세 서버. 포트 8100. VM도 이 안에 들어 있다 | 이 폴더, `alchemy/vm` |
| `stock-clickhouse` | 시세 데이터베이스. DB 이름은 `stock` | Collector 저장소 |
| `graph-server` | 공급 관계에 답한다 | `knowledge_graph` |
| 수집기 | LS증권 시세와 뉴스를 받아 저장한다 | Collector 저장소 |

시세 서버의 파일은 서버의 `/opt/stock-team/replay`에, 수집기는 `/opt/stock-team/collector`에 있다.

## 코드 파일

| 파일 | 하는 일 |
|---|---|
| `replay.py` | 서버를 켜는 곳. 열쇠를 확인하고, 지난 하루를 재생한다(`/replay`) |
| `live.py` | 장중 1분봉과 호가를 보낸다(`/live`) |
| `candles.py` | 체결로 분봉을 만드는 SQL. 화면과 전략이 모두 이 봉을 쓴다 |
| `history.py` | 지난 봉, 종목 정보, 그때의 호가, 지수(`/candles`, `/stocks`, `/orderbook`, `/indices`) |
| `ranking.py` | 거래대금, 거래량, 등락률 순위(`/ranking`) |
| `orderbook.py` | 가장 최근 호가를 읽는다 |
| `relations.py` | 공급 관계를 그래프 서버에 묻는다(`/relations`) |
| `strategy.py` | VM을 켜고 봉을 넣어 결과를 받는다. 장중에는 한 봉씩, 지난 봉은 여러 종목을 한 번에 |
| `strategy_requests.py` | 화면이 보낸 전략을 검사하고 돌린다(`/strategy/check`, `/strategy/run`) |
| `stored_candles.py` | 긴 백테스트에 쓸 저장된 1분봉을 읽는다 |
| `save_candles.py` | 끝난 날의 1분봉을 체결로 만들어 표에 저장한다. 아직 서버에서 돌리지 않는다 |
| `strategy_live.py` | 화면에서 켠 전략을 장중에 계속 돌린다(`/strategy/live`) |
| `loaders.py` | 재생기와 전략이 함께 쓰는, 하루치 봉을 읽는 코드 |
| `messages.py` | 화면이 보낸 말의 모양을 검사한다 |
| `replay_test.html` | 눈으로 확인하는 시험 화면 |
| `deploy/` | 서버에 올리기, 되돌리기, 확인하기 |

## 내 컴퓨터에서 시험하기

```bash
cd market_data
pip install -r requirements.txt pytest httpx
python -m pytest
```

데이터베이스와 `alchemy-vm`이 없어도 돈다. 진짜 VM과 데이터로 하는 확인은 서버에서 `deploy/check.sh`가 한다.

## 서버에 새 코드 올리기

**평일 08:00~20:00에는 올리지 않는다.** 이미지를 만드는 동안 수집기가 느려질 수 있어서, 설치 파일도 이 시간에는 스스로 멈춘다.

1. AWS 콘솔의 EC2에서 `stock-main`을 고르고 **연결 → Session Manager**로 들어간다.
2. 올릴 코드를 받는다. `브랜치`에는 `market_data`와 `alchemy/vm`이 **함께** 있는 브랜치 이름을 넣는다. `alchemy/vm`이 없으면 서버에 있던 VM을 그대로 쓴다.

   ```bash
   mkdir -p /tmp/new && cd /tmp/new && rm -rf ./*
   curl -fsSL https://codeload.github.com/Team-FireAnt/Stock_Studio/tar.gz/refs/heads/브랜치 | tar xz --strip-components=1
   sudo sh market_data/deploy/install.sh
   ```

3. 마지막에 "모두 맞아요"가 나오면 끝이다. "다름"이 있으면 그 줄을 본다.

- 만들다가 실패하면 켜져 있던 서버는 그대로다. 새 서버가 켜지지 않으면 전의 서버로 저절로 되돌린다.
- 켜진 뒤에 "다름"이 나온 것은 저절로 되돌리지 않는다. 직접 되돌린다.
- 되돌리기: `sudo sh market_data/deploy/install.sh undo`. 바로 전 버전으로 한 번만 된다.
- 확인만 다시 하기: `sudo sh market_data/deploy/check.sh`
- 기록 보기: `sudo docker logs --tail 50 stock-replay`

`check_server.py`와 `check_vm.py`는 2026-12-24 시세와 비교한다. 이날 체결을 지우면 확인도 고쳐야 한다.

## 매일 저녁에 할 일

거래가 몰리면 실시간 체결 일부가 빠진다. LS증권은 **그날 체결만** 다시 주므로, 장이 열린 날마다 **20:05~23:55**에 채운다. 하루를 넘기면 누적 거래량과 매수·매도 구분까지 있는 체결은 다시 받을 수 없다.

```bash
cd /opt/stock-team/collector
sudo docker compose --env-file ../.env run --rm --no-deps tick python -m tick_backfill fill
sudo docker compose --env-file ../.env run --rm --no-deps tick python -m tick_backfill.split_fill run
```

두 줄은 순서대로 돌린다. 여러 번 돌려도 같은 체결이 두 번 들어가지 않는다. 자세한 설명은 Collector 저장소 README의 "빠진 체결 채우기"에 있다. 아직 저절로 돌지 않아서 사람이 돌려야 한다.

- **20:05에 바로 시작하고, 늦어도 21시 30분 전에는 시작한다.** 거래가 많은 날은 두 줄을 합쳐 1시간 30분쯤 걸린다(12월 28일). 29일은 35분 걸렸다.
- 첫 줄의 "진행 1205/1205"는 끝났다는 뜻이 아니라 마지막 종목을 시작했다는 뜻이다. 여기서 한 시간 가까이 그대로여도 끄지 않는다. 끝나면 `=== 결과 ===`가 나온다.
- 둘째 줄이 "못 맞춘 곳이 많아서 저장하지 않았어요"로 끝나면 찾은 체결도 저장되지 않은 것이다. Collector 저장소 README의 "빠진 체결 채우기"를 본다.
- 끝나면 "채운 뒤 다시 확인"의 "빠진 체결" 수를 본다. 12월 28일은 28,653건이 4,274건으로 줄었다. 남은 것이 있으면 날짜, 종목, 시각을 [market-data.md](market-data.md)의 "안 정한 것" 중 "장중에 빠진 체결"에 적는다.
- LS증권은 한 분의 체결을 앞에서 약 4,000건까지만 차례로 보여 준다. 그래서 `split_fill`은 못 맞춘 곳을 다음 분 정각에서 거꾸로 받는다. 한 종목의 한 거래소에서 한 분에 약 1만 4천 건이 넘으면 가운데가 빈다. 12월 28일 삼성전자 10:35가 그랬다.
- 같은 초 안에서 KRX와 NXT의 순서는 추정이다. 그런 체결은 `raw`에 `order=estimated`로 적혀 있다.

## 하면 안 되는 것

- 장이 열리는 날 08:00~20:00에 수집기를 끄거나 다시 켜지 않는다. 그동안의 호가는 다시 받을 수 없다.
- 같은 LS증권 키로 다른 곳에서 수집기를 켜지 않는다. 서버의 연결이 끊길 수 있다.
- `docker compose down -v`를 쓰지 않는다. `-v`는 데이터까지 지운다.
- `/opt/stock-team/.env`와 `/opt/stock-team/replay/.env`를 복사하거나 채팅, 저장소에 올리지 않는다.
- 실제 시세 파일을 이 저장소에 올리지 않는다. 공개 저장소다.

## 접속과 열쇠

- 서버에는 각자의 AWS 계정으로 Session Manager를 써서 들어간다.
- 시세 서버의 열쇠는 서버의 `/opt/stock-team/replay/.env`에 `REPLAY_KEY`로 있다. 처음 설치할 때 저절로 만들어지고, 새 코드를 올려도 바뀌지 않는다.
- LS증권 키는 `/opt/stock-team/.env`에 있다. 시세 서버는 쓰지 않는다.
- 시세 서버는 데이터베이스를 읽기만 하는 계정으로 붙는다.

## 알려진 한계

- 화면은 `DB에 저장 → 다시 읽기`로 봉을 받는다. 그래서 1초마다 바뀌고, 체결마다 바뀌지는 않는다.
- 장중 봉은 빠진 체결 때문에 저녁에 채운 봉과 조금 다를 수 있다.
- 지난 며칠 실행은 한 번에 하나만 돌린다. 수집기와 같은 서버(CPU 2개)를 쓰기 때문이다. 장중에 켜 두는 전략은 차트 하나, 매매 하나다.
- 켜 둔 전략은 메모리에만 있어서 시세 서버를 다시 켜면 꺼진다.

## 남은 일

| 할 일 | 참고 |
|---|---|
| 12월 28일부터의 분봉도 `save_candles.py`로 매일 저녁 만들어, 차트와 백테스트가 체결 대신 읽게 하기 | [#120](https://github.com/Team-FireAnt/Stock_Studio/issues/120) |
| 액면분할을 전략과 백테스트에서 계산하기. 지금은 기간 안에 분할한 종목을 돌리지 않는다. 분할 전 가격과 거래량을 지금 기준으로 고치고, 갖고 있던 주식 수와 산 가격도 분할한 날 함께 바꿔야 한다 | [#89](https://github.com/Team-FireAnt/Stock_Studio/issues/89) |
| 종목 검색을 빠르게 하기. 지금은 찾을 때마다 전일 종가를 체결로 계산한다. 모든 종목의 전일 종가를 하루에 한 번만 구해 두면 된다 | `history.py`의 `/stocks` |
| 저녁 채우기를 저절로 돌게 하기 | 위의 "매일 저녁에 할 일" |
| LS증권 뉴스를 받을지 정하기. 12월 28일 밤 8분 동안 받은 19건에는 종목 코드가 없었다. 29일 아침에는 LS증권의 연결 수 한도 때문에 받지 못했다. 받으려면 수집기를 고쳐야 한다 | [#97](https://github.com/Team-FireAnt/Stock_Studio/issues/97) |
| 시세 서버를 다시 켜도 켜 둔 전략을 이어 가기. 방법은 `alchemy/spec/stream.md`의 "VM이 중간에 꺼지면"에 있다 | [#115](https://github.com/Team-FireAnt/Stock_Studio/issues/115) |
| 체결마다 바로 보내기(틱 단위) | 큐를 두고 화면, VM, 데이터베이스가 함께 받는 구조를 생각하고 있다. 정한 것은 아니다 |
| 다른 팀과 정할 것 | [market-data.md](market-data.md)의 "안 정한 것" |
