"""서버의 문: 이 컴퓨터에서 연 우리 화면의 요청만 받는지, 오류에도 읽을 수 있는 답을 주는지. 그리고 서버를 켤 때의 확인."""
import asyncio
import json
import re
import runpy
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from anyio.from_thread import start_blocking_portal
from clickhouse_connect.driver.exceptions import DatabaseError
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import config
from app.hub import Hub
from app.main import SETTINGS, WEB, app, claim, no_database, page_file
from app.saved import Saved

OURS = f"localhost:{SETTINGS.port}"


@pytest.fixture
def client():
    return TestClient(app, base_url=f"http://{OURS}")  # with 로 열지 않으므로 DB 에 붙지 않는다


def test_our_own_page_gets_through(client):
    assert client.get("/api/openapi.json").status_code == 200
    assert client.get("/api/openapi.json", headers={"origin": f"http://{OURS}"}).status_code == 200
    assert client.get("/api/openapi.json", headers={"origin": "http://localhost:5180"}).status_code == 200


@pytest.mark.parametrize("headers", [
    {"origin": "https://evil.example"},  # 다른 웹사이트가 사용자의 브라우저로 보낸 요청
    {"origin": "null"},
    {"origin": f"http://{OURS}.evil.example"},
    {"host": "evil.example"},  # 주소만 이 컴퓨터를 가리키게 바꾼 도메인(DNS 리바인딩)
    {"host": f"evil.example:{SETTINGS.port}"},
])
def test_other_websites_are_refused(client, headers):
    reply = client.post("/api/orders", headers=headers, json={"symbol": "000660", "side": "buy", "quantity": 1})
    assert reply.status_code == 403
    assert "이 컴퓨터" in reply.json()["detail"]


def test_only_the_api_refuses_requests_embedded_in_another_site(client):
    """<img src="http://localhost:8100/api/..."> 에는 Origin 이 없다. 링크를 눌러 화면을 여는 것은 괜찮다."""
    foreign = {"sec-fetch-site": "cross-site"}
    assert client.get("/api/openapi.json", headers=foreign).status_code == 403
    assert client.get("/stock/000660", headers=foreign).status_code != 403
    for ours in ("same-origin", "none"):  # none 은 주소창에 직접 친 것이다
        assert client.get("/api/openapi.json", headers={"sec-fetch-site": ours}).status_code == 200


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.example"}])
def test_websocket_needs_our_origin(client, headers):
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws", headers={"host": OURS} | headers):
        pass


def test_another_website_cannot_show_our_page_in_a_frame(client):
    """우리 화면을 보이지 않게 띄워 놓고 단추를 누르게 하면 주문이 들어간다. 그래서 오류까지 모든 답이 틀 안에 열리지 않아야 한다."""
    app.state.svc = None
    answers = {
        200: client.get("/api/openapi.json"), 403: client.get("/", headers={"host": "evil.example"}),
        404: client.get("/api/nope"), 405: client.put("/api/search"), 422: client.get("/api/graph/000660?at=abc"),
        500: client.get("/api/status")}
    assert [reply.status_code for reply in answers.values()] == list(answers)
    files = [client.get(f"/assets/{file.name}") for file in (WEB / "assets").glob("index*")]
    for reply in (*answers.values(), client.get("/stock/000660"), *files):
        assert reply.headers["content-security-policy"] == "frame-ancestors 'none'"
        assert reply.headers["x-frame-options"] == "DENY"


def test_a_file_outside_the_built_page_is_never_given(tmp_path):
    web = (tmp_path / "web" / "dist").resolve()
    web.mkdir(parents=True)
    for file in (web / "index.html", web / "icon.svg", tmp_path / ".env"):
        file.write_text("x")
    assert page_file("icon.svg", web) == web / "icon.svg"
    for path in ("../../.env", str(tmp_path / ".env"), "stock/000660", "..", ""):
        assert page_file(path, web) == web / "index.html"


@pytest.mark.skipif(not (WEB / "assets").is_dir(), reason="화면을 빌드해야 있는 주소다")
def test_the_browser_asks_for_a_new_page_every_time(client):
    """답에 때가 적혀 있지 않으면 브라우저가 옛 화면을 한동안 그냥 보여 준다. 그 화면이 찾는 파일은 다시 빌드할 때 지워졌다."""
    assert client.get("/stock/000660").headers["cache-control"] == "no-cache"


@pytest.mark.filterwarnings("ignore:'app.main' found in sys.modules")
def test_the_server_listens_only_on_this_computer(monkeypatch, tmp_path):
    def run(app, *, host, **_):
        raise SystemExit(host)

    monkeypatch.setattr("uvicorn.run", run)
    monkeypatch.setenv("DEMO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("app.db.connection_problem", lambda _: None)  # .env 에 적은 수집 DB 에 닿지 않는다
    monkeypatch.setattr("app.market.candle_store.folder_problem", lambda _: None)  # 시세 파일이 없어도 된다
    monkeypatch.setattr(sys, "argv", ["app.main"])
    with pytest.raises(SystemExit, match=r"^127\.0\.0\.1$"):
        runpy.run_module("app.main", run_name="__main__")


@pytest.mark.parametrize("before", ["nan", "inf", "-inf"])
def test_a_time_that_is_not_a_number_is_refused(client, before):
    app.state.svc = SimpleNamespace(universe={"000660"})
    assert client.get(f"/api/stocks/000660/candles?tf=tick&before={before}").status_code == 422


@pytest.mark.parametrize("path", ["/api/docs", "/docs", "/redoc"])
def test_no_page_of_ours_runs_a_script_from_outside(client, path):
    """FastAPI 가 만들어 주는 문서 화면은 바깥 주소의 스크립트를 읽어 우리 서버의 권한으로 돌린다."""
    assert "https://" not in client.get(path).text


def test_requests_that_wait_for_the_database_leave_room_for_the_others(client):
    """DB 가 대답하지 않는 동안 시세 요청이 아무리 쌓여도, DB 를 읽지 않는 일은 바로 된다."""
    silent, reading = threading.Event(), []

    def wait_for_the_database(*_):
        reading.append(1)
        silent.wait(10)
        return []

    app.state.svc = SimpleNamespace(
        universe={"000660"}, market=SimpleNamespace(status=dict, pages=SimpleNamespace(trades=wait_for_the_database)),
        trading=SimpleNamespace(account=dict, control=lambda *_: {}))
    # 서버처럼 이벤트 루프 하나가 모든 요청을 받는다
    with start_blocking_portal() as client.portal, ThreadPoolExecutor(60) as browsers:
        waiting = [browsers.submit(client.get, "/api/stocks/000660/trades") for _ in range(60)]
        time.sleep(0.5)
        began = time.monotonic()
        try:
            free = [client.get("/api/status"), client.get("/api/account"),
                    client.post("/api/runs/1/control", json={"action": "stop"})]
        finally:
            took, at_once = time.monotonic() - began, len(reading)
            silent.set()
        assert [r.status_code for r in free] == [200] * 3 and took < 1
        assert 10 <= at_once < 40  # FastAPI 의 스레드는 40개다
        assert {w.result().status_code for w in waiting} == {200}  # 줄을 섰던 요청도 모두 답을 받는다


# ---- 오류의 답 ------------------------------------------------------------------


def said(reply) -> str:
    """답에 적힌 까닭. 화면은 이 문장을 그대로 보여 준다."""
    detail = reply.json()["detail"]
    assert re.search("[가-힣]", detail), detail
    return detail


def test_wrong_values_are_explained_in_korean(client):
    app.state.svc = None  # 값을 확인하다가 걸러지므로 서비스까지 가지 않는다
    reply = client.get("/api/graph/000660?at=abc")
    assert (reply.status_code, reply.json()["detail"]) == (422, "보낸 값이 올바르지 않아요. 값을 확인하고 다시 해 주세요.")


@pytest.mark.parametrize("method, path, status, why", [
    ("GET", "/api/nope", 404, "없는 주소"), ("GET", "/api/%00", 404, "없는 주소"), ("GET", "/%00", 404, "없는 주소"),
    ("GET", "/assets/nope.js", 404, "없는 주소"), ("PUT", "/api/search", 405, "할 수 없는 요청")])
def test_a_wrong_address_is_explained_in_korean(client, method, path, status, why):
    reply = client.request(method, path)
    assert reply.status_code == status and why in said(reply)


@pytest.mark.parametrize("body", [b"", b"{", b"\x80", b'{"a":' * 9_000 + b"1" + b"}" * 9_000])
def test_a_body_that_cannot_be_read_is_explained_in_korean(client, body):
    app.state.svc = SimpleNamespace(trading=None)
    reply = client.post("/api/orders", content=body, headers={"content-type": "application/json"})
    assert reply.status_code in (400, 422) and "올바르지 않아요" in said(reply)


def test_an_unexpected_error_is_logged_and_still_answered(client, caplog):
    app.state.svc = None
    reply = client.get("/api/status")
    assert reply.status_code == 500 and "오류" in said(reply)
    assert "/api/status" in caplog.text and "AttributeError" in caplog.text


def test_what_could_not_be_saved_is_told(client):
    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")

    app.state.svc = SimpleNamespace(trading=SimpleNamespace(order=full, cancel_order=full, start_run=full))
    for reply in (client.post("/api/orders", json={"symbol": "000660", "side": "buy", "quantity": 1}),
                  client.delete("/api/orders/1"), client.post("/api/runs", json={"strategy_id": 1, "mode": "paper"})):
        assert reply.status_code == 503
        assert said(reply) == "저장 파일을 읽거나 쓰지 못했어요. 디스크에 남은 공간이 있는지 확인하고 다시 해 주세요."


def test_a_binary_message_ends_only_its_own_connection(client):
    hub, ours = Hub(), {"host": OURS, "origin": f"http://{OURS}"}
    app.state.svc = SimpleNamespace(hub=hub)

    async def attach():
        hub.attach()

    # 서버처럼 이벤트 루프 하나가 모든 연결을 맡는다
    with start_blocking_portal() as client.portal, client.websocket_connect("/ws", headers=ours) as other:
        client.portal.call(attach)
        other.send_json({"op": "sub", "ch": ["index"]})
        with client.websocket_connect("/ws", headers=ours) as strange:
            strange.send_bytes(b"\x00")
        while hub.clients > 1 or not hub.wanted("index"):
            time.sleep(0.01)
        hub.publish("index", 1)
        assert other.receive_json() == [{"ch": "index", "d": 1}]


def test_every_documented_endpoint_exists():
    """docs/api.md 의 표에 적힌 경로가 모두 있고, 적지 않은 경로는 없다."""
    from app.config import ROOT

    text = (ROOT / "docs" / "api.md").read_text(encoding="utf-8").split("## WebSocket")[0]
    documented = set()
    for methods, paths in re.findall(r"^\| ((?:GET|POST|PUT|DELETE)[A-Z, ]*) \| (.+?) \|", text, re.MULTILINE):
        base = ""
        for path in re.findall(r"`(/[^`?]*)[^`]*`", paths):
            if path == "/disclosures" or path == "/profile":  # "…/news, /disclosures, /profile" 처럼 줄여 쓴 것
                path = base.rsplit("/", 1)[0] + path
            base = path
            shape = re.sub(r"\{[^}]*\}", "{}", path)
            documented |= {(m, shape) for m in methods.split(", ")}
    real = {(method.upper(), re.sub(r"\{[^}]*\}", "{}", path.removeprefix("/api")))
            for path, methods in app.openapi()["paths"].items() for method in methods}
    assert real == documented


# ---- 켤 때의 확인 ----------------------------------------------------------------


def test_a_slow_query_and_a_lost_database_have_their_own_sentences():
    def said(message: str) -> str:
        request = SimpleNamespace(url=SimpleNamespace(path="/api/ranking"))
        return json.loads(asyncio.run(no_database(request, DatabaseError(message))).body)["detail"]

    slow = said("Received ClickHouse exception, code: 159, server response: Code: 159. DB::Exception: Timeout exceeded")
    assert "시간 안에" in slow and "연결하지 못했어요" in said("Connection refused") == said("code: 1590, 3159 rows")


def test_two_servers_cannot_share_a_folder(tmp_path):
    first = claim(tmp_path / "data")
    with pytest.raises(SystemExit, match="이미 켜져 있습니다"):
        claim(tmp_path / "data")
    assert claim(tmp_path / "other")
    first.close()
    assert claim(tmp_path / "data")


def used(folder: Path) -> Path:
    """전략 하나를 저장해 둔 자료 폴더의 studio.db."""
    claim(folder).close()
    saved = Saved(folder / "studio.db")
    saved.init("CREATE TABLE notes (text TEXT)")
    for n in range(300):
        saved.run("INSERT INTO notes VALUES (?)", (f"{n} " * 200,))
    saved.put("mine", "내 전략")
    saved.close()
    return folder / "studio.db"


def spoil(file: Path, way: str) -> None:
    content = file.read_bytes()
    match way:
        case "다른 파일":
            file.write_text("SQLite 가 아닌 파일입니다. " * 100, encoding="utf-8")
        case "잘린 파일":
            file.write_bytes(content[: len(content) // 2])
        case "가운데가 지워진 파일":
            middle = len(content) // 2 // 4096 * 4096
            file.write_bytes(content[:middle] + bytes(3 * 4096) + content[middle + 3 * 4096 :])
        case "읽을 수 없는 파일":
            file.chmod(0o000)
        case "쓸 수 없는 파일":
            file.chmod(0o444)
        case "쓸 수 없는 폴더":
            file.parent.chmod(0o555)
        case "파일이 아닌 폴더":
            file.unlink()
            file.mkdir()


@pytest.mark.parametrize("way, why", [
    ("다른 파일", "깨져서"), ("잘린 파일", "깨져서"), ("가운데가 지워진 파일", "깨져서"), ("읽을 수 없는 파일", "읽고 쓸 수 없습니다"),
    ("쓸 수 없는 파일", "읽고 쓸 수 없습니다"), ("쓸 수 없는 폴더", "읽고 쓸 수 없습니다"), ("파일이 아닌 폴더", "읽고 쓸 수 없습니다")])
def test_a_folder_that_cannot_be_used_is_explained_before_the_server_opens(tmp_path, way, why):
    """까닭과 할 일을 한두 줄로 알려 주고, 시키는 대로 하면 새로 시작할 수 있다. 있던 파일은 그대로 남는다."""
    folder, old = tmp_path / "data", tmp_path / "old"
    file = used(folder)
    spoil(file, way)
    with pytest.raises(SystemExit) as end:
        claim(folder)
    told = str(end.value)
    assert why in told and str(file) in told and told.count("\n") == 1 and "이름을 바꿔 두고" in told
    folder.chmod(0o755)
    before = {p.name: p.stat().st_size for p in folder.iterdir()}
    folder.rename(old)
    assert claim(folder)
    assert Saved(folder / "studio.db").get("mine") is None
    assert {p.name: p.stat().st_size for p in old.iterdir()} == before


def test_a_folder_that_cannot_be_made_is_explained(tmp_path):
    (tmp_path / "data").touch()
    with pytest.raises(SystemExit, match="자료 폴더에 쓸 수 없습니다.*data.*File exists"):
        claim(tmp_path / "data")


def test_a_sound_folder_is_left_as_it_was(tmp_path):
    file = used(tmp_path / "data")
    before = Saved(file).rows("SELECT * FROM notes")
    claim(tmp_path / "data").close()
    after = Saved(file)
    assert (after.rows("SELECT * FROM notes"), after.get("mine")) == (before, "내 전략")


@pytest.mark.parametrize("text, on", [("1", True), ("True", True), ("YES", True), (" on ", True), ("0", False), ("FALSE", False),
                                      ("no", False), ("Off", False)])
def test_secure_accepts_the_words_of_the_collector(text, on):
    assert config._switch("CLICKHOUSE_SECURE", text) is on


def test_an_unknown_word_does_not_quietly_turn_encryption_off():
    with pytest.raises(SystemExit, match="CLICKHOUSE_SECURE.*ture"):
        config._switch("CLICKHOUSE_SECURE", "ture")
