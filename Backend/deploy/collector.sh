#!/bin/bash
# 서버에서 예전 수집기(stock-tick-collector)를 끄고 새 수집기로 바꾼다. 같은 LS 키를 써서 둘을 함께 켤 수 없다.
#   collector.sh check            바꾸지 않고 확인만
#   collector.sh on               바꾸기. 체결은 수집기가 DB에 바로 넣고, 빠진 체결은 찾기만 한다
#   collector.sh on fill          빠진 체결도 LS에 물어 채운다
#   collector.sh on fill queue    DB 저장을 db_writer에 맡긴다(명세 "옮기는 순서" 5번)
#   collector.sh look             지금 잘 받고 있는지 보기
#   collector.sh undo             예전 수집기로 되돌리기
# on은 거래일 07:00~20:15에 하지 않는다. 제대로 켜지지 않으면 저절로 되돌린다.
set -uo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
OLD=stock-tick-collector
WAIT=${WAIT:-360}
LS_REST_URL=${LS_REST_URL:-https://openapi.ls-sec.co.kr:8080}
LS_WS_URL=${LS_WS_URL:-wss://openapi.ls-sec.co.kr:9443/websocket}

running() { [ "$(docker container inspect -f '{{.State.Running}}' "$1" 2>/dev/null)" = true ]; }
sql() { docker exec stock-clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --database stock --query "$1"' _ "$1" </dev/null; }

look() {
  docker ps -a --filter name=$OLD --filter name=stock-collector --filter name=stock-db-writer --format '{{.Names}} | {{.Status}}'
  for name in stock-collector stock-db-writer; do
    docker logs --tail 3000 "$name" 2>&1 | grep -E 'last minute|ALERT|refused|disconnected|Traceback|Error' | tail -6
  done
  echo "최근 5분에 DB에 들어온 것: 체결 $(sql "SELECT count() FROM ticks_trade WHERE ts > now() - 1200 AND recv_ts > now() - 300")건, 호가 $(sql "SELECT count() FROM ticks_orderbook WHERE ts > now() - 1200 AND recv_ts > now() - 300")건"
}
undo() {
  docker container inspect $OLD >/dev/null 2>&1 || { echo "멈춤: 예전 수집기가 없어서 되돌릴 수 없어요. 새 수집기는 그대로 둬요."; return 1; }
  docker stop -t 30 stock-collector stock-db-writer >/dev/null 2>&1
  docker rm -f stock-collector stock-db-writer >/dev/null 2>&1
  docker start $OLD >/dev/null && echo "예전 수집기를 다시 켰어요."
}

mode=${1:-check}; shift || true
case $mode in
  look) look; exit ;;
  undo) undo; exit ;;
  check | on) ;;
  *) echo "쓰는 법: collector.sh check | on [fill] [queue] | look | undo"; exit 1 ;;
esac
FILL=off STORE=collector
for word in "$@"; do case $word in fill) FILL=on ;; queue) STORE=queue ;; *) echo "모르는 말: $word"; exit 1 ;; esac; done

echo "1) 이미지 만들기 (1~3분)"
docker build -q -t stock-backend "$HERE" >/dev/null || { echo "멈춤: 이미지를 만들지 못함. 바꾼 것은 없어요."; exit 1; }
if [ "$mode" = on ]; then
  docker run --rm stock-backend python -c '
from shared import clock, market_calendar
now = clock.to_kst(clock.now()).strftime("%H%M")
raise SystemExit(3 if market_calendar.is_trading_day(clock.today()) and "0700" <= now < "2015" else 0)'
  case $? in
    0) ;;
    3) echo "멈춤: 장이 열리는 날 07:00~20:15에는 수집기를 바꾸지 않아요. 바꾼 것은 없어요."; exit 1 ;;
    *) echo "멈춤: 휴장일을 확인하지 못함. 바꾼 것은 없어요."; exit 1 ;;
  esac
fi
net=$(docker container inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' stock-clickhouse | cut -d' ' -f1)
[ -n "$net" ] || { echo "멈춤: stock-clickhouse를 찾지 못함"; exit 1; }
docker exec stock-redis redis-cli ping >/dev/null || { echo "멈춤: stock-redis가 답하지 않음"; exit 1; }

echo "2) 예전 수집기의 LS 키와 종목 배정 가져오기"
secret=$(mktemp) plan=$(mktemp) # mktemp는 root만 읽게 만든다. 끝나면 지운다. 키는 화면에 찍지 않는다
trap 'rm -f "$secret" "$plan"' EXIT
old_image=$(docker container inspect -f '{{.Config.Image}}' $OLD 2>/dev/null) || { echo "멈춤: 예전 수집기를 찾지 못함"; exit 1; }
old() { docker run --rm -i --network none --volumes-from "$OLD:ro" -w /app/collector "$old_image" python -; }
old >"$secret" <<'PY' || { echo "멈춤: LS 키를 읽지 못함"; exit 1; }
from tick_collector.config import load_settings
keys = load_settings().keys
print("LS_KEYS=" + ",".join(key.owner for key in keys))
for key in keys:
    print(f"{key.owner}_LS_app_key={key.app_key}\n{key.owner}_LS_app_secret={key.app_secret}")
PY
old >"$plan" <<'PY' || { echo "멈춤: 종목 배정을 읽지 못함"; exit 1; }
import json
from tick_collector.config import load_settings
saved = json.loads(load_settings().allocation_file.read_text(encoding="utf-8"))
print(json.dumps({key_id.removesuffix("_LS"): codes for key_id, codes in saved["keys"].items()}))
PY
CLICKHOUSE_USER=$(docker exec stock-clickhouse printenv CLICKHOUSE_USER)
CLICKHOUSE_PASSWORD=$(docker exec stock-clickhouse printenv CLICKHOUSE_PASSWORD)
export CLICKHOUSE_USER CLICKHOUSE_PASSWORD
options=(--network "$net" -v stock-studio:/var/lib/stock-studio -e CLICKHOUSE_USER -e CLICKHOUSE_PASSWORD -e CLICKHOUSE_HOST=stock-clickhouse
  -e CLICKHOUSE_PORT=8123 -e CLICKHOUSE_DB=stock -e MARKET_SOURCE=live -e REDIS_URL=redis://stock-redis:6379/0 -e TZ=Asia/Seoul
  -e MARKET_TRADE_STORE=$STORE -e MARKET_FILL=$FILL -e MARKET_QUEUE_MAX_ENTRIES=8000000)
keys=(--env-file "$secret" -e "LS_REST_URL=$LS_REST_URL" -e "LS_WS_URL=$LS_WS_URL" -e MARKET_ALLOCATION_FILE=/var/lib/stock-studio/allocation.json)

echo "3) 새 코드로 읽어 보기"
docker run --rm -i "${options[@]}" stock-backend sh -c 'cat > /var/lib/stock-studio/allocation.json' <"$plan" || { echo "멈춤: 배정을 적지 못함"; exit 1; }
docker run --rm -i "${options[@]}" "${keys[@]}" stock-backend python - <"$HERE/deploy/collector_check.py" || { echo "멈춤: 확인에서 문제가 나왔어요. 바꾼 것은 없어요."; exit 1; }
if [ "$mode" = check ]; then echo "=== 확인 끝. 바꾼 것은 없어요."; exit; fi

echo "4) 수집기 바꾸기 (길면 $((WAIT / 60))분)"
docker stop -t 60 $OLD stock-collector stock-db-writer >/dev/null 2>&1
docker rm -f stock-collector stock-db-writer >/dev/null 2>&1
if running $OLD; then echo "멈춤: 예전 수집기가 꺼지지 않아요. 그대로 둬요."; exit 1; fi
start() { # 이름 명령...
  local name=$1; shift
  docker run -d --name "$name" --restart unless-stopped --stop-timeout 60 --memory 2g --log-opt max-size=20m --log-opt max-file=5 "$@" >/dev/null
}
ok=
if start stock-collector "${options[@]}" "${keys[@]}" stock-backend python -m market_data.collector; then
  [ $STORE = collector ] || start stock-db-writer "${options[@]}" stock-backend python -m market_data.db_writer
  for _ in $(seq 1 $((WAIT / 5))); do
    sleep 5
    last=$(docker logs stock-collector 2>&1 | grep 'last minute' | tail -1)
    # 연결이 모두 붙고, 등록(초당 40건)을 다 보낼 때까지 세 번째 기록을 기다린다
    [ "$(docker logs stock-collector 2>&1 | grep -c 'last minute')" -ge 3 ] && [[ $last =~ ([0-9]+)/([0-9]+)\ sessions ]] && [ "${BASH_REMATCH[1]}" = "${BASH_REMATCH[2]}" ] && { ok=1; break; }
  done
fi
logs=$(docker logs stock-collector 2>&1)
refused=$(grep -cE 'was refused with|ALERT|cannot read a message' <<<"$logs")
[ "$refused" -eq 0 ] || ok=
[ $STORE = collector ] || running stock-db-writer || ok=
[ "$(docker container inspect -f '{{.RestartCount}}' stock-collector 2>/dev/null)" = 0 ] || ok=
echo
echo "=== 결과 ==="
TZ=Asia/Seoul date "+%m-%d %H:%M"
echo "등록 거절과 경고: ${refused}줄 (0줄이면 정상)"
if [ -n "$ok" ]; then
  echo "새 수집기로 바꿨어요. (빠진 체결 채우기 $FILL, 저장 $STORE)"
  look
else
  echo "새 수집기가 제대로 켜지지 않아 되돌려요."
  tail -15 <<<"$logs"
  undo
fi
echo "=== 끝"
[ -n "$ok" ]
