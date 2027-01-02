#!/bin/bash
# 서버 B에서 돌린다. 서버 A의 DB와 큐를 읽는 시세 서버와, 로그인, 전략 실행, 백테스트, 화면을 켠다.
#   up_b.sh 서버A의-내부-주소   처음 켜기. 서버 A의 server-b.env에 있는 비밀번호를 물어본다
#   up_b.sh                     새 코드로 다시 켜기(회원과 전략은 남는다)
#   up_b.sh user 메일 별명      메일 확인 없이 쓸 회원 만들기. 비밀번호는 물어본다
#   up_b.sh mail                서버가 보낸 셈 친 마지막 메일 보기(가입 확인, 비밀번호 바꾸기)
#   up_b.sh gmail 보내는주소     진짜 메일 보내기. Gmail 앱 비밀번호를 물어본다
#   up_b.sh open http://주소    화면을 밖에 열기(80번). 누가 들어올지는 AWS 보안 그룹이 정한다. 닫기는 up_b.sh close
#   up_b.sh down                끄기(회원 DB와 복사한 봉은 남는다)
# 서버 A에서 open_to_b.sh를 먼저 돌려 둔다. 처음 켤 때는 1년치 봉을 읽으므로 장이 끝난 뒤에 한다.
set -u
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
FILE=${FILE:-/opt/stock-team/server-b.env}
NET=stock-b
WORKERS=$(sed -n 's/^BACKTEST_WORKERS=//p' "$FILE" 2>/dev/null); WORKERS=${WORKERS:-3} # 백테스트 하나가 CPU 1개를 쓴다. 긴 것은 하나 적게 함께 돈다
PROGRAMS="stock-web $(seq -f stock-backtest-%g -s " " 1 "$WORKERS") stock-trader stock-app-server stock-bar-copy stock-market-server"

down() { # 켠 차례의 거꾸로. 하던 백테스트와 주문을 마무리할 시간을 준다. 백테스트 수를 줄였어도 전에 켠 것까지 끈다
  for name in $PROGRAMS $(docker ps -a --filter name=stock-backtest- --format '{{.Names}}'); do docker stop -t 30 "$name" >/dev/null 2>&1; docker rm -f "$name" >/dev/null 2>&1; done
}
put() { # 이름 값: 설정 파일의 줄을 새로 쓴다. 파일의 권한은 그대로다
  local kept; kept=$(grep -v "^$1=" "$FILE"); printf '%s\n' ${kept:+"$kept"} "$1=$2" > "$FILE"
}
case ${1:-} in
  down) down; docker stop stock-postgres >/dev/null 2>&1; echo "껐어요."; exit ;;
  mail) docker exec stock-app-server sh -c 'cd /var/lib/stock-studio/outbox 2>/dev/null && last=$(ls | tail -1) && cat "$last" || echo "보낸 메일이 없어요."'; exit ;;
  gmail) # 진짜 메일을 보내게 한다. 자기에게 한 통 보내 보고, 되어야 적는다. 적은 뒤 up_b.sh를 다시 돌려야 바뀐다
    [ $# -eq 2 ] && [ -e "$FILE" ] || { echo "쓰는 법: up_b.sh gmail 보내는주소"; exit 1; }
    [ -n "${APP_PASSWORD:-}" ] || { read -rsp "Gmail 앱 비밀번호 16글자: " APP_PASSWORD </dev/tty; echo; }
    APP_PASSWORD=$(printf %s "$APP_PASSWORD" | tr -cd 'a-z')
    [ ${#APP_PASSWORD} -eq 16 ] || { echo "멈춤: 앱 비밀번호는 영어 소문자 16글자예요. 바꾼 것은 없어요."; exit 1; }
    url="smtp://${2/@/%40}:$APP_PASSWORD@smtp.gmail.com:587"
    SMTP_URL=$url MAIL_FROM=$2 docker run --rm -i -e SMTP_URL -e MAIL_FROM stock-service python - <<'PY' || { echo "멈춤: 메일을 보내지 못함. 바꾼 것은 없어요."; exit 1; }
import os
from app.mailer import Mail, SmtpMailer
try:
    SmtpMailer(os.environ["SMTP_URL"], os.environ["MAIL_FROM"]).deliver(Mail(os.environ["MAIL_FROM"], "Stock Studio 시험 메일", "이 메일이 보이면 가입 확인 메일도 보낼 수 있어요."))
except Exception as error:
    raise SystemExit(f"{type(error).__name__}: {getattr(error, 'smtp_code', '')}")
PY
    put SMTP_URL "$url"; put MAIL_FROM "$2"; put MAIL_MODE smtp
    echo "시험 메일을 보냈어요."; exit ;;
  open) # 화면을 밖에 연다. 들어올 수 있는 IP는 AWS 보안 그룹이 정한다. 적은 뒤 up_b.sh를 다시 돌려야 바뀐다
    [[ ${2:-} =~ ^https?://[^/]+$ ]] && [ -e "$FILE" ] || { echo "쓰는 법: up_b.sh open http://밖에서보는주소"; exit 1; }
    put PUBLIC_URL "$2"; put WEB_OPEN 1; echo "적었어요."; exit ;;
  close) put PUBLIC_URL http://localhost:28080; put WEB_OPEN 0; echo "적었어요."; exit ;;
  user)
    [ $# -eq 3 ] || { echo "쓰는 법: up_b.sh user 메일 별명"; exit 1; }
    # create_user는 이 컴퓨터의 DB에만 만들어 준다. 그래서 DB와 같은 자리에서 돌린다
    url=$(sed -n 's/^APP_DATABASE_URL=//p' "$FILE" | sed 's/@stock-postgres:/@127.0.0.1:/')
    [ -t 0 ] && terminal=-it || terminal=-i
    APP_DATABASE_URL=$url docker run --rm $terminal --network container:stock-postgres --env-file "$FILE" -e APP_DATABASE_URL stock-service python -m app.create_user "$2" --nickname "$3"
    exit ;;
esac
command -v docker >/dev/null || { echo "멈춤: Docker가 없어요. sudo apt-get install -y docker.io 를 먼저 돌려 주세요."; exit 1; }
if docker container inspect stock-clickhouse >/dev/null 2>&1; then echo "멈춤: 여기는 서버 A예요. 서버 B에서 돌려 주세요."; exit 1; fi

# 설정은 이 파일에만 둔다. 이미 있는 줄은 바꾸지 않는다. SESSION_SECRET이 바뀌면 모두 로그아웃되고, DB 비밀번호가 바뀌면 붙지 못한다
mkdir -p "$(dirname "$FILE")"; [ -e "$FILE" ] || (umask 077 && : > "$FILE")
keep() { grep -q "^$1=" "$FILE" || put "$1" "$2"; }
secret() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
if [ -n "${1:-}" ]; then
  [ -n "${CLICKHOUSE_PASSWORD:-}" ] || read -rsp "서버 A의 server-b.env에서 CLICKHOUSE_PASSWORD= 뒤의 글자: " CLICKHOUSE_PASSWORD
  echo
  put CLICKHOUSE_HOST "$1"; put CLICKHOUSE_PASSWORD "$CLICKHOUSE_PASSWORD"; put REDIS_URL "redis://$1:16379/0"
fi
grep -q '^CLICKHOUSE_HOST=' "$FILE" || { echo "멈춤: 처음에는 서버 A의 내부 주소를 함께 적어 주세요."; exit 1; }
keep CLICKHOUSE_PORT 8123; keep CLICKHOUSE_USER server_b; keep CLICKHOUSE_DB stock; keep MARKET_SOURCE live; keep TZ Asia/Seoul
keep POSTGRES_USER stockstudio; keep POSTGRES_PASSWORD "$(secret)"
keep APP_DATABASE_URL "postgresql://stockstudio:$(sed -n 's/^POSTGRES_PASSWORD=//p' "$FILE")@stock-postgres:5432/stockstudio_app"
keep SESSION_SECRET "$(secret)"; keep BROKER_KEY_SECRET "$(secret)"
keep MARKET_SERVER_URL http://stock-market-server:18100; keep APP_SERVER_URL http://0.0.0.0:18200; keep FORWARDED_ALLOW_IPS '*'
keep GRAPH_SERVER_URL http://stock-graph-server:18300 # 진짜 관계 자료가 없어 아직 켜지 않는다. 그동안 관계 조건은 모름이 된다
keep PUBLIC_URL http://localhost:28080; keep MAIL_MODE outbox

echo "1) 이미지 만들기 (처음에는 5~10분)"
for target in app:stock-service web:stock-web; do
  docker build -f "$ROOT/Backend/deploy/service.Dockerfile" --target "${target%%:*}" -t "${target##*:}" "$ROOT" > /tmp/stock-build.log 2>&1 \
    || { tail -20 /tmp/stock-build.log; echo "멈춤: 이미지를 만들지 못함. 켜져 있던 것은 그대로예요."; exit 1; }
done
echo "2) 서버 A의 DB와 큐에 붙어 보기"
docker run --rm -i --env-file "$FILE" stock-service python - <<'PY' || { echo "멈춤: 서버 A에 붙지 못함. 보안 그룹, 내부 주소, 비밀번호를 보고, 서버 A에서 open_to_b.sh를 다시 돌려 주세요."; exit 1; }
import redis
from market_data import config, db
try:
    settings = config.load()
    client = db.connect(settings)
    print("DB의 종목:", client.query("SELECT count() FROM stock_info").result_rows[0][0])
    client.query("SELECT min(min_time) FROM system.parts WHERE database = currentDatabase()") # 이 권한이 없으면 오늘의 봉을 못 읽는다
    print("큐에 든 체결:", redis.from_url(settings.redis_url, socket_timeout=5, socket_connect_timeout=5).xlen(settings.trade_stream))
except Exception as error:
    raise SystemExit(f"{type(error).__name__}: {str(error)[:200]}")
PY

echo "3) 회원 DB 준비"
docker network inspect $NET >/dev/null 2>&1 || docker network create $NET >/dev/null
if ! docker container inspect stock-postgres >/dev/null 2>&1; then
  docker run -d --name stock-postgres --network $NET --restart unless-stopped --memory 1g --log-opt max-size=10m --log-opt max-file=3 \
    -v stock-postgres:/var/lib/postgresql/data --env-file <(grep '^POSTGRES_\|^TZ=' "$FILE"; echo POSTGRES_DB=stockstudio_app) postgres:17-alpine >/dev/null || exit 1
fi
docker start stock-postgres >/dev/null
for _ in $(seq 1 60); do docker exec stock-postgres pg_isready -q -h 127.0.0.1 -U stockstudio -d stockstudio_app && break; sleep 1; done
docker run --rm -i --network $NET --env-file "$FILE" stock-service python - <<'PY' || { echo "멈춤: 회원 DB를 준비하지 못함. 켜져 있던 것은 그대로예요."; exit 1; }
import asyncio, os
from app import db
print("적용한 표 파일:", ", ".join(asyncio.run(db.apply_sql(os.environ["APP_DATABASE_URL"]))) or "새것 없음")
PY

echo "4) 켜기"
down
start() { # 이름 메모리 명령...
  local name=$1 memory=$2; shift 2
  docker run -d --name "$name" --network $NET --restart unless-stopped --cpus 1 --memory "$memory" --log-opt max-size=10m --log-opt max-file=3 \
    -v stock-studio:/var/lib/stock-studio --env-file "$FILE" "${options[@]}" stock-service "$@" >/dev/null || exit 1
}
wait_for() { # 주소
  for _ in $(seq 1 100); do answer=$(curl -fsS --max-time 2 "$1" 2>/dev/null) && return; sleep 2; done; answer="답이 없음"
}
# 서버 안에서만 열린다. 팀원은 통로로 온다. 그래서 모두 같은 주소로 보여 한 주소의 연결 한도를 늘린다
options=(-e MARKET_SERVER_HOST=0.0.0.0 -e MARKET_MAX_CONNECTIONS_PER_PERSON=500 -p 127.0.0.1:18100:18100)
start stock-market-server 3g python -m market_data.server
options=()
start stock-bar-copy 1g sh -c 'while :; do if python -m market_data.minute_store --copy; then sleep 3600; else sleep 60; fi; done'
wait_for http://127.0.0.1:18100/api/market/state; market=$answer # 그날 체결을 읽느라 길면 3분
start stock-app-server 2g python -m app.server
start stock-trader 3g python -m app.trader
for i in $(seq 1 $WORKERS); do start "stock-backtest-$i" 2500m python -m app.backtest_worker; done
web=(-p 127.0.0.1:8080:80); grep -q '^WEB_OPEN=1' "$FILE" && web+=(-p 80:80) # 통로로 오는 길은 늘 둔다
docker run -d --name stock-web --network $NET --restart unless-stopped --memory 128m --log-opt max-size=10m --log-opt max-file=3 "${web[@]}" stock-web >/dev/null || exit 1
wait_for http://127.0.0.1:8080/api/me; me=$answer
page=$(curl -fsS --max-time 5 http://127.0.0.1:8080/ 2>/dev/null | grep -c '<div id="root"')
sleep 5

echo
echo "=== 결과 ==="
echo "장 상태: $market"
echo "서비스 서버: $me"
echo "화면: $([ "$page" = 1 ] && echo 나옴 || echo '안 나옴')"
docker ps -a --filter name=stock- --format '{{.Names}} | {{.Status}}'
docker stats --no-stream --format '{{.Name}} | CPU {{.CPUPerc}} | 메모리 {{.MemUsage}}' $PROGRAMS stock-postgres
for name in stock-market-server stock-bar-copy stock-app-server stock-trader stock-backtest-1; do echo "-- $name"; docker logs --tail 2 $name 2>&1 | cut -c1-300; done
free -m | sed -n 1,2p
echo "=== 끝"
