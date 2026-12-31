"""빠진 체결을 찾고, 급한 것부터 묻고, LS의 한도 안에서 거슬러 읽기(명세 7번)."""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from market_data import fake_ls, gaps, ls, tick_queue
from market_data.config import Config
from market_data.gaps import Filler, Gap, GapFinder, Walk, read_focus
from market_data.sample_market import SampleMarket
from market_data.tick import Tick
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import made_ticks, running, simple_ticks, until


@pytest.fixture
def ticks() -> list[Tick]:
    start = clock.at(DAY, 10)
    return simple_ticks("990010", [start + i for i in range(10)])


def see_all(finder: GapFinder, ticks: list[Tick], now: float = 0.0) -> None:
    for tick in ticks:
        finder.see(tick, now)


# --- 찾기 ---


def test_no_gap_when_volumes_join(ticks: list[Tick]) -> None:
    finder = GapFinder(1.0)
    see_all(finder, ticks)
    assert finder.confirm(10.0) == [] and finder.odd_counts == 0


def test_a_gap_is_confirmed_after_waiting(ticks: list[Tick]) -> None:
    finder = GapFinder(1.0)
    see_all(finder, ticks[:3] + ticks[6:])
    assert finder.confirm(0.9) == []
    [gap] = finder.confirm(1.0)
    assert (gap.before, gap.after, gap.missing, gap.expected) == (ticks[2], ticks[6], 30, 3)
    assert gap.id == "990010-20261230-30"
    assert finder.confirm(5.0) == []


def test_a_late_trade_closes_the_gap(ticks: list[Tick]) -> None:
    finder = GapFinder(1.0)
    see_all(finder, [ticks[0], ticks[3], ticks[4]])
    assert not finder.see(ticks[2], 0.5) and not finder.see(ticks[1], 0.6)
    assert finder.confirm(2.0) == []


def test_only_what_is_still_missing_is_a_gap(ticks: list[Tick]) -> None:
    finder = GapFinder(1.0)
    see_all(finder, [ticks[0], ticks[8]])
    finder.see(ticks[4], 0.5)
    found = finder.confirm(2.0)
    assert [(gap.before, gap.after) for gap in found] == [(ticks[0], ticks[4]), (ticks[4], ticks[8])]


def test_the_first_trade_of_the_day_starts_from_zero(ticks: list[Tick]) -> None:
    finder = GapFinder(1.0)
    see_all(finder, ticks[4:])
    [gap] = finder.confirm(2.0)
    assert gap.before is None and gap.missing == 40
    assert gap.message()["from_ts"] == clock.at(DAY, 8)


def test_a_new_day_starts_again(ticks: list[Tick]) -> None:
    """누적 거래량은 날마다 0부터다. 어제의 큰 값과 견주면 하루 내내 "지나간 체결"로 보게 된다."""
    finder = GapFinder(1.0)
    see_all(finder, ticks)
    tomorrow = [tick._replace(ts=tick.ts + 5 * 86_400) for tick in ticks]
    assert all(finder.see(tick, 0.0) for tick in tomorrow)
    assert finder.confirm(10.0) == []


def test_only_the_count_jumped(ticks: list[Tick]) -> None:
    """건수만 뛰고 수량은 이어지면 넣을 자리가 없다. 세어 두기만 한다."""
    finder = GapFinder(1.0)
    see_all(finder, [ticks[0], ticks[1]._replace(buy_n=5)])
    assert finder.odd_counts == 1 and finder.confirm(10.0) == []


# --- 누가 보고 있나 ---


def test_strategies_come_before_viewers() -> None:
    now = 1_000.0
    written = {
        b"view:a": json.dumps({"codes": ["1", "2"], "t": 995}).encode(),
        b"strategy:x": json.dumps({"codes": ["2"], "t": 995}).encode(),
        b"view:gone": json.dumps({"codes": ["3"], "t": 900}).encode(),
        b"view:broken": b"{",
    }
    assert read_focus(written, now, keep_seconds=10) == {"1": 1, "2": 0}


class StubApi:
    """무엇을 물었는지만 적고, 늘 "없다"고 답한다."""

    def __init__(self) -> None:
        self.key = SimpleNamespace(name="stub")
        self.seconds_to_next_query = 0.0
        self.asked: list[str] = []

    async def executions(self, symbol: str, exchange: str, end: int, position: str) -> tuple[list[ls.Execution], str]:
        if symbol not in self.asked:
            self.asked.append(symbol)
        await asyncio.sleep(0)
        return [], ""


async def test_urgent_stocks_are_asked_first(config: Config, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    """켜 둔 전략의 종목, 누가 보는 종목, 나머지 순서다. 같은 순서 안에서는 작은 구멍부터다."""
    set_clock(10)
    monkeypatch.setattr(gaps, "RETRY_SECONDS", 0.0)
    queue = tick_queue.connect(config)
    await queue.hset(config.focus_key, mapping={"view:server": json.dumps({"codes": ["990020"], "t": clock.now()}), "strategy:runner": json.dumps({"codes": ["990030"], "t": clock.now()})})
    api, busy = StubApi(), True
    filler = Filler(config, [api], lambda _: None, lambda: busy)  # type: ignore[list-item]
    async with running(filler.run()):
        for code, missing in (("990050", 9), ("990040", 3), ("990020", 7), ("990030", 8)):
            made = simple_ticks(code, [clock.at(DAY, 9, 50) + i for i in range(12)])
            filler.add(Gap(made[0], made[missing + 1]))
        await until(lambda: len(filler.ranks) == 2)
        assert api.asked == []  # 받는 일이 늦어지고 있으면 채우기를 멈춘다
        busy = False
        await until(lambda: len(api.asked) == 4)
    await queue.aclose()
    assert api.asked == ["990030", "990020", "990040", "990050"]


# --- LS의 한도 안에서 거슬러 읽기 ---


async def fill_one(config: Config, market: SampleMarket, first: int, last: int, code: str = "990030", keys: int = 1, refuse: int = 0) -> tuple[list[tick_queue.Fill], list[Tick], fake_ls.FakeLS]:
    """[first, last)번째를 빠뜨렸다고 하고 채운다. 가짜 LS의 HTTP를 네트워크 없이 바로 부른다."""
    fake = fake_ls.FakeLS(market, fake_ls.Settings(queries_per_second=1e9))
    fake.start_day(DAY, clock.now())
    fake.control.reject_queries = refuse
    config = replace(config, query_seconds=0.0, ls_rest_url="http://127.0.0.1:1", ls_ws_url="ws://127.0.0.1:1/websocket")
    transport = httpx.ASGITransport(fake_ls.create_app(fake))
    apis = [ls.Api(config, key) for key in ls.read_keys(config)[:keys]]
    for api in apis:
        await api.close()
        api.client = httpx.AsyncClient(transport=transport, base_url="http://fake")
    sent: list[tick_queue.Fill] = []

    def publish(messages: object) -> None:
        for message in messages:  # type: ignore[attr-defined]
            fields = [part for name, value in message.items() for part in (name.encode(), str(value).encode())]
            sent.append(tick_queue.read_fill(fields))

    truth = made_ticks(market.ticks(code, DAY), max(first - 1, 0), last + 1)
    before, dropped, after = (truth[0], truth[1:-1], truth[-1]) if first else (None, truth[:-1], truth[-1])
    filler = Filler(config, apis, publish, lambda: False)
    async with running(filler.run()):
        filler.add(Gap(before, after))
        await until(lambda: not filler.gaps, 40)
    for api in apis:
        await api.close()
    return sent, dropped, fake


def assert_filled(sent: list[tick_queue.Fill], dropped: list[Tick]) -> None:
    assert [fill.kind for fill in sent] == ["gap", *["trade"] * len(dropped), "done"]
    assert sent[-1].values["state"] == "filled"
    found = [fill.tick for fill in sent if fill.tick]
    assert Counter((tick.ts, tick.venue, tick.price, tick.volume) for tick in found) == Counter((tick.ts, tick.venue, tick.price, tick.volume) for tick in dropped)
    assert (found[0].before, found[-1].cum_volume) == (dropped[0].before, dropped[-1].cum_volume)


async def test_a_small_gap_needs_two_questions(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(15)
    middle = int(market.ticks("990030", DAY).ts.searchsorted(clock.at(DAY, 11)))
    sent, dropped, fake = await fill_one(config, market, middle, middle + 3)
    assert_filled(sent, dropped)
    assert fake.stats["queries"] <= 4  # KRX와 NXT 한 번씩. 그 분에 20건이 넘으면 한 쪽씩 더다


async def test_the_whole_morning_is_filled(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(15)
    morning = int(market.ticks("990030", DAY).ts.searchsorted(clock.at(DAY, 9, 20)))
    sent, dropped, _ = await fill_one(config, market, 0, morning, keys=2)
    assert_filled(sent, dropped)


def test_pages_can_come_back_in_any_order(ticks: list[Tick]) -> None:
    """여러 키가 쪽을 나눠 물으면 답의 순서가 뒤섞인다. 앞 체결까지 닿은 쪽이 먼저 와도 나머지를 기다리고, 거절당한 쪽은 다시 묻는다."""
    gap, start = Gap(ticks[2], ticks[6]), clock.at(DAY, 10)
    walk = Walk("K", since=start, until=start + 5)

    def rows(ts: int) -> list[ls.Execution]:
        return [ls.Execution(ts, 1, 1, 1, 0, 0, 0, 0, 0)]

    first, second, third, fourth = (walk.next(gap, ahead=4) for _ in range(4))
    assert first and second and third and fourth and [page.skip for page in (first, second, third, fourth)] == [0, 20, 40, 60]
    assert walk.next(gap, ahead=4) is None
    walk.take(third, rows(start - 1), "next")
    assert not walk.is_done  # 0과 20이 아직이다. 60은 이제 필요 없다
    walk.give_back(first)
    walk.give_back(fourth)
    walk.take(second, rows(start + 3), "next")
    assert not walk.is_done
    assert walk.next(gap, ahead=4) == first and walk.next(gap, ahead=4) is None
    walk.take(first, rows(start + 4), "next")
    assert walk.is_done


async def test_another_key_takes_over_a_refused_page(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    """한 키가 거절당해 1분 쉬는 동안 다른 키가 그 쪽을 묻는다. 채우기는 그대로 끝난다."""
    set_clock(15)
    morning = int(market.ticks("990030", DAY).ts.searchsorted(clock.at(DAY, 9, 5)))
    started = time.monotonic()
    sent, dropped, fake = await fill_one(config, market, 0, morning, keys=2, refuse=1)
    assert_filled(sent, dropped)
    assert fake.stats["rejected_queries"] == 1 and time.monotonic() - started < 20


async def test_more_trades_than_one_position_can_reach(config: Config, set_clock: Callable[..., None]) -> None:
    """한 시각에서 9,999건까지만 거슬러 간다. 그보다 많으면 읽은 데서 다시 시작하고, 한 분에 다 몰렸으면 그 분 안에서도 읽는다."""
    set_clock(15)
    second = 14 * 3600 + 30
    market = SampleMarket(bursts={("990030", DAY): [(second, 14_000), (second + 60, 6_000)]})
    ticks = market.ticks("990030", DAY)
    first = int(ticks.ts.searchsorted(clock.at(DAY, 14, 0, 30))) - 2
    last = int(ticks.ts.searchsorted(clock.at(DAY, 14, 1, 31))) + 2
    started = time.monotonic()
    sent, dropped, fake = await fill_one(config, market, first, last)
    assert len(dropped) >= 20_000
    assert_filled(sent, dropped)
    assert time.monotonic() - started < 30
    assert fake.stats["queries"] > 1_000


async def test_a_gap_that_cannot_be_matched_is_left_for_later(config: Config, market: SampleMarket, set_clock: Callable[..., None], monkeypatch: pytest.MonkeyPatch) -> None:
    """조회 결과와 앞뒤가 맞지 않으면 세 번 묻고 저녁으로 미룬다. 짐작으로 채우지 않는다."""
    set_clock(15)
    monkeypatch.setattr(gaps, "RETRY_SECONDS", 0.01)
    monkeypatch.setattr(fake_ls, "_query_row", lambda rows, i, prev_close, original=fake_ls._query_row: {**original(rows, i, prev_close), "price": "1"})
    middle = int(market.ticks("990030", DAY).ts.searchsorted(clock.at(DAY, 11)))
    sent, _, fake = await fill_one(config, market, middle, middle + 3)
    assert [fill.kind for fill in sent] == ["gap", "done"]
    assert sent[-1].values["state"] == "later"
    assert fake.stats["queries"] >= 2 * gaps.TRIES


async def test_a_huge_gap_waits_for_the_evening(config: Config, market: SampleMarket, set_clock: Callable[..., None]) -> None:
    set_clock(15)
    sent, _, fake = await fill_one(replace(config, fill_max_pages=10), market, 10, 3_000)
    assert [fill.values.get("state") for fill in sent] == [None, "later"]
    assert fake.stats["queries"] == 0
