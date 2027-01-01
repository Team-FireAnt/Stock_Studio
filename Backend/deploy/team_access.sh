#!/bin/bash
# 팀원이 통로로 DB와 큐를 읽을 때 쓰는 계정 team을 만든다. 읽기만 되고, 쓰거나 지울 수 없다.
# 비밀번호는 처음 한 번 만들어 이 서버의 team.env에만 둔다. Redis를 다시 켜면 계정이 없어지니 그때 다시 돌린다.
set -eu
FILE=${FILE:-/opt/stock-team/team.env}
if [ ! -s "$FILE" ]; then (umask 077 && echo "TEAM_PASSWORD=$(head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n')" > "$FILE"); fi
password=$(sed -n 's/^TEAM_PASSWORD=//p' "$FILE")
[ -n "$password" ] || { echo "멈춤: $FILE에 비밀번호가 없음"; exit 1; }

# 수집기가 쓰는 ClickHouse가 밀리지 않게 한 번에 쓰는 메모리, CPU, 시간을 묶는다. 표준 입력으로 줘서 비밀번호가 명령줄에 남지 않는다.
docker exec -i stock-clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -n' <<SQL
CREATE USER IF NOT EXISTS team IDENTIFIED BY '$password';
ALTER USER team IDENTIFIED BY '$password' SETTINGS readonly = 2, max_threads = 1 MAX 1, max_memory_usage = 1000000000 MAX 1000000000, max_execution_time = 60 MIN 1 MAX 60;
GRANT SELECT ON stock.* TO team;
SQL
docker exec -i stock-redis redis-cli <<REDIS | grep -qx OK
ACL SETUSER team reset on >$password ~ticks:* +xread +xrange +xrevrange +xlen +xinfo +ping +hello +select +client|setinfo +client|setname +client|id
REDIS
echo "=== 계정 확인 ==="
docker exec -i -e P="$password" stock-clickhouse sh -c 'team() { clickhouse-client --user team --password "$P" -d stock -q "$1" 2>&1; }
echo "DB에서 읽은 종목: $(team "SELECT count() FROM stock_info" | head -2)"
team "INSERT INTO stock_info (code) SELECT toString(0)" | grep -q "ACCESS_DENIED\|READONLY" && echo "DB에 쓰기는 막힘"'
docker exec -i -e REDISCLI_AUTH="$password" stock-redis sh -c 'echo "큐에 든 체결: $(redis-cli --user team xlen ticks:trade 2>&1)"; redis-cli --user team del ticks:trade 2>&1 | grep -q NOPERM && echo "큐에 쓰기는 막힘"'
echo "비밀번호 보기: sudo cat $FILE (팀원에게 개인 메시지로만 보낸다)"
