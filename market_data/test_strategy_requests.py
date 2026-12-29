import sys

import pytest
from fastapi.testclient import TestClient

import history
import strategy_requests
from candles import TSV_COLUMNS
from live import Live
from replay import create_app

# 진짜 VM 대신 켜는 프로그램. 받은 옵션과 봉을 그대로 돌려줘서 무엇을 넣었는지 볼 수 있다.
FAKE_VM = f"""#!{sys.executable}
import json, sys, time
source = open(sys.argv[1], encoding="utf-8").read()
def tell(**new):
    print(json.dumps({{"ok": True, "code": None, "interval": "1m", "return_pct": None, "trade_count": 0, "plots": [], "markers": [],
                       "hlines": [], "signals": [], "fills": [], "unfilled": [], "equity": [], "trace": [], "errors": []}} | new), flush=True)
if source == "틀린 전략":
    tell(ok=False, trade_count=None, interval=None,
         errors=[{{"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}}])
    sys.exit(1)
if source == "꺼지는 전략":
    sys.exit(1)
if source == "끝나지 않는 전략":
    time.sleep(60)
if sys.argv[2] == "--stream":
    sys.stdin.readline()
    tell()
else:
    rows = [line.rstrip("\\n").split("\\t") for line in open(sys.argv[2], encoding="utf-8")]
    tell(plots=rows, signals=sys.argv[3:])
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


RUN = {"source": "전략", "codes": ["042700"], "leader": None, "from": "2026-12-22", "to": "2026-12-24", "cash": 1000}


def test_check(client):
    assert post(client, "/strategy/check", source="전략").json() == {"ok": True, "interval": "1m", "errors": []}
    assert post(client, "/strategy/check", source="틀린 전략").json() == {"ok": False, "interval": None, "errors": [
        {"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}]}


def test_run_gives_every_day_to_one_vm(client, asked):
    result = post(client, "/strategy/run", **RUN).json()
    assert asked == [("2026-12-22", "042700"), ("2026-12-23", "042700"), ("2026-12-24", "042700")]
    assert result["plots"][0] == list(TSV_COLUMNS)
    assert [row[5] for row in result["plots"][1:]] == ["220", "221", "230", "231", "240", "241"]


def test_run_mixes_stocks_by_time_and_adds_the_leader(client, asked):
    result = post(client, "/strategy/run", **RUN | {"codes": ["095610", "042700"], "leader": "000660", "from": "2026-12-24"}).json()
    # 같은 시각에는 codes에 적힌 순서이고, 기준 종목은 줄이 아니라 열로만 들어간다
    assert [(row[5], row[9]) for row in result["plots"][1:]] == [
        ("240", "095610"), ("240", "042700"), ("241", "095610"), ("241", "042700")]
    assert [row[-3:] for row in result["plots"][1:]] == [["000660", "240", "100"]] * 2 + [["000660", "241", "100"]] * 2


def test_run_gives_the_account_to_the_vm(client, asked):
    result = post(client, "/strategy/run", **RUN | {"fee_pct": 0.015, "tax_pct": 0.00001}).json()
    assert result["signals"] == ["--json", "--cash", "1000", "--fee", "0.015000", "--tax", "0.000010"]


def test_run_asks_the_vm_for_conditions_of_each_candle(client, asked):
    trace = {"code": "042700", "from": "2026-12-24T09:01:00+09:00", "to": "2026-12-24T09:02:00"}  # 시간대를 빼면 한국 시각
    result = post(client, "/strategy/run", **RUN | {"trace": trace}).json()
    assert result["signals"][-4:] == ["--trace", "042700", "1798070460", "1798070520"]


def test_run_tells_what_is_wrong_in_the_same_shape(client, asked, monkeypatch):
    good = post(client, "/strategy/run", **RUN).json()
    wrong = post(client, "/strategy/run", **RUN | {"source": "틀린 전략"}).json()
    stopped = post(client, "/strategy/run", **RUN | {"source": "꺼지는 전략"}).json()
    empty = post(client, "/strategy/run", **RUN | {"from": "2026-12-19", "to": "2026-12-20"}).json()  # 주말
    for bad in (wrong, stopped, empty):
        assert bad.keys() == good.keys() and bad["ok"] is False
    assert wrong["errors"][0]["line"] == 3
    assert (stopped["errors"][0]["line"], stopped["errors"][0]["type"]) == (None, "E_RUN")
    assert "봉이 없는 종목" in empty["errors"][0]["message"]


@pytest.mark.parametrize("change", [{"from": "2026-12-10"}, {"to": "2026-12-21"}, {"to": "2027-02-01"}, {"codes": ["42700"]}, {"codes": []},
                                    {"codes": ["042700", "042700"]}, {"codes": [f"{n:06}" for n in range(10)], "to": "2026-12-30"},
                                    {"trace": {"code": "000660", "from": "2026-12-24T09:01:00", "to": "2026-12-24T09:02:00"}},
                                    {"trace": {"code": "042700", "from": "2026-12-24T09:02:00", "to": "2026-12-24T09:01:00"}},
                                    {"cash": 0}, {"cash": 10**15}, {"fee_pct": -1}, {"tax_pct": 100}])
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
