#!/bin/bash
# 지금 서버에서 도는 예전 수집기가 체결을 Redis 큐에도 보내게 하고 다시 켠다. 문제가 있으면 이전 코드로 되돌린다.
#   apply.sh          넣기
#   apply.sh undo     되돌리기
ROOT=${ROOT:-/opt/stock-team/collector}
WAIT=${WAIT:-200}
HERE=$(cd "$(dirname "$0")" && pwd)
LAST=backup-queue
set -o pipefail
export TZ=Asia/Seoul
cd "$ROOT" || exit 1
dc() { docker compose --env-file ../.env --progress quiet "$@"; }
py() { dc run --rm --no-deps -T -v "$HERE:/tmp/bridge:ro" tick python "$@" </dev/null; }

day=$(date +%u) now=$(date +%H%M)
case $(date +%m%d) in 1231|0101) day=7 ;; esac # 장이 쉬는 날
if [ "$day" -le 5 ] && [ "$now" -ge 0700 ] && [ "$now" -lt 2015 ]; then
  echo "장이 열리는 날 07:00~20:15에는 수집기를 다시 켜지 않아요. 바꾼 것은 없어요."; exit 1
fi

undo() {
  py /tmp/bridge/patch.py /app/collector "/app/collector/$LAST" restore || { echo "되돌리지 못했어요. 이 화면을 보내 주세요."; return 1; }
  mv "$LAST" "$LAST-undone-$(date +%m%d-%H%M%S)"
  dc restart tick && echo "이전 코드로 수집기를 다시 켰어요."
}
if [ "$1" = undo ]; then
  [ -d "$LAST" ] || { echo "되돌릴 것이 없어요."; exit 1; }
  undo; exit
fi
if [ -d "$LAST" ]; then echo "이미 넣은 코드예요. 바꾼 것은 없어요."; exit 1; fi

echo "1) 코드 바꾸기"
py /tmp/bridge/patch.py /app/collector "/app/collector/$LAST" apply || exit 1
echo "2) 코드와 큐 확인"
if ! py -c "import tick_collector.__main__" || ! py -m tick_collector.queue_out; then
  echo "수집기를 다시 켜기 전에 문제가 보여 되돌려요."
  undo; exit 1
fi
echo "3) 수집기 다시 켜기 (${WAIT}초쯤 기다려요)"
since=$(date +%Y-%m-%dT%H:%M:%S%:z)
dc restart tick || exit 1
sleep "$WAIT"
logs=$(dc logs --no-log-prefix --since "$since" tick 2>&1)
echo
echo "=== 결과 ==="
date "+%m-%d %H:%M"
docker ps --filter name=stock-tick-collector --format '{{.Names}} {{.Status}}'
echo "등록 요청을 마친 연결: $(grep -c '등록 요청 .*전송 완료' <<<"$logs")개 (27개면 정상)"
echo "등록 거절: $(grep -c '등록 거절 [A-Z0-9_]* .*: \[' <<<"$logs")줄 (0줄이면 정상)"
grep -E ' queue \||작업 .* 예외' <<<"$logs" | head -10
if ! grep -q '전송 완료' <<<"$logs"; then
  echo "수집기가 제대로 켜지지 않았어요. 아래 줄까지 보내 주세요."; tail -15 <<<"$logs"; undo
fi
echo "=== 끝"
