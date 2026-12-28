import sys

import pytest
from fastapi.testclient import TestClient

import history
import strategy_requests
from live import Live
from replay import create_app

# 진짜 VM 대신 켜는 프로그램. 봉마다 선의 점 하나를 내고, 첫 봉에는 기준선을 낸다.
FAKE_VM = f"""#!{sys.executable}
import json, sys, time
source = open(sys.argv[1], encoding="utf-8").read()
if source == "틀린 전략":
    print(json.dumps({{"ok": False, "errors": [{{"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}}]}}), flush=True)
    sys.exit(1)
if source == "끝나지 않는 전략":
    time.sleep(60)
def tell(**new):
    print(json.dumps({{"ok": True, "code": "042700", "interval": "1m", "return_pct": None, "trade_count": 0, "plots": [], "markers": [],
                       "hlines": [], "signals": [], "fills": [], "unfilled": [], "errors": []}} | new), flush=True)
sys.stdin.readline()
tell()
for count, line in enumerate(sys.stdin, 1):
    cells = line.rstrip("\\n").split("\\t")
    if source == "꺼지는 전략":
        sys.exit(1)
    points = [{{"bar_close_time": cells[1], "value": int(cells[5])}}]
    tell(plots=[{{"name": "a", "color": "", "panel": "", "unit": "원", "points": points}}], hlines=[1] if count == 1 else [],
         trade_count=count, pending_order={{"side": "buy"}}, signals=[cells[-3:]])
if source == "주문이 남는 전략":
    tell(unfilled=["end_of_data"], trade_count=9)
"""


@pytest.fixture(autouse=True)
def fake_vm(tmp_path, monkeypatch):
    path = tmp_path / "alchemy-vm"
    path.write_text(FAKE_VM, encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("ALCHEMY_VM", str(path))
    monkeypatch.delenv("GRAPH_SERVER", raising=False)


@pytest.fixture
def asked(monkeypatch):
    days = []

    def read_day(day, minutes, code):
        days.append((day.isoformat(), code))
        return [{"code": code, "time": f"{day}T09:0{minute}:00+09:00", "bar_close_time": f"{day}T09:0{minute + 1}:00+09:00",
                 "open": minute, "high": minute, "low": minute, "close": day.day * 10 + minute, "volume": 1, "traded_value": 1,
                 "prev_close": 100} for minute in range(2)]
    monkeypatch.setattr(history, "_read_day", read_day)
    return days


@pytest.fixture
def client():
    nothing = lambda *_: []  # noqa: E731
    return TestClient(create_app(nothing, Live(nothing, nothing, nothing, nothing), key="열쇠"))


def post(client, path, **body):
    return client.post(path, params={"key": "열쇠"}, json=body)


RUN = {"source": "전략", "code": "042700", "leader": None, "from": "2026-12-22", "to": "2026-12-24"}


def test_check(client):
    assert post(client, "/strategy/check", source="전략").json() == {"ok": True, "interval": "1m", "errors": []}
    assert post(client, "/strategy/check", source="틀린 전략").json() == {"ok": False, "interval": None, "errors": [
        {"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}]}


def test_run_joins_days_into_one_result(client, asked):
    result = post(client, "/strategy/run", **RUN).json()
    assert asked == [("2026-12-22", "042700"), ("2026-12-23", "042700"), ("2026-12-24", "042700")]
    assert [point["value"] for point in result["plots"][0]["points"]] == [220, 221, 230, 231, 240, 241]
    assert (len(result["plots"]), result["hlines"], result["trade_count"]) == (1, [1], 6)
    assert "pending_order" not in result


def test_run_gives_the_leader_and_the_cancelled_order(client, asked):
    result = post(client, "/strategy/run", **RUN | {"source": "주문이 남는 전략", "leader": "000660", "from": "2026-12-24"}).json()
    assert result["signals"] == [["000660", "240", "100"], ["000660", "241", "100"]]
    assert (result["unfilled"], result["trade_count"]) == (["end_of_data"], 9)


def test_run_tells_what_is_wrong_in_the_same_shape(client, asked, monkeypatch):
    good = post(client, "/strategy/run", **RUN).json()
    wrong = post(client, "/strategy/run", **RUN | {"source": "틀린 전략"}).json()
    stopped = post(client, "/strategy/run", **RUN | {"source": "꺼지는 전략"}).json()
    empty = post(client, "/strategy/run", **RUN | {"from": "2026-12-19", "to": "2026-12-20"}).json()  # 주말
    for bad in (wrong, stopped, empty):
        assert bad.keys() == good.keys() and bad["ok"] is False
    assert wrong["errors"][0]["line"] == 3
    assert (stopped["errors"][0]["line"], stopped["errors"][0]["type"]) == (None, "E_RUN")
    assert "봉이 없습니다" in empty["errors"][0]["message"]


@pytest.mark.parametrize("change", [{"from": "2026-12-10"}, {"to": "2026-12-21"}, {"to": "2027-02-01"}, {"code": "42700"}])
def test_run_refuses_wrong_requests(client, asked, change):
    assert post(client, "/strategy/run", **RUN | change).status_code == 422
    assert asked == []


def test_run_needs_the_graph_server_only_for_relations(client, asked):
    related = RUN | {"source": "contains_stock(leader.suppliers, stock)", "leader": "000660"}
    assert post(client, "/strategy/run", **related).status_code == 502
    assert asked == []


def test_run_gives_up_and_turns_off_the_vm(client, asked, monkeypatch):
    monkeypatch.setattr(strategy_requests, "TIMEOUT_SECONDS", 0.5)
    assert post(client, "/strategy/run", **RUN | {"source": "끝나지 않는 전략"}).status_code == 504
    assert post(client, "/strategy/check", source="끝나지 않는 전략").status_code == 504


def test_needs_the_key_and_lets_the_browser_ask(client):
    for path in ("/strategy/check", "/strategy/run"):
        assert client.post(path, json=RUN).status_code == 403
    allowed = client.options("/strategy/run", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert allowed.status_code == 200
