#!/usr/bin/env bash
# Stock Studio 데모를 켠다. 처음 한 번은 준비하느라 몇 분 걸린다.
#
#   ./run.sh          화면을 빌드해서 http://localhost:8100 에 띄운다
#   ./run.sh live     sample_data 에 담긴 날을 장중처럼 다시 볼 때. 시계를 그날 10:42 로 돌려서 봉이 1분에 하나씩 늘어난다.
#                     다른 시각부터 보려면 ./run.sh live 14:15. 그 시각보다 뒤에 돌린 백테스트와 실행 기록은 지운다
#   ./run.sh dev      화면 코드를 고치면서 볼 때. http://localhost:5180
#
# demo/.env 에 CLICKHOUSE_HOST 가 있으면 수집기의 DB 를 읽고, 없으면 sample_data 폴더의 1분봉 파일을 읽는다.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\033[1m▸ %s\033[0m\n' "$*"; }
fail() { printf '\033[31m✕ %s\033[0m\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || fail "$2"; }
# server 폴더에서 파이썬을 돌리고 끝나기를 기다린다. 파이썬이 Ctrl+C 를 받으면 고장 난 것처럼 보이는 글을 길게 찍으므로 뒤에서 돌린다
py() { (cd server && exec "$python" "$@") & wait $!; }
# .env 의 값. 서버와 다르게 읽는 일이 없도록 서버의 설정 코드에 묻는다. $1 은 app.config.Settings 의 이름이다
setting() { py -c 'import sys; from app import config; print(getattr(config.load(), sys.argv[1]))' "$1"; }
taken() { (: <"/dev/tcp/localhost/$1") 2>/dev/null; }
running() { kill -0 "$1" 2>/dev/null; }

mode=${1:-start}
case $mode in start | live | dev) ;; *) fail "모르는 명령입니다: $mode (start, live, dev 가운데 하나)" ;; esac

need python3 "Python 3.12 이상이 필요합니다: https://www.python.org/downloads/"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' ||
  fail "Python 3.12 이상이 필요합니다. 지금은 $(python3 -V 2>&1) 입니다. 새로 설치한 뒤 다시 켜 주세요: https://www.python.org/downloads/"
need node "Node.js 22.22 이상이 필요합니다: https://nodejs.org"
node=$(node -v)
python3 -c 'import sys; sys.exit([int(n) for n in sys.argv[1][1:].split(".")[:2]] < [22, 22])' "$node" ||
  fail "Node.js 22.22 이상이 필요합니다. 지금은 $node 입니다. 새로 설치한 뒤 다시 켜 주세요: https://nodejs.org"
need npm "npm 이 필요합니다. Node.js 를 설치하면 함께 들어옵니다: https://nodejs.org"
need curl "curl 이 필요합니다. 설치한 뒤 다시 켜 주세요."

# 이 폴더의 데모는 하나만 켠다. 둘이 함께 설치하고 빌드하면 서로를 망친다. 켠 프로그램이 모두 꺼지면 저절로 풀린다
mkdir -p data
exec 9>data/run.lock
python3 -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2>/dev/null ||
  fail "다른 창에서 이미 켰습니다. 그 창에 '켜졌습니다'가 나오면 바로 쓸 수 있습니다. 다시 켜려면 그 창에서 Ctrl+C 로 먼저 꺼 주세요."

finish() { # 뒤에서 도는 것을 모두 끈다. 10초 안에 꺼지지 않으면 억지로 끈다
  trap - EXIT
  trap '' INT TERM HUP # 끄는 동안 Ctrl+C 를 또 눌러도 남는 프로그램이 없게 한다
  local signal left
  for signal in TERM KILL; do
    left=$(jobs -pr)
    [ -n "$left" ] || return 0
    kill -$signal $left || true
    for _ in {1..100}; do [ -n "$(jobs -pr)" ] || return 0; sleep 0.1; done
  done
}
trap 'finish 2>/dev/null' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

# 설치: 목록 파일이 바뀌었을 때만 다시 한다
python=$PWD/.venv/bin/python
"$python" -c '' 2>/dev/null || rm -rf .venv # 파이썬을 새로 깔면 옛 파이썬을 가리키던 .venv 는 움직이지 않는다
if ! cmp -s server/requirements.txt .venv/installed.txt; then
  say "파이썬 패키지를 설치합니다"
  python3 -m venv .venv && "$python" -m pip install -q --disable-pip-version-check -r server/requirements.txt ||
    fail "파이썬 패키지를 설치하지 못했습니다. 인터넷 연결과 위의 오류를 확인해 주세요."
  cp server/requirements.txt .venv/installed.txt
fi
port=$(setting port) || fail ".env 를 읽지 못했습니다. 위의 오류를 보고 고쳐 주세요."
sample=$([ "$(setting mode)" = sample ] && echo yes || echo no)
[ "$mode" != live ] || [ "$sample" = yes ] || fail "live 는 sample_data 의 시세로만 켤 수 있습니다. .env 의 CLICKHOUSE_HOST 를 비워 주세요."

if taken "$port"; then
  if curl -fs -m 5 "http://localhost:$port/api/status" 2>/dev/null | grep -q '"mode"'; then
    fail "데모가 이미 켜져 있습니다: http://localhost:$port  다시 켜려면 켜 둔 터미널에서 Ctrl+C 로 먼저 꺼 주세요."
  fi
  fail "$port 포트를 다른 프로그램이 쓰고 있습니다. 그 프로그램을 끄거나 .env 의 PORT 에 다른 번호를 적어 주세요."
fi
if [ "$mode" = dev ] && taken 5180; then
  fail "5180 포트를 다른 프로그램이 쓰고 있습니다. 그 프로그램을 끈 뒤 다시 켜 주세요."
fi
if [ "$mode" = live ]; then
  opening=$(py -m app.live_clock ${2:+"$2"}) || exit # 시계가 가리킬 시각(epoch 초)과 그것을 읽기 좋게 적은 말
  export DEMO_DATA_DIR=$PWD/data/live # 평소에 쓰는 모의 계좌는 건드리지 않는다
fi
py -m app.main check || exit # 시세를 읽을 수 있는지. 까닭은 서버가 적는다

if ! cmp -s web/package-lock.json web/node_modules/.installed-lock; then
  say "화면 패키지를 설치합니다"
  (cd web && npm ci --no-fund --no-audit --loglevel=error) ||
    fail "화면 패키지를 설치하지 못했습니다. 인터넷 연결과 위의 오류를 확인해 주세요."
  cp web/package-lock.json web/node_modules/.installed-lock
fi

if [ "$mode" = live ]; then
  say "시계를 되돌려 켭니다. 전략과 커뮤니티 글은 남습니다"
  say "모의 계좌와 알림은 새로 시작하고, 되돌린 시각보다 뒤에 돌린 백테스트와 실행 기록은 지웁니다"
  say "거래 헌법에서 다음 거래일을 기다리던 값은 지금부터 적용합니다"
elif [ "$sample" = yes ]; then
  say "sample_data 의 1분봉 파일을 읽습니다"
else
  say ".env 의 ClickHouse 를 읽습니다(읽기만 합니다)"
fi

url=http://localhost:$port
if [ "$mode" = dev ]; then
  url=http://localhost:5180
  (cd web && exec env PORT="$port" node_modules/.bin/vite) & vite=$!
else
  say "화면을 빌드합니다"
  (cd web && npm run --silent build -- --logLevel warn) || fail "화면을 빌드하지 못했습니다. 위의 오류를 확인해 주세요."
fi

if [ "$mode" = live ]; then export DEMO_CLOCK_SHIFT=$((${opening%% *} - $(date +%s))); fi # 빌드하는 데 얼마나 걸렸든 그 시각부터 보여 준다
(cd server && exec "$python" -m app.main) & server=$!
waited=0
until curl -fs -m 5 -o /dev/null "http://localhost:$port/api/status" && { [ "$mode" != dev ] || taken 5180; }; do
  running "$server" || fail "서버가 켜지지 않았습니다. 위의 오류를 확인해 주세요."
  [ "$mode" != dev ] || running "$vite" || fail "화면을 띄우지 못했습니다. 위의 오류를 확인해 주세요."
  sleep 0.5
  waited=$((waited + 1))
  [ "$waited" != 20 ] || say "시세를 읽고 있습니다. 양이 많으면 1분 넘게 걸리기도 합니다"
done
say "켜졌습니다: $url  (끄려면 Ctrl+C)"
[ "$mode" != live ] || say "화면의 시계는 ${opening#* } 입니다. 봉이 1분에 하나씩 늘어납니다"
wait "$server" || fail "서버가 꺼졌습니다. 위의 오류를 확인해 주세요."
