"""모의투자가 진짜 DB 앞에서 겪는 일: 늦게 저장되는 체결, 답하지 않는 DB, 껐다 켜기, 한도를 피하려는 일."""
from __future__ import annotations

import random
import threading
import time
from collections import Counter
from dataclasses import replace

import numpy as np
import pytest
from test_engine_backtest import BUYER, plan_of
from test_engine_fills import rule
from test_engine_runs import SAMSUNG, World, morning
from test_engine_tape import DAY, HANMI, HYNIX, NEXT, CutShort, HandMade, Script, ScriptVM, at, buy, us

from app.contracts import Drawing, ExitRule, Guards, PlotSpec
from app.engine.tape import US
from app.market import rules
from app.saved import Saved


def alive(m: HandMade, first: str = "10:00:00", last: str = "10:40:00", every: int = 5, day=DAY) -> HandMade:
    """삼성전자가 쉬지 않고 거래돼 시세가 살아 있게 한다."""
    for t in range(int(at(first, day)), int(at(last, day)), every):
        s = t - int(at("00:00", day))
        m.trade(SAMSUNG, f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}", 70_000, day=day)
    return m


def once(clock: str, *intents):
    return lambda t, bars, ctx: list(intents) if t == at(clock) else []


def exit_of(symbol: str, kind: str, value: float) -> ExitRule:
    return replace(rule(kind, value), symbols=frozenset({symbol}))


HOLDER = Script(once("10:01", buy(HANMI, 80_000)), exits=(rule("take_profit", 0.05), rule("stop_loss", 0.015)))


def held_at_80000(*, prices: dict[str, int] | None = None, books: bool = True, days=(DAY,)) -> HandMade:
    """HOLDER 가 10:01:02.3 에 한미반도체 10주를 80,000원에 사는 시장. prices 는 그 뒤의 (시각 → 가격)이다."""
    m = alive(HandMade({HANMI: 80_000, HYNIX: 200_000, SAMSUNG: 70_000}, days))
    m.trade(HANMI, "10:00:30", 80_000, 50)
    m.book(HANMI, "10:01:02", [(80_000, 100)], [(79_900, 100)])
    for clock, price in (prices or {}).items():
        m.trade(HANMI, clock, price, 50)
        if books:
            m.book(HANMI, clock + ".2", [(price + 100, 100)], [(price, 100)])
    return m


# ---- 늦게 저장되는 체결 -----------------------------------------------------------


class Slow:
    """체결이 도착한 뒤 얼마가 지나야 조회되는 DB. 수집기는 순서대로 저장하므로, 앞의 것이 늦으면 뒤의 것도 기다린다."""

    def __init__(self, market: HandMade, delay, in_order: bool = True):
        self._market = market
        recv = market.rows["recv"]
        delays = {r: round(delay(r / US) * US) for r in sorted(set(recv.tolist()))}  # 같은 순간에 도착한 것은 함께 저장된다
        self._stored = np.array([r + delays[r] for r in recv.tolist()])
        if in_order:
            self._stored = np.maximum.accumulate(self._stored)
        self.clock = lambda: 0.0

    def __getattr__(self, name: str):
        found = getattr(self._market, name)
        if name not in ("trades", "minute_bars", "last_arrival"):
            return found

        def ask(*args, **options):
            whole = self._market.rows
            self._market._sorted = whole[self._stored <= self.clock() * US]
            try:
                return found(*args, **options)
            finally:
                self._market._sorted = whole

        return ask


def world_of(store: Slow, clock: str) -> World:
    world = World(store, clock)  # type: ignore[arg-type]
    store.clock = lambda: world.now
    return world


@pytest.mark.parametrize("seed", range(4))
def test_trades_stored_up_to_nine_seconds_late_give_the_same_record_as_a_backtest(seed):
    dice = random.Random(seed)
    market = alive(morning(), "10:00:00", "10:23:00", every=2)
    longest = [0, 3, 6, 9][seed]
    store = Slow(market, lambda _t: dice.uniform(0, longest))
    world = world_of(store, "10:01:00")
    run = world.paper.start(1, "시험", BUYER)
    world.until("10:22:30")
    session, trader = World(market, "23:00").lab.open(plan_of(BUYER, days=(DAY,)))
    session.advance(us("10:22:20"))
    assert run.trader.journal.digest == trader.journal.digest and len(trader.trades) == 1
    assert world.paper.account()["cash"] == session.account.cash


def test_clock_follows_the_stored_trades_but_waits_ten_seconds_at_most():
    market = alive(HandMade({SAMSUNG: 70_000}), "10:00:00", "10:02:00", every=1)
    store = Slow(market, lambda t: 5 if t < at("10:01") else 0.1)
    world = world_of(store, "10:00:30")
    world.paper.tick()
    assert world.paper.session.clock == us("10:00:26.05")  # 5초 늦게 저장되면 10:00:32 에는 26초의 체결까지 보인다
    world.until("10:01:30")
    assert world.paper.session.clock == us("10:01:30")  # 제때 저장되면 2초만 늦다
    world.until("10:03:00")
    assert world.paper.session.clock == us("10:02:52")  # 체결이 끊겨도 시간은 간다


def test_a_dip_stored_after_the_wait_still_triggers_the_stop_loss():
    m = held_at_80000(prices={"10:05:58": 80_000, "10:06:01": 77_000, "10:06:03": 79_900, "10:06:20": 79_900})
    outage = lambda t: max(0.0, at("10:06:17") - t) if t > at("10:06:00") else 0.1  # noqa: E731  수집기가 17초 동안 저장하지 못했다
    world = world_of(Slow(m, outage), "10:00:10")
    run = world.paper.start(1, "시험", HOLDER)
    world.until("10:06:14")
    assert len(run.trader.orders) == 1
    world.until("10:07:00")
    sell = run.trader.orders[1]
    assert (sell.origin, sell.signal_price, sell.filled) == ("stop_loss", 77_000, 10)
    assert sell.t == us("10:06:06") + 1  # 10:06:06 까지는 이미 판단했다. 찾은 순간에 온 것으로 친다
    [low] = [b[3] for b in world.paper.session.day.candles(HANMI, int(at("10:06")), world.paper.session.clock)[:1]]
    assert low == 77_000


def test_a_late_dip_from_before_the_purchase_sells_nothing():
    m = held_at_80000(prices={"10:05:00": 80_000})
    m.trade(HANMI, "10:00:50", 77_000, 5)
    stored = {us("10:00:50.05"): 15.0}  # 이 체결 하나만 15초 늦게 저장됐다
    world = world_of(Slow(m, lambda t: stored.get(round(t * US), 0.1), in_order=False), "10:00:10")
    run = world.paper.start(1, "시험", HOLDER)
    world.until("10:05:10")
    assert [o.side for o in run.trader.orders] == ["buy"]
    assert world.paper.session.price(HANMI) == 80_000


# ---- 답하지 않는 DB -------------------------------------------------------------


class Silent:
    """어떤 조회든 신호가 올 때까지 답하지 않는 DB."""

    def __init__(self, market: HandMade):
        self._market = market
        self.answers = threading.Event()
        self.answers.set()
        self.asked = threading.Event()

    def __getattr__(self, name: str):
        found = getattr(self._market, name)
        if not callable(found):
            return found

        def ask(*args, **options):
            self.asked.set()
            self.answers.wait(10)
            return found(*args, **options)

        return ask


@pytest.mark.parametrize("silent_from", ["10:03:00", "10:01:01"])  # 아무 일도 없을 때, 주문이 막 나가서 호가를 읽을 때
def test_account_pause_and_stop_do_not_wait_for_a_silent_database(silent_from):
    store = Silent(held_at_80000())
    world = World(store, "10:00:10")  # type: ignore[arg-type]
    run = world.paper.start(1, "시험", HOLDER)
    world.until(silent_from)
    store.answers.clear()
    store.asked.clear()
    world.now += 2
    tick = threading.Thread(target=world.paper.tick)
    tick.start()
    store.asked.wait(5)
    began = time.perf_counter()
    account = world.paper.account()
    with world.paper.lock:
        assert run.row()["status"] == "running"
    world.paper.pause(run, True)
    world.paper.stop(run)
    assert run.status()[0] == "stopped" and world.paper.orders(10) is not None
    assert time.perf_counter() - began < 0.5 and tick.is_alive()
    store.answers.set()
    tick.join(5)
    assert not tick.is_alive() and account["equity"] > 0
    world.until("10:04:00")  # 그 뒤로도 멀쩡히 간다
    assert world.paper.session.clock >= us("10:03:59")


def test_a_fill_is_saved_even_when_the_database_fails_right_after_it():
    class Failing(HandMade):
        broken = False

        def book_asof(self, symbol, recv_until, max_age_s=600):
            if self.broken and symbol == HYNIX:
                raise ConnectionError("시험용 끊김")
            return super().book_asof(symbol, recv_until, max_age_s)

    m = held_at_80000()
    m.__class__ = Failing
    m.trade(HYNIX, "10:00:30", 200_000, 5)
    m.book(HYNIX, "10:01:02", [(200_000, 9)], [(199_500, 9)])
    world = World(m, "10:00:50")
    program = Script(once("10:01", buy(HANMI, 80_000), buy(HYNIX, 200_000, 1)), symbols=(HANMI, HYNIX),
                     trade_symbols=(HANMI, HYNIX))
    world.paper.start(1, "시험", program)
    m.broken = True  # 한미반도체를 산 바로 뒤, 같은 tick 안에서 끊긴다
    for _ in range(20):
        world.now += 1
        try:
            world.paper.tick()
        except ConnectionError:
            break
    kept = world.saved.get("paper")["account"]["holdings"]
    assert ("info", "한미반도체 10주를 80,000원에 샀어요.") in world.told
    assert [(h["symbol"], h["quantity"]) for h in kept] == [(HANMI, 10)]


# ---- 끝까지 모으지 못한 날 ---------------------------------------------------------


def evening_after_a_cut(tmp_store=lambda market: market) -> tuple[World, CutShort]:
    """10:40 에 수집이 끊긴 날의 저녁에 서버를 다시 켰다. 한미반도체 10주를 80,000원에 샀고 마지막 가격은 82,500원이다."""
    m = held_at_80000(prices={"10:30:00": 82_500}, days=(DAY, NEXT))
    m.__class__, m.official, m.clock = CutShort, {}, lambda: 0.0
    first = World(m, "10:00:50")
    first.paper.start(1, "시험", HOLDER)
    first.until("10:39:00")
    world = World(tmp_store(m), "19:00", saved=first.saved)
    m.clock = lambda: world.now
    return world, m


def test_an_evening_after_a_cut_short_day_counts_with_the_last_stored_price():
    world, _ = evening_after_a_cut()
    account = world.paper.account()
    [held] = account["positions"]
    worth = 825_000 - 123 - 1_650  # 수수료 0.015%, 세금 0.2%
    assert (held["price"], held["value"], held["pnl"]) == (82_500, worth, worth - 800_120)
    assert (account["equity"], account["day_pnl"]) == (10_000_000 - 800_120 + worth, worth - 800_120)


@pytest.mark.parametrize("restarted", [False, True])
def test_the_opening_value_is_corrected_once_the_exchange_tells_the_base_price(restarted):
    """어제의 진짜 종가는 84,000원이었지만 우리는 82,500원까지만 보았다. 어제 오른 것을 오늘 번 돈으로 세지 않는다."""
    world, m = evening_after_a_cut()
    alive(m, "09:00:00", "09:03:00", day=NEXT)
    m.trade(HANMI, "09:00:30", 84_500, 20, day=NEXT)
    m.official = {HANMI: 84_000}
    world.until("08:59:00", day=NEXT, step=1_800)
    world.until("09:00:20", day=NEXT)
    account = world.paper.account()
    assert (account["positions"][0]["price"], account["day_pnl"]) == (82_500, 0)
    if restarted:
        world = World(m, "09:00:22", day=NEXT, saved=world.saved)
        m.clock = lambda: world.now
    world.until("09:00:40", day=NEXT)
    account = world.paper.account()
    assert account["positions"][0]["price"] == 84_500
    assert account["day_pnl"] == (845_000 - 126 - 1_690) - (840_000 - 126 - 1_680)


def test_the_account_answers_while_an_unknown_base_price_is_asked_again():
    """모르는 전일 종가는 10초마다 다시 묻는다. 그 답을 기다리는 동안 계좌를 보아도 DB 를 기다리거나 실패하지 않는다."""
    silent: list[Silent] = []
    world, _ = evening_after_a_cut(lambda m: silent.append(Silent(m)) or silent[0])
    [store] = silent
    run = world.paper.start(1, "시험", HOLDER)
    store.answers.clear()
    store.asked.clear()
    world.now += 11
    tick = threading.Thread(target=world.paper.tick)
    tick.start()
    assert store.asked.wait(5)
    began = time.perf_counter()
    assert world.paper.account()["positions"][0]["price"] == 82_500
    assert world.paper.locked(lambda: run.open(world.hub))["account"]["positions"][0]["price"] == 82_500
    assert world.paper.locked(run.row)["status"] == "running"
    world.paper.limits_changed()
    world.paper.stop(run)
    assert world.shelf.get(run.id)["status"] == "stopped" and not world.paper.runs
    assert time.perf_counter() - began < 0.5 and tick.is_alive()
    store.answers.set()
    tick.join(5)
    assert not tick.is_alive()


# ---- 멈췄다가 다시 시작하기 --------------------------------------------------------


def test_restarted_strategy_does_not_sell_on_a_price_from_while_it_was_off():
    m = held_at_80000(prices={"10:10:00": 78_000, "10:11:00": 81_000, "10:20:30": 81_000, "10:21:00": 78_500})
    world = World(m, "10:00:10")
    run = world.paper.start(1, "시험", HOLDER)
    world.until("10:05:00")
    world.paper.stop(run)
    world.until("10:20:00")
    again = world.paper.start(1, "시험", HOLDER)
    world.until("10:20:50")
    assert again.trader.orders == [] and world.paper.account()["positions"][0]["run_id"] == again.id
    world.until("10:21:10")  # 다시 시작한 뒤에 닿으면 판다
    assert [(o.origin, o.signal_price) for o in again.trader.orders] == [("stop_loss", 78_500)]


def test_stocks_the_new_code_does_not_protect_stay_behind_and_the_user_is_told():
    world = World(held_at_80000(prices={"10:20:00": 79_000}), "10:00:10")
    first = world.paper.start(1, "시험", HOLDER)
    world.until("10:05:00")
    world.paper.stop(first)
    before = world.paper.account()
    other = Script(symbols=(HYNIX,), trade_symbols=(HYNIX,), exits=(exit_of(HYNIX, "stop_loss", 0.02),))
    world.told.clear()
    run = world.paper.start(1, "시험", other)
    text = "지난번에 산 한미반도체 10주는 지키지 않아요. 지금 코드에 그 종목의 익절·손절이 없어요."
    assert world.told == [("warn", text)] and [e.text for e in run.trader.journal.events] == [text]
    after = world.paper.account()
    assert after["positions"][0]["run_id"] == first.id
    assert (after["day_pnl"], after["day_buy"], after["cash"]) == (before["day_pnl"], before["day_buy"], before["cash"])
    account = world.paper.session.account
    assert account.bought_today(run.id) == 800_000
    assert account.run_day_pnl(run.id, world.paper.session.price) == before["day_pnl"]
    world.paper.pause(run, True)
    assert run.status() == ("paused", "새로 사지 않아요.")  # 지키는 종목이 없으면 지킨다고 말하지 않는다
    world.until("10:20:10")
    assert world.paper.account()["day_pnl"] == before["day_pnl"] - 10_000 + 22  # 10주 × 1,000원. 팔 때 낼 수수료 2원과 세금 20원이 준다
    world.paper.stop(run)
    back = world.paper.start(1, "시험", HOLDER)  # 원래 코드로 돌아오면 다시 지킨다
    assert world.paper.account()["positions"][0]["run_id"] == back.id
    assert world.paper.account()["day_pnl"] == before["day_pnl"] - 9_978 and account.runs() == {back.id}


def test_restart_after_removing_the_guard_or_raising_it_says_what_is_true():
    prices = {f"10:{m:02}:00": 78_500 for m in range(2, 30)}
    m = held_at_80000(prices=prices)
    for minute in range(10, 20):
        m.trade(HYNIX, f"10:{minute}:10", 200_000, 5)
        m.book(HYNIX, f"10:{minute}:59", [(200_000, 100)], [(199_500, 100)])
    both = {"symbols": (HANMI, HYNIX), "trade_symbols": (HANMI, HYNIX)}
    guarded = Script(once("10:01", buy(HANMI, 80_000)), guards=Guards(daily_loss_limit=10_000), **both)
    for guards, status, bought in ((Guards(), "running", True), (Guards(daily_loss_limit=50_000), "halted", False)):
        world = World(m, "10:00:50")
        first = world.paper.start(1, "시험", guarded)
        world.until("10:05:00")
        assert first.status() == ("halted", "오늘 손실이 한도에 닿아서 새로 사지 않아요. 다음 거래일에 풀려요.")
        world.paper.stop(first)
        run = world.paper.start(1, "시험", Script(once("10:12", buy(HYNIX, 200_000, 2)), guards=guards, **both))
        assert run.status()[0] == status
        world.until("10:14:00")
        [order] = run.trader.orders
        assert (order.filled == 2) is bought
    assert order.note == ("이 전략의 오늘 손실이 한도에 닿은 적이 있어서 다음 거래일까지 새로 사지 않아요. 지금은 손실 "
                          "16,807원이에요.")


def test_yesterdays_halt_is_over_in_the_morning():
    market = held_at_80000(prices={"10:02:00": 60_000}, days=(DAY, NEXT))
    world = World(alive(market, "09:00:00", "09:02:00", day=NEXT), "10:00:50")
    run = world.paper.start(1, "시험", replace(HOLDER, exits=(rule("stop_loss", 0.5),)))
    world.until("10:03:10")
    assert run.status() == ("halted", "오늘 손실이 한도에 닿아서 새로 사지 않아요. 갖고 있는 종목의 익절·손절은 계속 지켜요. 다음 거래일에 풀려요.")
    world.until("08:30", day=NEXT, step=3_600)
    assert run.status() == ("running", "장이 열리는 12월 23일 09:00부터 판단해요.")
    account = world.paper.account()
    assert (account["day_pnl"], account["day_buy"], len(account["positions"])) == (0, 0, 1)
    world.hub.channels.add(f"run:{run.id}")
    world.hub.heard.clear()
    world.until("09:01", day=NEXT)
    assert [p for _, p in world.hub.heard if p.get("reload")] and run.out()["day"] == NEXT.isoformat()
    assert run.status() == ("running", "") and not world.paper.session.account.halted


# ---- 새로 시작하기와 헌법 -----------------------------------------------------------


def test_reset_gives_fresh_cash_but_keeps_todays_limits():
    m = held_at_80000(prices={"10:02:00": 60_000, "10:05:00": 60_000}, days=(DAY, NEXT))
    m.trade(HANMI, "09:00:05", 60_000, 9, day=NEXT)
    world = World(alive(m, "09:00:00", "09:03:00", day=NEXT), "10:00:50")
    run = world.paper.start(1, "시험", replace(HOLDER, exits=(rule("stop_loss", 0.5),)))
    world.until("10:03:10")
    world.paper.stop(run)
    fresh = world.paper.reset()
    assert (fresh["cash"], fresh["equity"], fresh["day_pnl"], fresh["day_buy"], fresh["positions"]) == (
        10_000_000, 10_000_000, 0, 800_000, [])
    refused = world.paper.order("buy", HANMI, 1, None)
    assert (refused["status"], refused["note"]) == (
        "rejected", "오늘 손실이 한도에 닿은 적이 있어서 다음 거래일까지 새로 사지 않아요. 지금은 이익 0원이에요.")
    again = World(m, "10:05:10", saved=world.saved)  # 껐다 켜도 그대로다
    assert again.paper.account()["day_buy"] == 800_000 and again.paper.session.account.halted
    world.until("09:00:30", day=NEXT, step=3_600)
    world.until("09:00:40", day=NEXT)
    assert world.paper.order("buy", HANMI, 1, None)["status"] == "open" and world.paper.account()["day_buy"] == 0


def test_a_limit_already_reached_stops_buying_at_once():
    """한도는 분마다 본다. 그사이에 한도를 줄이거나 계좌를 되돌려도 이미 난 손실은 그 자리에서 센다."""
    market = held_at_80000(prices={"10:02:10": 75_000})
    lowered, restarted = (World(market, "10:00:50") for _ in range(2))
    for world in (lowered, restarted):
        world.paper.start(1, "시험", replace(HOLDER, exits=(rule("stop_loss", 0.5),)))
        world.until("10:02:30")
        assert not world.paper.session.account.halted
        world.law.change({"daily_loss_limit": 10_000}, DAY)
    lowered.paper.limits_changed()
    assert lowered.paper.session.account.halted
    assert ("bad", "오늘 손실이 거래 헌법의 한도 10,000원에 닿아서 다음 거래일까지 새로 사지 않아요."
            " 켜 둔 전략은 산 종목의 익절·손절을 계속 지켜요.") in lowered.told
    restarted.paper.stop(next(iter(restarted.paper.runs.values())))
    restarted.paper.reset()
    assert restarted.paper.session.account.halted


def test_yesterdays_loss_does_not_stop_a_day_that_has_not_opened():
    """장이 열리기 전의 계좌는 아직 지난 거래일의 것을 세고 있다. 그때 한도를 줄여도 어제의 손실로 오늘을 막지 않는다."""
    world = World(held_at_80000(prices={"10:02:10": 75_000}, days=(DAY, NEXT)), "10:00:50")
    world.paper.start(1, "시험", replace(HOLDER, exits=(rule("stop_loss", 0.5),)))
    world.until("08:30:00", day=NEXT, step=1_800)
    world.law.change({"daily_loss_limit": 10_000}, NEXT)
    world.paper.limits_changed()
    assert not world.paper.session.account.halted and not any("닿아서" in text for _, text in world.told)


def test_a_clock_turned_back_starts_from_nothing():
    world = World(held_at_80000(), "10:00:50")
    world.paper.order("buy", HANMI, 1, None)
    world.until("10:01:30")
    assert world.paper.account()["day_buy"] == 80_100
    assert world.paper.reset(keep_today=False)["day_buy"] == 0 and world.paper.session.account.last_buys == {}


# ---- 직접 낸 주문 --------------------------------------------------------------


@pytest.mark.parametrize(("side", "price"), [("buy", 104_100), ("sell", 55_900)])
def test_manual_price_outside_the_daily_limits_is_refused(side, price):
    world = World(held_at_80000(), "10:00:50")
    order = world.paper.order(side, HANMI, 1, price)
    assert (order["status"], order["note"]) == (
        "rejected", "이 종목은 오늘 하한가 56,000원에서 상한가 104,000원 사이에서만 주문할 수 있어요.")


def test_manual_buys_work_again_when_the_feed_is_back_even_with_nothing_watched():
    m = alive(HandMade({HANMI: 80_000, SAMSUNG: 70_000}), "10:00:00", "10:02:00")
    alive(m, "10:04:00", "10:10:00")
    m.trade(HANMI, "10:00:30", 80_000, 50)
    world = World(m, "10:00:50")
    run = world.paper.start(1, "시험", Script())
    world.until("10:03:00")
    world.paper.stop(run)
    refused = world.paper.order("buy", HANMI, 1, None)
    assert "새 시세가 들어오지 않아서" in refused["note"]
    world.until("10:05:00")
    assert world.paper.order("buy", HANMI, 1, None)["status"] == "open"
    assert [text for _, text in world.told] == ["새 시세가 들어오지 않아 새로 사지 않아요.", "시세가 다시 들어와서 이어서 판단해요."]


def test_an_order_with_a_price_waits_until_the_market_closes():
    """증권사의 지정가 주문처럼 기다린다. 그동안 그 돈은 다른 주문이 쓸 수 없다."""
    m = alive(held_at_80000(prices={"10:20:00": 78_900, "10:20:01": 81_000}, books=False), "10:40:00", "15:25:00")
    world = World(m, "10:00:50")
    bought = world.paper.order("buy", HANMI, 1, None)
    waiting = world.paper.order("buy", HANMI, 2, 79_000)
    low = world.paper.order("buy", HANMI, 1, 70_000)
    high = world.paper.order("sell", HANMI, 1, 82_000)
    assert [bought["status"], high["status"]] == ["open", "rejected"]  # 아직 사지 못한 주식은 팔 수 없다
    world.until("10:02:00")
    high = world.paper.order("sell", HANMI, 1, 82_000)
    world.until("10:19:00")
    now = {o["id"]: (o["status"], o["avg_price"]) for o in world.paper.orders(10)}
    assert now[waiting["id"]] == now[low["id"]] == now[high["id"]] == ("open", None)
    assert not any("팔리지 않았어요" in text for _, text in world.told)  # 기다리라고 한 것이라 알릴 일이 아니다
    world.until("10:21:00")
    done = next(o for o in world.paper.orders(10) if o["id"] == waiting["id"])
    assert (done["status"], done["avg_price"]) == ("filled", 79_000)
    world.until("15:21:00", step=30)
    left = {o["id"]: (o["status"], o["note"]) for o in world.paper.orders(10)}
    assert left[low["id"]] == left[high["id"]] == ("cancelled", "종가 동시호가가 시작돼 거뒀어요.")


def test_an_order_without_a_price_does_not_wait():
    m = alive(HandMade({HANMI: 80_000, SAMSUNG: 70_000}))
    m.trade(HANMI, "10:00:30", 80_000, 50)
    m.book(HANMI, "10:00:50", [(80_000, 3)], [(79_900, 100)])
    world = World(m, "10:01:00")
    order = world.paper.order("buy", HANMI, 10, None)
    world.until("10:02:00")
    [done] = world.paper.orders(10)
    assert (done["id"], done["status"], done["note"]) == (order["id"], "partial", "3/10주만 체결. 30초 안에 체결되지 않아 취소했어요.")


def test_what_the_user_asked_for_is_not_a_warning():
    world = World(held_at_80000(), "10:00:50")
    order = world.paper.order("buy", HANMI, 1, 70_000)
    world.paper.cancel(order["id"])
    assert world.told == [("info", "한미반도체 1주 매수 주문: 직접 취소했어요.")]


def test_pausing_withdraws_the_buy_that_is_still_open():
    m = held_at_80000()
    m.book(HANMI, "10:01:02.1", [(80_300, 3)], [(79_900, 100)])
    for second in range(5, 30, 2):
        m.trade(HANMI, f"10:01:{second:02}", 80_100, 2)
    world = World(m, "10:00:50")
    run = world.paper.start(1, "시험", HOLDER)
    world.until("10:01:06")
    world.paper.pause(run, True)
    world.until("10:02:00")
    [order] = run.trader.orders
    assert (order.status, order.filled, order.note) == ("partial", 5, "5/10주만 체결. 새로 사지 않기로 해서 거뒀어요.")
    assert world.paper.orders(1)[0]["status"] == "partial"


# ---- 오래 멈춰 있었을 때 -----------------------------------------------------------


def test_an_hour_of_sleep_is_one_alert_and_the_journal_keeps_every_minute():
    m = held_at_80000()
    for minute in range(1, 40):
        m.trade(HANMI, f"10:{minute:02}:30", 80_000, 5)
    world = World(m, "10:00:10")
    run = world.paper.start(1, "시험", Script(lambda t, bars, ctx: [buy(HANMI, 80_000)] if t > at("10:01") else []))
    world.until("10:01:10")
    world.now = at("10:31:10") + 2
    world.paper.tick()
    assert [text for level, text in world.told if level == "warn"] == [
        "조건이 맞은 때가 29번 있었지만 판단이 늦어서 주문을 내지 않았어요."]
    late = [e.text for e in run.trader.journal.events if e.kind == "alert"]
    assert len(late) == 29 and late[0] == "조건 판단이 29분 늦어서 주문을 내지 않았어요."


def test_a_paused_run_has_nothing_to_say_about_buys_it_would_not_make():
    m = held_at_80000()
    for minute in range(1, 40):
        m.trade(HANMI, f"10:{minute:02}:30", 80_000, 5)
    world = World(m, "10:01:10")
    run = world.paper.start(1, "시험", Script(lambda t, bars, ctx: [buy(HANMI, 80_000)]))
    world.paper.pause(run, True)
    world.now = at("10:31:10") + 2
    world.paper.tick()
    assert world.told == [] and run.trader.journal.events == []


def test_alerts_written_in_the_code_are_also_one_alert_after_a_sleep():
    class Ringing(ScriptVM):
        def step(self, *args, **options):
            return replace(super().step(*args, **options), alerts=[("a1", "가격이 올랐어요.")])

    m = held_at_80000()
    for minute in range(1, 40):
        m.trade(HANMI, f"10:{minute:02}:30", 80_000, 5)
    world = World(m, "10:00:10")
    world.lab._make_vm = Ringing
    run = world.paper.start(1, "시험", Script())
    world.until("10:02:10")
    world.now = at("10:31:10") + 2
    world.paper.tick()
    assert world.told == [("info", "가격이 올랐어요.")] * 3 + [("warn", "코드에 적은 알림이 28번 늦었어요. 전략의 실행 상황에서 볼 수 있어요.")]
    assert [e.text for e in run.trader.journal.events] == ["가격이 올랐어요."] * 31


def test_an_alert_says_which_stock_it_is_about():
    """종목을 정해 두지 않은 전략의 알림에는 종목이 적혀 있지 않다. 코드에 적은 말에 이름이 있으면 두 번 적지 않는다."""
    texts = {"a1": "평균을 넘었어요.", "a2": "한미반도체가 평균을 넘었어요.", "a3": "장이 뜨거워요."}
    plots = tuple(PlotSpec(a, "alert", text, "red", "price", "bool", (HANMI,), 1) for a, text in texts.items())

    class Ringing(ScriptVM):
        def step(self, *args, **options):
            return replace(super().step(*args, **options), alerts=list(texts.items()), drawings=[Drawing(a, HANMI, True) for a in ("a1", "a2")])

    world = World(held_at_80000(), "10:00:10")
    world.lab._make_vm = Ringing
    world.paper.start(1, "시험", Script(plots=plots))
    world.until("10:01:10")
    assert [text for _, text in world.told] == ["한미반도체: 평균을 넘었어요.", "한미반도체가 평균을 넘었어요.", "장이 뜨거워요."]


LOST, BACK = "새 시세가 들어오지 않아 새로 사지 않아요.", "시세가 다시 들어와서 이어서 판단해요."


@pytest.mark.parametrize(("back", "told"), [("10:31:12", []), ("10:33:00", [LOST, BACK])])
def test_a_feed_is_lost_only_when_it_stays_away_after_we_wake_up(back, told):
    """컴퓨터가 잠들었다 깨면 수집기도 이제 막 깼다. 몇 초 만에 이어지는 시세를 끊겼다고 알리지 않되, 그동안에도 새로 사지는 않는다."""
    m = alive(alive(HandMade({HANMI: 80_000, SAMSUNG: 70_000}), "10:00:00", "10:05:00"), back, "10:40:00")
    m.trade(HANMI, "10:00:30", 80_000, 50)
    world = World(m, "10:00:10")
    run = world.paper.start(1, "시험", Script())
    world.until("10:05:00")
    world.now = at("10:31:10") + 2
    world.paper.tick()
    assert "새 시세가 들어오지 않아서" in world.paper.order("buy", HANMI, 1, None)["note"]
    world.until("10:31:16")
    assert world.told == []
    world.until("10:34:00")
    assert [text for _, text in world.told] == [e.text for e in run.trader.journal.events] == told
    assert run.status() == ("running", "")


def test_a_lost_feed_is_not_back_just_because_the_auction_began():
    """15:20 부터는 원래 체결이 없다. 시세가 돌아왔다고 하면 거짓말이다."""
    m = alive(HandMade({HANMI: 80_000, SAMSUNG: 70_000}, (DAY, NEXT)), "15:15:00", "15:19:00")
    world = World(alive(m, "09:00:00", "09:05:00", day=NEXT), "15:18:00")
    world.paper.start(1, "시험", Script())
    world.until("15:21:00")
    world.until("09:00:00", day=NEXT, step=1_800)
    world.until("09:01:00", day=NEXT)
    assert [text for _, text in world.told] == [LOST]


# ---- 화면에 보내는 것 -------------------------------------------------------------


def test_bar_of_the_starting_minute_is_not_skipped():
    m = held_at_80000(prices={"10:02:59": 80_500, "10:03:20": 80_600})
    world = World(m, "10:02:00")
    world.hub.channels.add("run:1")
    run = world.paper.start(1, "시험", HOLDER)
    run.open(world.hub)  # 막 분이 바뀐 때라 보낼 봉이 없다
    world.until("10:02:58")
    world.now = at("10:03:05") + 2  # 다음에 보낼 때는 이미 다음 분이다
    world.paper.tick()
    bars = {b["bar"][0]: b["bar"][4] for _, p in world.hub.heard for b in p.get("bars", []) if b["symbol"] == HANMI}
    assert bars == {at("10:02"): 80_500}


def test_list_of_runs_is_the_same_live_and_stored(monkeypatch):
    m = held_at_80000(prices={"10:05:00": 84_100, "10:06:00": 84_100})
    m.trade(HYNIX, "10:00:30", 200_000, 5)
    m.book(HYNIX, "10:01:02", [(200_000, 9)], [(199_500, 9)])
    program = replace(HOLDER, act=once("10:01", buy(HANMI, 80_000), buy(HYNIX, 200_000, 1)), symbols=(HANMI, HYNIX),
                      trade_symbols=(HANMI, HYNIX), exits=(rule("take_profit", 0.05), exit_of(HYNIX, "stop_loss", 0.1)))
    world = World(m, "10:00:50")
    run = world.paper.start(1, "시험", program)
    world.until("10:07:00")
    row = run.row()
    [sold], [kept] = run.trader.trades, world.paper.account()["positions"]
    assert (row["trades"], row["pnl"], row["name"], row["status"]) == (1, sold.pnl + kept["pnl"], "시험", "running")
    world.shelf.save(run)
    assert world.shelf.recent() == [row]
    assert run.out()["start"] is None and run.out()["market"][0] == (at("09:01"), 0.0)
    world.shelf.forget_after(run.started)
    assert len(world.shelf.recent()) == 1
    world.shelf.forget_after(run.started - 1)
    assert world.shelf.recent() == []


def test_restart_closes_what_was_open_and_counts_the_unprotected(tmp_path):
    saved = Saved(tmp_path / "studio.db")
    m = held_at_80000()
    m.book(HANMI, "10:01:02.1", [(80_300, 4)], [(79_900, 100)])
    first = World(m, "10:00:50", saved=saved)
    run = first.paper.start(1, "시험", HOLDER)
    first.until("10:01:05")
    second = World(m, "10:03:00", saved=saved)
    [mine], [shown] = second.paper.orders(5), second.shelf.get(run.id)["orders"]
    assert mine == shown | {"run_name": "시험"} and (mine["status"], mine["filled"]) == ("partial", 4)
    assert "산 종목 1개는 계좌에 남아 있고, 이제 익절·손절을 지키지 않아요." in second.told[0][1]
    assert second.shelf.interrupted(Counter()) == []


def test_a_clock_turned_back_does_not_say_that_the_shares_are_still_there(monkeypatch):
    """시계를 되돌려 켜면(run.sh live) 계좌가 비므로, 지난 실행에도 남은 종목이 있다고 적지 않는다."""
    first = World(held_at_80000(), "10:00:50")
    run = first.paper.start(1, "시험", HOLDER)
    first.until("10:01:05")
    assert first.paper.account()["positions"]
    monkeypatch.setattr(rules, "CLOCK_SHIFT_S", -60.0)
    second = World(held_at_80000(), "10:03:00", saved=first.saved)
    assert second.shelf.get(run.id)["status_note"] == "서버가 꺼졌다 켜져서 전략도 꺼졌어요. 이어서 하려면 다시 켜 주세요."


