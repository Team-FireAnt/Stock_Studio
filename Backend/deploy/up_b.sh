#!/bin/bash
# 서버 B에서 돌린다. 서버 A의 DB와 큐를 읽는 시세 서버와, 끝난 날의 1분봉을 파일로 복사하는 프로그램을 켠다.
#   up_b.sh 서버A의-내부-주소   처음 켜기. 서버 A의 server-b.env에 있는 비밀번호를 물어본다
#   up_b.sh                     새 코드로 다시 켜기
#   up_b.sh down                끄기(복사한 봉은 남는다)
# 서버 A에서 open_to_b.sh를 먼저 돌려 둔다. 처음 켤 때는 1년치 봉을 읽으므로 장이 끝난 뒤에 한다.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
FILE=${FILE:-/opt/stock-team/server-b.env}
PROGRAMS="stock-market-server stock-bar-copy"
down() { for name in $PROGRAMS; do docker rm -f "$name" >/dev/null 2>&1; done; }
if [ "${1:-}" = down ]; then down; echo "껐어요."; exit; fi
command -v docker >/dev/null || { echo "멈춤: Docker가 없어요. sudo apt-get install -y docker.io 를 먼저 돌려 주세요."; exit 1; }
if docker container inspect stock-clickhouse >/dev/null 2>&1; then echo "멈춤: 여기는 서버 A예요. 서버 B에서 돌려 주세요."; exit 1; fi

if [ -n "${1:-}" ]; then
  [ -n "${CLICKHOUSE_PASSWORD:-}" ] || read -rsp "서버 A의 server-b.env에서 CLICKHOUSE_PASSWORD= 뒤의 글자: " CLICKHOUSE_PASSWORD
  echo
  mkdir -p "$(dirname "$FILE")"
  (umask 077 && printf 'CLICKHOUSE_HOST=%s\nCLICKHOUSE_PORT=8123\nCLICKHOUSE_USER=server_b\nCLICKHOUSE_PASSWORD=%s\nCLICKHOUSE_DB=stock\nREDIS_URL=redis://%s:16379/0\nMARKET_SOURCE=live\nTZ=Asia/Seoul\n' "$1" "$CLICKHOUSE_PASSWORD" "$1" > "$FILE")
fi
[ -s "$FILE" ] || { echo "멈춤: 처음에는 서버 A의 내부 주소를 함께 적어 주세요."; exit 1; }

echo "1) 이미지 만들기 (1~3분)"
docker build -q -t stock-backend "$HERE" >/dev/null || { echo "멈춤: 이미지를 만들지 못함. 바꾼 것은 없어요."; exit 1; }
echo "2) 서버 A의 DB와 큐에 붙어 보기"
docker run --rm -i --env-file "$FILE" stock-backend python - <<'PY' || { echo "멈춤: 서버 A에 붙지 못함. 보안 그룹, 내부 주소, 비밀번호를 봐 주세요."; exit 1; }
import redis
from market_data import config, db
try:
    settings = config.load()
    print("DB의 종목:", db.connect(settings).query("SELECT count() FROM stock_info").result_rows[0][0])
    print("큐에 든 체결:", redis.from_url(settings.redis_url, socket_timeout=5, socket_connect_timeout=5).xlen(settings.trade_stream))
except Exception as error:
    raise SystemExit(f"{type(error).__name__}: {str(error)[:200]}")
PY

echo "3) 켜기"
down
start() { # 이름 메모리 명령...
  local name=$1 memory=$2; shift 2
  docker run -d --name "$name" --restart unless-stopped --cpus 1 --memory "$memory" --log-opt max-size=10m --log-opt max-file=3 \
    -v stock-studio:/var/lib/stock-studio --env-file "$FILE" "${options[@]}" stock-backend "$@" >/dev/null
}
options=(-e MARKET_SERVER_HOST=0.0.0.0 -e MARKET_MAX_CONNECTIONS_PER_PERSON=100 -p 127.0.0.1:18100:18100) # 서버 안에서만 열린다
start stock-market-server 3g python -m market_data.server || exit 1
options=()
start stock-bar-copy 1g sh -c 'while :; do if python -m market_data.minute_store --copy; then sleep 3600; else sleep 60; fi; done' || exit 1

echo "4) 시세 서버가 그날 체결을 읽는 동안 기다리기 (길면 3분)"
for _ in $(seq 1 60); do
  state=$(curl -fsS --max-time 2 http://127.0.0.1:18100/api/market/state 2>/dev/null) && break
  sleep 3
done
echo
echo "=== 결과 ==="
echo "장 상태: ${state:-답이 없음}"
docker ps -a --filter name=stock-market-server --filter name=stock-bar-copy --format '{{.Names}} | {{.Status}}'
docker stats --no-stream --format '{{.Name}} | CPU {{.CPUPerc}} | 메모리 {{.MemUsage}}' $PROGRAMS
docker logs --tail 5 stock-market-server 2>&1
docker logs --tail 3 stock-bar-copy 2>&1
echo "=== 끝"
