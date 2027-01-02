"""시험 날을 09:30부터 다시 시작하기(app/restart_day.py). `./dev.sh up`이 켤 때마다 부른다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

import pytest

from app import db, restart_day
from tests.app.conftest import TRADING_DAY, FakeClock, Person, Site
from tests.app.exchange import Exchange, until
from tests.app.standins import CHIP, SHIP, SHOP, MarketServer
from tests.app.test_backtests import request as backtest
from tests.app.test_connection import connect
from tests.app.test_live import BOUGHT, Start, is_prepared, turn_on, wait_live, wait_orders  # noqa: F401  is_prepared는 준비물이다
from tests.app.test_orders import balance_holds, order, set_limits

Restart = Callable[[], Awaitable[str]]


@pytest.fixture
async def free(me: Person, database: db.Database) -> Person:
    await set_limits(database, me.id)
    return me


@pytest.fixture
def restart(now: FakeClock, market_server: MarketServer, database_url: str, schema: str) -> Restart:
    """`./dev.sh up`이 하는 대로 시계와 시세를 09:30으로 되돌리고 기록을 맞춘다."""

    async def start_over() -> str:
        now.set(TRADING_DAY, 9, 30)
        market_server.bars.clear()
        for stock in market_server.stocks.values():
            stock.volume = 1_000
        return await restart_day.turn_back(database_url, schema=schema)

    return start_over


async def later_times(database: db.Database, now: FakeClock) -> dict[str, int]:
    """시각을 적는 모든 칸에서 지금보다 뒤인 것. 끝나는 때처럼 앞날이어야 하는 칸은 뺀다."""
    found = {}
    async with database.begin() as conn:
        columns = await db.many(
            conn,
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema()"
            " AND data_type IN ('double precision', 'bigint') AND (column_name IN ('t', 'created', 'updated', 'started', 'finished', 'heartbeat',"
            " 'seen', 'saved', 'bar_t', 'reset_at', 'waiting_since', 'no_data_since') OR column_name LIKE '%%\\_t')",
        )
        for column in columns:
            table, name = column["table_name"], column["column_name"]
            count = await db.value(conn, f"SELECT count(*) FROM {table} WHERE {name} > %s", (now() + 1,))
            if count:
                found[f"{table}.{name}"] = count
    return found


# --- 돈과 켜 둔 전략 ---


async def test_the_day_starts_over(
    free: Person, database: db.Database, now: FakeClock, exchange: Exchange, start_trader: Start, is_prepared, restart: Restart  # noqa: F811
) -> None:
    now.set(TRADING_DAY, 9, 30, 30)
    first = await start_trader()
    await is_prepared(await turn_on(free, "buy 09:31 10"))
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    now.set(TRADING_DAY, 10, 10)
    await free.post("/api/orders", order(SHIP, shares=3))
    await free.post("/api/orders", order(SHOP, price=4_900))
    await first.stop()

    told = await restart()
    assert "처음으로 돌린 모의 계좌 1개" in told and "지운 주문 3개" in told and "지운 전략 실행 1개" in told
    account = await balance_holds(free)
    assert (account["cash"], account["orderable_cash"], account["holdings"]) == (10_000_000, 10_000_000, [])
    assert [account["pnl"][name] for name in ("today", "realized", "unrealized")] == [0, 0, 0]
    assert (await free.get("/api/orders"))["orders"] == [] and (await free.get("/api/live"))["strategies"] == []
    assert (await free.get("/api/alerts"))["alerts"] == [] and await later_times(database, now) == {}

    # 되돌린 뒤에는 처음 켠 것과 같다. 전략은 첫 봉부터 판단하고, 기다리는 주문도 그때의 체결로 채운다.
    now.move(30)
    await start_trader()
    await is_prepared(await turn_on(free, "buy 09:31 10"))
    waiting = await free.post("/api/orders", order(SHOP, price=4_900, shares=3))
    t = await exchange.end_minute()
    assert t == int(now()) - 2 and (await wait_orders(free, BOUGHT))[0]["ordered_t"] == t
    await exchange.trade(4_900, 3, SHOP)

    async def is_filled() -> bool:
        listed = (await free.get("/api/orders"))["orders"]
        return next(row for row in listed if row["id"] == waiting["id"])["status"] == "filled"

    await until(is_filled)
    assert {row["code"]: row["shares"] for row in (await balance_holds(free))["holdings"]} == {CHIP: 10, SHOP: 3}


async def test_a_strategy_left_on_from_an_earlier_day_is_turned_off(
    free: Person, now: FakeClock, exchange: Exchange, start_trader: Start, is_prepared, restart: Restart  # noqa: F811
) -> None:
    now.set(date(2026, 12, 29), 10, 0, 30)
    trader = await start_trader()
    live_id = await turn_on(free, "buy 10:01 10")
    await is_prepared(live_id)
    await exchange.end_minute()
    await wait_orders(free, BOUGHT)
    now.set(TRADING_DAY, 10, 0, 30)
    t = await exchange.end_minute()
    await wait_live(free, lambda live: live["judged_t"] == t)
    await trader.stop()

    assert "끈 전략 1개" in await restart()
    live = (await free.get("/api/live"))["strategies"][0]
    assert (live["id"], live["state"]) == (live_id, "off") and "다시 시작해서" in live["ended"]
    # 앞선 날의 주문은 있었던 일로 남고, 계좌는 처음으로 돌아간다. 전략이 산 몫이 남아 있으면 없는 주식을 팔려고 한다.
    assert [row["ordered_t"] < now() - 80_000 for row in (await free.get("/api/orders"))["orders"]] == [True]
    account = await balance_holds(free)
    assert (account["cash"], account["holdings"]) == (10_000_000, [])


async def test_the_broker_account_is_taken_away(me: Person, now: FakeClock, restart: Restart) -> None:
    """처음의 잔고를 적어 두지 않아서 되돌릴 수 없다. 다시 연결하면 처음 연결한 것과 같다."""
    await connect(me)
    first = await me.get("/api/account")
    await me.post("/api/orders", order(shares=1))
    assert "지운 증권사 계좌 1개" in await restart()
    assert (await me.get("/api/connection"))["kind"] == "mock"
    assert (await me.get("/api/account"))["cash"] == 10_000_000
    await connect(me)
    again = await me.get("/api/account")
    assert (again["cash"], again["holdings"]) == (first["cash"], first["holdings"])


async def test_people_without_later_records_are_left_alone(me: Person, other: Person, now: FakeClock, restart: Restart) -> None:
    now.set(TRADING_DAY, 9, 29)
    await other.post("/api/orders", order(shares=1))
    kept = await other.get("/api/account")
    now.set(TRADING_DAY, 10)
    await me.post("/api/orders", order(shares=1))
    await restart()
    assert await other.get("/api/account") | {"t": 0} == kept | {"t": 0}
    assert len((await other.get("/api/orders"))["orders"]) == 1 and (await me.get("/api/orders"))["orders"] == []


async def test_a_loss_told_today_can_be_told_again(me: Person, database: db.Database, now: FakeClock, restart: Restart) -> None:
    await me.post("/api/orders", order(shares=1))
    async with database.begin() as conn:
        await conn.execute("UPDATE constitutions SET loss_alerted = %s WHERE user_id = %s", (TRADING_DAY, me.id))
    limits = (await me.get("/api/constitution"))["limits"]
    await restart()
    async with database.begin() as conn:
        assert await db.value(conn, "SELECT loss_alerted FROM constitutions WHERE user_id = %s", (me.id,)) is None
    assert (await me.get("/api/constitution"))["limits"] == limits


# --- 사람이 만든 것 ---


async def test_what_people_made_stays(site: Site, database: db.Database, now: FakeClock, restart: Restart) -> None:
    now.set(TRADING_DAY, 10, 5)
    late = await site.join("늦은손님")
    names = ["가", "나", "다"]
    made = [await late.post("/api/strategies", {"name": name, "source": "on candle(1m) { draw(close) }"}) for name in names]
    await late.put("/api/watchlist", {"codes": [SHIP, CHIP]})
    post = await late.post("/api/share", {"title": "글", "description": "", "strategy_id": made[0]["id"], "backtest_id": None})
    talks = f"/api/community/{CHIP}/posts"
    talked = [await late.post(talks, {"text": text}) for text in ("먼저", "나중")]
    await late.post(f"/api/community/posts/{talked[0]['id']}/comments", {"text": "댓글"})
    running = await late.post("/api/backtests", backtest(), 202)
    limits = (await late.put("/api/constitution", {"limits": {"daily_buy": 3_000_000}}))["limits"]
    now.set(TRADING_DAY, 9, 30)
    assert {"users.created", "strategies.updated", "posts.t", "backtests.created"} <= set(await later_times(database, now))

    assert "시각을 당긴 기록" in await restart()
    assert await later_times(database, now) == {}
    # 로그인이 이어지고, 목록의 차례도 그대로다.
    assert [row["name"] for row in (await late.get("/api/strategies"))["strategies"]] == names[::-1]
    assert (await late.get("/api/watchlist"))["codes"] == [SHIP, CHIP]
    assert [row["id"] for row in (await late.get("/api/share"))["posts"]] == [post["id"]]
    assert [row["text"] for row in (await late.get(talks))["posts"]] == ["나중", "먼저"]
    assert [row["id"] for row in (await late.get("/api/backtests"))["backtests"]] == [running["id"]]
    assert (await late.get("/api/constitution"))["limits"] == limits
    changed = await late.get(f"/api/strategies/{made[1]['id']}")
    await late.put(f"/api/strategies/{made[1]['id']}", {"name": "나 고침", "base_updated": changed["updated"]})


async def test_the_login_lasts_as_long_as_before(me: Person, database: db.Database, now: FakeClock, restart: Restart) -> None:
    async def left() -> list[Any]:
        async with database.begin() as conn:
            return [row["left"] for row in await db.many(conn, "SELECT expires - created AS left FROM sessions")]

    before = await left()
    await restart()
    assert await left() == before and (await me.get("/api/me"))["user"]["id"] == me.id


async def test_it_says_nothing_when_there_is_nothing_to_turn_back(me: Person, now: FakeClock, restart: Restart) -> None:
    await me.post("/api/orders", order(shares=1))
    assert await restart()
    assert await restart() == ""


# --- 하지 않는 때 ---


@pytest.fixture
def sample_day(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("APP_DATABASE_URL", database_url)
    monkeypatch.setenv("MARKET_SOURCE", "sample")
    monkeypatch.setenv("CLOCK_OFFSET_SECONDS", "-3600")


@pytest.mark.parametrize(("name", "value", "why"), [
    ("APP_DATABASE_URL", "postgresql://a:b@db.example.com:5432/x", "내 컴퓨터의 DB가 아니라서"),
    ("APP_DATABASE_URL", "postgresql://a:b@127.0.0.1:15432/x?host=db.example.com", "내 컴퓨터의 DB가 아니라서"),
    ("MARKET_SOURCE", "live", "시계를 시험 날로 옮긴 때"),
    ("CLOCK_OFFSET_SECONDS", "0", "시계를 시험 날로 옮긴 때"),
])
def test_it_refuses_anything_but_a_sample_day(
    sample_day: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str, value: str, why: str
) -> None:
    async def never(*_: object, **__: object) -> str:
        raise AssertionError("it must not touch the database")

    monkeypatch.setattr(restart_day, "turn_back", never)
    monkeypatch.setenv(name, value)
    assert restart_day.main() == 1
    assert why in capsys.readouterr().err


async def test_it_waits_for_no_running_strategy(
    me: Person, now: FakeClock, exchange: Exchange, start_trader: Start, restart: Restart, monkeypatch: pytest.MonkeyPatch
) -> None:
    """전략 실행이 켜져 있으면 되돌린 것을 다시 덮어쓴다. 거절하고 아무것도 바꾸지 않는다."""
    monkeypatch.setattr(restart_day, "_WAIT_SECONDS", 1)
    await me.post("/api/orders", order(shares=1))
    trader = await start_trader()
    with pytest.raises(restart_day.psycopg.errors.LockNotAvailable):
        await restart()
    assert len((await me.get("/api/orders"))["orders"]) == 1
    await trader.stop()
    assert "지운 주문 1개" in await restart()
