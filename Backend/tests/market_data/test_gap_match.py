"""빠진 자리에 들어갈 체결을 두 거래소의 조회 결과에서 찾기. 지어낸 하루에서 일부러 빼 보고, 뺀 것이 그대로 돌아오는지 본다."""

from __future__ import annotations

import random
from collections import Counter

import numpy as np
import pytest

from market_data.gap_match import Tape, match
from market_data.ls import Execution
from market_data.sample_market import BUY, SELL, DayTicks, SampleMarket
from market_data.tick import Tick
from shared import clock
from tests.market_data.conftest import DAY
from tests.market_data.helpers import made_ticks


def exchange(ticks: DayTicks, nxt: bool) -> list[Execution]:
    """조회가 주는 모양: 그 거래소만의 누적 값."""
    chosen = ticks.nxt == nxt
    volume, side, counted = ticks.volume[chosen], ticks.side[chosen], ticks.counted[chosen]
    sells, buys = (side == SELL) & counted, (side == BUY) & counted
    columns = (ticks.ts[chosen], ticks.price[chosen], volume, np.cumsum(volume), np.cumsum(sells), np.cumsum(buys), np.cumsum(volume * sells), np.cumsum(volume * buys), ticks.price[chosen] - ticks.prev_close)
    return [Execution(*(int(value) for value in row)) for row in zip(*columns, strict=True)]


def tapes(ticks: DayTicks, since: int, until: int) -> tuple[Tape, Tape]:
    """until이 든 초부터 거꾸로, since보다 앞의 체결이 하나 나올 때까지 두 거래소를 읽은 것(gaps.Walk가 하는 일)."""
    found = Tape(), Tape()
    for tape, nxt in zip(found, (False, True), strict=True):
        rows = exchange(ticks, nxt)
        older = [i for i, row in enumerate(rows) if row.ts < since]
        tape.add(row for row in rows[older[-1] if older else 0 :] if row.ts <= until)
    return found


def what(tick: Tick) -> tuple[int, str, int, int]:
    return tick.ts, tick.venue, tick.price, tick.volume


@pytest.fixture(scope="module")
def day(market: SampleMarket) -> tuple[DayTicks, list[Tick]]:
    ticks = market.ticks("990030", DAY)
    return ticks, made_ticks(ticks)


def test_dropped_trades_come_back(day: tuple[DayTicks, list[Tick]]) -> None:
    ticks, truth = day
    rng = random.Random(5)
    estimated = exact = 0
    for _ in range(150):
        size = rng.choice((1, 1, 2, 5, 30, 150))
        first = rng.randrange(1, len(truth) - size - 1)
        before, dropped, after = truth[first - 1], truth[first : first + size], truth[first + size]
        filled = match(before, after, *tapes(ticks, before.ts, after.ts))
        assert filled is not None
        assert Counter(what(tick) for tick, _ in filled) == Counter(map(what, dropped))
        assert filled[0][0].before == before.cum_volume and filled[-1][0].cum_volume == after.before
        for (tick, is_estimated), real in zip(filled, dropped, strict=True):
            if is_estimated:
                estimated += 1
                continue
            exact += 1  # 순서를 추정하지 않은 것은 누적 값까지 똑같다
            assert (tick.cum_volume, tick.sell_n, tick.buy_n, tick.sell_vol, tick.buy_vol, tick.side, tick.change) == (real.cum_volume, real.sell_n, real.buy_n, real.sell_vol, real.buy_vol, real.side, real.change)
            assert before.recv_ts <= tick.recv_ts <= after.recv_ts
    assert exact > estimated > 0


def test_the_beginning_of_the_day(day: tuple[DayTicks, list[Tick]]) -> None:
    ticks, truth = day
    after = truth[200]
    filled = match(None, after, *tapes(ticks, clock.at(DAY, 8), after.ts))
    assert filled is not None
    assert Counter(what(tick) for tick, _ in filled) == Counter(map(what, truth[:200]))


def test_before_the_market_opens_only_one_exchange_trades(day: tuple[DayTicks, list[Tick]]) -> None:
    """장 전에는 KRX의 누적이 0이다. 같은 종목의 뒤쪽 구멍 때문에 KRX의 낮 체결을 이미 읽어 두었어도 맞아야 한다."""
    ticks, truth = day
    krx, nxt = tapes(ticks, truth[20].ts, truth[40].ts)
    assert not krx.rows and truth[40].ts < clock.at(DAY, 9)
    krx.add(row for row in exchange(ticks, nxt=False)[500:600])
    filled = match(truth[20], truth[40], krx, nxt)
    assert filled is not None and [tick for tick, _ in filled] == [tick._replace(recv_ts=filled[i][0].recv_ts, value=None) for i, tick in enumerate(truth[21:40])]


def test_the_opening_auction_is_not_a_buy_or_a_sell(day: tuple[DayTicks, list[Tick]], market: SampleMarket) -> None:
    """동시호가는 건수가 늘지 않는다. 채운 체결도 매수·매도를 모름으로 둔다."""
    ticks, truth = day
    at = next(i for i, tick in enumerate(truth) if tick.side == "unknown")
    filled = match(truth[at - 1], truth[at + 1], *tapes(ticks, truth[at - 1].ts, truth[at + 1].ts))
    assert filled is not None and [tick.side for tick, _ in filled] == ["unknown"]


def test_an_incomplete_answer_is_not_used(day: tuple[DayTicks, list[Tick]]) -> None:
    """조회에 아직 없는 체결이 있으면 채우지 않고 다시 묻는다. 어림으로 채우지 않는다."""
    ticks, truth = day
    first = 1_000
    before, after = truth[first - 1], truth[first + 40]
    krx, nxt = tapes(ticks, before.ts, after.ts)
    lost = truth[first + 10]
    tape = nxt if lost.venue == "NXT" else krx
    gone = next(cum for cum, row in tape.rows.items() if (row.ts, row.price, row.volume) == (lost.ts, lost.price, lost.volume))
    broken = Tape()
    broken.add(row for cum, row in tape.rows.items() if cum != gone)
    assert match(before, after, *((krx, broken) if tape is nxt else (broken, nxt))) is None


def test_the_same_looking_trade_elsewhere_is_not_taken(market: SampleMarket) -> None:
    """같은 초, 같은 가격, 같은 수량의 체결이 여럿이면 누적 건수와 매수·매도 수량까지 맞는 자리를 고른다."""
    second = clock.at(DAY, 10)
    rows = [Execution(second, 100, 1, i, 0, i, 0, i, 0) for i in range(1, 9)]
    krx, nxt = Tape(), Tape()
    krx.add(rows)
    ticks = [Tick("990030", second, i, "KRX", 100, 1, "buy", i, 0, i, 0, i, None, 0, "k") for i in range(1, 9)]
    filled = match(ticks[1], ticks[6], krx, nxt)
    assert filled is not None and [tick.cum_volume for tick, _ in filled] == [3, 4, 5, 6]
