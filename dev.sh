#!/usr/bin/env bash
# 이 컴퓨터에서 Stock Studio를 통째로 켜고 끈다. 지어낸 시험 시세만 쓰고, live 말고는 바깥 서버에 붙지 않는다.
#
#   ./dev.sh setup        처음 한 번. .env, 꾸러미, Alchemy, 저장소를 준비한다
#   ./dev.sh up           모두 켠다. 시계를 시험 날 09:30으로 맞추고 그날의 시세를 처음부터 다시 시작한다
#   ./dev.sh live         진짜 시세로 켠다. 먼저 서버와의 통로를 열어 둔다(docs/live-server.md)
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
  command -v docker >/dev/null || fail "Docker가 필요하다."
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

# 시세는 서버의 것을 통로로 읽기만 하고, 회원·전략·주문은 이 컴퓨터의 DB에 둔다. 시험 날의 기록과 섞이지 않게 DB를 따로 쓴다.
# 백테스트는 봉 파일을 읽어서 여기서도 시험 시세로 돈다. 관계도 지어낸 것이라 진짜 종목에는 나오지 않는다.
live() {
  need_setup
  mkdir -p "$RUN"
  local name queue state database
  for name in $PROGRAMS; do
    if is_running "$name"; then fail "이미 켜져 있다. ./dev.sh down을 먼저 한다."; fi
  done
  need_free_ports
  MARKET_SERVER_URL="$(from_env LIVE_MARKET_URL)"
  export MARKET_SERVER_URL="${MARKET_SERVER_URL:-http://127.0.0.1:28100}" CLOCK_OFFSET_SECONDS=0
  state="$(curl -fsS --max-time 5 "$MARKET_SERVER_URL/api/market/state" 2>/dev/null)" || fail "서버의 시세가 답하지 않는다. 통로를 먼저 연다(docs/live-server.md)."
  case "$state" in *'"source":"live"'*) ;; *) fail "$MARKET_SERVER_URL은 진짜 시세가 아니다. LIVE_MARKET_URL을 본다." ;; esac
  printf '0\n' > "$RUN/clock_offset"
  say "저장소를 켠다."
  compose up -d --wait postgres > "$RUN/compose.log" 2>&1 || { tail -n 20 "$RUN/compose.log" >&2; fail "저장소를 켜지 못했다. Docker가 켜져 있는지 본다."; }
  database="$(from_env APP_DATABASE_URL)"
  export APP_DATABASE_URL="${database}_live"
  compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" "$1" 2>/dev/null || psql -qtA -U "$POSTGRES_USER" -d "$1" -c "SELECT 1" >/dev/null' - "${APP_DATABASE_URL##*/}" \
    || fail "진짜 시세용 DB를 만들지 못했다."

  say "프로그램을 켠다."
  python_program graph_server KG "$KG_PYTHON" knowledge_graph.graph_server
  python_program app_server Backend "$BACKEND_PYTHON" app.server
  # 관계는 up이 만든 시험 자료를 읽는다. up을 한 적이 없으면 관계만 빼고 켠다.
  (wait_for graph_server http://127.0.0.1:18300/health) 2>/dev/null \
    || say "관계 서버는 켜지지 않았다. 회사 관계만 안 나오고 나머지는 된다. 관계와 백테스트까지 보려면 ./dev.sh up을 한 번 한 뒤 다시 한다."
  wait_for app_server http://127.0.0.1:18200/api/me
  queue="$(from_env LIVE_REDIS_URL)"
  if [ -n "$queue" ]; then
    (export REDIS_URL="$queue"; python_program trader Backend "$BACKEND_PYTHON" app.trader)
  else
    say ".env에 LIVE_REDIS_URL이 없어 전략 실행과 모의 체결은 켜지 않는다."
  fi
  python_program backtest_worker Backend "$BACKEND_PYTHON" app.backtest_worker
  start frontend Frontend vite.js node node_modules/vite/bin/vite.js
  wait_for frontend http://localhost:5273/
  status
  say ""
  say "화면: http://localhost:5273   (서버의 진짜 시세다)"
}

down() {
  local name pid count
  # 켠 차례의 거꾸로 끈다. 감시부터 꺼야 끄는 것을 멈춘 것으로 알리지 않는다. 먼저 알리고, 15초가 지나도 남아 있으면 멈춘다.
  for name in watcher frontend backtest_worker trader app_server market_server graph_server collector minute_store db_writer fake_ls; do
    is_running "$name" || { rm -f "$RUN/$name.pid"; continue; }
    read -r pid < "$RUN/$name.pid"
    kill "$pid"
    for count in $(seq 1 75); do is_running "$name" || break; sleep 0.2; done
    if is_running "$name"; then kill -9 "$pid"; say "${name}은 스스로 꺼지지 않아 멈췄다."; fi
    rm -f "$RUN/$name.pid"
  done
  say "프로그램을 모두 껐다."
  if [ "${1:-}" = "--all" ]; then
    compose stop
    say "저장소를 껐다. 넣은 자료는 그대로 있다."
  fi
}

status() {
  local name
  for name in $PROGRAMS; do
    if is_running "$name"; then printf '  켜짐  %s\n' "$name"; else printf '  꺼짐  %s\n' "$name"; fi
  done
}

# ---------------------------------------------------------------- 그 밖

# 켜 둔 서버와 시계가 다르면 가입한 때가 미래가 되어 오늘 손익이 어긋난다. 마지막으로 켤 때 정한 시계를 쓴다.
make_user() {
  need_setup
  [ -f "$RUN/clock_offset" ] || fail "먼저 ./dev.sh up이나 live로 켠다."
  CLOCK_OFFSET_SECONDS="$(cat "$RUN/clock_offset")"
  export CLOCK_OFFSET_SECONDS
  # live로 켰으면 회원도 그쪽 DB에 만든다
  [ "$CLOCK_OFFSET_SECONDS" != 0 ] || export APP_DATABASE_URL="$(from_env APP_DATABASE_URL)_live"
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
  log) [ -f "$RUN/${2:-}.log" ] || fail "이름을 적는다: $PROGRAMS"; tail -n 50 -f "$RUN/$2.log" ;;
  user) [ $# -eq 3 ] || fail "./dev.sh user 메일 별명"; make_user "$2" "$3" ;;
  mail) last="$(ls -t "$ROOT"/Backend/var/outbox/* 2>/dev/null | head -n 1)"; [ -n "$last" ] || fail "보낸 메일이 없다."; cat "$last" ;;
  test) run_tests ;;
  *) sed -n '2,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' ;;
esac
