"""백테스트의 줄, 실행, 결과의 모양"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app import backtest_worker, config
from app.backtest import input as bar_input
from app.backtest import jobs
from app.backtest_worker import Worker
from app.services import Services
from market_data import bar_files, intervals
from shared import clock
from tests.app.conftest import FakeClock, Person
from tests.app.standins import CHIP, SHIP, SHOP, GraphServer, MarketServer

MONDAY = date(2026, 12, 21)
DAYS = [MONDAY + timedelta(days=n) for n in range(4)]  # 월~목. 25일은 쉰다
SOURCE = "on candle(1m) { if close > open { buy(10주) } }\n# buy 09:02 10\n# sell 09:05 all gain"


# --- 준비물 ---


def make_bars(day: date, closes: list[int], *, start: tuple[int, int] = (9, 0), prev_close: int = 70_000, volume: int = 100) -> np.ndarray:
    """1분마다 하나씩. 시가는 앞 봉의 종가다."""
    bars = np.zeros(len(closes), bar_files.MINUTE_BAR)
    bars["time"] = clock.at(day, *start) + np.arange(len(closes)) * 60
    bars["close"] = closes
    bars["open"] = [closes[0], *closes[:-1]]
    bars["high"], bars["low"] = np.maximum(bars["open"], bars["close"]) + 10, np.minimum(bars["open"], bars["close"]) - 10
    bars["volume"], bars["traded_value"] = volume, volume * bars["close"]
    bars["prev_close"] = prev_close
    bars["session"] = 1
    return bars


@pytest.fixture
def bars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """나흘 치 봉. 하루에 10분씩이다."""
    folder = tmp_path / "bars"
    monkeypatch.setattr(bar_files, "FOLDER", folder)
    for day in DAYS:
        bar_files.write_day(
            day,
            {
                CHIP: make_bars(day, [70_000, 70_100, 70_200, 71_000, 71_500, 71_600, 71_000, 70_500, 70_400, 70_300]),
                SHIP: make_bars(day, [20_000, 20_050, 20_000, 19_950, 19_900, 19_000, 18_900, 18_950, 19_000, 19_050], prev_close=20_000),
                SHOP: make_bars(day, [5_000] * 10, prev_close=5_000),
            },
            folder,
        )
    bar_files.write_share_changes({}, folder)
    return folder


@pytest.fixture
def make_worker(services: Services, bars: Path, vm: Path, tmp_path: Path) -> Callable[[], Worker]:
    return lambda: Worker(services, folder=tmp_path / "work")


@pytest.fixture
def index(market_server: MarketServer) -> None:
    """코스피와 코스닥의 5분봉. 첫날 앞의 종가는 2,000과 1,000이다."""
    for code, base in (("KOSPI", 2_000), ("KOSDAQ", 1_000)):
        rows = []
        for number, day in enumerate(DAYS):
            prev = base * (1 + number / 100)
            rows += [[clock.at(day, 9, minute), prev, prev, prev, prev * 1.01, None, None, "regular", prev] for minute in (5, 10)]
        market_server.bars[code] = rows


def request(source: str = SOURCE, codes: list[str] | None = None, **changes: Any) -> dict[str, Any]:
    return {
        "strategy_id": None, "source": source, "codes": [CHIP] if codes is None else codes, "from": "2026-12-22", "to": "2026-12-24", "cash": 10_000_000,
        "fee_pct": 0.015, "tax_pct": 0.2, "equity_interval": "5m",
    } | changes  # fmt: skip


async def run_and_read(me: Person, worker: Worker, body: dict[str, Any]) -> dict[str, Any]:
    made = await me.post("/api/backtests", body, 202)
    assert await worker.run_one()
    return await me.get(f"/api/backtests/{made['id']}")


# --- 줄 ---


async def test_a_waiting_backtest_tells_how_many_are_ahead(me: Person, other: Person) -> None:
    first = await me.post("/api/backtests", request(), 202)
    second = await other.post("/api/backtests", request(), 202)
    assert (first["status"], first["queue_ahead"], first["progress"], first["result"]) == ("running", 0, 0, None)
    assert second["queue_ahead"] == 1
    await me.delete(f"/api/backtests/{first['id']}", 204)
    assert (await other.get(f"/api/backtests/{second['id']}"))["queue_ahead"] == 0


async def test_one_person_runs_one_at_a_time(me: Person) -> None:
    await me.post("/api/backtests", request(), 202)
    assert (await me.post("/api/backtests", request(), 409))["error"]["code"] == "running"


async def test_two_requests_at_once_make_one_backtest(me: Person) -> None:
    answers = await asyncio.gather(*(me.http.post("/api/backtests", json=request()) for _ in range(4)))
    assert sorted(answer.status_code for answer in answers) == [202, 409, 409, 409]
    assert (await me.get("/api/backtests"))["count"] == 1


async def test_only_the_person_makes_room_for_new_results(me: Person, services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "BACKTEST_KEEP", 2)
    for _ in range(2):
        await me.post("/api/backtests", request(), 202)
        async with services.db.begin() as conn:
            await conn.execute("UPDATE backtests SET status = 'failed'")
    refused = await me.post("/api/backtests", request(), 409)
    assert refused["error"]["code"] == "full"
    listed = await me.get("/api/backtests")
    assert (listed["count"], listed["limit"]) == (2, 2)
    await me.delete(f"/api/backtests/{listed['backtests'][0]['id']}", 204)
    await me.post("/api/backtests", request(), 202)


async def test_others_cannot_see_or_delete_a_backtest(me: Person, other: Person) -> None:
    made = await me.post("/api/backtests", request(), 202)
    await other.get(f"/api/backtests/{made['id']}", 404)
    await other.delete(f"/api/backtests/{made['id']}", 404)
    assert (await other.get("/api/backtests"))["backtests"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"codes": [f"{990000 + n}" for n in range(21)]}, {"codes": []}, {"codes": ["삼성"]}, {"from": "2026-12-24", "to": "2026-12-22"},
        {"to": "2027-01-04"}, {"from": "2026-12-26", "to": "2026-12-27"}, {"cash": 0}, {"fee_pct": -1}, {"tax_pct": 50}, {"equity_interval": "7m"},
        {"from": "어제"},
    ],
)  # fmt: skip
async def test_bad_requests_are_refused_with_a_reason(me: Person, changes: dict[str, Any]) -> None:
    refused = await me.post("/api/backtests", request(**changes), 422)
    assert refused["error"]["message"].endswith("요.")


async def test_the_same_stock_twice_counts_once(me: Person) -> None:
    assert (await me.post("/api/backtests", request(codes=[CHIP, SHIP, CHIP]), 202))["request"]["codes"] == [CHIP, SHIP]


async def test_code_that_cannot_run_is_refused(me: Person, services: Services) -> None:
    refused = await me.post("/api/backtests", request("틀린 코드"), 422)
    assert refused["error"]["code"] == "bad_source"
    assert refused["check"]["errors"]
    assert (await me.post("/api/backtests", request("plot(close)"), 422))["error"]["code"] == "chart_strategy"
    three = "on candle(3m) { buy(1주) }"
    services.alchemy.answers[three] = {"interval": "3m", "unsupported_modes": [{"mode": "backtest", "reason": "interval_unavailable"}]}
    assert "봉 길이" in (await me.post("/api/backtests", request(three), 422))["error"]["message"]


# --- 나눠 가져가기 ---


async def add_job(services: Services, person: Person, lane: str = "short") -> int:
    made = await person.post("/api/backtests", request(), 202)
    async with services.db.begin() as conn:
        await conn.execute("UPDATE backtests SET lane = %s WHERE id = %s", (lane, made["id"]))
    return made["id"]


async def test_two_workers_never_take_the_same_job(me: Person, other: Person, services: Services) -> None:
    ids = {await add_job(services, me), await add_job(services, other)}
    taken = await asyncio.gather(*(jobs.claim(services.db, f"worker {n}") for n in range(4)))
    assert sorted(job["id"] for job in taken if job) == sorted(ids)


async def test_a_long_job_leaves_a_worker_for_short_ones(me: Person, other: Person, site: Any, services: Services, now: FakeClock) -> None:
    third = await site.join("저녁")
    for worker in ("a", "b"):
        await jobs.say_alive(services.db, worker)
    first = await add_job(services, me, "long")
    assert (await jobs.claim(services.db, "a"))["id"] == first  # type: ignore[index]
    await add_job(services, other, "long")
    assert await jobs.claim(services.db, "b") is None  # 긴 일이 하나 도는 동안 한 자리는 비워 둔다
    short = await add_job(services, third)
    assert (await jobs.claim(services.db, "b"))["id"] == short  # type: ignore[index]


async def test_a_long_job_does_not_wait_forever(me: Person, other: Person, services: Services, now: FakeClock) -> None:
    long = await add_job(services, me, "long")
    now.move(61)
    await add_job(services, other)
    assert (await jobs.claim(services.db, "a"))["id"] == long  # type: ignore[index]


async def test_a_dead_workers_job_is_tried_once_more_then_fails(me: Person, services: Services, now: FakeClock) -> None:
    job_id = await add_job(services, me)
    first = await jobs.claim(services.db, "a")
    assert await jobs.claim(services.db, "b") is None
    now.move(31)
    second = await jobs.claim(services.db, "b")
    assert first and second and second["id"] == job_id
    # 늦게 살아난 앞의 프로그램은 아무것도 바꾸지 못한다
    assert not await jobs.keep(services.db, first, 0.9)
    assert not await jobs.finish(services.db, first, {}, "late.json.gz")
    now.move(31)
    assert await jobs.claim(services.db, "c") is None
    failed = await me.get(f"/api/backtests/{job_id}")
    assert (failed["status"], failed["error"].endswith("돌려 주세요.")) == ("failed", True)
    assert (await me.get("/api/alerts"))["alerts"][0]["kind"] == "backtest"


async def test_two_workers_share_the_queue(
    me: Person, other: Person, site: Any, make_worker: Callable[[], Worker], index: None
) -> None:
    people = [me, other, await site.join("저녁"), await site.join("아침")]
    made = [(person, (await person.post("/api/backtests", request(), 202))["id"]) for person in people]
    stop = asyncio.Event()
    running = [asyncio.create_task(make_worker().run(stop)) for _ in range(2)]
    try:
        async with asyncio.timeout(20):
            for person, backtest_id in made:
                while (found := await person.get(f"/api/backtests/{backtest_id}"))["status"] == "running":
                    await asyncio.sleep(0.05)
                assert found["status"] == "done", found["error"]
    finally:  # 실패해도 끄고 나간다. 켜 두면 시험이 끝나지 않는다
        stop.set()
        await asyncio.gather(*running)


# --- 돌리기 ---


async def test_the_result_has_the_shape_the_screen_expects(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    found = await run_and_read(me, make_worker(), request(codes=[CHIP, SHOP]))
    assert (found["status"], found["progress"], found["error"], found["queue_ahead"]) == ("done", 1, None, None)
    assert found["request"] == request(codes=[CHIP, SHOP])
    result = found["result"]
    assert set(result) == {
        "interval", "leader", "symbols", "summary", "equity", "index", "trades", "orders", "condition_hits", "elapsed_ms", "skipped_days", "notes",
    }  # fmt: skip
    assert set(result["summary"]) == {
        "return_pct", "pnl", "trade_count", "closed", "wins", "win_rate_pct", "mdd_pct", "mdd_t", "avg_win_pct", "avg_loss_pct", "profit_factor",
        "fees", "taxes", "slippage_pct", "days", "blocked",
    }  # fmt: skip
    assert result["symbols"][1] == {"code": SHOP, "name": "시나브로정밀", "market": "KOSDAQ"}
    assert result["equity"]["columns"] == ["t", "value"]
    assert result["index"]["columns"] == ["t", "change_pct"]
    assert set(result["trades"][0]) == {
        "no", "code", "shares", "buy_t", "buy_price", "sell_t", "sell_price", "exit", "pnl", "pnl_pct", "cost", "market_buy_pct", "market_sell_pct",
    }  # fmt: skip
    assert set(result["orders"][0]) == {
        "code", "side", "shares", "reason", "order_type", "limit_price", "expires_t", "ordered_t", "signal_price", "filled_t", "price", "fee", "tax",
        "unfilled", "trade_no", "conditions",
    }  # fmt: skip
    listed = (await me.get("/api/backtests"))["backtests"][0]
    assert listed["result"] == {"summary": result["summary"]}


async def test_trades_and_summary_add_up(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    result = (await run_and_read(me, make_worker(), request()))["result"]
    tuesday = date(2026, 12, 22)
    trade, summary = result["trades"][0], result["summary"]
    # 09:02에 끝난 봉에서 내고 다음 봉의 시가에 산다. 파는 것도 같다
    assert (trade["buy_t"], trade["buy_price"]) == (clock.at(tuesday, 9, 3), 70_100)
    assert (trade["sell_t"], trade["sell_price"], trade["exit"]) == (clock.at(tuesday, 9, 6), 71_500, "take_profit")
    buy_fee, sell_fee, tax = 105, 107, 1_430
    assert trade["pnl"] == 715_000 - 701_000 - buy_fee - sell_fee - tax
    assert trade["cost"] == buy_fee + sell_fee + tax
    assert trade["pnl_pct"] == pytest.approx(trade["pnl"] / (701_000 + buy_fee) * 100, abs=0.01)
    assert (summary["trade_count"], summary["closed"], summary["wins"], summary["win_rate_pct"]) == (6, 3, 3, 100)
    assert summary["pnl"] == sum(item["pnl"] for item in result["trades"]) == result["equity"]["rows"][-1][1] - 10_000_000
    assert (summary["fees"], summary["taxes"]) == (3 * (buy_fee + sell_fee), 3 * tax)
    assert (summary["days"], summary["blocked"], summary["profit_factor"]) == (3, 0, None)
    assert [order["trade_no"] for order in result["orders"]] == [None, 1, None, 2, None, 3]


async def test_shares_left_at_the_end_are_an_open_trade(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    result = (await run_and_read(me, make_worker(), request("buy(10주)\n# buy 09:02 10")))["result"]
    [trade] = result["trades"]
    assert (trade["exit"], trade["sell_t"], trade["sell_price"]) == ("open", None, None)
    assert trade["pnl"] == 703_000 - 701_000 - 105 == result["summary"]["pnl"]
    assert (result["summary"]["closed"], result["summary"]["win_rate_pct"]) == (0, None)


async def test_losses_make_a_drawdown(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    source = "buy(100주)\n# buy 09:02 100\n# stop 3"
    result = (await run_and_read(me, make_worker(), request(source, [SHIP], to="2026-12-22")))["result"]
    [trade] = result["trades"]
    assert (trade["exit"], trade["sell_price"]) == ("stop_loss", 19_000)
    summary = result["summary"]
    lowest = 10_000_000 - 2_005_000 - 300 + 1_900_000
    assert summary["mdd_t"] in (clock.at(date(2026, 12, 22), 9, 6), clock.at(date(2026, 12, 22), 9, 7))
    assert summary["mdd_pct"] <= round((lowest / 10_000_000 - 1) * 100, 2)
    assert (summary["avg_win_pct"], summary["profit_factor"]) == (None, 0)
    assert result["orders"][1]["reason"] == "stop_loss"


async def test_a_buy_without_money_is_counted_as_blocked(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    result = (await run_and_read(me, make_worker(), request("buy(10주)\n# buy 09:02 200")))["result"]
    assert result["trades"] == []
    assert result["summary"]["blocked"] == 3
    assert {order["unfilled"] for order in result["orders"]} == {"no_cash"}
    assert result["condition_hits"]["conditions"][0]["hits"] == 3
    assert (result["summary"]["pnl"], result["summary"]["mdd_pct"], result["summary"]["mdd_t"]) == (0, 0, None)


async def test_equity_and_index_have_a_point_every_five_minutes(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    result = (await run_and_read(me, make_worker(), request("buy(10주)\n# buy 09:02 10", to="2026-12-22")))["result"]
    day = date(2026, 12, 22)
    assert [row[0] for row in result["equity"]["rows"]] == [clock.at(day, 9, 5), clock.at(day, 9, 10)]
    assert result["equity"]["rows"][0][1] == 10_000_000 - 701_000 - 105 + 715_000
    # 첫날 앞의 종가에 견준다
    assert result["index"]["rows"] == [[clock.at(day, 9, 5), 1.0], [clock.at(day, 9, 10), 1.0]]
    assert result["trades"][0]["market_buy_pct"] == 1.0


async def test_the_market_change_comes_from_the_stocks_own_market(me: Person, make_worker: Callable[[], Worker], market_server: MarketServer, index: None) -> None:
    for row in market_server.bars["KOSDAQ"]:
        row[4] = row[8] * 0.98
    result = (await run_and_read(me, make_worker(), request("buy(10주)\n# buy 09:02 10\n# sell 09:05 all", [SHOP], to="2026-12-22")))["result"]
    assert (result["trades"][0]["market_buy_pct"], result["trades"][0]["exit"]) == (-2.0, "sell")


async def test_days_without_stored_bars_are_skipped_and_told(me: Person, make_worker: Callable[[], Worker], bars: Path, index: None) -> None:
    bar_files.forget_days([date(2026, 12, 23)], bars)
    result = (await run_and_read(me, make_worker(), request()))["result"]
    assert result["skipped_days"] == ["2026-12-23"]
    assert result["summary"]["days"] == 2
    assert any("1일" in note for note in result["notes"])
    assert {clock.to_kst(row[0]).day for row in result["index"]["rows"]} == {22, 24}


async def test_limit_orders_come_with_a_note(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    result = (await run_and_read(me, make_worker(), request("buy(10주, 70000원)\n# buy 09:02 10 at 70000")))["result"]
    order = result["orders"][0]
    assert (order["order_type"], order["limit_price"]) == ("limit", 70_000)
    assert order["expires_t"] == order["ordered_t"] + 300
    assert any("지정가" in note for note in result["notes"])


async def test_a_missing_index_does_not_spoil_the_result(me: Person, make_worker: Callable[[], Worker]) -> None:
    result = (await run_and_read(me, make_worker(), request()))["result"]
    assert result["index"] is None
    assert result["trades"][0]["market_buy_pct"] is None
    assert any("코스피" in note for note in result["notes"])


async def test_a_failed_run_tells_why(me: Person, other: Person, make_worker: Callable[[], Worker], index: None) -> None:
    refused = await run_and_read(me, make_worker(), request("buy(1주)\n# fail 0으로 나눴습니다."))
    assert (refused["status"], refused["result"]) == ("failed", None)
    assert "0으로 나눴습니다" in refused["error"]
    crashed = await run_and_read(other, make_worker(), request("buy(1주)\n# crash"))
    assert "panicked" not in crashed["error"]
    assert crashed["error"].endswith("돌려 주세요.")


async def test_a_result_too_big_to_read_is_refused(me: Person, other: Person, make_worker: Callable[[], Worker], index: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """한 사람의 결과가 실행 프로그램의 메모리를 다 쓰면 뒤에 선 사람의 일까지 멈춘다(Alchemy 명세 11.1, X07)."""
    alone = (await run_and_read(other, make_worker(), request()))["result"]
    with monkeypatch.context() as small:
        small.setattr(config, "BACKTEST_OUTPUT_MB", 0)
        refused = await run_and_read(me, make_worker(), request())
    assert (refused["status"], refused["result"]) == ("failed", None)
    assert "횟수가 너무 많아" in refused["error"]
    again = (await run_and_read(other, make_worker(), request()))["result"]
    assert again["trades"] == alone["trades"] and again["summary"] == alone["summary"]


def test_blocked_buys_are_cut_before_reading_but_all_counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """돈이 떨어진 전략은 봉마다 못 산 주문을 낸다. 다 읽으면 결과가 커서 거절하게 된다."""

    def order(number: int, side: str, reason: str) -> dict[str, Any]:
        conditions = [{"text": 'name == "},{\\"code\\":"', "left": number}, {"text": "close > 1", "left": 2}]
        return {"code": SHIP, "side": side, "reason": reason, "number": number, "conditions": conditions}

    unfilled = [order(n, "sell", "no_shares") if n % 4 == 0 else order(n, "buy", "no_cash") for n in range(12)]
    answer = {"ok": True, "fills": [order(99, "buy", "no_cash")], "unfilled": unfilled, "equity": [{"value": 1}]}
    path = tmp_path / "report.json"
    path.write_text(json.dumps(answer, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    monkeypatch.setattr(config, "BACKTEST_KEEP_BLOCKED", 2)
    read = backtest_worker._read_answer(path, 0, "")
    assert [item["number"] for item in read["unfilled"]] == [0, 1, 2, 4, 8]
    assert read["blocked_dropped"] == 7
    assert read["fills"] == answer["fills"] and read["equity"] == answer["equity"]
    monkeypatch.setattr(config, "BACKTEST_KEEP_BLOCKED", 100)
    assert backtest_worker._read_answer(path, 0, "") == answer | {"blocked_dropped": 0}
    path.write_text(json.dumps(answer | {"unfilled": []}, separators=(",", ":")))
    assert backtest_worker._read_answer(path, 0, "")["unfilled"] == []


async def test_no_stored_day_at_all_fails_with_a_reason(me: Person, make_worker: Callable[[], Worker]) -> None:
    failed = await run_and_read(me, make_worker(), request(**{"from": "2026-12-14", "to": "2026-12-18"}))
    assert "저장되지 않아" in failed["error"]


async def test_progress_is_told_while_running(me: Person, services: Services, make_worker: Callable[[], Worker], index: None) -> None:
    made = await me.post("/api/backtests", request("buy(1주)\n# sleep 0.1"), 202)
    run = asyncio.create_task(make_worker().run_one())
    seen = set()
    while not run.done():
        seen.add((await me.get(f"/api/backtests/{made['id']}"))["progress"])
        await asyncio.sleep(0.05)
    assert await run
    assert any(0.1 < value < 1 for value in seen)


async def test_deleting_stops_the_run(me: Person, services: Services, make_worker: Callable[[], Worker], tmp_path: Path, index: None) -> None:
    made = await me.post("/api/backtests", request("buy(1주)\n# sleep 5"), 202)
    run = asyncio.create_task(make_worker().run_one())
    while not list((tmp_path / "work").glob("*/report.json")):
        await asyncio.sleep(0.02)
    await me.delete(f"/api/backtests/{made['id']}", 204)
    async with asyncio.timeout(6):
        await run
    assert not list((tmp_path / "work").iterdir())
    assert not (tmp_path / "results").exists()
    await me.post("/api/backtests", request(), 202)


async def test_deleting_while_the_bars_are_written_is_not_an_error(
    me: Person, make_worker: Callable[[], Worker], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """사람이 지운 것이다. 스레드가 봉을 적다가 멈춰도 로그에 오류로 남기지 않는다."""
    is_writing = threading.Event()

    def write_until_stopped(*args: Any, report: Callable[[float], None], **more: Any) -> None:
        while True:  # 멈추라고 하면 report가 예외를 던진다
            is_writing.set()
            report(0.5)
            time.sleep(0.01)

    monkeypatch.setattr(bar_input, "write_bars", write_until_stopped)
    caplog.set_level(logging.INFO, logger="app.backtest_worker")
    made = await me.post("/api/backtests", request(), 202)
    run = asyncio.create_task(make_worker().run_one())
    assert await asyncio.to_thread(is_writing.wait, 5)
    await me.delete(f"/api/backtests/{made['id']}", 204)
    async with asyncio.timeout(10):
        assert await run
    assert "is gone" in caplog.text
    assert not [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]


async def test_turning_off_a_worker_gives_the_job_back(me: Person, make_worker: Callable[[], Worker], tmp_path: Path, index: None) -> None:
    made = await me.post("/api/backtests", request("buy(1주)\n# sleep 5"), 202)
    stop = asyncio.Event()
    run = asyncio.create_task(make_worker().run(stop))
    while not list((tmp_path / "work").glob("*/report.json")):
        await asyncio.sleep(0.02)
    stop.set()
    async with asyncio.timeout(5):
        await run
    waiting = await me.get(f"/api/backtests/{made['id']}")
    assert (waiting["status"], waiting["queue_ahead"]) == ("running", 0)


async def test_the_result_is_the_same_with_and_without_compression(me: Person, make_worker: Callable[[], Worker], index: None) -> None:
    found = await run_and_read(me, make_worker(), request())
    zipped, plain = [await me.http.get(f"/api/backtests/{found['id']}", headers={"Accept-Encoding": way}) for way in ("gzip", "identity")]
    assert (zipped.headers.get("content-encoding"), plain.headers.get("content-encoding")) == ("gzip", None)
    assert zipped.json() == plain.json() == found
    assert set(found) == {"id", "name", "created", "request", "result", "status", "progress", "queue_ahead", "error"}


async def test_deleting_a_result_deletes_its_file(me: Person, make_worker: Callable[[], Worker], tmp_path: Path, index: None) -> None:
    found = await run_and_read(me, make_worker(), request())
    assert len(list((tmp_path / "results").iterdir())) == 1
    await me.delete(f"/api/backtests/{found['id']}", 204)
    assert not list((tmp_path / "results").iterdir())


@pytest.mark.parametrize("harm", [Path.unlink, lambda file: file.write_bytes(file.read_bytes()[:40]), lambda file: file.write_bytes(b"{}")])
async def test_a_lost_result_says_to_run_it_again(
    me: Person, make_worker: Callable[[], Worker], tmp_path: Path, index: None, harm: Callable[[Path], Any]
) -> None:
    """파일이 없거나 깨졌으면 기다려도 소용없다. 목록과 지우기는 그대로 된다."""
    found = await run_and_read(me, make_worker(), request())
    harm(next((tmp_path / "results").iterdir()))
    answer = await me.get(f"/api/backtests/{found['id']}", 404)
    assert "다시 돌려" in answer["error"]["message"]
    assert (await me.get("/api/backtests"))["backtests"][0]["result"]["summary"]
    await me.delete(f"/api/backtests/{found['id']}", 204)


# --- VM에 넣는 봉 ---


def make_plan(codes: list[str], columns: list[str], *, first: date = DAYS[1], last: date = DAYS[-1], **changes: Any) -> bar_input.Plan:
    checked = {"required_fields": columns, "interval": "1m", "warmup_bars": 0, "warmup_from_day_start": False, "leader": None} | changes
    return bar_input.make_plan({"codes": codes, "from": first.isoformat(), "to": last.isoformat()}, checked)


def write(plan: bar_input.Plan, path: Path, relations: Any = ()) -> tuple[list[dict[str, str]], bar_input.Written]:
    days, _ = bar_input.find_days(plan)
    written = bar_input.write_bars(path, plan, days, relations=relations, names={CHIP: "미리내반도체"})
    lines = path.read_text().splitlines()
    columns = lines[0].split("\t")
    return [dict(zip(columns, line.split("\t"), strict=True)) for line in lines[1:]], written


def test_rows_go_by_time_then_by_the_chosen_order(bars: Path, tmp_path: Path) -> None:
    rows, written = write(make_plan([SHIP, CHIP], ["close"]), tmp_path / "bars.tsv")
    assert [row["stock.ticker"] for row in rows[:4]] == [SHIP, CHIP, SHIP, CHIP]
    times = [int(row["bar_close_time"]) for row in rows]
    assert times == sorted(times)
    assert times[0] == clock.at(DAYS[1], 9, 1)
    assert written.last_close == {SHIP: 19_050, CHIP: 70_300}
    assert written.rows == len(rows) == 60


def test_warmup_bars_come_before_the_first_day(bars: Path, tmp_path: Path) -> None:
    rows, written = write(make_plan([CHIP], ["close"], warmup_bars=4), tmp_path / "bars.tsv")
    assert [int(row["bar_close_time"]) for row in rows[:5]] == [clock.at(DAYS[0], 9, minute) for minute in (7, 8, 9, 10)] + [clock.at(DAYS[1], 9, 1)]
    assert not written.is_warmup_short
    _, written = write(make_plan([CHIP], ["close"], warmup_bars=11), tmp_path / "bars.tsv")
    assert written.is_warmup_short


def test_daily_values_start_from_the_first_bar_of_the_day(bars: Path, tmp_path: Path) -> None:
    plan = make_plan([CHIP], ["day_high", "day_volume", "day_open"], warmup_bars=2, warmup_from_day_start=True)
    rows, _ = write(plan, tmp_path / "bars.tsv")
    assert int(rows[0]["bar_close_time"]) == clock.at(DAYS[0], 9, 1)
    assert [row["day_volume"] for row in rows[8:12]] == ["900", "1000", "100", "200"]
    assert (rows[9]["day_high"], rows[10]["day_high"], rows[10]["day_open"]) == ("71610", "70010", "70000")


def test_unknown_values_are_empty(bars: Path, tmp_path: Path) -> None:
    bar_files.write_day(DAYS[1], {CHIP: make_bars(DAYS[1], [70_000], prev_close=-1)}, bars)
    rows, _ = write(make_plan([CHIP], ["prev_day_close"], last=DAYS[1]), tmp_path / "bars.tsv")
    assert rows[0]["prev_day_close"] == ""


def test_the_leader_bar_is_the_last_finished_one(bars: Path, tmp_path: Path) -> None:
    leader = make_bars(DAYS[1], [30_000, 30_500], start=(9, 2), prev_close=29_000)  # 09:03과 09:04에 끝난다
    bar_files.write_day(DAYS[1], {CHIP: make_bars(DAYS[1], [70_000] * 6), SHIP: leader}, bars)
    bar_files.write_bars({SHIP: np.zeros(0, bar_files.MINUTE_BAR)}, DAYS[0], DAYS[0], bars)
    plan = make_plan([CHIP], ["leader.close", "leader.prev_day_close"], last=DAYS[1], leader={"code": SHIP})
    rows, _ = write(plan, tmp_path / "bars.tsv")
    assert [row["leader.close"] for row in rows] == ["", "", "30000", "30500", "30500", "30500"]
    assert rows[3]["leader.prev_day_close"] == "29000"


def test_relations_are_the_ones_known_at_that_time(bars: Path, tmp_path: Path) -> None:
    relations = [
        {"known_at": clock.at(DAYS[1], 9, 2), "suppliers": ["990130"], "customers": None},
        {"known_at": clock.at(DAYS[1], 9, 4), "suppliers": [], "customers": None},
    ]
    plan = make_plan([CHIP], ["leader.suppliers", "leader.customers"], last=DAYS[1], leader={"code": SHIP})
    rows, _ = write(plan, tmp_path / "bars.tsv", relations)
    assert [row["leader.suppliers"] for row in rows[:5]] == ["", '["990130"]', '["990130"]', "[]", "[]"]
    assert rows[2]["leader.customers"] == "null"


async def test_relations_are_asked_from_the_first_warmup_bar(
    me: Person, services: Services, make_worker: Callable[[], Worker], graph_server: GraphServer, index: None
) -> None:
    source = 'leader = "990020"\nbuy(1주)\n# buy 09:02 10'
    services.alchemy.answers[source] = {
        "required_fields": ["leader.suppliers"], "leader": {"code": SHIP}, "warmup_bars": 3,
        "requirements": {"leader": True, "relations": True, "ticks": False, "fills": False},
    }  # fmt: skip
    graph_server.relations[SHIP] = [{"known_at": clock.at(DAYS[0], 0), "suppliers": [CHIP], "customers": []}]
    result = (await run_and_read(me, make_worker(), request(source)))["result"]
    assert result["leader"] == SHIP
    asked = graph_server.asked[-1]
    assert (asked["code"], int(asked["from"])) == (SHIP, clock.at(DAYS[0], 9, 8))
    graph_server.is_down = True
    failed = await run_and_read(me, make_worker(), request(source))
    assert "회사 관계" in failed["error"]


def test_long_bars_are_the_same_as_the_charts(bars: Path, tmp_path: Path) -> None:
    rows, _ = write(make_plan([CHIP], ["volume", "bar_open_time"], interval="5m", warmup_bars=1), tmp_path / "bars.tsv")
    chart = intervals.group_minutes(intervals.from_minutes(bar_files.read_minute_bars(CHIP, DAYS[0], DAYS[-1])), 5)[1:]
    assert [(int(row["bar_close_time"]), int(row["high"]), int(row["volume"])) for row in rows] == [
        (bar["t"], bar["high"], bar["volume"]) for bar in chart
    ]
    assert int(rows[0]["bar_close_time"]) - int(rows[0]["bar_open_time"]) == 300


@pytest.mark.parametrize("day", [DAYS[1], DAYS[2], DAYS[3]])
def test_a_stock_split_inside_the_period_is_refused(bars: Path, tmp_path: Path, day: date) -> None:
    """저장할 때 적어 둔 목록만 본다(틱큐 명세 2번). 바뀐 날의 봉에는 바뀌기 전의 전날 종가가 적혀 있어 그날로 시작하거나 끝나도 안 된다."""
    bar_files.write_share_changes({CHIP: [day], "990999": [DAYS[2]]}, bars)
    with pytest.raises(bar_input.CannotRun, match=f"^12월 {day.day}일에 미리내반도체의 주식 수가 바뀌어"):
        write(make_plan([SHIP, CHIP], ["close"]), tmp_path / "bars.tsv")
    assert write(make_plan([SHIP], ["close"]), tmp_path / "bars.tsv")[1].rows == 30


def test_every_split_is_told_at_once(bars: Path, tmp_path: Path) -> None:
    bar_files.write_share_changes({SHOP: [DAYS[3]], CHIP: [DAYS[0], DAYS[2]]}, bars)
    with pytest.raises(bar_input.CannotRun, match="^12월 23일에 미리내반도체, 12월 24일에 990040의 주식 수가 바뀌어"):
        write(make_plan([SHOP, CHIP], ["close"]), tmp_path / "bars.tsv")


def test_a_split_of_the_leader_counts_when_its_bars_are_used(bars: Path, tmp_path: Path) -> None:
    bar_files.write_share_changes({CHIP: [DAYS[2]]}, bars)
    leader = {"leader": {"code": CHIP}}
    with pytest.raises(bar_input.CannotRun, match="미리내반도체의 주식 수가 바뀌어"):
        write(make_plan([SHIP], ["leader.close"], **leader), tmp_path / "bars.tsv")
    assert write(make_plan([SHIP], ["close"], **leader), tmp_path / "bars.tsv")[1].rows == 30


def test_warmup_starts_after_a_split(bars: Path, tmp_path: Path) -> None:
    """기간 앞에서 바뀌었으면 돌린다. 다만 바뀌기 전의 가격으로 지표를 준비하지 않고, 모자란 만큼 짧게 준비했다고 알린다."""
    bar_files.write_share_changes({CHIP: [DAYS[1]]}, bars)
    rows, written = write(make_plan([CHIP], ["close"], first=DAYS[2], warmup_bars=15), tmp_path / "bars.tsv")
    assert int(rows[0]["bar_close_time"]) == clock.at(DAYS[1], 9, 1) and len(rows) == 30
    assert written.is_warmup_short and written.rows == 20
    rows, written = write(make_plan([CHIP], ["close"], first=DAYS[2], warmup_bars=10), tmp_path / "bars.tsv")
    assert not written.is_warmup_short


def test_it_does_not_run_without_the_list(bars: Path) -> None:
    (bars / "share_changes.json").unlink()
    with pytest.raises(bar_input.CannotRun, match="목록이 아직 준비되지 않아"):
        make_plan([CHIP], ["close"])


def test_values_we_do_not_have_are_refused() -> None:
    with pytest.raises(bar_input.CannotRun, match="stock.vi.active"):
        make_plan([CHIP], ["stock.vi.active"])
