"""프로그램을 진짜로 켜 본다 (검증 4, 9, 10, 25)."""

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

from conftest import SAMPLE_NOW
from kit import CONTRACT_TITLE, BuildKit, create_contract_fields

from knowledge_graph.moments import count_seconds

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def test_graph_server_answers_http_and_tcp(sample_url: str) -> None:
    """한 프로그램이 두 길로 답한다. 주가를 못 읽어도 나머지는 답한다."""
    http, line = _find_free_port(), _find_free_port()
    addresses = {
        "GRAPH_SERVER_URL": f"http://127.0.0.1:{http}",
        "GRAPH_VM_ADDRESS": f"127.0.0.1:{line}",
    }
    at = count_seconds(SAMPLE_NOW)
    with _run_program("graph_server", sample_url, addresses) as program:
        health = _wait_for(lambda: _fetch_json(f"{http}/health"), program)
        path = f"{http}/relations?code=990170&t={at}"
        relations = _fetch_json(path)
        answer = _ask_line(line, f"CUSTOMERS 990170 {at}")
    assert health["ok"] is True
    assert relations["co_movement"] is None
    customers = {edge["to"] for edge in relations["edges"]} - {"990170"}
    assert json.loads(answer) == sorted(customers)
    assert program.returncode == 0


def test_builder_adds_what_arrives_and_is_the_only_one(
    kit: BuildKit,
) -> None:
    """두 번째로 켠 것은 켜지지 않는다. 끄면 하던 것을 마치고 끝난다."""
    kit.workspace.close()
    with _run_program("builder", kit.url, {}) as program:
        kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
        _wait_for(lambda: kit.fetch_rows(_RELATIONS), program)
        with _run_program("builder", kit.url, {}) as second:
            _, output = second.communicate(timeout=_WAIT_SECONDS)
    assert program.returncode == 0
    assert second.returncode != 0
    assert "SecondWriterError" in output


def test_builder_refuses_empty_graph(empty_url: str) -> None:
    with _run_program("builder", empty_url, {}) as program:
        _, output = program.communicate(timeout=_WAIT_SECONDS)
    assert program.returncode != 0
    assert "load_sample" in output


def test_review_tells_in_one_line_what_is_wrong(kit: BuildKit) -> None:
    """고른 것을 넣지 못했으면 실패로 끝난다. 켜진 builder를 꺼야 한다."""
    choice = ("set", "hop_decay", "0.4", "--by", "사람", "--why", "까닭")
    with _run_program("review", kit.url, {}, *choice) as program:
        _, output = program.communicate(timeout=_WAIT_SECONDS)
    assert program.returncode == 1
    assert output.startswith("review: 지식.changes: expected to be the only")
    assert len(output.splitlines()) == 1
    kit.workspace.close()
    with _run_program("review", kit.url, {}, *choice) as program:
        program.communicate(timeout=_WAIT_SECONDS)
    assert program.returncode == 0
    assert kit.fetch_rows(_LAST_DECAY) == [(0.4, "사람", "까닭")]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_WAIT_SECONDS = 20
_RELATIONS = "SELECT seq FROM 지식.relations"
_LAST_DECAY = (
    "SELECT value, approved_by, reason FROM 지식.parameters "
    "WHERE name = 'hop_decay' ORDER BY seq DESC LIMIT 1"
)


def _find_free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


@contextmanager
def _run_program(
    name: str, url: str, changes: Mapping[str, str], *arguments: str
) -> Iterator[subprocess.Popen[str]]:
    """끝나면 이 시험이 켠 프로그램만 끈다. AI와 진짜 주가는 쓰지 않는다."""
    environment = {
        **os.environ,
        "KG_DATABASE_URL": str(url),
        "ANTHROPIC_API_KEY": "",
        "KG_COLLECTORS": "",
        "CLICKHOUSE_PORT": str(_find_free_port()),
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
        program.wait(_WAIT_SECONDS)
        program.stderr.close()


def _wait_for[Found](
    ask: Callable[[], Found], program: subprocess.Popen[str]
) -> Found:
    """켜지고 답할 때까지 되풀이해 묻는다."""
    deadline = time.monotonic() + _WAIT_SECONDS
    while time.monotonic() < deadline and program.poll() is None:
        try:
            found = ask()
        except URLError:
            found = None
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError(f"program: expected an answer, {program.returncode}")


def _fetch_json(path: str) -> dict:
    with urlopen(f"http://127.0.0.1:{path}", timeout=5) as response:
        return json.load(response)


def _ask_line(port: int, line: str) -> str:
    with (
        socket.create_connection(("127.0.0.1", port), timeout=5) as opened,
        opened.makefile("rw", encoding="utf-8") as stream,
    ):
        stream.write(f"{line}\n")
        stream.flush()
        return stream.readline()
