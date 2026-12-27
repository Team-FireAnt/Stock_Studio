"""언어의 API. 화면이 보내는 요청 그대로 부른다."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_alchemy import EXAMPLES, HYNIX, STOCKS, env, on

from app.alchemy import dictionary
from app.api import alchemy


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(alchemy.router, prefix="/api")
    app.state.svc = SimpleNamespace(universe=STOCKS, compile_env=env, check_symbol="005930")
    return TestClient(app)


def test_compile_reads_the_stock_on_the_chart(client):
    source = on("signal up = close > open")
    found = client.post("/api/alchemy/compile", json={"source": source, "symbol": HYNIX}).json()
    assert found["ok"] and found["symbols"] == [{"symbol": HYNIX, "name": "SK하이닉스", "market": "KOSPI", "role": "watch"}]
    no_chart = client.post("/api/alchemy/compile", json={"source": source}).json()
    assert [d["code"] for d in no_chart["diagnostics"]] == ["E_STOCK"]


def test_a_draft_without_a_stop_loss_already_tells_its_stocks_and_bars(client):
    """만들고 있는 전략의 차트를 띄우려면 아직 돌릴 수 없는 코드의 종목도 알아야 한다."""
    draft = EXAMPLES["1-follow-leader"].replace("bar_close(1m)", "bar_close(5m)")
    draft = "\n".join(line for line in draft.splitlines() if "stop_loss" not in line)
    found = client.post("/api/alchemy/compile", json={"source": draft}).json()
    assert [d["code"] for d in found["diagnostics"]] == ["E_STOP_LOSS"] and not found["watches"]
    assert (found["interval"], [(s["name"], s["role"]) for s in found["symbols"]]) == (
        5, [("SK하이닉스", "watch"), ("한미반도체", "trade")])
    unread = client.post("/api/alchemy/compile", json={"source": draft.replace("target.close", "target.clsoe")}).json()
    assert unread["symbols"] == []  # 읽지 못한 문장이 있으면 무엇을 사는지 모른다


def test_broken_code_is_an_answer_and_not_a_failure(client):
    reply = client.post("/api/alchemy/compile", json={"source": "on candle(1m):\n    buy(stock, 10주)", "symbol": HYNIX})
    assert reply.status_code == 200 and not reply.json()["ok"]
    assert {fix["label"] for d in reply.json()["diagnostics"] for fix in d["fixes"]}


def test_dictionary(client):
    assert client.get("/api/alchemy/dictionary").json() == dictionary()


def test_share_form_shows_what_is_left_out(client):
    found = client.post("/api/alchemy/share-form", json={"source": EXAMPLES["1-follow-leader"]}).json()
    assert len(found["removed"]) == 3 and "buy(" not in found["source"] and "highlight(" in found["source"]
    reply = client.post("/api/alchemy/share-form", json={"source": on("highlight(clse > open)")})
    assert reply.status_code == 422 and "오류를 먼저 고쳐 주세요" in reply.json()["detail"]
