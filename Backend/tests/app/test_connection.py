"""증권사 계좌 연결(FE-ACCT-02~06). 연결할 수 있는 것은 지어낸 "시험 증권사"뿐이다."""

from __future__ import annotations

import logging

import pytest
from cryptography.exceptions import InvalidTag

from app import brokers, db
from app.brokers.keys import KeyBox
from tests.app.conftest import Person
from tests.app.standins import CHIP, MarketServer
from tests.app.test_orders import order

KEYS = {"app_key": "TEST-my-key", "app_secret": "my-secret-value", "account_no": "12345678"}


async def connect(person: Person, expect: int = 200, **changes):
    return await person.post("/api/connection", {"broker": "sample", "values": KEYS, "confirmed": True} | changes, expect)


async def test_starts_with_the_mock_account(me: Person) -> None:
    found = await me.get("/api/connection")
    assert (found["kind"], found["broker"], found["connected_t"]) == ("mock", None, None)
    names = [broker["name"] for broker in found["brokers"]]
    assert names == ["한국투자증권", "키움증권", "토스증권", "LS증권", "시험 증권사"]
    assert all(broker["fields"] for broker in found["brokers"])


@pytest.mark.parametrize("broker", ["korea_investment", "kiwoom", "toss", "ls"])
async def test_real_brokers_say_they_are_not_ready(me: Person, database: db.Database, broker: str) -> None:
    refused = await connect(me, 409, broker=broker)
    assert refused["error"]["code"] == "not_available" and "저장하지 않았어요" in refused["error"]["message"]
    async with database.begin() as conn:
        assert await db.value(conn, "SELECT count(*) FROM broker_keys") == 0
    assert (await me.get("/api/connection"))["kind"] == "mock"


async def test_connect_and_disconnect(me: Person, market_server: MarketServer) -> None:
    await me.post("/api/orders", order(shares=1))
    mock = await me.get("/api/account")
    connected = await connect(me)
    assert (connected["kind"], connected["broker"]) == ("real", "sample") and connected["connected_t"]
    real = await me.get("/api/account")
    assert (real["kind"], real["broker"], real["start_cash"], real["cash"]) == ("real", "sample", None, 20_000_000)
    assert {row["code"]: row["shares"] for row in real["holdings"]} == {CHIP: 10, "990040": 25}
    placed = await me.post("/api/orders", order(shares=1))
    assert placed["account"] == "real"
    assert (await connect(me, 409))["error"]["code"] == "already_connected"
    assert (await me.post("/api/account/reset", expect=409))["error"]["code"] == "not_mock"

    waiting = await me.post("/api/orders", order(shares=1, price=60_000))
    assert (await me.delete("/api/connection"))["kind"] == "mock"
    assert await me.get("/api/account") == mock
    listed = {row["id"]: row for row in (await me.get("/api/orders"))["orders"]}
    assert listed[waiting["id"]]["status"] == "cancelled" and len(listed) == 3
    # 다시 연결하면 그 계좌의 앞선 모습이 이어진다.
    await connect(me)
    assert (await me.get("/api/account"))["cash"] < 20_000_000


async def test_confirmation_and_every_field_are_needed(me: Person) -> None:
    assert (await connect(me, 422, confirmed=False))["error"]["code"] == "needs_confirm"
    assert "앱 비밀 키" in (await connect(me, 422, values=KEYS | {"app_secret": " "}))["error"]["message"]
    assert (await connect(me, 422, values=KEYS | {"app_key": "real-looking-key"}))["error"]["code"] == "bad_key"
    assert (await connect(me, 422, broker="nobody"))["error"]["code"] == "bad_input"


async def test_keys_are_sealed_and_never_shown(me: Person, other: Person, database: db.Database, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    shown = str(await connect(me)) + str(await me.get("/api/connection")) + str(await me.get("/api/account"))
    async with database.begin() as conn:
        sealed = bytes(await db.value(conn, "SELECT sealed FROM broker_keys"))
    for secret in ("TEST-my-key", "my-secret-value"):
        assert secret not in shown and secret not in caplog.text and secret.encode() not in sealed
    box = KeyBox("test key secret")
    assert box.open(sealed, user_id=me.id, broker="sample") == KEYS
    with pytest.raises(InvalidTag):
        box.open(sealed, user_id=other.id, broker="sample")
    with pytest.raises(InvalidTag):
        KeyBox("another secret").open(sealed, user_id=me.id, broker="sample")
    await me.delete("/api/connection")
    async with database.begin() as conn:
        assert await db.value(conn, "SELECT count(*) FROM broker_keys") == 0


def test_the_made_up_broker_is_only_for_sample_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MARKET_SOURCE", "ls")
    assert "sample" not in brokers.available_brokers()
