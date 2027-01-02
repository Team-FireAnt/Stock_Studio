# 서버에 붙어서 시험하기

시세, 회원, 전략, 백테스트, 모의 주문은 모두 서버에 있다. 내 컴퓨터에는 아무것도 저장하지 않는다. 서버는 인터넷에 열려 있지 않아서 AWS의 통로로 붙는다.

| 하려는 것 | 방법 |
|---|---|
| 서비스를 써 보기 | 통로만 열고 `http://localhost:28080`을 연다. 코드는 없어도 된다 |
| 화면 코드를 고치며 보기 | `./dev.sh live`로 켜고 `http://localhost:5273`을 연다. 고치면 바로 보인다 |
| 서버 코드(`Backend`)를 고치며 보기 | `./dev.sh up`의 시험 시세로 확인한 뒤 서버에 올려서 본다 |

**모두 같은 서버를 쓴다.** 시험하다 만든 전략과 모의 주문도 서버에 남는다.

## 처음 한 번

1. AWS 로그인과 통로 권한을 예나에게, `stock-app`의 서버ID와 사이트 계정을 지현에게 받는다. 서버ID와 비밀번호는 저장소, 이슈, 채팅방에 올리지 않는다.
2. [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)(2.32.0 이상)와 [Session Manager 플러그인](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)을 깐다. `dev.sh`를 WSL에서 돌리면 WSL 안에 깐다.

## 서비스를 써 보기

```
aws login --region ap-northeast-2
aws ssm start-session --region ap-northeast-2 --target 서버ID --document-name AWS-StartPortForwardingSession --parameters "portNumber=8080,localPortNumber=28080"
```

`Waiting for connections...`가 나오면 창을 그대로 두고 `http://localhost:28080`을 연다.

## 화면 코드를 고치며 보기

맥과 WSL에서는 이것 하나면 된다. `setup`, Docker, 파이썬은 필요 없고 Node.js 22 이상만 있으면 된다.

```
./dev.sh live
```

AWS 로그인이 끝났으면 다시 로그인하고, 통로를 열고, 화면을 켠다. 서버ID는 처음에만 묻고 `.env.live`에 적는다. 끄는 것은 `./dev.sh down`이고 통로도 함께 닫힌다. 통로가 이미 열려 있으면 그것을 쓴다.

WSL이 없는 윈도우에서는 위의 통로를 먼저 열고, 다른 PowerShell 창의 저장소 폴더에서 한다.

```
cd Frontend
npm ci
$env:MARKET_SERVER_URL="http://127.0.0.1:28080"; $env:APP_SERVER_URL="http://127.0.0.1:28080"; npm run dev
```

- 장이 쉬는 날과 08시 전에는 마지막 거래일의 시세가 보이고 새 체결은 오지 않는다.
- 회사 관계는 진짜 자료가 연결되기 전이라 나오지 않는다.

## 안 될 때

| 나오는 말 | 할 일 |
|---|---|
| `aws login`에서 400 | 예나에게 `SignInLocalDevelopmentAccess` 권한을 부탁한다 |
| `AccessDenied` | 예나에게 `stock-app`의 통로 권한을 부탁한다 |
| `TargetNotConnected` | 서버ID를 본다. `dev.sh`는 `.env.live`에 적어 둔다 |
| 사이트에 로그인이 안 됨 | 지현에게 계정을 부탁한다. 회원은 서버에서 만든다 |

## 서버의 DB와 큐를 직접 볼 때

`stock-main`으로 통로를 연다. DB는 8123을 28123에, 큐는 16379를 26379에 잇는다. 명령은 위와 같고 서버ID와 포트만 다르다. 읽기 전용 계정 `team`만 쓴다. 이 컴퓨터의 `.env`에 있는 `REDIS_URL`과 `CLICKHOUSE_*`를 서버 것으로 바꾸지 않는다. 시험 프로그램이 거기에 쓰려고 한다.

```
curl "http://127.0.0.1:28123/?database=stock" --user team --data "SELECT * FROM candles_minute FINAL WHERE code = '005930' ORDER BY time DESC LIMIT 5 FORMAT PrettyCompact"
```

비밀번호는 물어볼 때 넣는다. `team`은 한 번에 메모리 1GB, CPU 하나, 60초까지만 쓸 수 있다.
