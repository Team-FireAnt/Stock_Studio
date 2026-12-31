"""시세 서버를 껐다 켜도 같은 봉이 나온다(첫메시지 5번, 명세 4번). DB에 아직 없는 마지막 체결은 큐에서 되살린다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Any

import httpx
import numpy as np

from market_data import db, load_sample, server, tick_queue
from market_data.config import Config
from market_data.minute_bars import make_bars
from market_data.sample_market import SampleMarket
from market_data.tick import Tick
from market_data.tick_queue import Fill
from market_data.trade_store import TradeStore
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import made_ticks, send, send_fills, serving, until

CODES = ("990010", "990030", "990400")
PATHS: tuple[tuple[str, dict[str, Any]], ...] = tuple(
    (path, {"code": code, **more})
    for code in CODES
    for path, more in (("/api/bars", {"interval": "1m"}), ("/api/bars", {"interval": "30m"}), ("/api/bars", {"interval": "1d"}), ("/api/trade-stats", {}), ("/api/flow", {}), ("/api/ticks", {"count": 100}))
)  # fmt: skip


async def answers(config: Config, expected: dict[str, int]) -> dict[str, Any]:
    """서버를 켜서 받은 체결을 다 읽을 때까지 기다린 뒤, 화면이 묻는 것을 모두 묻는다."""
    app = server.create_app(config)
    async with serving(app) as address, httpx.AsyncClient(base_url=f"http://{address}") as http:
        stocks = app.state.service.market.stocks
        await until(lambda: all(stocks[code].ticks == count for code, count in expected.items()), what="every trade")
        found: dict[str, Any] = {f"{path} {params}": (await http.get(path, params=params)).raise_for_status().json() for path, params in PATHS}
        found |= {code: (await http.get(f"/api/stocks/{code}")).json() for code in CODES}
        ranking = (await http.get("/api/ranking")).json()
        return found | {"ranking": ranking["rows"]}


def rows_of(ticks: list[Tick], prev_close: int) -> list[list[Any]]:
    bars = make_bars(*(np.array([getattr(tick, name) for tick in ticks]) for name in ("ts", "price", "volume", "cum_volume")), prev_close)
    sessions = ("pre", "regular", "after")
    return [[int(bar["bar_close_time"]), *(int(bar[name]) for name in ("open", "high", "low", "close", "volume", "traded_value")), sessions[bar["session"]], prev_close] for bar in bars]


async def test_a_restarted_server_shows_the_same_bars(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(9, 12)
    load_sample.load_companies(client, market)
    config = replace(config, max_connections=5)
    now = clock.now()
    days = {code: market.ticks(code, DAY) for code in CODES}
    everything = {code: made_ticks(ticks, 0, int(ticks.time.searchsorted(now))) for code, ticks in days.items()}
    hidden = {code: set(ticks[60:70] + ticks[-300:-290]) for code, ticks in everything.items()}  # 놓쳤다가 나중에 채운 것
    received = sorted((tick for code, ticks in everything.items() for tick in ticks if tick not in hidden[code]), key=lambda tick: tick.recv_ts)
    filled = [Fill("trade", "g", {}, tick._replace(value=None), False) for ticks in hidden.values() for tick in sorted(ticks, key=lambda tick: tick.cum_volume)]
    counts = {code: len(ticks) for code, ticks in everything.items()}

    # 저장 프로그램이 조금 밀려 있어서 마지막 3,000건과 채운 체결의 절반은 아직 DB에 없다
    store = TradeStore(config, client)
    store.store(received[:-3_000], filled[: len(filled) // 2])
    queue = tick_queue.connect(config)
    real = clock.now() - clock.offset_seconds()
    async with queue.pipeline(transaction=False) as pipeline:
        for i, tick in enumerate(received):  # 큐의 번호는 받은 때의 것이다
            pipeline.xadd(config.trade_stream, tick_queue.to_fields(tick), id=f"{int((real - now + tick.recv_ts / 1e6) * 1000)}-{i + 1}")
        await pipeline.execute()
    await queue.aclose()
    await send_fills(config, [tick_queue.trade_fill("g", fill.tick, False) for fill in filled if fill.tick])

    first = await answers(config, counts)
    second = await answers(config, counts)
    assert first == second
    for code in CODES:  # 지어낸 하루와도 같다. 두 번 다 똑같이 틀린 것이 아니다
        bars = first[f"/api/bars {{'code': '{code}', 'interval': '1m'}}"]
        assert bars["rows"] == rows_of(everything[code], days[code].prev_close)
        assert sum(row[5] for row in bars["rows"]) == bars["cum_volume"] == everything[code][-1].cum_volume

    # 나머지까지 DB에 들어간 뒤에 켜도, 큐가 비어 있어도 같다
    store.store(received, filled)
    assert await answers(config, counts) == first
    async with tick_queue.connect(config) as queue:
        await queue.delete(config.trade_stream, config.fill_stream)
    assert await answers(config, counts) == first


async def test_starting_with_nothing(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """첫날 아침처럼 DB도 큐도 비어 있어도 켜지고, 첫 체결부터 보인다. 종목 정보에 없는 종목도 다시 켰을 때 사라지지 않는다."""
    set_clock(8, 1)
    ticks = made_ticks(market.ticks("990010", DAY), 0, 3)
    shown = []
    for turn in ("empty", "restarted"):
        async with serving(server.create_app(config)) as address, httpx.AsyncClient(base_url=f"http://{address}") as http:
            assert (await http.get("/api/themes")).json()["themes"] is None
            assert (await http.get("/api/news")).json() == {"items": None, "more": False, "known_from": None}
            if turn == "empty":
                assert (await http.get("/api/ranking")).json()["rows"] == []
                assert (await http.get("/api/market/state")).json()["last_tick_t"] is None
                await send(config, ticks)

            async def bars() -> Any:
                answer = await http.get("/api/bars", params={"code": "990010"})
                return answer.status_code == 200 and answer.json()["cum_volume"] == ticks[-1].cum_volume and answer.json()["rows"]

            shown.append(await until(bars))
        TradeStore(config, client).store(ticks, [])
        async with tick_queue.connect(config) as queue:
            await queue.delete(config.trade_stream)
    assert shown[0] == shown[1] and shown[0][0][8] == market.prev_close("990010", DAY)  # 전날 종가를 몰라도 전일 대비로 안다


async def test_a_holiday_shows_the_last_trading_day(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(14, day=date(2026, 12, 31))
    load_sample.load_companies(client, market)
    ticks = made_ticks(market.ticks("990010", DAY))
    TradeStore(config, client).store(ticks, [])
    async with serving(server.create_app(config)) as address, httpx.AsyncClient(base_url=f"http://{address}") as http:
        state = (await http.get("/api/market/state")).json()
        assert (state["day"], state["is_today"], state["session"], state["holiday"]) == ("2026-12-30", False, "closed", "연말 휴장")
        assert state["next_open_t"] == clock.at(date(2027, 1, 4), 8) and state["last_tick_t"] == ticks[-1].ts
        assert (await http.get("/api/stocks/990010")).json()["volume"] == ticks[-1].cum_volume
        assert (await http.get("/api/data/status")).json()["live"] is False
