"""기다리는 모의 주문이 시장 체결로 채워지는지(FE-ACCT-08, 09)"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app import accounts, db, orders
from tests.app.conftest import Person
from tests.app.exchange import Exchange, RunningTrader, until
from tests.app.standins import SHIP
from tests.app.test_orders import order, set_limits

Start = Callable[[], Awaitable[RunningTrader]]


@pytest.fixture
async def free(me: Person, database: db.Database) -> Person:
    await set_limits(database, me.id)
    return me


async def read(person: Person, order_id: int) -> dict[str, Any]:
    return next(row for row in (await person.get("/api/orders"))["orders"] if row["id"] == order_id)


async def filled(person: Person, order_id: int, shares: int) -> dict[str, Any]:
    async def look() -> dict[str, Any] | None:
        found = await read(person, order_id)
        return found if found["filled_shares"] == shares else None

    return await until(look)


async def test_a_waiting_order_fills_as_much_as_the_market_traded(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    placed = await free.post("/api/orders", order(price=69_900))
    assert placed["status"] == "waiting"
    exchange.now.move(1)
    await exchange.trade(70_000, 100)  # 지정가보다 비싸면 체결되지 않는다
    await exchange.trade(69_900, 4)
    assert (await filled(free, placed["id"], 4))["status"] == "partial"
    await exchange.trade(69_800, 1)  # 지정가보다 싸게 거래됐으면 앞에 기다리던 주문은 모두 체결된 것이다
    done = await filled(free, placed["id"], 10)
    assert done["status"] == "filled"
    assert [(fill["price"], fill["shares"]) for fill in done["fills"]] == [(69_900, 4), (69_900, 6)]


async def test_the_same_trade_twice_fills_once(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    placed = await free.post("/api/orders", order(price=69_900))
    exchange.now.move(1)
    await exchange.trade(69_900, 4)
    await exchange.trade(69_900, 4, repeat=True)
    await filled(free, placed["id"], 4)
    await exchange.trade(69_900, 1)
    await filled(free, placed["id"], 5)


async def test_a_trade_before_the_order_does_not_fill_it(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    await exchange.trade(69_900, 50)
    placed = await free.post("/api/orders", order(price=69_900))
    exchange.now.move(1)
    await exchange.trade(69_900, 3)
    await filled(free, placed["id"], 3)


async def test_orders_of_one_person_share_a_trade(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    first = await free.post("/api/orders", order(price=69_900, shares=3))
    second = await free.post("/api/orders", order(price=69_900, shares=5))
    exchange.now.move(1)
    await exchange.trade(69_900, 4)
    await filled(free, first["id"], 3)
    await filled(free, second["id"], 1)


async def test_people_do_not_share_a_trade(free: Person, other: Person, database: db.Database, exchange: Exchange, start_trader: Start) -> None:
    """모의 주문은 시장에 나가지 않으므로 다른 사람의 주문이 내 몫을 줄이지 않는다."""
    await set_limits(database, other.id)
    await start_trader()
    mine = await free.post("/api/orders", order(price=69_900, shares=4))
    theirs = await other.post("/api/orders", order(price=69_900, shares=4))
    exchange.now.move(1)
    await exchange.trade(69_900, 4)
    await filled(free, mine["id"], 4)
    await filled(other, theirs["id"], 4)


async def test_a_conditional_order_is_placed_when_the_price_is_reached(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    placed = await free.post("/api/orders", order(trigger=70_500))
    assert placed["status"] == "armed"
    exchange.now.move(1)
    await exchange.trade(70_400)
    await exchange.trade(70_500)
    done = await filled(free, placed["id"], 10)
    assert done["fills"][0]["price"] == 70_100  # 닿은 다음 지금 호가로 산다
    alerts = await free.get("/api/alerts")
    assert any("미리내반도체" in alert["title"] + alert["body"] for alert in alerts["alerts"])


async def test_an_amended_order_waits_at_its_new_price(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    placed = await free.post("/api/orders", order(price=69_000))
    exchange.now.move(1)
    await free.put(f"/api/orders/{placed['id']}", {"limit_price": 69_900, "shares": 10})
    exchange.now.move(1)
    await exchange.trade(69_900, 10)
    assert (await filled(free, placed["id"], 10))["fills"][0]["price"] == 69_900


async def test_a_cancelled_order_never_fills(free: Person, exchange: Exchange, start_trader: Start) -> None:
    await start_trader()
    gone = await free.post("/api/orders", order(price=69_900))
    kept = await free.post("/api/orders", order(price=69_900))
    await free.delete(f"/api/orders/{gone['id']}")
    exchange.now.move(1)
    await exchange.trade(69_800, 100)
    await filled(free, kept["id"], 10)
    assert (await read(free, gone["id"]))["filled_shares"] == 0


async def test_trades_while_the_trader_was_off_still_fill(free: Person, exchange: Exchange, start_trader: Start) -> None:
    first = await start_trader()
    placed = await free.post("/api/orders", order(price=69_900))
    exchange.now.move(1)
    await exchange.trade(69_900, 4)
    await filled(free, placed["id"], 4)
    await first.stop()
    await exchange.trade(69_900, 5)
    exchange.now.move(40)
    await exchange.trade(70_000, 1)
    await start_trader()
    done = await filled(free, placed["id"], 9)  # 앞에서 센 4주를 또 세지 않는다
    assert [fill["shares"] for fill in done["fills"]] == [4, 5]


async def test_only_one_trader_works(free: Person, exchange: Exchange, start_trader: Start) -> None:
    first = await start_trader()
    waiting = asyncio.create_task(start_trader())
    placed = await free.post("/api/orders", order(price=69_900))
    exchange.now.move(1)
    await exchange.trade(69_900, 4)
    await filled(free, placed["id"], 4)
    assert not waiting.done()
    await first.stop()
    await waiting
    await exchange.trade(69_900, 4)
    await filled(free, placed["id"], 8)


async def test_one_broken_order_does_not_stop_the_others(
    free: Person, other: Person, database: db.Database, exchange: Exchange, start_trader: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    await set_limits(database, other.id)
    await start_trader()
    broken = await other.post("/api/orders", order(price=69_900))
    placed = await free.post("/api/orders", order(price=69_900))
    fill = orders.fill_from_trade

    async def fail_for_one(database: db.Database, order_id: int, trade: Any) -> int:
        if order_id == broken["id"]:
            raise RuntimeError("broken order")
        return await fill(database, order_id, trade)

    monkeypatch.setattr(orders, "fill_from_trade", fail_for_one)
    exchange.now.move(1)
    await exchange.trade(69_900, 10)
    await filled(free, placed["id"], 10)


async def test_the_day_ends_with_nothing_waiting(free: Person, database: db.Database, exchange: Exchange, start_trader: Start) -> None:
    placed = await free.post("/api/orders", order(price=69_000))
    armed = await free.post("/api/orders", order(SHIP, trigger=25_000))
    exchange.now.move(10 * 3_600)  # 20:00:30
    await start_trader()

    async def ended() -> list[str] | None:
        """화면이 주문을 읽으면 그때도 정리되므로, 전략 실행이 했는지는 DB에서 본다."""
        async with database.begin() as conn:
            rows = await db.many(conn, "SELECT status, unfilled FROM orders WHERE id = ANY(%s)", ([placed["id"], armed["id"]],))
        return None if any(row["status"] in accounts.OPEN_STATUSES for row in rows) else [row["unfilled"] for row in rows]

    assert await until(ended) == ["expired", "expired"]
