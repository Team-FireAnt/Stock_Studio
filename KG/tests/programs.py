"""프로그램을 진짜로 켜고 묻는 시험이 함께 쓰는 것."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from urllib.error import URLError
from urllib.request import urlopen

WAIT_SECONDS = 20


def find_free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


@contextmanager
def run_program(
    name: str, url: str, changes: Mapping[str, str], *arguments: str
) -> Iterator[subprocess.Popen[str]]:
    """끝나면 이 시험이 켠 프로그램만 끈다. AI와 진짜 주가는 쓰지 않는다."""
    environment = {
        **os.environ,
        "KG_DATABASE_URL": str(url),
        "ANTHROPIC_API_KEY": "",
        "KG_COLLECTORS": "",
        "CLICKHOUSE_PORT": str(find_free_port()),
        **changes,
    }
    program = subprocess.Popen(
        [sys.executable, "-m", f"knowledge_graph.{name}", *arguments],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        yield program
    finally:
        if program.poll() is None:
            program.send_signal(signal.SIGTERM)
        program.wait(WAIT_SECONDS)
        program.stderr.close()


def wait_for[Found](
    ask: Callable[[], Found], program: subprocess.Popen[str]
) -> Found:
    """켜지고 답할 때까지 되풀이해 묻는다."""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline and program.poll() is None:
        try:
            found = ask()
        except URLError:
            found = None
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError(f"program: expected an answer, {program.returncode}")


def fetch_json(path: str) -> dict:
    with urlopen(f"http://127.0.0.1:{path}", timeout=5) as response:
        return json.load(response)
