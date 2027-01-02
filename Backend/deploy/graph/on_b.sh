#!/bin/bash
# 서버 B에서 돌린다. 그래프 DB(stock-kg-postgres)를 서버 A에만 연다. 그래프 DB와 그래프 서버는 다시 켜지 않는다.
#   on_b.sh 서버A의-내부-주소     열기
#   on_b.sh close                 닫기
# 서버 A가 쓰는 계정은 `원본`의 공시, 기사, 본문, 테마만 읽고 넣을 수 있다. AWS 보안 그룹에서도 서버 A에만 5432를 열어야 한다.
set -eu
FILE=${FILE:-/opt/stock-team/graph-writer.env}
DB=${DB:-stock-kg-postgres}
NAME=stock-graph-door
if [ "${1:-}" = close ]; then docker rm -f $NAME >/dev/null 2>&1 || true; echo "닫았어요."; exit; fi
A=${1:-}
[[ $A =~ ^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)[0-9.]+$ ]] || { echo "멈춤: 서버 A의 내부 주소(10., 172.16~31., 192.168.로 시작)를 적어 주세요."; exit 1; }
B=${B:-$(ip -4 route get "$A" | sed -n 's/.* src \([0-9.]*\).*/\1/p')}
[ -n "$B" ] || { echo "멈춤: 이 서버의 내부 주소를 찾지 못함"; exit 1; }
psql() { docker exec -i $DB sh -c 'exec psql -X -q -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" "$@"' _ "$@"; }
database=
for name in $(psql -d postgres -Atc "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname NOT LIKE '%\_test'" </dev/null); do
  [ "$(psql -d "$name" -Atc "SELECT to_regclass('원본.disclosures') IS NOT NULL" </dev/null)" = t ] && database="$database $name"
done
set -- $database
[ $# -eq 1 ] || { echo "멈춤: 원본.disclosures가 있는 데이터베이스가 $#개예요($database). 그래프 담당과 확인해 주세요."; exit 1; }
database=$1

if [ ! -s "$FILE" ]; then (umask 077 && echo "PGPASSWORD=$(head -c 18 /dev/urandom | od -An -tx1 | tr -d ' \n')" > "$FILE"); fi
password=$(sed -n 's/^PGPASSWORD=//p' "$FILE")
psql -d "$database" <<SQL
DO \$\$ BEGIN CREATE ROLE graph_writer LOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END \$\$;
ALTER ROLE graph_writer PASSWORD '$password' CONNECTION LIMIT 10;
GRANT USAGE ON SCHEMA 원본 TO graph_writer;
GRANT SELECT, INSERT ON 원본.disclosures, 원본.articles, 원본.article_bodies, 원본.theme_members TO graph_writer;
GRANT UPDATE (fields) ON 원본.disclosures TO graph_writer;
SQL

port=$(docker port $DB 5432/tcp | head -1 | sed 's/.*://')
[ -n "$port" ] || { echo "멈춤: $DB 가 이 서버에 포트를 열어 두지 않았어요. 그래프 담당과 확인해 주세요."; exit 1; }
docker rm -f $NAME >/dev/null 2>&1 || true
# 서버의 네트워크를 그대로 써야 누가 붙었는지 주소가 바뀌지 않고 보인다
docker run -d --name $NAME --network host --restart unless-stopped --memory 64m --log-opt max-size=5m --log-opt max-file=2 \
  -e A="$A" -e B="$B" -e PORT="$port" -e LISTEN="${LISTEN:-5432}" nginx:1.28-alpine sh -c 'cat > /etc/nginx/nginx.conf <<CONF
events { worker_connections 256; }
stream {
  allow $A; deny all;
  proxy_timeout 1h; proxy_socket_keepalive on;
  server { listen $B:$LISTEN; proxy_pass 127.0.0.1:$PORT; }
}
CONF
exec nginx -g "daemon off;"' >/dev/null
sleep 2
echo "=== 결과 ==="
docker ps -a --filter name=$NAME --format '{{.Names}} | {{.Status}}'
if docker logs --tail 5 $NAME 2>&1 | grep -i emerg; then echo "멈춤: 열지 못함"; exit 1; fi
echo "서버 B의 내부 주소: $B, 데이터베이스: $database"
psql -d "$database" -Atc "SELECT '지금 든 공시 ' || source || ' ' || count(*) FROM 원본.disclosures GROUP BY source UNION ALL SELECT '지금 든 기사 ' || source || ' ' || count(*) FROM 원본.articles GROUP BY source" </dev/null
echo "비밀번호 보기: sudo cat $FILE (서버 A의 창에만 붙인다. 채팅에 올리지 않는다)"
echo "=== 끝"
