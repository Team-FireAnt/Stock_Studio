import sys
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import live
from history import SEOUL
from live import Live
from replay import create_app
from strategy_live import find_kind, merge_results

# 진짜 VM 대신 켜는 프로그램. 봉마다 체결 하나를 내고, 042700에는 늘 기다리는 주문이 있다.
FAKE_VM = f"""#!{sys.executable}
import json, sys
source = open(sys.argv[1], encoding="utf-8").read()
def tell(**new):
    print(json.dumps({{"ok": True, "code": None, "interval": "1m", "return_pct": None, "trade_count": 0, "plots": [], "markers": [],
                       "hlines": [], "signals": [], "fills": [], "unfilled": [], "equity": [], "trace": [], "errors": []}} | new), flush=True)
if source == "틀린 전략":
    tell(ok=False, errors=[{{"line": 3, "column": 5, "type": "E_PARSE", "message": "괄호가 닫히지 않았어요"}}])
    sys.exit(1)
sys.stdin.readline()
tell(signals=sys.argv[2:])
count = 0
for line in sys.stdin:
    cells = line.rstrip("\\n").split("\\t")
    if "멈추는 전략" in source:
        tell(ok=False, errors=[{{"message": "봉이 잘못됐어요"}}])
        sys.exit(1)
    count += 1
    order = {{"pending_order": {{"side": "buy", "shares": 1}}}} if cells[9] == "042700" else {{}}
    tell(trade_count=count, fills=[{{"code": cells[9], "price": cells[5]}}], equity=[{{"bar_close_time": cells[1], "value": count}}], **order)
if count:
    tell(trade_count=count, unfilled=["end_of_data"])
"""

BODY = {"source": "buy(1주)", "codes": ["095610", "042700"], "leader": "000660", "cash": 1000, "fee_pct": 0.015}
OPENED = datetime.now(SEOUL).replace(second=0, microsecond=0)


def candle(minute, code, close):
    opened = OPENED + timedelta(minutes=minute)
    return {"code": code, "time": opened.isoformat(), "bar_close_time": (opened + timedelta(minutes=1)).isoformat(), "open": close,
            "high": close, "low": close, "close": close, "volume": 1, "traded_value": close, "prev_close": 100}


@pytest.fixture
def market():
    return [candle(0, "042700", 10), candle(0, "095610", 20), candle(0, "000660", 30)]


@pytest.fixture
def client(tmp_path, monkeypatch, market):
    path = tmp_path / "alchemy-vm"
    path.write_text(FAKE_VM, encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("ALCHEMY_VM", str(path))
    monkeypatch.delenv("GRAPH_SERVER", raising=False)
    monkeypatch.setattr(live, "next_read_time", lambda now, delay: now + timedelta(seconds=0.05))
    nothing = lambda *_: []  # noqa: E731

    def load(day, codes):
        return [dict(bar) for bar in market if bar["code"] in codes]

    app = create_app(nothing, Live(load, nothing, nothing, nothing, now=lambda: OPENED), key="열쇠")
    with TestClient(app) as client:
        client.params = {"key": "열쇠"}
        yield client


def turn_on(client, **change):
    return client.post("/strategy/live", json=BODY | change)


def wait_for(client, strategy_id, is_ready, after=0):
    for _ in range(100):
        answer = client.get(f"/strategy/live/{strategy_id}", params={"after": after}).json()
        if is_ready(answer):
            return answer
        time.sleep(0.05)
    raise AssertionError(answer)


def list_fills(answer):
    return [(fill["code"], fill["price"]) for fill in answer["result"]["fills"]]


def test_gives_only_new_results_and_keeps_waiting_orders(client, market):
    strategy_id = turn_on(client).json()["id"]
    first = wait_for(client, strategy_id, lambda answer: len(answer["result"]["fills"]) == 2)
    assert list_fills(first) == [("095610", "20"), ("042700", "10")]  # codes에 적힌 순서
    assert [point["value"] for point in first["result"]["equity"]] == [2]  # 같은 시각은 마지막 값만
    assert first["pending_orders"] == [{"code": "042700", "side": "buy", "shares": 1}]

    market += [candle(1, "095610", 21)]
    second = wait_for(client, strategy_id, lambda answer: answer["result"]["fills"], after=first["next"])
    assert list_fills(second) == [("095610", "21")]
    assert second["pending_orders"] == first["pending_orders"]  # 다른 종목의 주문은 그대로 기다린다
    empty = client.get(f"/strategy/live/{strategy_id}", params={"after": second["next"]}).json()
    assert (empty["result"]["fills"], empty["result"]["trade_count"], empty["next"]) == ([], 3, second["next"])


def test_trades_with_the_account_only_after_turning_on(client):
    before = int(time.time())
    strategy_id = turn_on(client).json()["id"]
    options = client.get(f"/strategy/live/{strategy_id}").json()["result"]["signals"]
    assert options[:-1] == ["--stream", "--cash", "1000", "--fee", "0.015000", "--tax", "0.000000", "--trade-from"]
    assert before <= int(options[-1]) <= time.time()


def test_one_strategy_of_each_kind(client):
    trade = turn_on(client).json()["id"]
    assert turn_on(client).status_code == 409
    chart = turn_on(client, source='plot("buy(", close) // sell(1주)').json()["id"]
    listed = client.get("/strategy/live").json()["strategies"]
    assert [(item["id"], item["kind"], item["state"], item["codes"]) for item in listed] == [
        (trade, "trade", "on", BODY["codes"]), (chart, "chart", "on", BODY["codes"])]

    client.delete(f"/strategy/live/{trade}")
    newer = turn_on(client).json()["id"]
    assert client.get(f"/strategy/live/{trade}").status_code == 404
    assert client.get(f"/strategy/live/{newer}").json()["state"] == "on"


def test_turning_off_cancels_waiting_orders_and_keeps_results(client):
    strategy_id = turn_on(client).json()["id"]
    seen = wait_for(client, strategy_id, lambda answer: len(answer["result"]["fills"]) == 2)
    ended = client.delete(f"/strategy/live/{strategy_id}", params={"after": seen["next"]}).json()
    assert (ended["state"], ended["pending_orders"], ended["result"]["unfilled"]) == ("off", [], ["end_of_data"])
    assert client.delete(f"/strategy/live/{strategy_id}").json()["result"]["unfilled"] == ["end_of_data"]  # 두 번 꺼도 같다


def test_tells_why_it_did_not_start_or_stopped(client):
    wrong = turn_on(client, source="틀린 전략").json()
    assert (wrong["ok"], wrong["id"], wrong["errors"][0]["line"]) == (False, None, 3)
    assert client.get("/strategy/live").json() == {"strategies": []}

    strategy_id = turn_on(client, source="멈추는 전략 buy(1주)").json()["id"]
    stopped = wait_for(client, strategy_id, lambda answer: answer["state"] == "error")
    assert stopped["errors"][0] == {"line": None, "column": None, "type": "E_RUN", "message": "봉이 잘못됐어요"}
    assert turn_on(client).json()["ok"]  # 멈춘 전략은 새 전략을 막지 않는다


def test_refuses_wrong_requests(client):
    assert turn_on(client, codes=["042700", "042700"]).status_code == 422
    assert turn_on(client, cash=0).status_code == 422
    assert client.get("/strategy/live", params={"key": "틀림"}).status_code == 403
    assert client.get("/strategy/live/없는번호").status_code == 404
    assert turn_on(client, source="contains_stock(leader.suppliers, stock)").status_code == 502


def test_lets_the_browser_turn_off(client):
    allowed = client.options("/strategy/live/1", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE"})
    assert allowed.status_code == 200


def test_find_kind():
    assert find_kind("sell (all)") == "trade"
    assert find_kind('signal("buy(")\n// buy(1주)') == "chart"


def test_merges_lines_by_stock_and_order():
    def result(code, *values):
        return {"code": None, "interval": "1m", "return_pct": None, "trade_count": 0,
                "plots": [{"code": code, "name": "선", "points": [value]} for value in values]}

    merged = merge_results([result("A", 1, 2), result("B", 3), result("A", 4, 5)])
    assert [(plot["code"], plot["points"]) for plot in merged["plots"]] == [("A", [1, 4]), ("A", [2, 5]), ("B", [3])]
