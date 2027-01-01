"""거래 정지: 매매정지 목록을 비교해 달라진 종목만 저장한다. 근거는 결정-기록.md의 "매매정지 조회"다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from market_data import db, fake_ls, halts, ls
from market_data.config import Config
from market_data.halts import HaltWatcher
from market_data.sample_market import SampleMarket
from tests.market_data.helpers import until
from tests.market_data.test_collector import collecting, faking

MANY = [f"99{i:04d}" for i in range(250)]  # 세 쪽


def stored(client: db.Client) -> list[tuple[str, str]]:
    sql = "SELECT toString(symbol), toString(state) FROM market_events WHERE kind = 'halt' ORDER BY recv_ts, state DESC, symbol"
    return [tuple(row) for row in client.query(sql).result_rows]


async def checked(config: Config, address: str, *steps: Callable[[], None]) -> list[tuple[str, str]]:
    """차례로 목록을 바꾸며 한 번씩 묻는다. (종목, 상태)를 받은 순서대로 돌려준다."""
    rows: list[ls.Row] = []
    api = ls.Api(replace(config, ls_rest_url=f"http://{address}", query_seconds=0.0), ls.Key("test_A", "test_A", "test_A"))
    watcher = HaltWatcher(config, api, rows.append)
    try:
        for step in steps:
            step()
            await watcher.check()
    finally:
        await api.close()
    assert all(row.table == "market_events" and row.values[5:7] == ("", "halt") for row in rows)
    return [(row.values[0], row.values[7]) for row in rows]


async def test_only_changes_are_kept(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(10)
    async with faking(market) as (fake, address):

        def halt(*codes: str) -> Callable[[], None]:
            return lambda: setattr(fake.control, "halted", list(codes))

        found = await checked(config, address, halt("990010", "990030"), halt("990010", "990030"), halt("990010", "990240"))
        assert found == [("990010", "on"), ("990030", "on"), ("990240", "on"), ("990030", "off")]
        assert await checked(config, address, halt(*MANY)) == [(code, "on") for code in MANY]  # 모든 쪽을 읽는다
        with pytest.raises(ls.LsError, match="empty"):  # 빈 답을 모두 풀린 것으로 보지 않는다
            await checked(config, address, halt("990010"), halt())


async def test_it_continues_after_a_restart(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    """수집기를 다시 켜도 이미 저장한 정지를 또 저장하지 않고, 꺼져 있는 동안 풀린 것은 풀렸다고 저장한다."""
    monkeypatch.setattr(halts, "POLL_SECONDS", 0.1)
    set_clock(10)
    async with faking(market) as (fake, address):
        fake.control.halted = ["990010", "990030"]
        async with collecting(config, fake, address):
            await until(lambda: len(stored(client)) == 2, 10, "the halts")
        fake.control.halted = ["990010"]
        async with collecting(config, fake, address):
            await until(lambda: len(stored(client)) == 3, 10, "the release")
    assert stored(client) == [("990010", "on"), ("990030", "on"), ("990030", "off")]


async def test_a_refusal_does_not_stop_the_collector(config: Config, client: db.Client, market: SampleMarket, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(halts, "POLL_SECONDS", 0.1)
    set_clock(10)
    async with faking(market) as (fake, address):
        fake.control.halted = ["990010"]
        answer, refused = fake_ls.FakeLS._halted, []

        def refuse_twice(block: dict[str, str]) -> object:
            if len(refused) < 2:
                refused.append(block)
                return fake_ls.JSONResponse({"rsp_cd": "IGW00201", "rsp_msg": "초당 전송 건수를 초과"}, 500)
            return answer(fake, block)

        fake._halted = refuse_twice  # type: ignore[method-assign,assignment]
        async with collecting(config, fake, address):
            await until(lambda: stored(client) == [("990010", "on")], 10, "the halt")
    assert len(refused) == 2
