"""진짜 컴파일러와 VM으로 끝까지 이어 본다. 빌드하지 않은 곳에서는 건너뛴다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from app import config, db
from app.backtest_worker import Worker
from app.clients.alchemy import AlchemyClient, is_ready
from app.services import Services
from app.vm_rows import columns_for
from market_data import bar_files
from tests.app.conftest import Person
from tests.app.exchange import Exchange, RunningTrader
from tests.app.standins import CHIP, SHIP, GraphServer
from tests.app.test_backtests import DAYS, bars, index, make_bars, run_and_read  # noqa: F401
from tests.app.test_backtests import request as backtest_request
from tests.app.test_live import is_prepared, journal, request, wait_live, wait_orders  # noqa: F401
from tests.app.test_orders import balance_holds, order, set_limits

pytestmark = pytest.mark.skipif(not is_ready(AlchemyClient()), reason="Alchemy/target/release가 없다")

Start = Callable[[], Awaitable[RunningTrader]]

TRADE = """guard { stop_loss = 3% }
on candle(1m) {
    if close >= 70100원 { buy(10주) }
    if position.return_pct >= 1% { sell(position.shares) }
}"""
BROKEN = """guard { stop_loss = 3% }
on candle(1m) {
    if close / (close - close) > 1 { buy(10주) }
}"""
SUPPLIER = f"""leader = "{SHIP}"
guard {{ stop_loss = 3% }}
on candle(1m) {{
    if contains_stock(leader.suppliers, stock) and leader.change_from_prev_close_pct >= 1% {{ buy(10주) }}
}}"""


@pytest.fixture
def real(services: Services, vm: Path) -> AlchemyClient:
    """대역을 넣는 준비물(vm)이 끝난 다음에 진짜로 바꾼다."""
    services.alchemy = AlchemyClient()
    return services.alchemy


@pytest.fixture
async def free(me: Person, database: db.Database) -> Person:
    await set_limits(database, me.id)
    return me


async def turn_on(person: Person, source: str, codes: list[str] | None = None) -> str:
    strategy = await person.post("/api/strategies", {"name": "진짜 전략", "source": source})
    return (await person.post("/api/live", request(strategy["id"], source, codes)))["id"]


# --- 검사 ---


async def test_the_check_has_what_we_read() -> None:
    client = AlchemyClient()
    checked = await client.check(SUPPLIER)
    assert (checked["ok"], checked["kind"], checked["leader"]["code"]) == (True, "trade", SHIP)
    assert checked["requirements"]["relations"] is True
    columns, unknown = columns_for(checked)
    assert unknown == [] and {"leader.close", "leader.prev_day_close", "leader.suppliers"} <= set(columns)
    broken = await client.check("on candle(1m) { if close > { buy(10주) } }")
    assert broken["ok"] is False and {"line", "column", "end_line", "end_column", "type", "message"} <= set(broken["errors"][0])


# --- 백테스트 ---


@pytest.fixture
def worker(services: Services, real: AlchemyClient, bars: Path, tmp_path: Path) -> Worker:  # noqa: F811
    return Worker(services, folder=tmp_path / "work")


async def test_a_backtest_adds_up(me: Person, worker: Worker, index: None) -> None:  # noqa: F811
    done = await run_and_read(me, worker, backtest_request(TRADE, [CHIP, SHIP]))
    assert done["status"] == "done", done["error"]
    result, summary = done["result"], done["result"]["summary"]
    assert summary["trade_count"] == len([line for line in result["orders"] if line["filled_t"]]) > 0
    assert round(sum(trade["pnl"] for trade in result["trades"])) == summary["pnl"]
    assert result["equity"]["rows"][-1][1] == 10_000_000 + summary["pnl"]
    assert {trade["exit"] for trade in result["trades"]} <= {"take_profit", "stop_loss", "open"}
    assert "take_profit" in {trade["exit"] for trade in result["trades"]}
    assert result["condition_hits"]["bars"] == 2 * 3 * 10
    assert [hit["text"] for hit in result["condition_hits"]["conditions"]] == ["close >= 70100원", "position.return_pct >= 1%"]
    assert result["index"]["columns"] == ["t", "change_pct"]


async def test_relations_and_the_leader_decide_a_backtest(me: Person, worker: Worker, graph_server: GraphServer) -> None:
    """한바다조선은 날마다 떨어진다. 기준 종목을 미리내로 두면 첫날에만 1% 넘게 오른 봉이 있다."""
    source = SUPPLIER.replace(SHIP, CHIP)
    graph_server.relations[CHIP] = [{"known_at": 0, "suppliers": [], "customers": []}, {"known_at": 1_782_000_000, "suppliers": [SHIP], "customers": []}]
    done = await run_and_read(me, worker, backtest_request(source, [SHIP]))
    assert done["status"] == "done", done["error"]
    assert [(line["side"], line["code"]) for line in done["result"]["orders"]][:1] == [("buy", SHIP)]
    graph_server.relations[CHIP] = [{"known_at": 0, "suppliers": None, "customers": None}]  # 모르면 사지 않는다
    done = await run_and_read(me, worker, backtest_request(source, [SHIP]))
    assert done["result"]["orders"] == []


async def test_a_backtest_that_cannot_be_calculated_says_why(me: Person, worker: Worker) -> None:
    done = await run_and_read(me, worker, backtest_request(BROKEN))
    assert done["status"] == "failed" and "0" in done["error"]


async def test_a_backtest_that_uses_too_much_memory_says_what_to_reduce(
    me: Person, worker: Worker, bars: Path, index: None, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    for day in DAYS:
        bar_files.write_day(day, {CHIP: make_bars(day, [70_000 + minute % 7 * 100 for minute in range(390)])}, bars)
    long = " and ".join(f"sma(close + {number}원, 700) > 0원" for number in range(1, 101))
    greedy = f"guard {{ stop_loss = 3% }}\non candle(1m) {{\n    if {long} {{ buy(10주) }}\n}}"
    with monkeypatch.context() as small:
        small.setattr(config, "VM_MEMORY_MB", 1)
        done = await run_and_read(me, worker, backtest_request(greedy))
    assert done["status"] == "failed" and "메모리를 1MB 넘게 써서" in done["error"]
    assert (await run_and_read(me, worker, backtest_request(greedy)))["status"] == "done"


# --- 켜 둔 전략 ---


async def test_a_live_strategy_buys_takes_profit_and_stops_out(
    free: Person, real: AlchemyClient, exchange: Exchange, start_trader: Start, is_prepared: Any  # noqa: F811
) -> None:
    exchange.add_bar(int(exchange.now()) - 90, 70_000)
    await start_trader()
    await is_prepared(await turn_on(free, TRADE))
    t = await exchange.end_minute(70_100)
    bought = ("buy", 10, 70_100, None, "strategy")
    first = (await wait_orders(free, bought))[0]
    assert first["conditions"] == [{"text": "close >= 70100원", "left": 70_100, "right": 70_100, "unit": "원", "passed": True}]
    live = await wait_live(free, lambda live: live["judged_t"] == t)
    assert [lamp["text"] for lamp in live["conditions"]] == ["close >= 70100원", "position.return_pct >= 1%"]

    exchange.server.stocks[CHIP].bids = [[71_000, 100]]
    await exchange.end_minute(71_000)
    sold = ("sell", 10, 71_000, None, "strategy")
    found = await wait_orders(free, bought, sold)
    assert (await free.get("/api/live/report"))["trades"][0]["exit"] == "take_profit" and found[1]["trade_no"] == 1

    await exchange.end_minute(70_200)
    await wait_orders(free, bought, sold, bought)
    exchange.now.move(5)
    await exchange.trade(68_000)  # -2.996%라서 아직이다
    await exchange.trade(67_990)
    stopped = await wait_orders(free, bought, sold, bought, ("sell", 10, 71_000, None, "stop_loss"))
    assert stopped[3]["conditions"][0]["text"] == "position.return_pct <= -3%"
    await balance_holds(free)


async def test_a_live_strategy_survives_a_restart(
    free: Person, database: db.Database, real: AlchemyClient, exchange: Exchange, start_trader: Start, is_prepared: Any  # noqa: F811
) -> None:
    exchange.add_bar(int(exchange.now()) - 90, 70_000)
    first = await start_trader()
    live_id = await turn_on(free, TRADE)
    await is_prepared(live_id)
    await exchange.end_minute(70_100)
    bought = ("buy", 10, 70_100, None, "strategy")
    await wait_orders(free, bought)
    await free.post("/api/orders", order(side="sell", shares=4))  # 전략이 산 것 가운데 4주를 직접 판다
    await exchange.trade(69_900)
    await first.stop()
    exchange.now.move(70)
    exchange.add_bar(int(exchange.now() // 60) * 60, 71_000)
    await start_trader()
    await wait_orders(free, bought, ("sell", 6, 70_000, None, "strategy"))
    assert sum(line.startswith("990010") or "\t990010" in line for line in await journal(database, live_id)) == 3
    await balance_holds(free)


async def test_a_live_strategy_that_cannot_be_calculated_ends_with_the_reason(
    free: Person, real: AlchemyClient, exchange: Exchange, start_trader: Start, is_prepared: Any  # noqa: F811
) -> None:
    await start_trader()
    await is_prepared(await turn_on(free, BROKEN))
    await exchange.end_minute()
    ended = await wait_live(free, lambda live: live["state"] == "error")
    assert "코드를 고친 뒤" in ended["ended"]
