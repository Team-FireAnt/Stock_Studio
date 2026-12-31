"""켜 둔 매매 전략(FE-RUN)이 봉과 체결을 받아 계좌에 주문하는지. VM은 대역이고 나머지는 진짜다."""

from __future__ import annotations

import asyncio
import zlib
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import pytest

from app import config, db, orders
from app.backtest import jobs
from app.clients.market import Quote
from app.live import watch
from app.live.bar_feed import BarFeed
from app.services import Services
from market_data.config import Config
from market_data.gaps import read_focus
from shared import clock
from tests.app.conftest import FakeClock, Person, Site
from tests.app.exchange import Exchange, RunningTrader, until
from tests.app.standins import CHIP, SHIP, SHOP, GraphServer, MarketServer
from tests.app.test_connection import connect
from tests.app.test_orders import balance_holds, order, set_limits

Start = Callable[[], Awaitable[RunningTrader]]
CODE = "on candle(1m) { if close > open { buy(10주) } }"
KEYS = ("side", "shares", "price", "unfilled", "reason")


@pytest.fixture
async def free(me: Person, database: db.Database) -> Person:
    await set_limits(database, me.id)
    return me


def request(strategy_id: int | None, source: str, codes: list[str] | None = None, **changes: Any) -> dict[str, Any]:
    return {"strategy_id": strategy_id, "source": source, "codes": codes or [CHIP], "fee_pct": 0.015, "tax_pct": 0.2} | changes


def source_of(*rules: str) -> str:
    return "\n".join([CODE, *(f"# {rule}" for rule in rules)])


async def turn_on(person: Person, *rules: str, codes: list[str] | None = None) -> str:
    source = source_of(*rules)
    strategy = await person.post("/api/strategies", {"name": "시험 전략", "source": source})
    return (await person.post("/api/live", request(strategy["id"], source, codes)))["id"]


@pytest.fixture
def is_prepared(database: db.Database) -> Callable[[str], Awaitable[None]]:
    """지난 봉을 다 넣고 새 봉을 기다릴 때까지 기다린다."""

    async def wait(live_id: str, epoch: int = 1) -> None:
        async def look() -> bool:
            async with database.begin() as conn:
                return await db.value(conn, "SELECT count(*) FROM live_inputs WHERE live_id = %s AND epoch = %s", (live_id, epoch)) > 0

        await until(look)

    return wait


async def orders_of(person: Person) -> list[dict[str, Any]]:
    """전략이 낸 주문을 낸 순서로."""
    return (await person.get("/api/live/orders"))["orders"][::-1]


async def wait_orders(person: Person, *expected: tuple[Any, ...]) -> list[dict[str, Any]]:
    """전략의 주문이 (쪽, 수량, 체결 가격, 체결되지 않은 까닭, 낸 까닭)과 같아질 때까지 기다린다."""
    found: list[dict[str, Any]] = []

    async def look() -> bool:
        found[:] = await orders_of(person)
        return [tuple(row[key] for key in KEYS) for row in found] == list(expected)

    try:
        await until(look, 5)
    except AssertionError:
        raise AssertionError([tuple(row[key] for key in KEYS) for row in found]) from None
    return found


async def live_of(person: Person) -> dict[str, Any]:
    return (await person.get("/api/live"))["strategies"][0]


async def wait_live(person: Person, look: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    async def check() -> dict[str, Any] | None:
        found = await live_of(person)
        return found if look(found) else None

    return await until(check)


async def titles(person: Person) -> list[str]:
    return [alert["title"] for alert in (await person.get("/api/alerts"))["alerts"]]


async def body_of(person: Person, title: str) -> str:
    return next(alert["body"] for alert in (await person.get("/api/alerts"))["alerts"] if alert["title"] == title)


async def journal(database: db.Database, live_id: str) -> list[str]:
    async with database.begin() as conn:
        rows = await db.many(conn, "SELECT lines FROM live_inputs WHERE live_id = %s ORDER BY epoch, seq", (live_id,))
    return [line for row in rows for line in zlib.decompress(row["lines"]).decode().split("\n")]


BOUGHT = ("buy", 10, 70_100, None, "strategy")
STOPPED = ("sell", 10, 70_000, None, "stop_loss")


# --- 사고팔기 ---


async def test_buys_on_a_finished_bar_and_stops_out_on_a_trade(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    live_id = await turn_on(free, "buy 10:01 10", "stop 3")
    await is_prepared(live_id)
    t = await exchange.end_minute(70_050)
    bought = (await wait_orders(free, BOUGHT))[0]
    assert (bought["ordered_t"], bought["filled_t"], bought["signal_price"], bought["fee"]) == (t, t + 60, 70_050, 105)
    assert bought["conditions"][0]["passed"] is True and bought["live_id"] == live_id
    live = await wait_live(free, lambda live: live["judged_t"] == t)
    assert live["conditions"] == [{"code": CHIP, "text": "close > open", "left": 70_050, "right": 70_050, "unit": "원", "passed": False}]
    assert (await balance_holds(free))["holdings"][0]["shares"] == 10

    exchange.now.move(5)
    await exchange.trade(68_100)  # -2.9%
    await exchange.trade(67_900)  # -3.1%
    sold = (await wait_orders(free, BOUGHT, STOPPED))[1]
    assert (sold["trade_no"], sold["tax"]) == (1, 1_400)
    report = await free.get("/api/live/report")
    assert [(trade["code"], trade["shares"], trade["exit"]) for trade in report["trades"]] == [(CHIP, 10, "stop_loss")]
    assert report["holdings"] == [] and report["trades"][0]["pnl"] == 700_000 - 105 - 1_400 - 701_000 - 105
    await balance_holds(free)


async def test_sells_on_the_rule(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10", "sell 10:03 all gain"))
    await exchange.end_minute(70_050)
    await wait_orders(free, BOUGHT)
    await exchange.end_minute(70_060)
    await exchange.end_minute(70_070)
    await wait_orders(free, BOUGHT, ("sell", 10, 70_000, None, "strategy"))
    assert (await free.get("/api/live/report"))["trades"][0]["exit"] == "take_profit"


async def test_a_limit_order_waits_for_the_market(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10 at 69900", "sell 10:03 all"))
    t = await exchange.end_minute()
    waiting = await wait_live(free, lambda live: live["pending_orders"])
    assert [(item["limit_price"], item["shares"], item["expires_t"]) for item in waiting["pending_orders"]] == [(69_900, 10, t + 300)]
    exchange.now.move(1)
    await exchange.trade(69_900, 4)
    await exchange.trade(69_800, 1)
    await wait_orders(free, ("buy", 10, 69_900, None, "strategy"))
    await exchange.end_minute()
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, 69_900, None, "strategy"), ("sell", 10, 70_000, None, "strategy"))


async def test_an_expired_order_lets_the_strategy_order_again(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10 at 69000", "buy 10:07 10"))
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, None, None, "strategy"))
    exchange.now.move(300)
    await wait_orders(free, ("buy", 10, None, "expired", "strategy"))
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, None, "expired", "strategy"), BOUGHT)


async def test_a_stop_loss_takes_back_the_waiting_order_first(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10", "sell 10:02 all at 72000", "stop 3"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT, ("sell", 10, None, None, "strategy"))
    exchange.now.move(1)
    await exchange.trade(67_900)
    await wait_orders(free, BOUGHT, ("sell", 10, None, "cancelled", "strategy"), STOPPED)
    await balance_holds(free)


async def test_orders_the_vm_would_not_send_are_kept_with_the_reason(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "first 10:01", "buy 10:01 10", "buy 10:02 10 at 69950"))
    await exchange.end_minute()
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, None, "first_bar", "strategy"), ("buy", 10, None, "invalid_price", "strategy"))
    invalid, first = (await free.get("/api/orders"))["orders"]
    assert "69,900원이나 70,000원" in invalid["reason"] and "첫 봉" in first["reason"]
    assert [order.get("near_prices") for order in await orders_of(free)] == [None, [69_900, 70_000]]
    assert len(await titles(free)) == 1  # 장의 첫 봉은 날마다 있는 일이라 알리지 않는다


async def test_the_limits_hold_for_strategies_too(me: Person, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await set_limits(database, me.id, order_amount=500_000)
    await start_trader()
    await is_prepared(await turn_on(me, "buy 10:01 10", "buy 10:02 5"))
    await exchange.end_minute()
    await wait_orders(me, ("buy", 10, None, "blocked", "strategy"))
    await exchange.end_minute()  # 막힌 것을 VM도 알아서 다음 주문을 낸다
    await wait_orders(me, ("buy", 10, None, "blocked", "strategy"), ("buy", 5, 70_100, None, "strategy"))
    assert (await me.get("/api/constitution"))["blocked"][0]["source"] == "strategy"


async def test_what_was_missing_is_told_by_name(free: Person, database: db.Database, services: Services, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    """살 때 모자란 것은 돈이고, 팔 때 모자란 것은 주식이다(FE-MY-06)."""
    await start_trader()
    live_id = await turn_on(free, "buy 10:01 1000 at 70000")
    await is_prepared(live_id)
    await exchange.end_minute()
    await wait_orders(free, ("buy", 1000, None, "no_cash", "strategy"))
    async with database.begin() as conn:
        run = await db.one(conn, "SELECT * FROM live_runs WHERE id = %s", (live_id,))
    assert run is not None
    tag = orders.LiveTag(live_id, run["epoch"], "시험", run["strategy_id"], run["name"], "strategy", int(clock.now()), 70_000, [])
    draft = orders.Draft(code=CHIP, side="sell", order_type="market", shares=3, live=tag)
    sold = await orders.submit_for_strategy(database, services.market, free.id, run["account_id"], draft)
    assert sold is not None and (sold["status"], sold["unfilled"]) == ("rejected", "no_shares")


async def test_several_stocks_share_the_money(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10", codes=[CHIP, SHIP]))
    await exchange.end_minute(70_000, s990020=20_000)
    await wait_orders(free, BOUGHT, ("buy", 10, 20_050, None, "strategy"))
    assert {lamp["code"] for lamp in (await wait_live(free, lambda live: len(live["conditions"]) == 2))["conditions"]} == {CHIP, SHIP}
    await balance_holds(free)


# --- 넣는 줄 ---


async def test_past_bars_prepare_but_never_order(
    free: Person, now: FakeClock, services: Services, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared
) -> None:
    source = source_of("buy 09:59 10", "buy 10:00 10", "buy 10:01 10")
    services.alchemy.answers[source] = {"warmup_bars": 4}  # type: ignore[attr-defined]
    yesterday = int(now()) - 86_400
    for t in (*range(yesterday - 300, yesterday, 60), int(now()) - 90, int(now()) - 30):
        exchange.add_bar(t // 60 * 60, 70_000)
    await start_trader()
    live_id = await turn_on(free, "buy 09:59 10", "buy 10:00 10", "buy 10:01 10")
    await is_prepared(live_id)
    lines = [line.split("\t") for line in (await journal(database, live_id))[1:]]
    assert len(lines) == 4 and [int(line[0]) < int(now()) - 80_000 for line in lines] == [True, True, False, False]
    t = await exchange.end_minute()
    assert (await wait_orders(free, BOUGHT))[0]["ordered_t"] == t


async def test_the_leader_goes_in_as_columns(
    free: Person, services: Services, database: db.Database, exchange: Exchange, graph_server: GraphServer, start_trader: Start, is_prepared
) -> None:
    source = source_of("buy 10:02 10")
    services.alchemy.answers[source] = {  # type: ignore[attr-defined]
        "leader": {"code": SHIP}, "required_fields": ["close", "leader.close", "leader.suppliers"], "requirements": {"leader": True, "relations": True},
    }
    graph_server.relations[SHIP] = [{"known_at": 0, "suppliers": [CHIP], "customers": []}]
    await start_trader()
    live_id = await turn_on(free, "buy 10:02 10")
    await is_prepared(live_id)
    await exchange.end_minute(70_000, s990020=20_100)
    await wait_live(free, lambda live: live["judged_t"])
    graph_server.is_down = True  # 관계를 모르면 모른다고 넣고 가격 판단은 이어 간다
    await exchange.end_minute(70_000, s990020=20_200)
    await wait_orders(free, BOUGHT)
    bars = [line.split("\t")[-2:] for line in await journal(database, live_id) if line[0] != "{"]
    assert bars == [["20100", '["990010"]'], ["20200", "null"]]


# --- 빠진 체결이 있는 봉(틱큐 명세 7) ---


async def test_waits_for_missing_trades_before_judging(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10"))
    t = await exchange.end_minute(69_000, gap=CHIP)
    await asyncio.sleep(0.6)
    assert (await live_of(free))["judged_t"] is None
    await exchange.socket.send_bars(CHIP, [exchange.add_bar(t, 70_050)])
    [bought] = await wait_orders(free, BOUGHT)
    assert (bought["ordered_t"], bought["signal_price"], bought["had_gap"]) == (t, 70_050, False)


async def test_judges_what_it_has_when_missing_trades_do_not_come(
    free: Person, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "GAP_WAIT_SECONDS", 0.5)
    await start_trader()
    live_id = await turn_on(free, "buy 10:01 10")
    await is_prepared(live_id)
    t = await exchange.end_minute(69_000, gap=CHIP)
    [bought] = await wait_orders(free, BOUGHT)
    assert (bought["ordered_t"], bought["signal_price"], bought["had_gap"]) == (t, 69_000, True)
    await exchange.socket.send_bars(CHIP, [exchange.add_bar(t, 70_050)])  # 뒤늦게 채워져도 다시 판단하지 않는다
    later = await exchange.end_minute(70_000)
    await wait_live(free, lambda live: live["judged_t"] == later)
    bars = [line for line in await journal(database, live_id) if line[0] != "{"]
    assert [int(line.split("\t")[0]) for line in bars] == [t, later] and len(await orders_of(free)) == 1


async def test_a_gap_in_the_leader_holds_every_stock(
    free: Person, services: Services, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared
) -> None:
    source = source_of("buy 10:01 10")
    services.alchemy.answers[source] = {  # type: ignore[attr-defined]
        "leader": {"code": SHIP}, "required_fields": ["close", "leader.close"], "requirements": {"leader": True},
    }
    await start_trader()
    live_id = await turn_on(free, "buy 10:01 10")
    await is_prepared(live_id)
    t = await exchange.end_minute(70_000, gap=SHIP, s990020=20_100)
    await asyncio.sleep(0.6)
    assert (await live_of(free))["judged_t"] is None
    await exchange.socket.send_bars(SHIP, [exchange.add_bar(t, 20_200, SHIP)])
    await wait_orders(free, BOUGHT)
    assert [line.split("\t")[-1] for line in await journal(database, live_id) if line[0] != "{"] == ["20200"]


# --- 다시 켜기 ---


async def test_a_restart_goes_on_without_ordering_twice(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    first = await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10", "sell 10:03 all", "buy 10:04 10"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    await first.stop()
    for t in (1, 2, 3):  # 꺼져 있는 동안 10:02, 10:03, 10:04 봉이 끝났다
        exchange.now.move(60)
        exchange.add_bar(int(exchange.now() // 60) * 60, 70_000 + t)
    exchange.now.move(90)
    await start_trader()
    # 파는 주문은 늦어도 내고, 사는 주문은 늦었으면 내지 않는다
    await wait_orders(free, BOUGHT, ("sell", 10, 70_000, None, "strategy"), ("buy", 10, None, "stale_data", "strategy"))
    await balance_holds(free)


async def test_a_restart_places_what_was_decided_but_not_sent(
    free: Person, exchange: Exchange, start_trader: Start, is_prepared, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10"))
    is_deciding = asyncio.Event()

    async def hang(*_: Any) -> None:
        is_deciding.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(orders, "submit_for_strategy", hang)
        await exchange.end_minute()
        await asyncio.wait_for(is_deciding.wait(), 5)
        await first.stop()
    assert await orders_of(free) == []
    await start_trader()
    await wait_orders(free, BOUGHT)


async def test_a_restart_tells_the_vm_about_fills_it_missed(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    first = await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10 at 69900", "sell 10:03 all"))
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, None, None, "strategy"))
    await first.stop()
    exchange.now.move(1)
    await exchange.trade(69_900, 10)
    await start_trader()
    await wait_orders(free, ("buy", 10, 69_900, None, "strategy"))
    await exchange.end_minute()
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, 69_900, None, "strategy"), ("sell", 10, 70_000, None, "strategy"))


async def test_broken_records_stop_the_strategy_instead_of_guessing(
    free: Person, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared
) -> None:
    first = await start_trader()
    live_id = await turn_on(free, "buy 10:01 10")
    await is_prepared(live_id)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    await first.stop()
    async with database.begin() as conn:
        await conn.execute("DELETE FROM live_inputs WHERE live_id = %s AND seq = 1", (live_id,))
    await start_trader()
    ended = await wait_live(free, lambda live: live["state"] == "error")
    assert "되살리지 못해서" in ended["ended"]
    assert "손절도 멈췄으니" in await body_of(free, "시험 전략 전략이 꺼졌어요")
    assert [row["shares"] for row in (await free.get("/api/account"))["holdings"]] == [10]


async def test_a_killed_vm_comes_back_with_the_same_state(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    running = await start_trader()
    live_id = await turn_on(free, "buy 10:01 10", "sell 10:03 all")
    await is_prepared(live_id)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    running.trader.runners[live_id]._vm._process.kill()
    await exchange.end_minute()
    await wait_live(free, lambda live: live["judged_t"] == int(exchange.now()) - 2)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT, ("sell", 10, 70_000, None, "strategy"))


async def test_a_vm_that_keeps_dying_ends_only_its_own_strategy(
    free: Person, other: Person, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared
) -> None:
    await set_limits(database, other.id)
    await start_trader()
    await is_prepared(await turn_on(free, "crash 10:01"))
    await is_prepared(await turn_on(other, "buy 10:02 10"))
    await exchange.end_minute()
    ended = await wait_live(free, lambda live: live["state"] == "error")
    assert "거듭 멈춰서" in ended["ended"] and ended["ended_t"]
    assert await body_of(free, "시험 전략 전략이 꺼졌어요") == ended["ended"]  # 산 주식이 없으면 덧붙일 말도 없다
    await exchange.end_minute()
    await wait_orders(other, BOUGHT)


async def test_a_strategy_that_cannot_be_calculated_says_why(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "broken 10:01 0으로 나눴어요"))
    await exchange.end_minute()
    assert "0으로 나눴어요" in (await wait_live(free, lambda live: live["state"] == "error"))["ended"]


async def test_a_lost_database_starts_everything_over(
    free: Person, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[int] = []
    connect_to = database.listen_connection

    async def remember() -> db.Connection:
        conn = await connect_to()
        opened.append(conn.info.backend_pid)
        return conn

    monkeypatch.setattr(database, "listen_connection", remember)
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10", "sell 10:02 all"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    before = len(opened)
    async with database.begin() as conn:
        for pid in opened:
            await conn.execute("SELECT pg_terminate_backend(%s)", (pid,))

    async def is_back() -> bool:
        return len(opened) >= before + 2

    await until(is_back)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT, ("sell", 10, 70_000, None, "strategy"))


# --- 계좌와 어긋나지 않기 ---


async def test_the_person_sells_what_the_strategy_bought(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10", "sell 10:02 all"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    await free.post("/api/orders", order(side="sell", shares=4))

    async def told() -> bool:
        return "시험 전략 전략의 보유가 줄었어요" in await titles(free)

    await until(told)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT, ("sell", 6, 70_000, None, "strategy"))
    assert (await balance_holds(free))["holdings"] == []


async def test_the_strategy_never_sells_the_persons_own_shares(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await free.post("/api/orders", order(shares=5))
    await start_trader()
    await is_prepared(await turn_on(free, "sell 10:01 all", "buy 10:02 10", "sell 10:03 all"))
    await exchange.end_minute()
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT, ("sell", 10, 70_000, None, "strategy"))
    assert [row["shares"] for row in (await balance_holds(free))["holdings"]] == [5]


async def test_another_account_means_a_fresh_start(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    live_id = await turn_on(free, "buy 10:01 10 at 69000", "buy 10:02 10")
    await is_prepared(live_id)
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, None, None, "strategy"))
    await connect(free)
    await is_prepared(live_id, epoch=2)
    await exchange.end_minute()
    found = await wait_orders(free, ("buy", 10, None, "cancelled", "strategy"), BOUGHT)
    account = await free.get("/api/account")
    assert account["kind"] == "real" and next(row for row in account["holdings"] if row["code"] == CHIP)["shares"] == 20
    assert found[1]["live_id"] == live_id


async def test_the_loss_limit_turns_the_strategy_off_once(
    free: Person, database: db.Database, services: Services, market_server: MarketServer, exchange: Exchange, start_trader: Start, is_prepared
) -> None:
    await set_limits(database, free.id, daily_loss=20_000)
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    await watch.stop_after_loss(database, services.market)
    assert (await live_of(free))["state"] == "on"
    market_server.stocks[CHIP].price = 68_000
    ended = await wait_live(free, lambda live: live["state"] == "error")  # 사람이 끈 것(off)과 달리 까닭을 알려야 한다
    assert "하루 손실 한도 20,000원" in ended["ended"]
    for _ in range(2):
        await watch.stop_after_loss(database, services.market)
    assert (await titles(free)).count("오늘 손실이 한도에 닿았어요") == 1
    assert "손절도 멈췄으니" in await body_of(free, "오늘 손실이 한도에 닿았어요")
    refused = await free.post("/api/live", request(ended["request"]["strategy_id"], ended["request"]["source"]), 409)
    assert refused["rule"] == "daily_loss"


async def test_the_loss_limit_is_told_to_people_without_a_strategy(free: Person, database: db.Database, services: Services, market_server: MarketServer) -> None:
    await set_limits(database, free.id, daily_loss=20_000)
    await free.post("/api/orders", order(shares=10))
    market_server.stocks[CHIP].price = 60_000
    await watch.stop_after_loss(database, services.market)
    await watch.stop_after_loss(database, services.market)
    assert (await titles(free)) == ["오늘 손실이 한도에 닿았어요"]


# --- 시세가 끊기면 ---


async def test_no_bars_for_three_minutes_is_told_once(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    running = await start_trader()
    live_id = await turn_on(free, "buy 10:09 10")
    await is_prepared(live_id)
    t = await exchange.end_minute()
    await wait_live(free, lambda live: live["judged_t"] == t)
    runner = running.trader.runners[live_id]
    exchange.now.move(config.NO_DATA_SECONDS - 10)
    await runner.check_silence()
    await wait_live(free, lambda live: live["no_data_since"] is None)
    exchange.now.move(20)
    await runner.check_silence()
    exchange.now.move(60)
    await runner.check_silence()
    assert (await live_of(free))["no_data_since"] == t
    assert (await titles(free)) == ["시험 전략 전략에 시세가 오지 않아요"]
    later = await exchange.end_minute()
    await wait_live(free, lambda live: live["judged_t"] == later and live["no_data_since"] is None)


async def test_a_lost_connection_fills_in_the_bars_it_missed(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:02 10"))
    t = await exchange.end_minute()
    await wait_live(free, lambda live: live["judged_t"] == t)
    await exchange.socket.drop()
    exchange.now.move(60)
    exchange.add_bar(t + 60, 70_000)
    await wait_orders(free, BOUGHT)


async def test_many_stocks_are_split_over_connections(services: Services, market_server: MarketServer, exchange: Exchange) -> None:
    """한 연결에 20종목까지만 볼 수 있다(interfaces 3장)."""
    codes = [f"{number:06d}" for number in range(25)]
    for code in codes:
        market_server.add(code, code)
    heard: list[int] = []

    def listen() -> None:
        heard.append(len(feed.today(codes[24])))

    async with asyncio.TaskGroup() as group:
        feed = BarFeed(services.market, exchange.socket.url, group)
        await feed.follow(codes, listen)
        assert sorted(map(len, exchange.socket.watched)) == [5, 20]
        assert {code for watched in exchange.socket.watched for code in watched} == set(codes)
        t = int(exchange.now() // 60 + 1) * 60
        for code in codes:
            await exchange.socket.send_bars(code, [exchange.add_bar(t, 70_000, code)])

        async def told() -> bool:
            return heard == [1]  # 한꺼번에 온 봉은 한 번만 알린다

        await until(told)
        feed.leave(listen)

        async def is_closed() -> bool:
            return exchange.socket.watched == []

        await until(is_closed)


async def test_a_delisted_stock_does_not_stop_the_rest(free: Person, market_server: MarketServer, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:02 10", codes=[CHIP, SHOP]))
    del market_server.stocks[SHOP]
    await exchange.socket.drop()

    async def is_watching() -> bool:
        return exchange.socket.watched == [[CHIP]]

    await until(is_watching)
    await exchange.end_minute()
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)


# --- 얼마나 바쁜지 ---


async def test_reports_how_late_it_judges(free: Person, exchange: Exchange, start_trader: Start, is_prepared, caplog: pytest.LogCaptureFixture) -> None:
    trader = await start_trader()
    await is_prepared(await turn_on(free))
    await exchange.end_minute()
    await wait_live(free, lambda live: live["judged_t"])
    with caplog.at_level("INFO", logger="app.trader"):
        await trader.trader._report_load()
        await trader.trader._report_load()  # 새로 판단한 것이 없으면 남기지 않는다
    told = [record.getMessage() for record in caplog.records if "last minute" in record.getMessage()]
    assert len(told) == 1 and told[0].startswith("last minute: 1 strategies, judged 2.")


# --- 빠진 체결을 먼저 채울 종목 ---


async def test_the_collector_hears_which_stocks_come_first(free: Person, services: Services, exchange: Exchange, start_trader: Start) -> None:
    """쓴 것을 수집기가 읽는 함수로 읽는다. 0이 가장 먼저 채우는 차례다."""
    source = source_of()
    services.alchemy.answers[source] = {"leader": {"code": SHIP}}  # type: ignore[attr-defined]

    async def wait_ranks(expected: dict[str, int]) -> None:
        async def look() -> bool:
            written = await exchange.queue.hgetall(exchange.config.focus_key)
            return bool(written) and read_focus(written, clock.now(), Config().focus_seconds) == expected

        await until(look)

    trader = await start_trader()
    await wait_ranks({})
    live_id = await turn_on(free, codes=[CHIP, SHOP])
    await wait_ranks({CHIP: 0, SHOP: 0, SHIP: 0})
    exchange.now.move(30)  # 오래된 것은 읽지 않으므로 계속 다시 적어야 한다
    await wait_ranks({CHIP: 0, SHOP: 0, SHIP: 0})
    await free.delete(f"/api/live/{live_id}", 200)
    await wait_ranks({})
    await trader.stop()
    assert await exchange.queue.hgetall(exchange.config.focus_key) == {}


async def test_strategies_go_on_when_the_focus_cannot_be_written(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await exchange.queue.set(exchange.config.focus_key, "해시가 아니라서 적을 수 없다")
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)


# --- 켜고 끄기 ---


async def test_what_cannot_be_turned_on(free: Person, services: Services) -> None:
    chart = await free.post("/api/strategies", {"name": "차트", "source": "on candle(1m) { plot(close) }"})
    refused = await free.post("/api/live", request(chart["id"], "on candle(1m) { plot(close) }"), 409)
    assert refused["error"]["code"] == "chart_strategy"
    assert "먼저 저장" in (await free.post("/api/live", request(None, CODE), 422))["error"]["message"]
    saved = await free.post("/api/strategies", {"name": "매매", "source": CODE})
    assert (await free.post("/api/live", request(saved["id"], CODE + " 틀린"), 422))["error"]["code"] == "bad_source"
    assert "000000" in (await free.post("/api/live", request(saved["id"], CODE, ["000000"]), 422))["error"]["message"]
    many = [f"{number:06d}" for number in range(11)]
    assert "10" in (await free.post("/api/live", request(saved["id"], CODE, many), 422))["error"]["message"]
    services.alchemy.answers[CODE] = {"leader": {"code": "000001"}}  # type: ignore[attr-defined]
    assert "000001" in (await free.post("/api/live", request(saved["id"], CODE), 422))["error"]["message"]


async def test_one_at_a_time_and_the_records_stay(free: Person, other: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    await start_trader()
    live_id = await turn_on(free, "buy 10:01 10 at 69000")
    await is_prepared(live_id)
    saved = await free.post("/api/strategies", {"name": "둘째", "source": CODE})
    assert (await free.post("/api/live", request(saved["id"], CODE), 409))["error"]["code"] == "already_on"
    await other.delete(f"/api/live/{live_id}", 404)
    assert (await other.get("/api/live"))["strategies"] == [] and await orders_of(other) == []
    await exchange.end_minute()
    await wait_orders(free, ("buy", 10, None, None, "strategy"))
    ended = await free.delete(f"/api/live/{live_id}")
    assert (ended["state"], ended["ended"], ended["pending_orders"]) == ("off", "직접 껐어요.", [])
    await wait_orders(free, ("buy", 10, None, "cancelled", "strategy"))
    again = await free.post("/api/live", request(saved["id"], CODE))
    assert [row["id"] for row in (await free.get("/api/live"))["strategies"]] == [again["id"], live_id]
    assert [row["id"] for row in (await free.get("/api/live/report"))["runs"]] == [again["id"], live_id]


async def test_nothing_is_ordered_after_it_is_turned_off(free: Person, exchange: Exchange, start_trader: Start, is_prepared) -> None:
    running = await start_trader()
    live_id = await turn_on(free, "buy 10:01 10")
    await is_prepared(live_id)
    await free.delete(f"/api/live/{live_id}")

    async def is_gone() -> bool:
        return not running.trader.runners

    await until(is_gone)
    await exchange.end_minute()
    await exchange.end_minute()
    assert await orders_of(free) == []


async def test_a_silent_trader_does_not_look_healthy(free: Person, now: FakeClock) -> None:
    await turn_on(free)
    fresh = await live_of(free)
    assert (fresh["no_data_since"], fresh["errors"]) == (None, [])
    now.move(config.TRADER_SILENT_SECONDS + 1)
    found = await live_of(free)
    assert found["no_data_since"] == fresh["started_t"] and "답하지 않아서" in found["errors"][0]


async def test_health_tells_which_programs_answer(site: Site, now: FakeClock, database: db.Database) -> None:
    visitor = site.visitor()  # 감시 프로그램은 로그인하지 않는다
    assert await visitor.get("/api/health") == {"trader": False, "backtest_worker": False}
    await jobs.say_alive(database, "worker")
    async with database.begin() as conn:
        await conn.execute("INSERT INTO trader_state (name, value, t) VALUES ('queue', '0-0', %s)", (now(),))
    assert await visitor.get("/api/health") == {"trader": True, "backtest_worker": True}
    now.move(31)
    assert await visitor.get("/api/health") == {"trader": False, "backtest_worker": False}


async def test_a_removed_account_does_not_stop_the_others(
    me: Person, other: Person, services: Services, database: db.Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    await turn_on(me)
    await turn_on(other)
    ask = services.market.quotes

    async def remove_me(codes: Iterable[str]) -> dict[str, Quote]:
        """손익을 남길 계좌를 읽은 뒤에 한 사람이 지워진다."""
        async with database.begin() as conn:
            await conn.execute("DELETE FROM users WHERE id = %s", (me.id,))
        return await ask(codes)

    monkeypatch.setattr(services.market, "quotes", remove_me)
    await watch.save_profits(database, services.market)
    async with database.begin() as conn:
        saved = await db.many(conn, "SELECT a.user_id FROM live_profits p JOIN accounts a ON a.id = p.account_id")
    assert [row["user_id"] for row in saved] == [other.id]


async def test_profit_points_are_kept_every_five_minutes(
    free: Person, services: Services, market_server: MarketServer, database: db.Database, exchange: Exchange, start_trader: Start, is_prepared
) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, "buy 10:01 10"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    exchange.now.move(300)
    market_server.stocks[CHIP].price = 71_000
    await watch.save_profits(database, services.market)
    await watch.save_profits(database, services.market)
    equity = (await free.get("/api/live/report"))["equity"]
    assert equity["columns"] == ["t", "value"]
    assert [value for t, value in equity["rows"] if t == int(exchange.now() // 300) * 300] == [9_000 - 105]
    market_server.stocks[CHIP].price = None  # 현재가를 모르면 손익도 모른다. 0원으로 적지 않는다
    unknown = await free.get("/api/live/report")
    assert (unknown["summary"]["pnl"], unknown["holdings"][0]["pnl"], unknown["trades"][0]["pnl"]) == (None, None, None)
