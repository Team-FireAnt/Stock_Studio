import sys

import pytest
from fastapi.testclient import TestClient

import history
import stored_candles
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
                       "hlines": [], "signals": [], "fills": [], "unfilled": [], "equity": [], "trace": [], "errors": []}} | new, separators=(",", ":")), flush=True)
if source == "틀린 전략":
    tell(ok=False, trade_count=None, interval=None,
         errors=[{{"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}}])
    sys.exit(1)
if source == "꺼지는 전략":
    sys.exit(1)
if source == "5분봉 전략":
    tell = lambda tell=tell, **new: tell(**{{"interval": "5m"}} | new)
if source == "끝나지 않는 전략":
    time.sleep(60)
if sys.argv[2] == "--stream":
    sys.stdin.readline()
    tell()
else:
    rows = [line.rstrip("\\n").split("\\t") for line in open(sys.argv[2], encoding="utf-8")]
    tell(plots=[] if "--no-drawings" in sys.argv else rows, signals=sys.argv[3:])
"""


@pytest.fixture(autouse=True)
def fake_vm(tmp_path, monkeypatch):
    path = tmp_path / "alchemy-vm"
    path.write_text(FAKE_VM, encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("ALCHEMY_VM", str(path))
    monkeypatch.delenv("GRAPH_SERVER", raising=False)


@pytest.fixture
def asked(monkeypatch, stored):
    """체결로 봉을 만드는 데이터베이스 대신, 묻는 날마다 봉 두 개를 준다."""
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


RUN = {"source": "전략", "codes": ["042700"], "leader": None, "from": "2026-12-28", "to": "2026-12-29", "cash": 1000}


def test_check(client):
    assert post(client, "/strategy/check", source="전략").json() == {"ok": True, "interval": "1m", "errors": []}
    assert post(client, "/strategy/check", source="틀린 전략").json() == {"ok": False, "interval": None, "errors": [
        {"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}]}


def test_run_gives_every_day_to_one_vm(client, asked):
    result = post(client, "/strategy/run", **RUN).json()
    assert asked == [("2026-12-28", "042700"), ("2026-12-29", "042700")]
    assert result["plots"][0] == list(TSV_COLUMNS)
    assert [row[5] for row in result["plots"][1:]] == ["280", "281", "290", "291"]


def test_run_mixes_stocks_by_time_and_adds_the_leader(client, asked):
    result = post(client, "/strategy/run", **RUN | {"codes": ["095610", "042700"], "leader": "000660", "from": "2026-12-29"}).json()
    # 같은 시각에는 codes에 적힌 순서이고, 기준 종목은 줄이 아니라 열로만 들어간다
    assert [(row[5], row[9]) for row in result["plots"][1:]] == [
        ("290", "095610"), ("290", "042700"), ("291", "095610"), ("291", "042700")]
    assert [row[-3:] for row in result["plots"][1:]] == [["000660", "290", "100"]] * 2 + [["000660", "291", "100"]] * 2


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
    empty = post(client, "/strategy/run", **RUN | {"from": "2026-12-26", "to": "2026-12-27"}).json()  # 주말
    for bad in (wrong, stopped, empty):
        assert bad.keys() == good.keys() and bad["ok"] is False
    assert wrong["errors"][0]["line"] == 3
    assert (stopped["errors"][0]["line"], stopped["errors"][0]["type"]) == (None, "E_RUN")
    assert "봉이 없는 종목" in empty["errors"][0]["message"]


@pytest.mark.parametrize("change", [{"from": "2026-01-01"}, {"to": "2026-12-21"}, {"to": "2027-06-01"}, {"codes": ["42700"]}, {"codes": []},
                                    {"codes": ["042700", "042700"]}, {"codes": [f"{n:06}" for n in range(20)], "to": "2026-12-31"},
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


@pytest.fixture
def stored(monkeypatch):
    """저장된 1분봉을 읽는 데이터베이스 대신, 묻는 달마다 종목마다 봉 하나를 준다."""
    asked = []

    def query_text(sql, codes, **parameters):
        asked.append(parameters)
        opened = parameters["param_since"] + 9 * 3600
        text = ""
        for place, code in enumerate(codes):
            row = [opened, opened + 60 * parameters["param_minutes"], 1, 2, 1, 100 + place, 5, 500, 90 + place, code]
            text += "\t".join(map(str, row)) + "\n"
        return text

    monkeypatch.setattr(stored_candles, "query_text", query_text)
    monkeypatch.setattr(stored_candles, "query", lambda sql, codes, **_: iter([{"code": code} for code in codes if code == "000001"]))
    return asked


def test_a_long_run_reads_stored_candles_and_drops_the_lines(client, asked, stored):
    result = post(client, "/strategy/run", **RUN | {"from": "2026-01-02", "to": "2026-12-24"}).json()
    assert result["ok"] and result["plots"] == [] and result["signals"][0] == "--json"
    assert asked == [] and len(stored) == 12
    for before, after in zip(stored, stored[1:]):  # 달 사이에 빠지거나 겹치는 날이 없다
        assert before["param_until"] == after["param_since"]


def test_an_old_day_keeps_the_lines_and_adds_the_leader(client, asked, stored):
    day = {"codes": ["095610", "042700"], "leader": "000660", "from": "2026-03-05", "to": "2026-03-05"}
    rows = post(client, "/strategy/run", **RUN | day).json()["plots"]
    assert rows[0][-3:] == ["leader.ticker", "leader.close", "leader.prev_day_close"]
    assert [row[9:] for row in rows[1:]] == [["095610", "000660", "102", "92"], ["042700", "000660", "102", "92"]]


def test_stored_candles_are_followed_by_the_days_made_from_trades(client, asked, stored):
    days = {"from": "2026-12-24", "leader": "000660"}
    rows = post(client, "/strategy/run", **RUN | days).json()["plots"][1:]
    assert len(stored) == 1 and stored[0]["param_until"] == 1798124400  # 12월 25일 0시
    assert {day for day, _ in asked} == {"2026-12-28", "2026-12-29"}
    assert rows[0][5] == "100" and [row[5] for row in rows[-4:]] == ["280", "281", "290", "291"]
    assert [int(row[0]) for row in rows] == sorted(int(row[0]) for row in rows)


def test_a_leader_can_be_traded_too(client, stored):
    day = {"codes": ["095610", "000660"], "leader": "000660", "from": "2026-03-05", "to": "2026-03-05"}
    assert [row[9:] for row in post(client, "/strategy/run", **RUN | day).json()["plots"][1:]] == [
        ["095610", "000660", "101", "91"], ["000660", "000660", "101", "91"]]


def test_the_strategy_chooses_the_length_of_candles(client, stored, monkeypatch):
    many = {"codes": [f"{n:06}" for n in range(10, 30)], "from": "2026-01-02", "to": "2026-12-24"}
    assert post(client, "/strategy/run", **RUN | many | {"source": "5분봉 전략"}).json()["ok"]
    assert {parameters["param_minutes"] for parameters in stored} == {5}
    assert post(client, "/strategy/run", **RUN | many).json()["ok"]
    assert {parameters["param_minutes"] for parameters in stored} == {1, 5}


def test_refuses_a_stock_that_was_split(client, stored):
    result = post(client, "/strategy/run", **RUN | {"codes": ["042700", "000001"], "from": "2026-01-02"}).json()
    assert not result["ok"] and "000001" in result["errors"][0]["message"] and stored == []


def test_a_long_run_tells_when_there_are_no_candles_or_no_database(client, stored, monkeypatch):
    monkeypatch.setattr(stored_candles, "query_text", lambda *_, **__: "")
    assert "봉이 없는 종목" in post(client, "/strategy/run", **RUN | {"from": "2026-01-02", "to": "2026-12-24"}).json()["errors"][0]["message"]

    def fail(*_, **__):
        raise RuntimeError("ClickHouse 조회 실패")
    monkeypatch.setattr(stored_candles, "query_text", fail)
    assert post(client, "/strategy/run", **RUN | {"from": "2026-01-02", "to": "2026-12-24"}).status_code == 502


def test_run_leaves_out_the_drawings_when_asked(client, asked):
    whole = post(client, "/strategy/run", **RUN).json()
    small = post(client, "/strategy/run", **RUN | {"drawings": False}).json()
    assert whole["plots"] and small["plots"] == []
    assert small["signals"] == [*whole["signals"], "--no-drawings"]
