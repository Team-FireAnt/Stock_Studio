"""run.sh 를 진짜로 돌려 본다. Node 와 서버는 부른 일과 시계만 적는 대역으로 바꾼다. 폴더 이름에는 일부러 빈칸을 넣는다."""
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
OPENING = 1_798_076_520  # 2026-12-24 10:42
BUILD = "npm run --silent build -- --logLevel warn"
# 대역. 불린 때와 그때 화면의 시계를 적고, 서버면 /api/status 에 답한다
STAND_IN = '''
import json, os, signal, sys, time
name = " ".join(sys.argv[1:])
if name.startswith("n"):  # node 와 npm 은 파이썬처럼 긴 글을 찍지 않고 꺼진다
    signal.signal(signal.SIGINT, signal.SIG_DFL)
clock = time.time() + int(os.environ.get("DEMO_CLOCK_SHIFT") or 0)
with open(os.environ["LOG"], "a") as log:
    log.write(json.dumps({"name": name, "pid": os.getpid(), "clock": clock, "data": os.environ.get("DEMO_DATA_DIR", "")}) + "\\n")
if name == os.environ["STUCK"]:
    time.sleep(60)
elif name == "node -v":
    print(os.environ["NODE_VERSION"])
elif name.startswith("python -m app.live_clock"):
    print("%d 12월 24일 10:42")
elif name.startswith("npm run"):
    time.sleep(float(os.environ["BUILD_S"]))
elif name == "python -m app.main":
    if os.environ["SERVER"] == "dies":
        sys.exit("포트를 열지 못했습니다")
    from http.server import BaseHTTPRequestHandler, HTTPServer
    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"mode": "sample"}')
        def log_message(self, *args): pass
    HTTPServer(("127.0.0.1", int(os.environ["PORT_OF_DEMO"])), Answer).serve_forever()
''' % OPENING


@pytest.fixture(scope="module")
def programs(tmp_path_factory) -> Path:
    """대역이 들어 있는 폴더. 맥은 새로 만든 프로그램을 처음 돌릴 때마다 한참 검사하므로 시험마다 만들지 않는다."""
    folder = tmp_path_factory.mktemp("bin")
    (folder / "stand_in.py").write_text(STAND_IN)
    real = f'exec {shlex.quote(sys.executable)} "$@"'
    stand_in = f'exec {shlex.quote(sys.executable)} "{folder}/stand_in.py" "${{0##*/}}" "$@"'
    for name, body in {"python3": real, "python": f'[ "$1" != -c ] || {real}\n{stand_in}',  # .env 를 읽는 것은 진짜로 한다
                       "node": stand_in, "npm": stand_in}.items():
        (folder / name).write_text(f"#!/bin/sh\n{body}\n")
        (folder / name).chmod(0o755)
    return folder


class Demo:
    """패키지가 이미 설치된 데모 폴더."""

    runs: list[subprocess.Popen] = []

    def __init__(self, folder: Path, programs: Path):
        self.folder, self.programs, self.log = folder, programs, folder / "log"
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        for name in ("server/app", "web/node_modules", ".venv/bin", "data"):
            (folder / name).mkdir(parents=True)
        shutil.copy(ROOT / "run.sh", folder)
        shutil.copy(ROOT / "server/app/config.py", folder / "server/app")
        for name in ("server/requirements.txt", ".venv/installed.txt", "web/package-lock.json", "web/node_modules/.installed-lock"):
            (folder / name).touch()
        (folder / ".env").write_text(f"export PORT={self.port} # 우리 팀\n")
        (folder / ".venv/bin/python").symlink_to(programs / "python")

    def start(self, *mode: str, node: str = "v22.22.0", server: str = "works", build_s: float = 0,
              stuck: str = "") -> subprocess.Popen:
        """build_s 는 빌드에 걸리는 시간이고, stuck 은 끝나지 않는 일의 이름이다."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEMO_")}
        env |= {"PATH": f"{self.programs}:/usr/bin:/bin:/usr/sbin:/sbin", "LOG": str(self.log), "NODE_VERSION": node,
                "SERVER": server, "PORT_OF_DEMO": str(self.port), "BUILD_S": str(build_s), "STUCK": stuck}
        self.runs.append(subprocess.Popen(
            ["bash", "./run.sh", *mode], cwd=self.folder, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            start_new_session=True, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)))
        return self.runs[-1]

    def refused(self, *mode: str, **options) -> str:
        """켜지지 않고 끝난 까닭."""
        run = self.start(*mode, **options)
        out = run.communicate(timeout=20)[0]
        assert run.returncode == 1, out
        return out

    def calls(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def wait_for(self, name: str) -> None:
        until = time.monotonic() + 20
        while name not in [c["name"] for c in self.calls()]:
            assert time.monotonic() < until, f"{name} 을 부르지 않았다"
            time.sleep(0.05)

    def still_running(self) -> list[str]:
        return [c["name"] for c in self.calls() if subprocess.run(["ps", "-p", str(c["pid"])], capture_output=True).returncode == 0]


@pytest.fixture(autouse=True)
def clean_up():
    """시험이 실패해도 켜 둔 것을 남기지 않는다."""
    yield
    while Demo.runs:
        with suppress(ProcessLookupError), Demo.runs.pop() as run:
            os.killpg(run.pid, signal.SIGKILL)


@pytest.fixture
def demo(tmp_path, programs):
    return Demo(tmp_path / "우리 팀 데모", programs)


ENV_LINES = ["PORT=8149", "  PORT = 8149  ", 'PORT="8149"', "PORT='8149' # 우리 팀", "PORT=8149 # 우리 팀", "export PORT=8149",
             "PORT=8149\r\nSLACK_WEBHOOK_URL=\r", "PORT=1\nPORT=8149", "PORT=8149\nPORT=", "PORT=   # 비워 둔다", "#PORT=1", "MY_PORT=1",
             "CLICKHOUSE_HOST=   # 비워 두면 파일을 읽는다", "CLICKHOUSE_HOST=''", 'export CLICKHOUSE_HOST="db.local" # 수집기']


def test_env_is_read_like_the_server_reads_it(tmp_path):
    functions = "\n".join(re.findall(r"^(?:py|setting)\(\) .*$", (ROOT / "run.sh").read_text(encoding="utf-8"), re.MULTILINE))
    expected = []
    for n, lines in enumerate(ENV_LINES):
        (tmp_path / f"{n:02d}/server/app").mkdir(parents=True)
        shutil.copy(ROOT / "server/app/config.py", tmp_path / f"{n:02d}/server/app")
        (tmp_path / f"{n:02d}/.env").write_text(f"{lines}\n", newline="")
        values = dotenv_values(tmp_path / f"{n:02d}/.env")
        expected += [values.get("PORT") or "8100", "collector" if values.get("CLICKHOUSE_HOST") else "sample"]
    script = f'{functions}\npython={shlex.quote(sys.executable)}\nfor d in */; do (cd "$d" && setting port && setting mode); done'
    env = {k: v for k, v in os.environ.items() if not k.startswith("DEMO_")}
    out = subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, check=True).stdout
    assert dict(enumerate(out.split())) == dict(enumerate(expected))


def test_needs_a_new_enough_node_and_one_start_at_a_time(demo):
    with (demo.folder / "data/run.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for version in ("v18.20.4", "v22.21.1"):
            assert f"Node.js 22.22 이상이 필요합니다. 지금은 {version}" in demo.refused(node=version)
        for version in ("v22.22.0", "v24.1.0"):
            assert "다른 창에서 이미 켰습니다" in demo.refused(node=version)
    assert {c["name"] for c in demo.calls()} == {"node -v"}  # 설치도 빌드도 건드리지 않았다


def test_the_clock_is_never_turned_back_on_the_database_of_the_collector(demo):
    with (demo.folder / ".env").open("a") as env:
        env.write('export CLICKHOUSE_HOST="db.local"  # 수집기\n')
    assert "live 는 sample_data 의 시세로만" in demo.refused("live")
    run = demo.start()
    demo.wait_for("python -m app.main")
    run.terminate()
    run.communicate(timeout=20)
    assert {c["name"] for c in demo.calls()} == {"node -v", "python -m app.main check", BUILD, "python -m app.main"}
    assert {c["data"] for c in demo.calls()} == {""}


@pytest.mark.parametrize("time_of_day", [(), ("14:15",)])
def test_live_turns_the_clock_back_when_everything_is_ready(demo, time_of_day):
    run = demo.start("live", *time_of_day, build_s=0.8)
    out = ""
    while "화면의 시계는" not in out:
        line = run.stdout.readline()
        assert line, out
        out += line
    again = demo.refused()
    os.killpg(run.pid, signal.SIGINT)
    rest = run.communicate(timeout=20)[0]
    calls = [c for c in demo.calls() if c["name"].startswith(("python", "npm"))]
    asked = " ".join(("python -m app.live_clock", *time_of_day))
    assert [c["name"] for c in calls] == [asked, "python -m app.main check", BUILD, "python -m app.main"]
    assert calls[1]["clock"] > OPENING + 60 and -1 <= calls[3]["clock"] - OPENING < 1.5  # 빌드한 시간은 세지 않는다
    assert {Path(c["data"]) for c in calls[1:]} == {demo.folder / "data/live"}  # 평소의 모의 계좌와 섞이지 않는다
    assert "12월 24일 10:42" in out and "뒤에 돌린 백테스트와 실행 기록은 지웁니다" in out and "다른 창에서 이미 켰습니다" in again
    assert (run.returncode, rest.strip(), demo.still_running()) == (130, "", [])


def test_nothing_is_left_when_it_is_stopped_while_starting(tmp_path, programs):
    check, server, runs = "python -m app.main check", "python -m app.main", []
    for sent, stage in ((signal.SIGINT, check), (signal.SIGTERM, check), (signal.SIGINT, BUILD), (signal.SIGINT, server),
                        (signal.SIGHUP, server), (signal.SIGTERM, server)):
        demo = Demo(tmp_path / f"우리 팀 {len(runs)}", programs)
        runs.append((sent, stage, demo, demo.start(stuck=stage)))
    for sent, stage, demo, run in runs:
        demo.wait_for(stage)
        if sent == signal.SIGTERM:
            run.terminate()  # run.sh 에만 보낸다. 나머지는 run.sh 가 끈다
        else:
            os.killpg(run.pid, sent)  # Ctrl+C 를 누르거나 창을 닫으면 함께 켠 프로그램에도 간다
        out = run.communicate(timeout=20)[0]
        assert run.returncode == 128 + sent and demo.still_running() == []
        assert "✕" not in out and "Traceback" not in out  # 끈 것을 고장 난 것처럼 말하지 않는다


def test_says_so_when_the_server_does_not_start(demo):
    out = demo.refused(server="dies")
    assert "포트를 열지 못했습니다" in out and "서버가 켜지지 않았습니다" in out and "켜졌습니다" not in out
    assert demo.still_running() == []


@pytest.mark.parametrize("family, address", [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")])
def test_a_port_used_by_another_program_is_named(demo, family, address):
    class Other(HTTPServer):
        address_family = family

    with Other((address, demo.port), BaseHTTPRequestHandler) as other:
        threading.Thread(target=other.serve_forever, daemon=True).start()
        assert f"{demo.port} 포트를 다른 프로그램이 쓰고 있습니다" in demo.refused()
        other.shutdown()
