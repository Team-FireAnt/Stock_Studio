#!/bin/bash
# 서버에서 시세 서버와 1분봉 저장을 컨테이너로 켠다. 예전 프로그램은 건드리지 않는다. 다시 돌리면 이 폴더의 코드로 바꿔 켠다.
#   up.sh          켜기
#   up.sh down     끄기(저장한 것은 남는다)
# ClickHouse와 Redis는 이미 켜져 있어야 한다(stock-clickhouse, stock-redis). 수집기와 db_writer는 여기서 켜지 않는다.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
PROGRAMS="stock-market-server stock-minute-store"

down() { for name in $PROGRAMS; do docker rm -f "$name" >/dev/null 2>&1; done; }
if [ "${1:-}" = down ]; then down; echo "껐어요."; exit; fi

net=$(docker container inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' stock-clickhouse | cut -d' ' -f1)
[ -n "$net" ] || { echo "멈춤: stock-clickhouse를 찾지 못함"; exit 1; }
docker exec stock-redis redis-cli ping >/dev/null || { echo "멈춤: stock-redis가 답하지 않음"; exit 1; }
echo "1) 이미지 만들기 (1~3분)"
docker build -q -t stock-backend "$HERE" || { echo "멈춤: 이미지를 만들지 못함. 바꾼 것은 없어요."; exit 1; }

CLICKHOUSE_USER=$(docker exec stock-clickhouse printenv CLICKHOUSE_USER)
CLICKHOUSE_PASSWORD=$(docker exec stock-clickhouse printenv CLICKHOUSE_PASSWORD)
export CLICKHOUSE_USER CLICKHOUSE_PASSWORD
start() { # 이름 메모리 명령...  (값을 적지 않은 -e는 위의 환경 변수를 넘긴다)
  local name=$1 memory=$2; shift 2
  docker run -d --name "$name" --network "$net" --restart unless-stopped --cpus 1 --memory "$memory" \
    --log-opt max-size=10m --log-opt max-file=3 -v stock-studio:/var/lib/stock-studio \
    -e CLICKHOUSE_USER -e CLICKHOUSE_PASSWORD -e CLICKHOUSE_HOST=stock-clickhouse -e CLICKHOUSE_PORT=8123 -e CLICKHOUSE_DB=stock \
    -e MARKET_SOURCE=live -e REDIS_URL=redis://stock-redis:6379/0 "${options[@]}" stock-backend "$@" >/dev/null
}
echo "2) 켜기"
down
# 통로로 온 팀원은 모두 같은 주소로 보여서 한 주소의 연결 한도를 늘린다
options=(-e MARKET_SERVER_HOST=0.0.0.0 -e MARKET_MAX_CONNECTIONS_PER_PERSON=100 -p 127.0.0.1:18100:18100) # 서버 안에서만 열린다
start stock-market-server 1500m python -m market_data.server || exit 1
options=(-e TZ=Asia/Seoul)
start stock-minute-store 1g python -m market_data.minute_store || exit 1

echo "3) 시세 서버가 그날 체결을 읽는 동안 기다리기 (길면 3분)"
for _ in $(seq 1 60); do
  state=$(curl -fsS --max-time 2 http://127.0.0.1:18100/api/market/state 2>/dev/null) && break
  sleep 3
done
echo
echo "=== 결과 ==="
echo "장 상태: ${state:-답이 없음}"
docker ps -a --filter name=stock-market-server --filter name=stock-minute-store --format '{{.Names}} | {{.Status}}'
docker stats --no-stream --format '{{.Name}} | CPU {{.CPUPerc}} | 메모리 {{.MemUsage}}' stock-market-server stock-minute-store
docker logs --tail 6 stock-market-server 2>&1
docker logs --tail 2 stock-minute-store 2>&1
free -m | sed -n 1,2p
echo "=== 끝"
