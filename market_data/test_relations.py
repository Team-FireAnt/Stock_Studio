import socket
import time
from contextlib import contextmanager
from datetime import datetime
from threading import Thread

import pytest
from fastapi.testclient import TestClient

from live import SEOUL, Live
from replay import create_app

# 칸 사이의 빈칸까지 그대로 전하는지 보려고 일부러 넣었다
ANSWER = '{"center": "000660","nodes":[{"code":"000660","name":"SK하이닉스"}],  "edges":[]}'.encode()


@pytest.fixture
def client():
    live = Live(lambda *_: [], lambda *_: [], lambda *_: [])
    return TestClient(create_app(lambda *_: [], live, key="right"))


@contextmanager
def graph_server(monkeypatch, reply):
    """질문을 하나씩 받아 적고 reply를 보내는 가짜 그래프 서버. reply가 None이면 답하지 않는다."""
    questions, held = [], []
    with socket.create_server(("127.0.0.1", 0)) as server:
        monkeypatch.setenv("GRAPH_SERVER", f"127.0.0.1:{server.getsockname()[1]}")

        def run():
            while True:
                try:
                    connection, _ = server.accept()
                except OSError:
                    return
                questions.append(connection.recv(1000).split(b"\r\n")[2::2])
                if reply is None:
                    held.append(connection)
                else:
                    connection.sendall(reply)
                    connection.close()

        Thread(target=run, daemon=True).start()
        yield questions
    for connection in held:
        connection.close()


def write_reply(body):
    return b"$%d\r\n%s\r\n" % (len(body), body)


def test_passes_the_answer_as_it_is(client, monkeypatch):
    with graph_server(monkeypatch, write_reply(ANSWER)):
        response = client.get("/relations?key=right&code=000660", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert response.content == ANSWER
    assert response.headers["content-type"] == "application/json"
    assert response.headers["access-control-allow-origin"] == "*"


def test_long_answer_is_not_cut(client, monkeypatch):
    long = b'"' + b"x" * 500_000 + b'"'
    with graph_server(monkeypatch, write_reply(long)):
        assert client.get("/relations?key=right&code=000660").content == long


def test_asks_for_the_given_moment_or_now(client, monkeypatch):
    with graph_server(monkeypatch, write_reply(ANSWER)) as questions:
        for zone in ("%2B09:00", "+09:00", ""):
            client.get(f"/relations?key=right&code=000660&at=2026-12-24T10:15:00{zone}")
        client.get("/relations?key=right&code=000660")
    moment = str(int(datetime(2026, 12, 24, 10, 15, tzinfo=SEOUL).timestamp())).encode()
    assert questions[:3] == [[b"RELATIONS", b"000660", moment]] * 3
    assert abs(int(questions[3][2]) - time.time()) < 5


@pytest.mark.parametrize("query, status", [
    ("code=000660", 403), ("key=wrong&code=000660", 403), ("key=right", 422), ("key=right&code=660", 422),
    ("key=right&code=000660&at=yesterday", 422)])
def test_wrong_requests_do_not_reach_the_graph_server(client, monkeypatch, query, status):
    with graph_server(monkeypatch, write_reply(ANSWER)) as questions:
        assert client.get(f"/relations?{query}").status_code == status
    assert questions == []


@pytest.mark.parametrize("reply", [None, b"", b"$100\r\nshort", b"-ERR unknown command\r\n", b"$-1\r\n", b"$x\r\n"])
def test_bad_answer_is_502_within_two_seconds(client, monkeypatch, reply):
    with graph_server(monkeypatch, reply):
        started = time.monotonic()
        assert client.get("/relations?key=right&code=000660").status_code == 502
        assert time.monotonic() - started < 2.5


@pytest.mark.parametrize("address", ["127.0.0.1:1", "", "graph-server", "graph-server:x"])
def test_no_graph_server_is_502(client, monkeypatch, address):
    monkeypatch.setenv("GRAPH_SERVER", address)
    assert client.get("/relations?key=right&code=000660").status_code == 502
