#!/bin/bash
# 서버 A에서 돌린다. DB와 큐를 서버 B에만 연다. 이미 켜져 있는 DB, 큐, 수집기는 건드리지 않는다.
#   open_to_b.sh 서버B의-내부-주소     열기(주소가 바뀌면 다시 돌린다)
#   open_to_b.sh close                 닫기
# 이 컨테이너가 서버 B의 주소만 받는다. AWS 보안 그룹에서도 서버 B에만 8123, 16379를 열어야 한다.
set -eu
FILE=${FILE:-/opt/stock-team/server-b.env}
NAME=stock-door
if [ "${1:-}" = close ]; then docker rm -f $NAME >/dev/null 2>&1 || true; echo "닫았어요."; exit; fi
B=${1:-}
[[ $B =~ ^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)[0-9.]+$ ]] || { echo "멈춤: 서버 B의 내부 주소(10., 172.16~31., 192.168.로 시작)를 적어 주세요."; exit 1; }
A=${A:-$(ip -4 route get "$B" | sed -n 's/.* src \([0-9.]*\).*/\1/p')}
[ -n "$A" ] || { echo "멈춤: 이 서버의 내부 주소를 찾지 못함"; exit 1; }
for port in 8123 16379; do
  (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null || { echo "멈춤: 이 서버의 127.0.0.1:$port 이 답하지 않음"; exit 1; }
done

# 서버 B가 쓰는 읽기 전용 계정. 표준 입력으로 줘서 비밀번호가 명령줄에 남지 않는다
if [ ! -s "$FILE" ]; then (umask 077 && echo "CLICKHOUSE_PASSWORD=$(head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n')" > "$FILE"); fi
password=$(sed -n 's/^CLICKHOUSE_PASSWORD=//p' "$FILE")
docker exec -i stock-clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -n' <<SQL
CREATE USER IF NOT EXISTS server_b IDENTIFIED BY '$password';
ALTER USER server_b IDENTIFIED BY '$password' SETTINGS readonly = 2, max_memory_usage = 3000000000 MAX 3000000000;
GRANT SELECT ON stock.* TO server_b;
GRANT SELECT ON system.parts TO server_b; -- 체결이 며칠부터 있는지 본다
SQL

docker rm -f $NAME >/dev/null 2>&1 || true
# 서버 안에서만 열린 포트로 이어 준다. 서버의 네트워크를 그대로 써야 누가 붙었는지 주소가 바뀌지 않고 보인다
docker run -d --name $NAME --network host --restart unless-stopped --memory 128m --log-opt max-size=5m --log-opt max-file=2 \
  -e A="$A" -e B="$B" nginx:1.28-alpine sh -c 'cat > /etc/nginx/nginx.conf <<CONF
events { worker_connections 1024; }
stream {
  allow $B; deny all;
  proxy_timeout 1h; proxy_socket_keepalive on;
  server { listen $A:8123; proxy_pass 127.0.0.1:8123; }
  server { listen $A:16379; proxy_pass 127.0.0.1:16379; }
}
CONF
exec nginx -g "daemon off;"' >/dev/null
sleep 2
echo "=== 결과 ==="
docker ps -a --filter name=$NAME --format '{{.Names}} | {{.Status}}'
if docker logs --tail 5 $NAME 2>&1 | grep -i emerg; then echo "멈춤: 열지 못함"; exit 1; fi
echo "서버 A의 내부 주소: $A"
echo "비밀번호 보기: sudo cat $FILE (서버 B의 창에만 붙인다. 채팅에 올리지 않는다)"
echo "=== 끝"
