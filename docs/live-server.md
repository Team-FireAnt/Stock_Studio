# 서버의 진짜 시세로 켜 보기

`./dev.sh up`은 지어낸 시험 시세를 쓴다. 서버의 진짜 시세, 큐, DB로 확인하려면 이 문서대로 한다. 서버는 인터넷에 열려 있지 않아서, 내 컴퓨터와 서버 사이에 통로를 만든다.

**읽기만 한다.** 서버의 DB와 큐는 지금 도는 수집기가 쓰고 있다. `team` 계정은 읽기만 되지만, 통로를 연 채로 다른 계정이나 계정 없이 붙지 않는다. 이 컴퓨터의 `.env`에 있는 `REDIS_URL`과 `CLICKHOUSE_*`를 서버 것으로 바꾸지도 않는다. 시험 프로그램이 거기에 쓰려고 한다.

## 처음 한 번

1. AWS 로그인과 통로 권한을 예나에게, 서버ID와 `team` 비밀번호를 지현에게 개인 메시지로 받는다. 저장소, 이슈, 채팅방에 올리지 않는다.
2. [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)(2.32.0 이상)와 [Session Manager 플러그인](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)을 깐다.
3. `./dev.sh setup`을 아직 안 했으면 한다.
4. 전략 실행과 모의 체결도 볼 사람은 `.env`에 `LIVE_REDIS_URL=redis://team:비밀번호@127.0.0.1:26379/0`을 더한다.

## 쓸 때마다

`aws login --region ap-northeast-2`로 로그인하고, 필요한 통로를 연다. 통로 하나가 창 하나를 쓰고, 쓰는 동안 창을 닫지 않는다.

| 볼 것 | 서버의 포트 | 내 컴퓨터의 포트 |
|---|---|---|
| 시세(화면, 서비스 서버) | 18100 | 28100 |
| 큐(전략 실행, 모의 체결) | 16379 | 26379 |
| DB(표를 직접 볼 때) | 8123 | 28123 |

```
aws ssm start-session --region ap-northeast-2 --target 서버ID --document-name AWS-StartPortForwardingSession --parameters "portNumber=18100,localPortNumber=28100"
```

`http://127.0.0.1:28100/api/market/state`를 브라우저에서 열어 `"source":"live"`가 보이면 통로가 된 것이다. 그다음 `./dev.sh live`로 켜고 `http://localhost:5273`을 본다. 끄는 것은 `./dev.sh down`이다.

- 회원, 전략, 모의 주문은 내 컴퓨터의 따로 만든 DB(`…_live`)에 들어간다. 팀원끼리 섞이지 않는다.
- 장이 쉬는 날과 08시 전에는 마지막 거래일의 시세가 보이고 새 체결은 오지 않는다.
- 백테스트와 회사 관계는 `live`에서도 지어낸 시험 자료로 돈다. 그 자료는 `./dev.sh up`이 만든다. 둘 다 볼 사람만 처음에 한 번 `up`을 하고 `down`으로 끈 뒤 `live`로 켠다. 시세와 차트만 볼 때는 `up`이 필요 없다.
- `up`과 `live`는 함께 켤 수 없다. `up`이 켜져 있으면 `down`을 먼저 한다.

DB에 직접 묻기:

```
curl "http://127.0.0.1:28123/?database=stock" --user team --data "SELECT * FROM candles_minute FINAL WHERE code = '005930' ORDER BY time DESC LIMIT 5 FORMAT PrettyCompact"
```

비밀번호는 물어볼 때 넣는다. `team`은 한 번에 메모리 1GB, CPU 하나, 60초까지만 쓸 수 있다.
