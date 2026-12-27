"""체결 없이 1분봉만 있는 저장소에서 도는 엔진. 지어낸 봉 하루로 백테스트, 잘게 나눈 걸음, 모의투자가 같은 기록을 내는지 본다."""
from __future__ import annotations

import random

import numpy as np
import pytest
from test_candle_store import STOCKS, write
from test_candle_store import bar as bar_of
from test_engine_fills import rule
from test_engine_runs import World, records
from test_engine_session import BUSY_LIMITS, busy_script, fingerprint
from test_engine_tape import DAY, HANMI, HYNIX, NEXT, Script, ScriptVM, at, buy, us

from app.contracts import Limits
from app.engine import backtest
from app.engine.account import Account, Costs
from app.engine.broker import Trigger
from app.engine.closed_bars import US, ClosedBars
from app.engine.lab import Lab, Plan, close_of
from app.engine.paper import Refused
from app.market import rules
from app.market.candle_store import CandleStore
from app.market.matrix import IndexHistory
from app.market.store import MIN_BAR

FOLLOWERS = (HANMI, "036930", "089030")


def bar(clock: str, close: int, **more) -> dict:
    return bar_of(clock, close, day=DAY, **more)


def bars_of(*rows: tuple[str, int, int, int, int, int]) -> ClosedBars:
    """(시작, 시가, 고가, 저가, 종가, 거래량)"""
    made = ClosedBars(0)
    made.add(np.array([(HANMI, int(at(clock)), *prices, volume, 0, 0, 0) for clock, *prices, volume in rows], MIN_BAR), us("15:31"))
    return made


# ---- 봉 하나하나 --------------------------------------------------------------


def test_the_price_now_is_the_close_of_the_last_bar():
    bars = bars_of(("10:00", 100, 110, 90, 105, 7), ("10:02", 106, 120, 106, 118, 3))
    assert [bars.last(us(t)) for t in ("10:00:59.9", "10:01", "10:02:30", "10:03")] == [None, 105, 105, 118]
    assert (bars.volume(us("10:01"), us("10:03")), bars.volume(us("10:00"), us("10:03"))) == (3, 10)
    assert bars.candles(int(at("10:01")), us("10:03")) == [(at("10:02"), 106, 120, 106, 118, 3, 0)]


def test_a_line_that_was_touched_inside_a_bar_is_known_when_the_bar_ends():
    bars = bars_of(("10:00", 100, 100, 100, 100, 1), ("10:01", 101, 110, 99, 102, 1), ("10:02", 102, 103, 80, 101, 1))
    start = us("10:01")
    assert bars.touch(start, us("10:01:59"), 108, None, None) is None
    assert bars.touch(start, us("10:05"), 108, None, None) == (us("10:02"), 110, 102)  # 110 에 닿았고, 그때의 지금 가격은 102 다
    assert bars.touch(start, us("10:05"), None, 90, None) == (us("10:03"), 80, 101)
    assert bars.touch(start, us("10:05"), 108, 99, None) == (us("10:02"), 99, 102)  # 둘 다 닿았으면 손절로 본다
    assert bars.touch(start, us("10:05"), 200, 50, None) is None


def test_prices_before_the_order_do_not_count():
    """10:01:20 에 샀으면 그 봉의 고가와 저가는 사기 전의 일일 수 있다. 봉이 끝난 때의 가격만 본다."""
    bars = bars_of(("10:00", 100, 100, 100, 100, 1), ("10:01", 101, 110, 90, 102, 1), ("10:02", 102, 109, 101, 103, 1))
    assert bars.touch(us("10:01:20"), us("10:05"), 108, 95, None) == (us("10:03"), 109, 103)
    assert bars.touch(us("10:01:02.3"), us("10:05"), 108, 95, None) == (us("10:02"), 90, 102)  # 봉이 막 바뀐 때에 산 것


def test_a_time_limit_ends_at_its_own_moment():
    bars = bars_of(("10:00", 100, 100, 100, 100, 1), ("10:01", 101, 102, 100, 101, 1), ("10:04", 104, 110, 103, 105, 1))
    start = us("10:01")
    assert bars.touch(start, us("10:06"), None, None, us("10:02:30")) == (us("10:02:30"), 101, 101)
    assert bars.touch(start, us("10:02:29"), None, None, us("10:02:30")) is None
    assert bars.touch(start, us("10:06"), 102, None, us("10:02:30")) == (us("10:02"), 102, 101)  # 그 앞에 익절에 닿았다
    assert bars.touch(us("10:03"), us("10:06"), None, None, us("10:02:30")) == (us("10:05"), 105, 105)  # 기한이 지난 채로 들고 있다


def test_a_waiting_order_is_filled_by_a_bar_that_went_past_its_price():
    bars = bars_of(("10:01", 101, 110, 99, 102, 30), ("10:02", 102, 103, 80, 101, 40))
    assert bars.passing(us("10:01"), us("10:05"), "buy", 99) == (us("10:03"), 40)  # 99 에 닿기만 한 봉은 세지 않는다
    assert bars.passing(us("10:01"), us("10:05"), "sell", 109) == (us("10:02"), 30)
    assert bars.passing(us("10:01"), us("10:05"), "sell", 110) is None


# ---- 하루 전체 ----------------------------------------------------------------


def random_day(folder, seed: int, *, last: str = "15:30") -> CandleStore:
    """네 종목의 정규장 하루. 가끔 거래가 없는 분이 있다."""
    dice, rows = random.Random(seed), []
    for symbol, price in {HYNIX: 200_000, HANMI: 80_000, "036930": 40_000, "089030": 30_000}.items():
        prev = price
        for minute in (*range(380), 390):
            clock = f"{9 + minute // 60:02}:{minute % 60:02}"
            if clock > last or dice.random() < 0.05:
                continue
            tick = rules.tick_size(price)
            steps = [price + dice.randint(-3, 3) * tick for _ in range(4)]
            rows.append(bar(clock, steps[3], code=symbol, opened=steps[0], high=max(steps), low=min(steps),
                            volume=dice.randint(1, 5_000), prev=prev))
            price = steps[3]
    return CandleStore(write(folder, *rows), STOCKS, now=lambda: at("23:59"))


def lab_of(store: CandleStore, folder) -> Lab:
    return Lab(store, IndexHistory(store, folder), ScriptVM, now=lambda: at("23:59"))


def plan_of(script: Script, limits: Limits = BUSY_LIMITS) -> Plan:
    return Plan(script, (DAY,), close_of(DAY), 10_000_000, Costs(), limits)


@pytest.mark.parametrize("seed", range(3))
def test_small_steps_give_the_identical_record(tmp_path, seed):
    lab = lab_of(random_day(tmp_path, seed), tmp_path)
    script = lambda: busy_script((HYNIX, *FOLLOWERS))  # noqa: E731  안에 상태가 있어서 돌릴 때마다 새로 만든다
    whole, trader = lab.open(plan_of(script()))
    whole.advance(close_of(DAY))
    expected = fingerprint(whole, trader)
    assert whole.finished and len(trader.trades) >= 30 and {t.exit for t in trader.trades} >= {"take_profit", "stop_loss"}
    dice = random.Random(seed)
    for longest in (5, 200):
        session, again = lab.open(plan_of(script()))
        clock = rules.at(DAY, rules.REGULAR_OPEN) * US
        while not session.finished:
            clock += dice.randrange(1, longest * US)
            session.advance(min(clock, close_of(DAY)))
        assert fingerprint(session, again) == expected


def test_every_fill_is_at_a_price_known_at_that_moment(tmp_path):
    """봉이 끝나기 전에는 그 봉의 값을 쓸 수 없다. 체결 가격은 언제나 마지막으로 끝난 봉의 종가에서 한 호가 불리한 값이다."""
    store = random_day(tmp_path, 5)
    session, trader = lab_of(store, tmp_path).open(plan_of(busy_script((HYNIX, *FOLLOWERS))))
    session.advance(close_of(DAY))
    rows = store.session_bars(None, DAY)
    checked = 0
    for order in trader.orders:
        mine = rows[rows["symbol"] == order.symbol.encode()]
        for fill in order.fills:
            if order.if_unfilled == "keep" or fill.t > order.arrives:
                continue  # 걸어 두고 기다린 주문은 적어 낸 가격에 체결된다
            now = int(mine["close"][mine["t"].astype("i8") + 60 <= fill.t / US][-1])
            worse = now + rules.tick_size(now) if order.side == "buy" else now - rules.tick_size(now - 1)
            assert fill.price == worse, (order.symbol, rules.kst(fill.t / US))
            checked += 1
    assert checked >= 60


def test_paper_trading_gives_the_same_record_as_a_backtest(tmp_path):
    signals = {at("10:07"): 81_000, at("10:30"): 80_500}
    script = Script(lambda t, bars, ctx: [buy(HANMI, bars[HANMI].close)] if t in signals and HANMI in bars else [],
                    exits=(rule("take_profit", 0.01), rule("stop_loss", 0.01), rule("max_hold", 12)))
    rows = [bar(f"10:{n:02}", 80_000 + 100 * (n % 7), opened=80_000, high=80_700, low=79_900, prev=80_000, volume=500) for n in range(59)]
    rows += [bar(f"10:{n:02}", 200_000, code=HYNIX, prev=200_000) for n in range(59)]
    store = CandleStore(write(tmp_path, *rows), STOCKS)
    world = World(store, "10:01:00", index=IndexHistory(store, tmp_path))
    store._now = lambda: world.now  # 모의투자의 시계까지 끝난 봉만 보인다
    run = world.paper.start(1, "시험", script)
    world.until("10:55:00", step=0.5)
    session, trader = Lab(store, IndexHistory(store, tmp_path), ScriptVM, now=lambda: at("23:59")).open(plan_of(script, Limits()))
    session.advance(us("10:55:00"))
    assert records(run) == records(type("Run", (), {"trader": trader})) and len(trader.trades) == 2
    assert run.status() == ("running", "") and not [t for _, t in world.told if "새 시세" in t]


def paper_on(folder, clock: str, *bars: dict) -> World:
    store = CandleStore(write(folder, *bars), STOCKS)
    world = World(store, clock, index=IndexHistory(store, folder))
    store._now = lambda: world.now
    return world


def test_an_order_right_after_the_minute_meets_the_price_on_the_screen(tmp_path):
    """화면은 봉이 끝나자마자 새 가격을 보여 준다. 엔진의 시계가 늦으면 방금 본 가격이 아니라 1분 전의 가격에 체결된다."""
    world = paper_on(tmp_path, "10:02:50", bar("10:01", 80_000, prev=80_000), bar("10:02", 81_000, prev=80_000), bar("10:03", 81_000, prev=80_000))
    world.now = at("10:03") + 0.3
    world.paper.tick()
    bought = world.paper.order("buy", HANMI, 1, None)
    world.until("10:03:01")
    [shown] = [o for o in world.paper.orders(5) if o["id"] == bought["id"]]
    assert (shown["status"], shown["avg_price"]) == ("filled", 81_100)


def test_a_market_order_needs_a_minute_with_trades(tmp_path):
    """첫 1분봉이 끝나기 전에는 지금 얼마인지 모른다. 받아 두면 체결될 수 없는 주문이 30초 뒤에 말없이 취소된다."""
    world = paper_on(tmp_path, "09:00:10", *(bar(f"09:0{n}", 82_000, prev=80_000) for n in range(3)))
    refused = world.paper.order("buy", HANMI, 1, None)
    assert refused["status"] == "rejected" and refused["note"].startswith("직전 1분에 거래된 기록이 없어서")
    waiting = world.paper.order("buy", HANMI, 1, 83_000)
    world.until("09:01:10")
    assert next(o for o in world.paper.orders(5) if o["id"] == waiting["id"])["status"] == "filled"
    assert world.paper.order("sell", HANMI, 1, None)["status"] != "rejected"


@pytest.mark.parametrize("trigger", [Trigger(80_500, "above"), Trigger(80_500, "below"), Trigger(80_000, "below")])
def test_a_condition_needs_the_first_trade_of_the_day(tmp_path, trigger):
    """첫 1분봉이 끝나기 전에 아는 가격은 전일 종가뿐이다. 그것으로 조건을 보면 오늘 없던 가격에 주문이 나간다."""
    world = paper_on(tmp_path, "09:00:20", *(bar(f"09:0{n}", 82_000, prev=80_000) for n in range(3)))
    refused = world.paper.order("buy", HANMI, 1, 81_000, trigger)
    assert refused["status"] == "rejected" and refused["note"].startswith("오늘 첫 거래를 아직 받지 못해서")
    world.until("09:01:00")
    assert world.paper.order("buy", HANMI, 1, 81_000, Trigger(80_500, "below"))["status"] == "open"
    world.until("09:03:10")
    assert [o["status"] for o in world.paper.orders(5)] == ["open", "rejected"]


def test_a_stop_on_shares_from_the_day_before_needs_the_first_trade_too(tmp_path):
    """갖고 있던 주식을 파는 조건도 오늘 첫 거래를 받은 뒤에 건다."""
    world = paper_on(tmp_path, "10:01:10", *(bar(f"10:0{n}", 80_000, prev=80_000) for n in range(3)),
                     *(bar_of(f"09:0{n}", 82_000, day=NEXT, prev=80_000) for n in range(3)))
    world.paper.order("buy", HANMI, 1, None)
    world.until("10:02")
    world.now = at("09:00:20", NEXT) + 2
    world.paper.tick()
    refused = world.paper.order("sell", HANMI, 1, None, Trigger(80_500, "below"))
    assert refused["status"] == "rejected" and refused["note"].startswith("오늘 첫 거래를 아직 받지 못해서")
    world.until("09:01:00", day=NEXT)
    assert world.paper.order("sell", HANMI, 1, None, Trigger(80_500, "below"))["status"] == "open"


def test_a_condition_can_be_set_in_a_minute_without_trades(tmp_path):
    """조건은 오늘 한 번이라도 거래됐으면 건다. 직전 1분에 거래가 없었다고 막으면, 뜸하게 거래되는 종목에는 손절을 걸 수 없다."""
    world = paper_on(tmp_path, "10:02:10", *(bar(f"10:0{n}", 80_000, prev=80_000) for n in (0, 1, 4)))
    world.paper.order("buy", HANMI, 1, None)
    world.until("10:04:20")  # 10:02 와 10:03 에는 거래가 없었다
    assert world.paper.order("sell", HANMI, 1, None, Trigger(79_000, "below"))["status"] == "open"


def test_a_strategy_sells_in_a_minute_without_trades(tmp_path):
    """직전 1분에 거래가 없다고 막는 것은 손으로 낸 주문뿐이다. 전략의 매도까지 막으면 보유 시간이 끝나도 팔지 못한다."""
    world = paper_on(tmp_path, "10:00:30", *(bar(f"10:0{n}", 80_000, prev=80_000) for n in (0, 1, 2, 5, 6, 7)),
                     *(bar(f"10:0{n}", 200_000, code=HYNIX, prev=200_000) for n in range(8)))
    script = Script(lambda t, bars, ctx: [buy(HANMI, 80_000)] if t == at("10:01") else [], symbols=(HANMI, HYNIX),
                    exits=(rule("max_hold", 3),))
    run = world.paper.start(1, "시험", script)
    world.until("10:07")
    assert [(o.side, o.status) for o in run.trader.orders] == [("buy", "filled"), ("sell", "filled")]


def test_changing_to_a_market_order_needs_a_minute_with_trades_too(tmp_path):
    """지정가 주문을 시장가로 고칠 때도 같다. 막히면 원래 주문이 그대로 남는다."""
    world = paper_on(tmp_path, "10:02:10", *(bar(f"10:0{n}", 80_000, prev=80_000) for n in (0, 1, 4)),
                     *(bar(f"10:0{n}", 200_000, code=HYNIX, prev=200_000) for n in range(5)))
    waiting = world.paper.order("buy", HANMI, 1, 79_000)
    world.until("10:04:20")  # 10:02 와 10:03 에는 거래가 없었다
    with pytest.raises(Refused, match="직전 1분에 거래된 기록이 없어서"):
        world.paper.change(waiting["id"], 1, None, None)
    assert [(o["status"], o["limit_price"]) for o in world.paper.orders(5)] == [("open", 79_000)]


def test_a_market_sale_is_not_kept_for_a_worse_price(tmp_path):
    """거래가 없던 분에 낸 시장가 매도를 받아 두면 다음 봉에서 1% 낮은 가격에 팔린다. 받지 않고 까닭을 말한다."""
    world = paper_on(tmp_path, "10:02:10", *(bar(f"10:0{n}", 80_000, prev=80_000) for n in (0, 1, 4)))
    world.paper.order("buy", HANMI, 1, None)
    world.until("10:04:20")  # 10:02 와 10:03 에는 거래가 없었다
    assert world.paper.order("sell", HANMI, 1, None)["note"].startswith("직전 1분에 거래된 기록이 없어서")
    world.until("10:05:02")
    sold = world.paper.order("sell", HANMI, 1, None)
    world.until("10:05:04")
    [done] = [o for o in world.paper.orders(5) if o["id"] == sold["id"]]
    assert (done["status"], done["avg_price"]) == ("filled", 79_900)


def test_no_new_buys_when_the_bars_stop_coming(tmp_path):
    """봉은 1분에 하나씩 온다. 다음 봉이 올 때가 지나고 30초가 더 지나야 끊긴 것으로 본다."""
    world = paper_on(tmp_path, "10:03:30", *(bar(clock, 80_000, prev=80_000) for clock in ("10:00", "10:01", "10:02", "10:03", "10:20")))
    run = world.paper.start(1, "시험", Script())
    world.until("10:05:25")
    assert run.status() == ("running", "") and world.told == []
    world.until("10:05:40")
    assert run.status() == ("running", "새 시세가 들어오지 않아 새로 사지 않아요.")
    assert world.told == [("warn", "새 시세가 들어오지 않아 새로 사지 않아요.")]


def test_the_file_is_not_over_while_its_last_bar_is_still_to_come(tmp_path):
    """마지막 봉은 그 분이 끝나야 온다. 그 전에 끝났다고 하면, 판단할 봉이 남았는데 없다고 말하게 된다."""
    world = paper_on(tmp_path, "10:03:30", *(bar(clock, 80_000, prev=80_000) for clock in ("10:00", "10:01", "10:02", "10:03")))
    run = world.paper.start(1, "시험", Script())
    world.until("10:03:50")
    assert run.status() == ("running", "")


@pytest.mark.parametrize("after", [(), ("15:45", "19:59")])
def test_the_end_of_the_file_is_not_a_broken_feed(tmp_path, after):
    """파일의 마지막 봉까지 다 읽었으면 끊긴 것이 아니라서 알리지 않고, 다음 거래일부터 판단한다고도 하지 않는다.

    정규장이 끝난 뒤의 봉(after)이 남아 있어도 그렇다. 전략은 정규장의 봉으로만 판단한다.
    """
    world = paper_on(tmp_path, "10:03:30", *(bar(clock, 80_000, prev=80_000) for clock in ("10:00", "10:01", "10:02", "10:03", *after)))
    run = world.paper.start(1, "시험", Script())
    over = "running", "파일의 정규장 시세가 끝나서 새로 판단할 봉이 없어요."
    world.until("10:08")
    assert run.status() == over and world.told == []
    assert world.paper.order("buy", HANMI, 1, None)["note"] == "지금은 새 시세가 들어오지 않아서 새로 사지 않아요."
    world.now = at("21:00") + 2
    world.paper.tick()
    late = world.paper.start(2, "밤에 켠 것", Script())
    assert run.status() == late.status() == over
    world.until("10:05", day=NEXT, step=600)
    assert run.status() == late.status() == over and world.told == []


class Dark(ScriptVM):
    def states(self) -> dict[str, bool]:
        return {}


def test_the_account_is_drawn_flat_until_the_first_buy(tmp_path):
    """지수가 없으면 화면이 이을 시각도 없다. 그대로인 때를 빼면 사기 몇 시간 전부터 내려가는 선이 그려진다."""
    bars = [bar(f"{h:02}:{m:02}", 80_000 if h < 11 else 79_000, prev=80_000) for h in (9, 10, 11) for m in range(60)]
    store = CandleStore(write(tmp_path, *bars), STOCKS)
    lab = Lab(store, IndexHistory(store, tmp_path), Dark, now=lambda: at("23:59"))
    script = Script(lambda t, bars, ctx: [buy(HANMI, 80_000)] if t == at("10:58") else [])
    out = backtest.run(lab, plan_of(script, Limits()), lambda _part: None)
    curve = dict(out["equity"])
    assert {curve[int(at("09:00")) + 300 * n] for n in range(24)} == {10_000_000}  # 10:55 까지
    assert curve[int(at("11:05"))] < 9_990_000 and out["index"] == []


def test_an_account_is_valued_at_the_last_bar(tmp_path):
    store = CandleStore(write(tmp_path, *(bar(f"10:0{n}", 80_000 + n * 100, prev=80_000) for n in range(9))), STOCKS)
    lab = Lab(store, IndexHistory(store, tmp_path), ScriptVM, now=lambda: at("23:59"))
    session, _ = lab.open(plan_of(Script(lambda t, bars, ctx: [buy(HANMI, 80_300)] if t == at("10:03") else []), Limits()))
    session.advance(us("10:07:30"))
    [held] = session.account.holdings.values()
    assert isinstance(session.account, Account) and session.price(HANMI) == 80_600 and held.quantity == 10
