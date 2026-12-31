"""거래 헌법(FE-MY-03). 다섯 한도, 바꾸는 때, 막힌 주문의 목록"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app import constitution, db
from app.constitution import Usage, find_block
from tests.app.conftest import FakeClock, Person
from tests.app.standins import CHIP, SHIP, MarketServer
from tests.app.test_orders import FREE, order, set_limits

DEFAULTS = {"daily_buy": 5_000_000, "daily_loss": 300_000, "order_amount": 2_000_000, "stock_weight_pct": 30, "repeat_seconds": 30}


def usage(**values: Any) -> Usage:
    return Usage(**({"daily_buy": 0, "daily_loss": 0, "total": 10_000_000, "stock_amount": 0, "repeated_seconds_ago": None} | values))


@pytest.mark.parametrize(("used", "amount", "rule"), [
    (usage(), 2_000_000, None),
    (usage(), 2_000_001, "order_amount"),
    (usage(daily_buy=4_000_000), 1_000_000, None),
    (usage(daily_buy=4_000_000), 1_000_001, "daily_buy"),
    (usage(daily_loss=299_999), 1, None),
    (usage(daily_loss=300_000), 1, "daily_loss"),
    (usage(stock_amount=1_000_000), 2_000_000, None),
    (usage(stock_amount=1_000_001), 2_000_000, "stock_weight_pct"),
    (usage(repeated_seconds_ago=30), 1, None),
    (usage(repeated_seconds_ago=29.9), 1, "repeat_seconds"),
])
def test_each_limit_blocks_only_beyond_its_edge(used: Usage, amount: int, rule: str | None) -> None:
    block = find_block(DEFAULTS, used, amount, "미리내반도체")
    assert (block.rule if block else None) == rule
    if block:
        assert block.message.endswith("요.")


async def test_defaults_are_shown(me: Person) -> None:
    assert await me.get("/api/constitution") == {
        "limits": DEFAULTS, "pending": None, "used": {"daily_buy": 0, "daily_loss": 0}, "blocked": [],
    }


async def test_stricter_applies_now_and_looser_from_the_next_trading_day(me: Person, now: FakeClock) -> None:
    changed = await me.put("/api/constitution", {"limits": {"daily_buy": 3_000_000, "daily_loss": 500_000, "repeat_seconds": 60}})
    assert changed["limits"] == DEFAULTS | {"daily_buy": 3_000_000, "repeat_seconds": 60}
    # 12월 31일과 1월 1일은 쉬고 2일과 3일은 주말이다.
    assert changed["pending"] == {"limits": {"daily_loss": 500_000}, "from": "2027-01-04"}
    now.set(date(2027, 1, 4), 7, 59)
    assert (await me.get("/api/constitution"))["pending"] is not None
    now.set(date(2027, 1, 4), 8)
    later = await me.get("/api/constitution")
    assert later["pending"] is None and later["limits"]["daily_loss"] == 500_000


async def test_going_back_cancels_a_waiting_change(me: Person) -> None:
    await me.put("/api/constitution", {"limits": {"daily_buy": 9_000_000, "order_amount": 9_000_000}})
    changed = await me.put("/api/constitution", {"limits": {"daily_buy": 5_000_000}})
    assert changed["pending"]["limits"] == {"order_amount": 9_000_000}
    changed = await me.put("/api/constitution", {"limits": {"order_amount": 1_000_000}})
    assert changed["pending"] is None and changed["limits"]["order_amount"] == 1_000_000


@pytest.mark.parametrize("limits", [
    {}, {"daily_buy": -1}, {"daily_buy": "많이"}, {"stock_weight_pct": 101}, {"unknown": 1}, {"repeat_seconds": 1.5}, {"daily_loss": True},
])
async def test_bad_limits_are_refused(me: Person, limits: dict[str, Any]) -> None:
    assert (await me.put("/api/constitution", {"limits": limits}, 422))["error"]["code"] == "bad_input"


async def test_blocked_order_is_listed_and_not_placed(me: Person) -> None:
    refused = await me.post("/api/orders", order(shares=29), 409)
    assert refused["error"]["code"] == "blocked" and refused["rule"] == "order_amount"
    assert (await me.get("/api/orders"))["orders"] == []
    listed = (await me.get("/api/constitution"))["blocked"]
    assert len(listed) == 1 and set(listed[0]) == {"t", "code", "name", "shares", "price", "rule", "message", "source"}
    assert (listed[0]["name"], listed[0]["shares"], listed[0]["rule"], listed[0]["source"]) == ("미리내반도체", 29, "order_amount", "user")
    assert listed[0]["message"] == refused["error"]["message"]


async def test_daily_buy_counts_filled_and_waiting_orders(me: Person, database: db.Database) -> None:
    await set_limits(database, me.id, daily_buy=1_000_000)
    await me.post("/api/orders", order(shares=5))
    await me.post("/api/orders", order(shares=5, price=60_000))
    assert (await me.get("/api/constitution"))["used"]["daily_buy"] == 5 * 70_100 + 5 * 60_000
    assert (await me.post("/api/orders", order(shares=5, price=70_000), 409))["rule"] == "daily_buy"
    # 취소하면 다시 쓸 수 있다.
    waiting = (await me.get("/api/orders", status="waiting"))["orders"][0]
    await me.delete(f"/api/orders/{waiting['id']}")
    await me.post("/api/orders", order(shares=5, price=70_000))


async def test_daily_loss_blocks_buying_but_never_selling(me: Person, database: db.Database, market_server: MarketServer) -> None:
    await set_limits(database, me.id, daily_loss=100_000)
    await me.post("/api/orders", order(shares=20))
    market_server.stocks[CHIP].price = 60_000
    assert (await me.get("/api/constitution"))["used"]["daily_loss"] > 100_000
    assert (await me.post("/api/orders", order(code=SHIP, shares=1), 409))["rule"] == "daily_loss"
    assert (await me.post("/api/orders", order(side="sell", shares=20)))["status"] == "filled"


async def test_yesterdays_loss_does_not_count_today(me: Person, database: db.Database, market_server: MarketServer, now: FakeClock) -> None:
    await set_limits(database, me.id, daily_loss=100_000)
    await me.post("/api/orders", order(shares=20))
    now.set(date(2027, 1, 4), 9)
    stock = market_server.stocks[CHIP]
    stock.price, stock.prev_close = 60_000, 60_000
    assert (await me.get("/api/constitution"))["used"]["daily_loss"] == 0
    assert (await me.get("/api/account"))["pnl"]["today"] == 0
    await me.post("/api/orders", order(code=SHIP, shares=1))


async def test_weight_counts_what_is_held_and_waiting(me: Person, database: db.Database) -> None:
    await set_limits(database, me.id, stock_weight_pct=10)
    await me.post("/api/orders", order(shares=7))
    await me.post("/api/orders", order(shares=6, price=60_000))
    refused = await me.post("/api/orders", order(shares=3, price=60_000), 409)
    assert refused["rule"] == "stock_weight_pct" and "미리내반도체가" in refused["error"]["message"]
    await me.post("/api/orders", order(code=SHIP, shares=40))


async def test_same_order_within_seconds_is_blocked(me: Person, database: db.Database, now: FakeClock) -> None:
    await set_limits(database, me.id, repeat_seconds=30)
    await me.post("/api/orders", order(shares=1))
    now.move(29)
    assert (await me.post("/api/orders", order(shares=1), 409))["rule"] == "repeat_seconds"
    await me.post("/api/orders", order(shares=2))
    now.move(2)
    await me.post("/api/orders", order(shares=1))
    # 파는 주문은 되풀이해도 막지 않는다.
    await me.post("/api/orders", order(side="sell", shares=1))
    await me.post("/api/orders", order(side="sell", shares=1))


async def test_amending_to_a_bigger_order_is_checked(me: Person, database: db.Database) -> None:
    placed = await me.post("/api/orders", order(shares=10, price=60_000))
    refused = await me.put(f"/api/orders/{placed['id']}", {"shares": 40}, 409)
    assert refused["rule"] == "order_amount"
    assert (await me.get("/api/orders"))["orders"][0]["shares"] == 10
    # 한도를 낮춘 뒤에도 줄이는 것은 막지 않는다.
    await me.put("/api/constitution", {"limits": {"order_amount": 100_000}})
    await me.put(f"/api/orders/{placed['id']}", {"shares": 5})


async def test_limits_are_shared_by_both_accounts(me: Person, database: db.Database) -> None:
    await me.post("/api/connection", {"broker": "sample", "values": {"app_key": "TEST-1", "app_secret": "x", "account_no": "1"}, "confirmed": True})
    assert (await me.post("/api/orders", order(shares=29), 409))["rule"] == "order_amount"


async def test_null_means_no_limit(me: Person, now: FakeClock) -> None:
    changed = await me.put("/api/constitution", {"limits": {"order_amount": None}})
    assert changed["limits"]["order_amount"] == 2_000_000 and changed["pending"]["limits"] == {"order_amount": None}
    assert constitution.split_changes(FREE, {"daily_buy": 1}) == ({"daily_buy": 1}, {})
