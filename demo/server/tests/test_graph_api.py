"""지식 그래프 API: 맞게 물으면 서비스에 그대로 넘기고, 잘못 물으면 무엇을 고칠지 한국어로 알려 주는지."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import graph as api
from app.market import universe


class Asked:
    """그래프 서비스 대신 쓴다. 무엇을 물었는지 그대로 돌려준다."""

    def graph(self, *args):
        return {"graph": args}

    def history(self, *args):
        return {"history": args}


async def run(fn, *args):
    return fn(*args)


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(api.router, prefix="/api")
    app.state.svc = SimpleNamespace(universe=universe.load_bundled(), db=SimpleNamespace(run=run), graph=Asked())
    return TestClient(app)


@pytest.mark.parametrize("path, asked", [
    ("000660", {"graph": ["000660", None]}),
    ("000660?at=1797985860", {"graph": ["000660", 1_797_985_860]}),
    ("000660/history/042700", {"history": ["000660", "042700", 3.0, 1.0, 30]}),
    ("000660/history/042700?leader_pct=2.5&follow_pct=0.5&within_min=180", {"history": ["000660", "042700", 2.5, 0.5, 180]}),
])
def test_passes_the_question_on(client, path, asked):
    reply = client.get(f"/api/graph/{path}")
    assert (reply.status_code, reply.json()) == (200, asked)


@pytest.mark.parametrize("path, status, told", [
    ("999999", 404, "999999 종목이 없어요"),
    ("999999/history/000660", 404, "999999 종목이 없어요"),
    ("000660/history/999999", 404, "999999 종목이 없어요"),
    ("000660?at=5", 422, "시각이 올바르지 않아요"),
    ("000660/history/000660", 422, "서로 다른 두 종목"),
    ("000660/history/042700?leader_pct=0", 422, "0보다 크고 30% 이하"),
    ("000660/history/042700?leader_pct=30.1", 422, "0보다 크고 30% 이하"),
    ("000660/history/042700?follow_pct=-1", 422, "0보다 크고 30% 이하"),
    ("000660/history/042700?follow_pct=nan", 422, "0보다 크고 30% 이하"),
    ("000660/history/042700?within_min=0", 422, "1분에서 180분 사이"),
    ("000660/history/042700?within_min=181", 422, "1분에서 180분 사이"),
])
def test_wrong_question_is_answered_with_what_to_fix(client, path, status, told):
    reply = client.get(f"/api/graph/{path}")
    assert reply.status_code == status and told in reply.json()["detail"]
