"""서버 전체: 서비스를 모두 진짜로 만들고, 있는 주소를 하나도 빠뜨리지 않고 불러 본다. 수집 DB 와 1분봉 파일로 한 번씩 한다."""
import asyncio
import json
import re
import time
from collections.abc import Iterator
from dataclasses import replace

import pytest
from conftest import collector_settings, need_files
from fastapi.testclient import TestClient
from test_engine_api import FOLLOW, HANMI, HYNIX, REQUEST
from test_engine_session import week_database

from app.config import ROOT
from app.main import READS, SETTINGS, app
from app.market.universe import load_bundled
from app.services import Services

CHART = 'strategy "시험: 이동평균"\non bar_close(1m) {\n    plot(sma(close, 20), "20분 평균")\n}\n'
# 주소마다 보낼 내용. 여기에 없는 주소는 아무것도 보내지 않는다
BODIES = {
    "POST /alchemy/compile": {"source": FOLLOW}, "POST /alchemy/share-form": {"source": CHART},
    "POST /alchemy/preview": {"source": FOLLOW, "days": 1},
    "POST /strategies": {"source": FOLLOW}, "PUT /strategies/{strategy_id}": {"name": "새 이름"},
    "POST /gallery": {"title": "이동평균", "source": CHART},
    "POST /backtests": REQUEST | {"source": FOLLOW},
    "POST /runs": {"strategy_id": 1, "mode": "replay", "symbol": HANMI},
    "POST /runs/{run_id}/control": {"action": "pause"}, "POST /orders": {"symbol": HANMI, "side": "buy", "quantity": 1},
    "PUT /constitution": {"daily_buy_limit": 1_000_000}, "POST /ai/strategy": {"message": "SK하이닉스가 3% 오르면 사 줘"},
    "POST /ai/ask": {"symbol": HYNIX, "question": "왜 올랐어?"}, "PUT /orders/{order_id}": {"quantity": 2},
    "POST /community/{symbol}": {"name": "개미", "text": "안녕하세요"}, "PUT /community/posts/{post_id}/like": {"on": True},
    "POST /community/posts/{post_id}/comments": {"name": "개미", "text": "반가워요"},
}
# 거절하는 것이 맞을 수도 있는 주소. 실행이 돌고 있으면 계좌를 되돌릴 수 없고, 장이 닫혀 있으면 주문은 내자마자 끝난다
MAY_REFUSE = {"POST /account/reset", "PUT /orders/{order_id}", "DELETE /orders/{order_id}"}


class Server:
    def __init__(self, svc: Services, backtest: dict):
        self.svc = svc
        self.bodies = BODIES | {"POST /backtests": backtest}
        self.client = TestClient(app, base_url=f"http://localhost:{SETTINGS.port}", raise_server_exceptions=False)
        strategy = self.ask("POST", "/strategies", {"source": FOLLOW}).json()["id"]
        self.ids = {
            "symbol": HANMI, "name": "반도체 장비", "leader": HYNIX, "follower": HANMI, "no": 1,
            "backtest_id": self.ask("POST", "/backtests", backtest).json()["id"],
            "strategy_id": self.ask("POST", "/strategies", {"source": FOLLOW}).json()["id"],
            "run_id": self.ask("POST", "/runs", {"strategy_id": strategy, "mode": "paper"}).json()["id"],
            "order_id": self.ask("POST", "/orders", BODIES["POST /orders"]).json()["id"],
            "item_id": self.ask("POST", "/gallery", BODIES["POST /gallery"]).json()["id"],
            "post_id": self.write("안녕하세요")}
        # 글을 지우면 댓글도 지워지므로, 지워 볼 댓글은 다른 글에 단다
        to = {"post_id": self.write("다른 글")}
        path = "/community/posts/{post_id}/comments"
        self.ids["comment_id"] = self.ask("POST", path.format(**to), BODIES[f"POST {path}"]).json()["id"]

    def write(self, text: str) -> int:
        return self.ask("POST", f"/community/{HYNIX}", BODIES["POST /community/{symbol}"] | {"text": text}).json()["id"]

    def ask(self, method: str, path: str, body: dict | None = None):
        app.state.svc = self.svc
        reply = self.client.request(method, f"/api{path}", json=body)
        if (method, path) == ("POST", "/backtests"):  # 뒤에서 도는 계산이 다음 요청과 섞이지 않게 끝날 때까지 기다린다
            while self.ask("GET", f"/backtests/{reply.json()['id']}").json()["status"] == "running":
                time.sleep(0.02)
        return reply

    def every(self) -> list[tuple[str, str]]:
        """있는 주소 모두의 (방법, 경로). 지우는 것을 맨 나중에 부른다."""
        found = [(method.upper(), path.removeprefix("/api"))
                 for path, methods in app.openapi()["paths"].items() for method in methods]
        return sorted(found, key=lambda x: ("GET", "POST", "PUT", "DELETE").index(x[0]))

    def all_answers(self) -> Iterator[tuple[str, str]]:
        """모든 주소를 한 번씩 부르고 (방법과 주소, 부른 주소)를 준다. 하나라도 오류면 실패한다."""
        for method, path in self.every():
            name, real = f"{method} {path}", path.format(**self.ids)
            reply = self.ask(method, real, self.bodies.get(name))
            assert reply.status_code < 400 or (name in MAY_REFUSE and reply.status_code == 409), (name, reply.text)
            yield name, real


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    svc = Services(collector_settings(week_database(), tmp_path_factory.mktemp("server")), load_bundled())
    yield Server(svc, REQUEST | {"source": FOLLOW})
    asyncio.run(svc.close())


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """sample_data 의 1분봉 파일로 켠 서버."""
    need_files()
    folder = tmp_path_factory.mktemp("files")
    svc = Services(replace(collector_settings("", folder), mode="sample", sample_dir=ROOT.parent / "sample_data"), load_bundled())
    [*_, day] = svc.store.days()
    code = (ROOT / "server/data/examples/5-breakout.alchemy").read_text(encoding="utf-8")
    yield Server(svc, REQUEST | {"source": code, "from": day.isoformat(), "to": day.isoformat()})
    asyncio.run(svc.close())


def test_every_address_answers_without_a_database(files):
    assert len(list(files.all_answers())) > 60


def test_whatever_reads_the_database_waits_in_its_own_line(server, monkeypatch):
    """시세 DB 를 읽는 주소는 스레드를 반만 쓴다(main.READS). 새 주소를 더하면서 빠뜨리면 여기서 알 수 있다."""
    asked = []
    db = server.svc.store.db
    for name in ("rows", "array"):
        read = getattr(db, name)
        monkeypatch.setattr(db, name, lambda *a, read=read: asked.append(1) or read(*a))
    in_line, outside = set(), set()
    for name, real in server.all_answers():
        if asked:
            (in_line if READS.match("/api" + real) else outside).add(name)
        asked.clear()
    # 사람이 단추를 눌러 하나씩 보낸다
    assert outside <= {"POST /backtests", "POST /runs", "POST /orders", "PUT /orders/{order_id}"}
    assert {"GET /ranking", "GET /pipeline", "GET /stocks/{symbol}", "GET /graph/{symbol}"} <= in_line


@pytest.mark.parametrize("which", ["server", "files"])
def test_values_that_cannot_be_kept_are_refused_everywhere(which, request):
    """SQLite 에 들어가지 않는 큰 번호, UTF-8 로 적을 수 없는 반쪽짜리 글자, 끝없는 시각. 서버의 오류(500)가 되면 안 된다."""
    server = request.getfixturevalue(which)
    huge, half, asked = 2**63, "\ud800", []
    for method, path in server.every():
        body, real = server.bodies.get(f"{method} {path}", {}), path.format(**server.ids)
        asked += [(method, path.format(**server.ids | {i: n}), body)
                  for i in re.findall(r"{(\w+_id|no)}", path) for n in (huge, -huge)]
        asked += [(method, real, body | {field: half}) for field, value in body.items() if isinstance(value, str)]
        asked += [(method, real, body | {field: huge}) for field in body if field.endswith("_id")]
    replay = server.ask("POST", "/runs", server.bodies["POST /runs"]).json()["id"]
    asked += [("PUT", "/constitution", {half: 1}),
              ("POST", f"/runs/{replay}/control", {"action": "seek", "value": float("inf")})]
    for method, path, body in asked:
        reply = server.client.request(method, f"/api{path}", content=json.dumps(body),
                                      headers={"content-type": "application/json"})
        what = method, path, body, reply.text
        assert 400 <= reply.status_code < 500 and re.search("[가-힣]", reply.json()["detail"]), what
    assert len(asked) > 40
