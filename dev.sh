#!/usr/bin/env bash
# 이 컴퓨터에서 Stock Studio를 통째로 켜고 끈다. 지어낸 시험 시세만 쓰고, live 말고는 바깥 서버에 붙지 않는다.
#
#   ./dev.sh setup        처음 한 번. .env, 꾸러미, Alchemy, 저장소를 준비한다
#   ./dev.sh up           모두 켠다. 시계를 시험 날 09:30으로 맞추고 그날의 시세를 처음부터 다시 시작한다
#   ./dev.sh live         화면만 이 컴퓨터에서 켜고 나머지는 모두 서버 것을 쓴다. setup도 Docker도 필요 없다(docs/live-server.md)
#   ./dev.sh down         켠 프로그램을 끈다. 저장소(DB, 큐)까지 끄려면 ./dev.sh down --all
#   ./dev.sh status       무엇이 켜져 있는지
#   ./dev.sh log 이름     그 프로그램의 기록을 이어서 본다. 이름은 status에 나온다
#   ./dev.sh user 메일 별명   메일 확인을 마친 시험용 회원을 만든다. 비밀번호는 물어본다
#   ./dev.sh mail         서버가 보낸 셈 친 마지막 메일을 본다(가입 확인, 비밀번호 바꾸기)
#   ./dev.sh test         모든 폴더의 시험을 돌린다
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN="$ROOT/Backend/var/run"
BACKEND_PYTHON="$ROOT/Backend/.venv/bin/python"
KG_PYTHON="$ROOT/KG/.venv/bin/python"
PROGRAMS="fake_ls db_writer collector minute_store market_server graph_server app_server trader backtest_worker frontend watcher"
REGION=ap-northeast-2

say() { printf '%s\n' "$*"; }
fail() { printf '%s\n' "$*" >&2; exit 1; }
compose() { docker compose --env-file "$ROOT/.env" -f "$ROOT/DB/docker-compose.yml" "$@"; }

from_env() { sed -n "s/^$1=//p" "$ROOT/.env" | tail -n 1; }

need_setup() {
  [ -f "$ROOT/.env" ] && [ -x "$BACKEND_PYTHON" ] && [ -x "$KG_PYTHON" ] && [ -d "$ROOT/Frontend/node_modules" ] \
    && [ -x "$ROOT/Alchemy/target/release/alchemy-vm" ] || fail "먼저 ./dev.sh setup을 돌린다."
  # 키 이름이 비어 있으면 수집기만 꺼져서 체결이 오지 않는다. 가짜 LS는 이름만 있으면 받아 준다.
  grep -q '^LS_KEYS=.' "$ROOT/.env" || fail ".env의 LS_KEYS가 비어 있다. LS_KEYS=sample1로 바꾼다."
  # 이 스크립트는 시험 시세만 쓴다. 진짜 LS에 붙는 설정이면 켜지 않는다.
  grep -q '^MARKET_SOURCE=sample$' "$ROOT/.env" || fail ".env의 MARKET_SOURCE가 sample이 아니라서 켜지 않는다."
}

# ---------------------------------------------------------------- 준비

# 있던 .env는 고치지 않는다. 비밀번호는 이 컴퓨터에서 아무렇게나 만든다.
write_env() {
  [ ! -e "$ROOT/.env" ] || { say ".env가 이미 있어 그대로 쓴다."; return; }
  (umask 077 && "$1" - > "$ROOT/.env") <<'PYTHON'
import secrets

clickhouse, postgres = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
database = f"postgresql://stockstudio:{postgres}@127.0.0.1:15432"
print(f"""# 이 컴퓨터에서만 쓰는 시험용 값. 저장소에 올리지 않는다.
REDIS_URL=redis://127.0.0.1:16379/0
CLICKHOUSE_HOST=127.0.0.1
CLICKHOUSE_PORT=18123
CLICKHOUSE_USER=stockstudio
CLICKHOUSE_PASSWORD={clickhouse}
CLICKHOUSE_DB=market
POSTGRES_USER=stockstudio
POSTGRES_PASSWORD={postgres}
APP_DATABASE_URL={database}/stockstudio_app
KG_DATABASE_URL={database}/stockstudio_kg
MARKET_SERVER_URL=http://127.0.0.1:18100
APP_SERVER_URL=http://127.0.0.1:18200
GRAPH_SERVER_URL=http://127.0.0.1:18300
GRAPH_VM_ADDRESS=127.0.0.1:18301
MARKET_SOURCE=sample
LS_REST_URL=http://127.0.0.1:18090
LS_WS_URL=ws://127.0.0.1:18090/websocket
LS_KEYS=sample1
SESSION_SECRET={secrets.token_urlsafe(48)}
BROKER_KEY_SECRET={secrets.token_urlsafe(48)}
PUBLIC_URL=http://localhost:5273
MAIL_MODE=outbox
SMTP_URL=
MAIL_FROM=
ALERT_MODE=outbox
ALERT_TOPIC_ARN=
ANTHROPIC_API_KEY=
KG_COLLECTORS=
CLOCK_OFFSET_SECONDS=0""")
PYTHON
  say ".env를 만들었다."
}

setup() {
  local python
  python="${PYTHON:-$(command -v python3.14 || command -v python3 || true)}"
  [ -n "$python" ] && "$python" -c 'import sys; sys.exit(sys.version_info < (3, 14))' || fail "파이썬 3.14 이상이 필요하다."
  docker info >/dev/null 2>&1 || fail "Docker를 켠다. WSL이면 Docker Desktop의 Settings > Resources > WSL integration에서 쓰는 배포판도 켠다."
  command -v npm >/dev/null || fail "Node.js 22 이상이 필요하다."
  write_env "$python"

  local folder
  for folder in Backend KG; do
    say "${folder}의 파이썬 꾸러미를 준비한다."
    [ -x "$ROOT/$folder/.venv/bin/python" ] || "$python" -m venv "$ROOT/$folder/.venv"
    # 이 폴더에서 바로 돌리므로 setuptools가 늘 내는 경고는 볼 것이 없다.
    (cd "$ROOT/$folder" && PYTHONWARNINGS=ignore .venv/bin/python -m pip install --quiet --disable-pip-version-check -e '.[dev]')
  done
  say "Frontend의 꾸러미를 준비한다."
  (cd "$ROOT/Frontend" && npm ci --no-fund --no-audit --loglevel=error)

  if command -v cargo >/dev/null; then
    say "Alchemy를 만든다."
    "$ROOT/Alchemy/build.sh"
  elif [ -x "$ROOT/Alchemy/target/release/alchemy-vm" ]; then
    say "Rust가 없어 전에 만든 Alchemy를 그대로 쓴다."
  else
    fail "Alchemy를 만들려면 Rust가 필요하다. rustup으로 설치하고 rustup target add wasm32-unknown-unknown을 돌린 뒤 다시 한다."
  fi
  compose up -d --wait
  say "준비가 끝났다. ./dev.sh up으로 켠다."
}

# ---------------------------------------------------------------- 켜고 끄기

# 번호는 다른 프로그램이 다시 쓸 수 있으므로, 돌고 있는 것이 정말 우리가 켠 것인지 명령까지 본다.
is_running() {
  local file="$RUN/$1.pid" pid mark
  [ -f "$file" ] || return 1
  { read -r pid; read -r mark; } < "$file"
  ps -p "$pid" -o command= 2>/dev/null | grep -qF -- "$mark"
}

start() { # 이름 폴더 알아볼-글자 명령...
  local name="$1" folder="$2" mark="$3"
  shift 3
  if is_running "$name"; then return; fi
  (
    cd "$ROOT/$folder"
    nohup "$@" > "$RUN/$name.log" 2>&1 < /dev/null &
    printf '%s\n%s\n' "$!" "$mark" > "$RUN/$name.pid"
  )
}

python_program() { start "$1" "$2" "$4" "$3" -m "$4"; }

# 다른 프로그램이 같은 포트를 쓰고 있으면, 켜졌는지 물었을 때 그 프로그램이 답해서 켜진 것으로 잘못 안다.
need_free_ports() {
  "$BACKEND_PYTHON" - <<'PYTHON' || fail "그 프로그램을 끄고 다시 한다."
import socket
import sys

PORTS = {18090: "fake_ls", 18100: "market_server", 18200: "app_server", 18300: "graph_server", 18301: "graph_server", 5273: "frontend"}


def is_used(port: int) -> bool:
    try:
        socket.create_connection(("localhost", port), 0.5).close()
    except OSError:
        return False
    return True


busy = [f"{port}({name})" for port, name in PORTS.items() if is_used(port)]
if busy:
    print(f"다른 프로그램이 쓰고 있는 포트: {', '.join(busy)}", file=sys.stderr)
    sys.exit(1)
PYTHON
}

wait_for() { # 이름 주소
  local count
  for count in $(seq 1 120); do
    curl -fsS -o /dev/null --max-time 2 "$2" 2>/dev/null && return
    is_running "$1" || { tail -n 20 "$RUN/$1.log" >&2; fail "$1이 켜지지 않았다. 기록: Backend/var/run/$1.log"; }
    sleep 0.5
  done
  fail "$1이 1분이 지나도 답하지 않는다. 기록: Backend/var/run/$1.log"
}

up() {
  need_setup
  mkdir -p "$RUN"
  local name
  for name in $PROGRAMS; do
    if is_running "$name"; then fail "이미 켜져 있다. 처음부터 다시 시작하려면 ./dev.sh down을 먼저 한다."; fi
  done
  need_free_ports
  say "저장소를 켠다."
  compose up -d --wait > "$RUN/compose.log" 2>&1 || { tail -n 20 "$RUN/compose.log" >&2; fail "저장소를 켜지 못했다. Docker가 켜져 있는지 본다."; }

  cd "$ROOT/Backend"
  CLOCK_OFFSET_SECONDS="$("$BACKEND_PYTHON" -c 'import time; from market_data.sample_market import SampleMarket; print(round(SampleMarket().live_starts_at - time.time()))')"
  export CLOCK_OFFSET_SECONDS
  printf '%s\n' "$CLOCK_OFFSET_SECONDS" > "$RUN/clock_offset"
  say "시험 시세를 넣는다. 처음에는 1분쯤 걸린다."
  "$BACKEND_PYTHON" -m market_data.load_sample > "$RUN/load_sample.log" 2>&1 || { tail -n 20 "$RUN/load_sample.log" >&2; fail "시험 시세를 넣지 못했다."; }
  "$BACKEND_PYTHON" -m market_data.load_sample --today >> "$RUN/load_sample.log" 2>&1 || { tail -n 20 "$RUN/load_sample.log" >&2; fail "시험 날의 시세를 넣지 못했다."; }
  say "관계를 만든다."
  (cd "$ROOT/KG" && "$KG_PYTHON" -m knowledge_graph.load_sample) > "$RUN/load_graph.log" 2>&1 || { tail -n 20 "$RUN/load_graph.log" >&2; fail "관계를 만들지 못했다."; }

  # 시계가 09:30으로 돌아갔으니, 앞서 켰을 때 그 뒤에 낸 주문과 켠 전략도 되돌린다. 남기면 그 시각이 다시 올 때까지 전략이 멈춰 있다.
  "$BACKEND_PYTHON" -m app.restart_day || fail "앞서 켰을 때의 주문과 전략을 되돌리지 못했다."

  say "프로그램을 켠다."
  python_program fake_ls Backend "$BACKEND_PYTHON" market_data.fake_ls
  python_program db_writer Backend "$BACKEND_PYTHON" market_data.db_writer
  python_program collector Backend "$BACKEND_PYTHON" market_data.collector
  python_program minute_store Backend "$BACKEND_PYTHON" market_data.minute_store
  python_program graph_server KG "$KG_PYTHON" knowledge_graph.graph_server
  python_program market_server Backend "$BACKEND_PYTHON" market_data.server
  python_program app_server Backend "$BACKEND_PYTHON" app.server
  wait_for market_server http://127.0.0.1:18100/api/market/state
  wait_for graph_server http://127.0.0.1:18300/health
  wait_for app_server http://127.0.0.1:18200/api/me
  python_program trader Backend "$BACKEND_PYTHON" app.trader
  python_program backtest_worker Backend "$BACKEND_PYTHON" app.backtest_worker
  start frontend Frontend vite.js node node_modules/vite/bin/vite.js
  wait_for frontend http://localhost:5273/
  python_program watcher Backend "$BACKEND_PYTHON" market_data.watcher
  sleep 1
  status
  say ""
  say "화면: http://localhost:5273   (지어낸 시험 시세다)"
}

# ---------------------------------------------------------------- 서버에 붙기

is_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

kill_tree() { # aws가 켠 플러그인은 aws만 끄면 남아서 포트를 쥐고 있다
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
  kill "$1" 2>/dev/null || true
}

# 통로는 20분쯤 쓰지 않으면 AWS가 닫는다. 닫히면 다시 연다.
tunnel() {
  local pid="" began
  trap '[ -z "$pid" ] || kill_tree "$pid"; exit 0' TERM INT
  while :; do
    began=$SECONDS
    aws ssm start-session --region "$REGION" --target "$LIVE_SERVER_ID" --document-name AWS-StartPortForwardingSession \
      --parameters "portNumber=8080,localPortNumber=28080" &
    pid=$!
    wait "$pid" || true
    # 열자마자 닫혔으면 권한이나 로그인 문제다. 쉬었다가 다시 연다
    if [ $((SECONDS - began)) -gt 60 ]; then sleep 1 & else sleep 10 & fi
    pid=$!
    wait "$pid" || true
  done
}

open_tunnel() {
  local saved="$ROOT/.env.live" count
  command -v aws >/dev/null || fail "AWS CLI(2.32.0 이상)를 먼저 깐다(docs/live-server.md)."
  command -v session-manager-plugin >/dev/null || fail "Session Manager 플러그인을 먼저 깐다(docs/live-server.md)."
  LIVE_SERVER_ID="$(sed -n 's/^LIVE_SERVER_ID=//p' "$saved" 2>/dev/null || true)"
  if [ -z "$LIVE_SERVER_ID" ]; then
    [ -t 0 ] || fail ".env.live에 LIVE_SERVER_ID=서버ID를 적는다."
    read -r -p "stock-app의 서버ID(i-로 시작, 지현에게 받는다): " LIVE_SERVER_ID
    LIVE_SERVER_ID="$(printf '%s' "$LIVE_SERVER_ID" | tr -d '[:space:]')"
  fi
  case "$LIVE_SERVER_ID" in i-*) ;; *) fail "서버ID는 i-로 시작한다. .env.live를 본다." ;; esac
  export LIVE_SERVER_ID
  if ! aws sts get-caller-identity --region "$REGION" >/dev/null 2>&1; then
    say "AWS에 로그인한다. 브라우저가 열리지 않으면 아래에 나오는 주소를 직접 연다."
    aws login --region "$REGION" || fail "AWS에 로그인하지 못했다. 400 오류면 예나에게 SignInLocalDevelopmentAccess 권한을 부탁한다."
  fi
  say "서버와 통로를 연다."
  start tunnel . "dev.sh tunnel" bash "$ROOT/dev.sh" tunnel
  for count in $(seq 1 60); do
    if is_open 28080; then
      printf 'LIVE_SERVER_ID=%s\n' "$LIVE_SERVER_ID" > "$saved"
      return 0
    fi
    if grep -qi 'error' "$RUN/tunnel.log"; then break; fi
    sleep 0.5
  done
  tail -n 5 "$RUN/tunnel.log" >&2
  stop_one tunnel
  fail "통로를 열지 못했다. AccessDenied면 예나에게 통로 권한을 부탁하고, TargetNotConnected면 서버ID를 본다."
}

# 이 컴퓨터에서는 화면 코드만 돈다. 시세, 회원, 전략, 백테스트, 모의 주문은 모두 서버가 하고 서버에 남는다.
live() {
  local name state
  command -v npm >/dev/null || fail "Node.js 22 이상이 필요하다."
  mkdir -p "$RUN"
  for name in $PROGRAMS; do
    if is_running "$name"; then fail "이미 켜져 있다. ./dev.sh down을 먼저 한다."; fi
  done
  if is_open 5273; then fail "5273 포트를 쓰는 다른 프로그램을 끄고 다시 한다."; fi
  if [ ! -d "$ROOT/Frontend/node_modules" ]; then
    say "화면의 꾸러미를 준비한다."
    (cd "$ROOT/Frontend" && npm ci --no-fund --no-audit --loglevel=error)
  fi
  # 이미 열어 둔 통로가 있으면 그대로 쓴다
  if ! is_open 28080; then stop_one tunnel; open_tunnel; fi
  export MARKET_SERVER_URL=http://127.0.0.1:28080 APP_SERVER_URL=http://127.0.0.1:28080
  state="$(curl -fsS --max-time 10 "$MARKET_SERVER_URL/api/market/state" 2>/dev/null)" || fail "서버가 답하지 않는다. 기록: ./dev.sh log tunnel"
  case "$state" in *'"source":"live"'*) ;; *) fail "28080 포트에 있는 것이 우리 서버가 아니다. 그 프로그램을 끈다." ;; esac
  start frontend Frontend vite.js node node_modules/vite/bin/vite.js
  wait_for frontend http://localhost:5273/
  say ""
  say "화면: http://localhost:5273   (이 컴퓨터의 화면 코드 + 서버의 시세, 회원, 전략, 백테스트)"
  say "여기서 만든 전략과 주문은 서버에 남는다. 끄는 것은 ./dev.sh down이다."
}

stop_one() {
  local pid count
  is_running "$1" || { rm -f "$RUN/$1.pid"; return 0; }
  read -r pid < "$RUN/$1.pid"
  kill "$pid"
  for count in $(seq 1 75); do is_running "$1" || break; sleep 0.2; done
  if is_running "$1"; then kill -9 "$pid"; say "${1}은 스스로 꺼지지 않아 멈췄다."; fi
  rm -f "$RUN/$1.pid"
}

down() {
  local name
  # 켠 차례의 거꾸로 끈다. 감시부터 꺼야 끄는 것을 멈춘 것으로 알리지 않는다. 먼저 알리고, 15초가 지나도 남아 있으면 멈춘다.
  for name in watcher frontend backtest_worker trader app_server market_server graph_server collector minute_store db_writer fake_ls tunnel; do
    stop_one "$name"
  done
  say "프로그램을 모두 껐다."
  if [ "${1:-}" = "--all" ]; then
    compose stop
    say "저장소를 껐다. 넣은 자료는 그대로 있다."
  fi
}

status() {
  local name
  for name in $PROGRAMS tunnel; do
    if is_running "$name"; then printf '  켜짐  %s\n' "$name"; else printf '  꺼짐  %s\n' "$name"; fi
  done
}

# ---------------------------------------------------------------- 그 밖

# 켜 둔 서버와 시계가 다르면 가입한 때가 미래가 되어 오늘 손익이 어긋난다. 마지막으로 켤 때 정한 시계를 쓴다.
make_user() {
  need_setup
  [ -f "$RUN/clock_offset" ] || fail "먼저 ./dev.sh up으로 켠다. live의 회원은 서버에서 만든다."
  CLOCK_OFFSET_SECONDS="$(cat "$RUN/clock_offset")"
  export CLOCK_OFFSET_SECONDS
  cd "$ROOT/Backend" && "$BACKEND_PYTHON" -m app.create_user "$1" --nickname "$2"
}

run_tests() {
  need_setup
  local failed="" cargo_note=""
  if command -v cargo >/dev/null; then
    (cd "$ROOT/Alchemy" && cargo test --locked) || failed="$failed Alchemy"
  else
    cargo_note=" Rust가 없어 Alchemy의 언어 시험은 돌리지 않았다."
  fi
  (cd "$ROOT/Alchemy" && node --test browser/alchemy.test.js) || failed="$failed Alchemy/browser"
  (cd "$ROOT/Backend" && .venv/bin/python -m pytest -q -n 4 --dist loadgroup) || failed="$failed Backend"
  (cd "$ROOT/KG" && .venv/bin/python -m pytest -q) || failed="$failed KG"
  (cd "$ROOT/Frontend" && npm run --silent check && npm run --silent test) || failed="$failed Frontend"
  [ -z "$failed" ] || fail "실패한 곳:$failed.$cargo_note"
  say "모두 통과했다.$cargo_note"
}

case "${1:-}" in
  setup) setup ;;
  up) up ;;
  live) live ;;
  down) down "${2:-}" ;;
  status) status ;;
  log) [ -f "$RUN/${2:-}.log" ] || fail "이름을 적는다: $PROGRAMS tunnel"; tail -n 50 -f "$RUN/$2.log" ;;
  user) [ $# -eq 3 ] || fail "./dev.sh user 메일 별명"; make_user "$2" "$3" ;;
  mail) last="$(ls -t "$ROOT"/Backend/var/outbox/* 2>/dev/null | head -n 1)"; [ -n "$last" ] || fail "보낸 메일이 없다."; cat "$last" ;;
  test) run_tests ;;
  tunnel) tunnel ;; # live가 부른다
  *) sed -n '2,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ;;
esac
