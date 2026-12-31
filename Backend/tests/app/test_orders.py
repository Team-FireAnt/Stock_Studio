"""모의 계좌의 주문(FE-ACCT-07~10)과 돈"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest

from app import accounts, db, orders
from app.matching import MarketTrade
from tests.app.conftest import TRADING_DAY, FakeClock, Person
from tests.app.standins import CHIP, SHIP, SHOP, MarketServer

FREE = {"daily_buy": None, "daily_loss": None, "order_amount": None, "stock_weight_pct": None, "repeat_seconds": None}


async def set_limits(database: db.Database, user_id: int, **limits: Any) -> None:
    async with database.begin() as conn:
        await conn.execute(
            "INSERT INTO constitutions (user_id, limits) VALUES (%s, %s) ON CONFLICT (user_id) DO UPDATE SET limits = EXCLUDED.limits",
            (user_id, db.json_value(FREE | limits)),
        )


@pytest.fixture
async def free(me: Person, database: db.Database) -> Person:
    """거래 헌법의 한도를 모두 푼 사람."""
    await set_limits(database, me.id)
    return me


def order(code: str = CHIP, side: str = "buy", shares: int = 10, price: int | None = None, trigger: int | None = None) -> dict[str, Any]:
    return {
        "code": code, "side": side, "order_type": "market" if price is None else "limit",
        "limit_price": price, "shares": shares, "trigger_price": trigger,
    }


def trade(now: FakeClock, price: int, volume: int, cum_volume: int, code: str = CHIP) -> MarketTrade:
    return MarketTrade(code, price, volume, cum_volume, int(now()), now())


async def balance_holds(person: Person) -> dict[str, Any]:
    """시작 금액 + 확정 손익 + 평가 손익 = 총 평가"""
    account = await person.get("/api/account")
    assert account["start_cash"] + account["pnl"]["realized"] + account["pnl"]["unrealized"] == account["total"]
    assert account["total"] == account["cash"] + account["stock_value"]
    return account


# --- 시장가 ---


async def test_market_buy_walks_the_book(free: Person) -> None:
    done = await free.post("/api/orders", order(shares=35))
    amount = 70_100 * 10 + 70_200 * 20 + 70_300 * 5
    assert done["status"] == "filled" and done["filled_shares"] == 35
    assert [(fill["price"], fill["shares"]) for fill in done["fills"]] == [(70_100, 10), (70_200, 20), (70_300, 5)]
    assert done["avg_price"] == round(amount / 35, 2)
    assert done["fee"] == amount * 15 // 100_000 == 368 and done["tax"] == 0
    account = await balance_holds(free)
    assert account["cash"] == 10_000_000 - amount - 368
    assert account["holdings"][0] | {"weight_pct": 0} == {
        "code": CHIP, "name": "미리내반도체", "shares": 35, "orderable_shares": 35, "avg_price": round(amount / 35, 2), "price": 70_000,
        "value": 2_450_000, "pnl": 2_450_000 - amount - 368, "pnl_pct": round((2_450_000 - amount - 368) / (amount + 368) * 100, 2), "weight_pct": 0,
    }


async def test_market_order_cancels_what_ten_levels_cannot_fill(free: Person) -> None:
    done = await free.post("/api/orders", order(shares=100))
    assert (done["status"], done["filled_shares"]) == ("cancelled", 60)
    assert "40주는 취소" in done["reason"]
    assert (await free.get("/api/account"))["orderable_cash"] == (await free.get("/api/account"))["cash"]


async def test_market_order_needs_todays_book(free: Person, market_server: MarketServer, now: FakeClock) -> None:
    stock = market_server.stocks[CHIP]
    stock.book_t = int(now()) - 24 * 3600
    assert (await free.post("/api/orders", order(), 409))["error"]["code"] == "no_orderbook"
    stock.asks = None
    assert (await free.post("/api/orders", order(), 409))["error"]["code"] == "no_orderbook"
    waiting = await free.post("/api/orders", order(price=70_000))
    assert waiting["status"] == "waiting"


async def test_an_old_book_counts_only_while_trades_arrive(free: Person, market_server: MarketServer, now: FakeClock) -> None:
    """조용한 종목의 호가는 오래돼도 지금 호가다. 시장 전체에 체결이 없으면 시세가 끊긴 것이라 그 호가로 체결하지 않는다."""
    market_server.stocks[CHIP].book_t = int(now()) - 600
    assert (await free.post("/api/orders", order()))["status"] == "filled"
    market_server.last_tick_t = int(now()) - 600
    assert (await free.post("/api/orders", order(), 409))["error"]["code"] == "no_orderbook"
    waiting = await free.post("/api/orders", order(price=70_200))  # 호가에 닿지만 바로 체결하지 않고, 체결이 다시 오면 채운다
    assert (waiting["status"], waiting["filled_shares"]) == ("waiting", 0)


async def test_round_trip_profit(free: Person, market_server: MarketServer, now: FakeClock) -> None:
    await free.post("/api/orders", order(shares=10))
    market_server.stocks[CHIP].bids = [[75_000, 100]]
    market_server.stocks[CHIP].price = 75_000
    sold = await free.post("/api/orders", order(side="sell", shares=4))
    assert (sold["fee"], sold["tax"]) == (300_000 * 15 // 100_000, 600)
    account = await balance_holds(free)
    buy_fee = 701_000 * 15 // 100_000
    assert account["pnl"]["realized"] == 300_000 - 45 - 600 - 701_000 * 4 // 10 - buy_fee * 4 // 10
    assert account["pnl"]["today"] == account["total"] - 10_000_000
    await free.post("/api/orders", order(side="sell", shares=6))
    account = await balance_holds(free)
    assert account["holdings"] == [] and account["pnl"]["unrealized"] == 0
    assert account["cash"] == 10_000_000 + account["pnl"]["realized"]


# --- 지정가 ---


async def test_limit_buy_takes_the_book_then_waits_for_trades(free: Person, services, database: db.Database, now: FakeClock) -> None:
    placed = await free.post("/api/orders", order(shares=50, price=70_200))
    assert (placed["status"], placed["filled_shares"]) == ("partial", 30)
    account = await free.get("/api/account")
    left = 20 * 70_200
    total_fee = (70_100 * 10 + 70_200 * 40) * 15 // 100_000
    assert account["orderable_cash"] == account["cash"] - left - (total_fee - placed["fee"])

    now.move(5)
    assert await orders.fill_from_trade(database, placed["id"], trade(now, 70_300, 100, 1_100)) == 0
    assert await orders.fill_from_trade(database, placed["id"], trade(now, 70_200, 7, 1_107)) == 7
    # 같은 체결이 다시 와도 두 번 채우지 않는다.
    assert await orders.fill_from_trade(database, placed["id"], trade(now, 70_200, 7, 1_107)) == 0
    assert await orders.fill_from_trade(database, placed["id"], trade(now, 70_100, 1, 1_108)) == 13
    done = (await free.get("/api/orders"))["orders"][0]
    assert (done["status"], done["filled_shares"], done["fee"]) == ("filled", 50, total_fee)
    assert [fill["price"] for fill in done["fills"]] == [70_100, 70_200, 70_200, 70_200]
    account = await balance_holds(free)
    assert account["orderable_cash"] == account["cash"]
    assert (await free.get("/api/alerts"))["alerts"][0]["title"] == "미리내반도체 50주를 샀어요"


async def test_trades_before_the_order_do_not_fill_it(free: Person, database: db.Database, now: FakeClock) -> None:
    before = trade(now, 69_000, 10, 1_001)
    now.move(1)
    placed = await free.post("/api/orders", order(shares=5, price=69_000))
    assert await orders.fill_from_trade(database, placed["id"], before) == 0
    # 주문을 낼 때 이미 본 누적 거래량까지의 체결도 쓰지 않는다.
    assert await orders.fill_from_trade(database, placed["id"], trade(now, 69_000, 10, 1_000)) == 0


async def test_waiting_orders_hold_money_and_shares(free: Person) -> None:
    await free.post("/api/orders", order(shares=100, price=60_000))
    refused = await free.post("/api/orders", order(shares=100, price=60_000), 409)
    assert refused["error"]["code"] == "not_enough"
    await free.post("/api/orders", order(shares=10))
    selling = await free.post("/api/orders", order(side="sell", shares=8, price=80_000))
    assert (await free.get("/api/account"))["holdings"][0]["orderable_shares"] == 2
    assert (await free.post("/api/orders", order(side="sell", shares=3), 409))["error"]["code"] == "not_enough"
    cancelled = await free.delete(f"/api/orders/{selling['id']}")
    assert cancelled["status"] == "cancelled" and cancelled["reason"]
    assert (await free.delete(f"/api/orders/{selling['id']}", 409))["error"]["code"] == "not_open"
    await free.post("/api/orders", order(side="sell", shares=3))


async def test_off_tick_price_is_refused_with_neighbours(free: Person) -> None:
    refused = await free.post("/api/orders", order(price=70_150), 422)
    assert refused["error"]["code"] == "invalid_price" and refused["near"] == [70_100, 70_200]
    assert "70,100원" in refused["error"]["message"]
    assert (await free.get("/api/orders"))["orders"] == []


async def test_price_outside_the_daily_limits_is_refused(free: Person) -> None:
    assert (await free.post("/api/orders", order(price=91_100), 422))["error"]["code"] == "price_limit"
    assert (await free.post("/api/orders", order(side="sell", price=48_950), 422))["error"]["code"] == "price_limit"


async def test_amend_price_and_shares(free: Person, database: db.Database, now: FakeClock) -> None:
    placed = await free.post("/api/orders", order(shares=20, price=69_000))
    now.move(10)
    amended = await free.put(f"/api/orders/{placed['id']}", {"limit_price": 70_100, "shares": 15})
    # 새 가격이 호가에 닿으면 바로 체결한다.
    assert (amended["limit_price"], amended["shares"], amended["filled_shares"], amended["status"]) == (70_100, 15, 10, "partial")
    assert (await free.put(f"/api/orders/{placed['id']}", {"shares": 10}, 422))["error"]["code"] == "bad_input"
    assert (await free.put(f"/api/orders/{placed['id']}", {"limit_price": 70_155}, 422))["error"]["code"] == "invalid_price"
    assert (await free.put(f"/api/orders/{placed['id']}", {"shares": 200}, 409))["error"]["code"] == "not_enough"
    unchanged = (await free.get("/api/orders"))["orders"][0]
    assert unchanged == amended
    await balance_holds(free)


# --- 시간 ---


@pytest.mark.parametrize(("day", "hour", "minute", "is_open"), [
    (TRADING_DAY, 7, 59, False), (TRADING_DAY, 8, 0, True), (TRADING_DAY, 19, 59, True), (TRADING_DAY, 20, 0, False),
    (date(2026, 12, 25), 10, 0, False), (date(2026, 12, 26), 10, 0, False),
])
async def test_orders_are_taken_from_8_to_20_on_trading_days(free: Person, now: FakeClock, day: date, hour: int, minute: int, is_open: bool) -> None:
    now.set(day, hour, minute)
    answer = await free.post("/api/orders", order(shares=1, price=60_000), 200 if is_open else 409)
    if not is_open:
        assert answer["error"]["code"] == "closed" and "08:00" in answer["error"]["message"]


async def test_unfilled_orders_end_with_the_day(free: Person, now: FakeClock) -> None:
    waiting = await free.post("/api/orders", order(shares=20, price=70_100))
    await free.post("/api/orders", order(shares=1, price=71_000, trigger=71_000))
    now.set(TRADING_DAY, 20)
    listed = (await free.get("/api/orders"))["orders"]
    assert [row["status"] for row in listed] == ["cancelled", "cancelled"]
    assert listed[1]["id"] == waiting["id"] and listed[1]["filled_shares"] == 10 and "장이 끝날 때까지" in listed[1]["reason"]
    account = await balance_holds(free)
    assert account["orderable_cash"] == account["cash"]
    assert len((await free.get("/api/alerts"))["alerts"]) == 2


async def test_orders_of_an_old_day_do_not_hold_money(free: Person, now: FakeClock) -> None:
    await free.post("/api/orders", order(shares=100, price=60_000))
    now.set(date(2027, 1, 4), 9)
    account = await free.get("/api/account")
    assert account["orderable_cash"] == account["cash"] == 10_000_000


# --- 조건 주문 ---


async def test_trigger_order_waits_then_is_placed(free: Person, services, database: db.Database, now: FakeClock) -> None:
    placed = await free.post("/api/orders", order(shares=5, trigger=71_000))
    assert placed["status"] == "armed" and placed["trigger_price"] == 71_000
    # 조건을 기다리는 동안에는 돈을 잡아 두지 않는다.
    assert (await free.get("/api/account"))["orderable_cash"] == 10_000_000
    now.move(1)
    assert not await orders.fire_trigger(database, services.market, placed["id"], trade(now, 70_900, 1, 2_000))
    assert await orders.fire_trigger(database, services.market, placed["id"], trade(now, 71_000, 1, 2_001))
    done = (await free.get("/api/orders"))["orders"][0]
    assert (done["status"], done["avg_price"]) == ("filled", 70_100)
    assert not await orders.fire_trigger(database, services.market, placed["id"], trade(now, 71_000, 1, 2_002))
    await balance_holds(free)


async def test_stop_order_fires_when_the_price_falls(free: Person, services, database: db.Database, now: FakeClock) -> None:
    await free.post("/api/orders", order(shares=10))
    placed = await free.post("/api/orders", order(side="sell", shares=10, trigger=69_000))
    now.move(1)
    assert not await orders.fire_trigger(database, services.market, placed["id"], trade(now, 69_100, 1, 2_000))
    assert await orders.fire_trigger(database, services.market, placed["id"], trade(now, 68_900, 1, 2_001))
    assert (await free.get("/api/account"))["holdings"] == []


async def test_trigger_that_cannot_be_placed_says_why(free: Person, services, database: db.Database, market_server: MarketServer, now: FakeClock) -> None:
    placed = await free.post("/api/orders", order(shares=100, price=71_000, trigger=71_000))
    await free.post("/api/orders", order(shares=100, price=60_000))
    now.move(1)
    # 시세 서버가 답하지 않으면 버리지 않고 다음 체결을 기다린다.
    market_server.is_down = True
    assert not await orders.fire_trigger(database, services.market, placed["id"], trade(now, 71_000, 1, 2_000))
    market_server.is_down = False
    assert await orders.fire_trigger(database, services.market, placed["id"], trade(now, 71_000, 1, 2_001))
    done = (await free.get("/api/orders", status="rejected"))["orders"][0]
    assert done["id"] == placed["id"] and "주문할 수 있는 돈" in done["reason"]
    assert "주문을 내지 못했어요" in (await free.get("/api/alerts"))["alerts"][0]["title"]


# --- 남의 것, 목록 ---


async def test_other_people_cannot_see_or_cancel_my_orders(free: Person, other: Person) -> None:
    mine = await free.post("/api/orders", order(price=60_000))
    await other.delete(f"/api/orders/{mine['id']}", 404)
    await other.put(f"/api/orders/{mine['id']}", {"shares": 1}, 404)
    assert (await other.get("/api/orders"))["orders"] == []
    assert (await free.get("/api/orders"))["orders"] == [mine]


async def test_order_list_filters_and_pages(free: Person, now: FakeClock) -> None:
    placed = [await free.post("/api/orders", order(shares=number, price=60_000)) for number in range(1, 5)]
    await free.delete(f"/api/orders/{placed[0]['id']}")
    await free.post("/api/orders", order(code=SHIP, shares=1))
    page = await free.get("/api/orders", limit=2, status="waiting,partial")
    assert [row["shares"] for row in page["orders"]] == [4, 3] and page["more"]
    rest = await free.get("/api/orders", limit=2, status="waiting,partial", before=page["orders"][-1]["id"])
    assert [row["shares"] for row in rest["orders"]] == [2] and not rest["more"]
    assert [row["code"] for row in (await free.get("/api/orders", code=SHIP))["orders"]] == [SHIP]
    assert (await free.get("/api/orders", day="2026-12-29"))["orders"] == []
    await free.get("/api/orders", 422, status="nonsense")


async def test_order_shape(free: Person) -> None:
    done = await free.post("/api/orders", order(shares=1))
    assert set(done) == {
        "id", "code", "name", "side", "order_type", "limit_price", "trigger_price", "shares", "filled_shares", "avg_price", "status",
        "ordered_t", "updated_t", "filled_t", "fee", "tax", "fills", "source", "strategy_name", "live_id", "account", "reason",
    }
    assert done["source"] == "user" and done["account"] == "mock" and isinstance(done["ordered_t"], int)


@pytest.mark.parametrize("body", [
    order(shares=0), order(shares=-1), order(code="없음"), order() | {"side": "hold"}, order() | {"order_type": "limit"}, order(price=0),
    order(shares=2_000_000),
])
async def test_bad_orders_are_refused(free: Person, body: dict[str, Any]) -> None:
    assert (await free.post("/api/orders", body, 422))["error"]["message"]


async def test_unknown_stock(free: Person) -> None:
    assert (await free.post("/api/orders", order(code="123456"), 404))["error"]["code"] == "not_found"


async def test_orders_are_refused_while_the_market_server_is_down(free: Person, market_server: MarketServer) -> None:
    await free.post("/api/orders", order(shares=1))
    market_server.is_down = True
    assert (await free.post("/api/orders", order(), 503))["error"]["code"] == "no_market"
    account = await free.get("/api/account")
    assert account["total"] is None and account["stock_value"] is None and account["holdings"][0]["shares"] == 1
    assert account["pnl"]["unrealized"] is None and account["cash"] < 10_000_000


# --- 처음으로 돌리기 ---


async def test_reset_starts_over_but_keeps_records(free: Person, now: FakeClock) -> None:
    await free.post("/api/orders", order(shares=10))
    waiting = await free.post("/api/orders", order(shares=1, price=60_000))
    now.move(60)
    account = await free.post("/api/account/reset")
    assert (account["cash"], account["orderable_cash"], account["holdings"]) == (10_000_000, 10_000_000, [])
    assert account["pnl"] == {"today": 0, "unrealized": 0, "realized": 0}
    rows = (await free.get("/api/orders"))["orders"]
    assert len(rows) == 2 and rows[0]["id"] == waiting["id"] and rows[0]["status"] == "cancelled"


# --- 함께 쓰기 ---


async def test_many_writers_at_once_keep_the_books_right(free: Person, database: db.Database, market_server: MarketServer, now: FakeClock) -> None:
    """서버의 주문과 전략 실행의 체결이 한꺼번에 와도 1원도 어긋나지 않는다."""
    market_server.stocks[SHOP].asks = [[5_010, 50], [5_020, 50]]
    waiting = await free.post("/api/orders", order(code=SHOP, shares=300, price=5_000))
    now.move(1)
    fills = [orders.fill_from_trade(database, waiting["id"], trade(now, 5_000, 3, 1_001 + number, SHOP)) for number in range(60)]
    placing = [free.http.post("/api/orders", json=order(code=SHOP, shares=shares)) for shares in range(1, 31)]
    filled, answers = await asyncio.gather(asyncio.gather(*fills), asyncio.gather(*placing))
    assert {answer.status_code for answer in answers} == {200}
    async with database.begin() as conn:
        row = await db.one(conn, "SELECT count(*) AS count, sum(shares) AS shares FROM order_fills WHERE order_id = %s", (waiting["id"],))
        assert row == {"count": sum(shares > 0 for shares in filled), "shares": sum(filled)}
        account = await accounts.active(conn, free.id)
        moved = await db.one(
            conn,
            "SELECT sum(price * shares) AS amount, sum(fee) AS fee, sum(shares) AS shares FROM order_fills WHERE account_id = %s", (account["id"],),
        )
    assert account["cash"] == 10_000_000 - moved["amount"] - moved["fee"]
    seen = await balance_holds(free)
    assert seen["holdings"][0]["shares"] == moved["shares"] == sum(filled) + sum(range(1, 31))


async def test_two_orders_cannot_spend_the_same_money(free: Person) -> None:
    answers = await asyncio.gather(*(free.http.post("/api/orders", json=order(shares=80, price=69_900)) for _ in range(4)))
    assert sorted(answer.status_code for answer in answers) == [200, 409, 409, 409]
    assert (await free.get("/api/account"))["orderable_cash"] >= 0
