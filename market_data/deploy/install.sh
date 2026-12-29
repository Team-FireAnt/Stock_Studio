#!/bin/sh
# 시세 서버를 설치하거나 새 코드로 바꾼다. 서버(stock-main) 안에서 돌린다. 쓰는 법은 ../README.md에 있다.
#   sudo sh install.sh          설치하거나 바꾸기. 실패하면 전의 서버로 되돌린다
#   sudo sh install.sh undo     마지막으로 바꾸기 전으로 되돌리기
# 수집기, 그래프 서버, 데이터베이스의 자료와 열쇠(.env)는 건드리지 않는다.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
CODE=$(dirname "$HERE")
VM_CODE=$(dirname "$CODE")/alchemy/vm
DIR=/opt/stock-team/replay
BEFORE=/opt/stock-team/replay-before
LOG=$(mktemp -d)
stop() { echo "$1"; exit 1; }
UNCHANGED="지금 켜져 있는 서버는 그대로예요."

wait_until_open() {
  i=0
  until curl -fsS -o /dev/null http://127.0.0.1:8100/ 2>/dev/null; do
    i=$((i + 1)); [ $i -le 30 ] || return 1; sleep 1
  done
}
restore() {
  # 새로 생긴 파일이 남지 않게 폴더를 통째로 바꾼다
  rm -rf "$DIR.failed"
  mv "$DIR" "$DIR.failed"
  cp -a "$BEFORE" "$DIR"
  docker tag stock-replay:before stock-replay
}
start() { (cd "$DIR" && docker compose up -d --no-build) > "$LOG/up" 2>&1 && wait_until_open; }

[ "$(id -u)" = 0 ] || stop "sudo를 붙여서 돌려 주세요. $UNCHANGED"
NOW=$(TZ=KST-9 date +%u%H%M)
if [ "${NOW%????}" -le 5 ] && [ "${NOW#?}" -ge 0800 ] && [ "${NOW#?}" -lt 2000 ]; then
  stop "장이 열려 있어요(평일 08:00~20:00). 수집기가 느려질 수 있으니 20시 뒤에 다시 돌려 주세요. $UNCHANGED"
fi

if [ "${1:-}" = undo ]; then
  [ -d "$BEFORE" ] || stop "되돌릴 것이 없어요. $UNCHANGED"
  restore
  start || { cat "$LOG/up"; stop "되돌렸지만 켜지지 않았어요. sudo docker logs --tail 30 stock-replay 로 이유를 보세요."; }
  rm -rf "$BEFORE"
  echo "바꾸기 전의 서버로 되돌렸어요. 되돌리기 전 코드는 $DIR.failed 에 있어요."
  exit
fi
[ -z "${1:-}" ] || stop "모르는 명령이에요: $1. $UNCHANGED"

for name in stock-clickhouse graph-server; do
  [ "$(docker inspect -f '{{.State.Running}}' $name 2>/dev/null)" = true ] || stop "$name 이 꺼져 있어요. $UNCHANGED"
done
FREE=$(df -Pm "$(docker info -f '{{.DockerRootDir}}')" | awk 'NR==2 {print $4}')
[ "$FREE" -ge 5000 ] || stop "디스크가 ${FREE}MB만 남았어요. 5,000MB는 있어야 해요. $UNCHANGED"
others() { docker ps --format '{{.ID}} {{.Names}}' | grep -v ' stock-replay$' | sort; }
OTHERS=$(others)
FIRST=yes; [ ! -f "$DIR/.env" ] || FIRST=

echo "=== 1. 이미지 만들기 (처음에는 몇 분 걸려요) ==="
# CPU가 2개뿐이라 VM은 수집기에 양보하면서 만든다
if [ -f "$VM_CODE/Dockerfile" ]; then
  cp -a "$VM_CODE" "$LOG/vm-code"
  sed -i 's/^RUN cargo build \(.*\)$/RUN nice -n 19 cargo build \1 --jobs 1/' "$LOG/vm-code/Dockerfile"
  docker build -t alchemy-vm "$LOG/vm-code" > "$LOG/vm" 2>&1 || { tail -n 20 "$LOG/vm"; stop "VM을 만들지 못했어요. $UNCHANGED"; }
elif docker image inspect alchemy-vm >/dev/null 2>&1; then
  echo "  이 코드에 alchemy/vm이 없어서 서버에 있던 VM을 그대로 써요."
else
  stop "VM이 없어요. alchemy/vm이 함께 있는 브랜치의 코드를 받아 주세요. $UNCHANGED"
fi
docker build -t stock-replay:new "$CODE" > "$LOG/server" 2>&1 || { tail -n 20 "$LOG/server"; stop "시세 서버를 만들지 못했어요. $UNCHANGED"; }

echo "=== 2. 파일 넣기 ==="
if [ -z "$FIRST" ]; then
  rm -rf "$BEFORE"
  cp -a "$DIR" "$BEFORE"
  docker tag "$(docker inspect -f '{{.Image}}' stock-replay)" stock-replay:before
else
  mkdir -p "$DIR"
fi
find "$CODE" -maxdepth 1 -type f ! -name 'test_*' ! -name '*.md' ! -name '.env*' -exec install -m 644 -t "$DIR" {} +
if [ -n "$FIRST" ]; then
  random() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
  NET=$(docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' stock-clickhouse | cut -d' ' -f1)
  PASSWORD=$(random)
  (umask 077; printf '%s\n' "REPLAY_KEY=$(random)" "CLICKHOUSE_USER=replay" "CLICKHOUSE_PASSWORD=$PASSWORD" \
    "COLLECTOR_NETWORK=$NET" "REPLAY_BIND=127.0.0.1" > "$DIR/.env")
  # 시세를 읽기만 하는 계정. 메모리와 CPU를 제한해 수집기의 저장이 밀리지 않게 한다
  printf '%s\n' \
    "CREATE USER IF NOT EXISTS replay IDENTIFIED WITH sha256_password BY '$PASSWORD';" \
    "ALTER USER replay IDENTIFIED WITH sha256_password BY '$PASSWORD' SETTINGS max_memory_usage = 2000000000, max_threads = 2;" \
    "GRANT SELECT ON stock.* TO replay;" |
    docker exec -i stock-clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery' ||
    { rm -f "$DIR/.env"; stop "데이터베이스 계정을 만들지 못했어요."; }
fi

echo "=== 3. 켜기 ==="
docker tag stock-replay:new stock-replay
if ! start; then
  tail -n 5 "$LOG/up"; docker logs --tail 30 stock-replay 2>&1 || true
  [ -z "$FIRST" ] || stop "켜지지 않았어요. 위 기록을 보세요."
  restore
  start || stop "새 서버도 전의 서버도 켜지지 않았어요. 위 기록을 보세요."
  rm -rf "$BEFORE"
  stop "새 서버가 켜지지 않아서 전의 서버로 되돌렸어요. 위 기록을 보세요."
fi
[ "$OTHERS" = "$(others)" ] && echo "  맞음  다른 프로그램은 그대로예요" || echo "  다름  다른 프로그램 목록이 바뀌었어요. sudo docker ps -a 로 확인해 주세요"

exec sh "$HERE/check.sh"
