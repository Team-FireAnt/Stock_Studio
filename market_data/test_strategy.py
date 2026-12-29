import asyncio
import json
import sys

import pytest

import strategy
from strategy import StrategyError, follow_live, open_strategy

# 진짜 VM 대신 켜는 프로그램. 받은 줄을 그대로 돌려줘서 무엇을 넣었는지 볼 수 있다.
FAKE_VM = f"""#!{sys.executable}
import json, sys
source = open(sys.argv[1], encoding="utf-8").read()
if source == "틀린 전략":
    print(json.dumps({{"ok": False, "errors": [{{"message": "괄호가 닫히지 않았어요"}}]}}), flush=True)
    sys.exit(1)
for line in sys.stdin:
    cells = line.rstrip("\\n").split("\\t")
    if cells[3] == "0":
        sys.exit(1)
    print(json.dumps({{"ok": True, "cells": cells, "options": sys.argv[2:]}}), flush=True)
if source == "주문이 남는 전략":
    print(json.dumps({{"ok": True, "unfilled": ["end_of_data"]}}), flush=True)
"""


@pytest.fixture(autouse=True)
def fake_vm(tmp_path, monkeypatch):
    path = tmp_path / "alchemy-vm"
    path.write_text(FAKE_VM, encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("ALCHEMY_VM", str(path))
    monkeypatch.delenv("GRAPH_SERVER", raising=False)


def candle(minute: int, close: int, code: str = "042700", prev_close: int | None = 100) -> dict:
    return {"code": code, "time": f"2026-12-28T09:{minute:02}:00+09:00",
            "bar_close_time": f"2026-12-28T09:{minute + 1:02}:00+09:00",
            "open": close, "high": close, "low": close, "close": close,
            "volume": 1, "traded_value": close, "prev_close": prev_close}


async def feed_all(run, candles) -> list[list[str]]:
    return [result["cells"] async for result in run.feed(candles)]


def test_joins_the_last_finished_leader_candle():
    async def scenario():
        async with open_strategy("전략", ["042700"], "000660") as run:
            # 기준 종목은 0분에 봉이 없고, 2분에는 거래가 없었다
            candles = [candle(0, 10), candle(1, 11), candle(2, 12), candle(3, 13),
                       candle(1, 201, "000660"), candle(3, 203, "000660", None)]
            return await feed_all(run, candles)

    rows = asyncio.run(scenario())
    assert [row[5] for row in rows] == ["10", "11", "12", "13"]
    assert [row[-3:] for row in rows] == [["000660", "", ""], ["000660", "201", "100"],
                                          ["000660", "201", "100"], ["000660", "203", ""]]


def test_does_not_feed_the_same_minute_twice():
    async def scenario():
        async with open_strategy("전략", ["042700"]) as run:
            first = await feed_all(run, [candle(0, 10), candle(2, 12)])
            corrected_and_late = await feed_all(run, [candle(1, 11), candle(2, 99), candle(3, 13)])
            return first, corrected_and_late

    first, second = asyncio.run(scenario())
    assert [row[5] for row in first] == ["10", "12"]
    assert [row[5] for row in second] == ["13"]
    assert len(first[0]) == len(strategy.TSV_COLUMNS)


def test_live_waits_for_every_candle_of_the_minute():
    class FakeLive:
        async def watch(self, mailbox, codes):
            self.codes = codes
            mailbox.put_nowait({"type": "history", "candles": [candle(0, 10), candle(0, 200, "000660")]})

            async def finish_a_minute():
                mailbox.put_nowait({"type": "forming", "candle": candle(1, 77)})
                mailbox.put_nowait({"type": "error", "message": "시세를 읽지 못했습니다"})
                mailbox.put_nowait({"type": "candle", "candle": candle(1, 11)})
                mailbox.put_nowait({"type": "candle", "candle": candle(1, 201, "000660")})
            self.task = asyncio.create_task(finish_a_minute())

        def leave(self, mailbox):
            self.has_left = True

    async def scenario():
        live, rows = FakeLive(), []
        async with open_strategy("전략", ["042700"], "000660") as run:
            results = follow_live(run, live)
            async for result in results:
                rows.append(result["cells"])
                if len(rows) == 2:
                    break
            await results.aclose()
        return live, rows

    live, rows = asyncio.run(scenario())
    assert live.codes == {"042700", "000660"}
    assert live.has_left
    assert [(row[5], row[-2]) for row in rows] == [("10", "200"), ("11", "201")]


def test_gives_the_graph_server_address(monkeypatch):
    monkeypatch.setenv("GRAPH_SERVER", "graph-server:6379")

    async def scenario():
        async with open_strategy("전략", ["042700"]) as run:
            return [result async for result in run.feed([candle(0, 10)])]

    assert asyncio.run(scenario())[0]["options"] == ["--stream", "--graph", "redis://graph-server:6379"]


def test_finish_gives_the_cancelled_order():
    async def scenario(source):
        async with open_strategy(source, ["042700"]) as run:
            return await run.finish()

    assert [result["unfilled"] for result in asyncio.run(scenario("주문이 남는 전략"))] == [["end_of_data"]]
    assert asyncio.run(scenario("전략")) == []


def test_tells_why_the_vm_stopped():
    async def scenario(source):
        async with open_strategy(source, ["042700"]) as run:
            await feed_all(run, [candle(0, 0)])

    with pytest.raises(StrategyError, match="괄호가 닫히지 않았어요"):
        asyncio.run(scenario("틀린 전략"))
    with pytest.raises(StrategyError, match="꺼졌습니다"):
        asyncio.run(scenario("전략"))


def test_turns_off_the_vm_when_the_viewer_leaves():
    async def scenario():
        async with open_strategy("전략", ["042700"]) as run:
            process = run._process
        return process.returncode

    assert asyncio.run(scenario()) is not None


def test_results_can_be_long(monkeypatch):
    async def scenario():
        async with open_strategy("전략", ["042700"]) as run:
            return await feed_all(run, [candle(0, 10) | {"volume": "1" * 200_000}])

    assert len(json.dumps(asyncio.run(scenario()))) > 200_000
