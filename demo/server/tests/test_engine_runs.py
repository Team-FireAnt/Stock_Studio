"""모의투자와 재생: 지금 시각을 따라가는 시계, 서버를 다시 켰을 때, DB 가 끊겼을 때, 화면에 바뀐 것만 보내기."""
from __future__ import annotations

import copy
import math
import random
import sqlite3
import time
from collections.abc import Callable
from dataclasses import replace

import pytest
from clickhouse_connect.driver.exceptions import OperationalError
from test_core import Disk
from test_engine_backtest import BUYER, plan_of
from test_engine_tape import DAY, HANMI, HYNIX, NEXT, FlatIndex, HandMade, Script, ScriptVM, at, buy, us

from app.contracts import Drawing, Guards, PlotSpec, StepResult, WatchSpec, WatchValue
from app.engine import replay
from app.engine.alerts import Alerts
from app.engine.broker import Trigger
from app.engine.constitution import Constitution
from app.engine.lab import Lab
from app.engine.paper import Mismatched, Paper, Refused, trading_days
from app.engine.replay import Replays
from app.engine.runs import RunShelf, Ticker
from app.saved import Saved

SAMSUNG = "005930"


class Listener:
    """화면 대신 채널을 듣는다."""

    def __init__(self, *channels: str):
        self.channels = set(channels)
        self.heard: list[tuple[str, dict]] = []

    def wanted(self, prefix: str) -> set[str]:
        return {c[len(prefix):] for c in self.channels if c.startswith(prefix)}

    def publish(self, channel: str, data: dict) -> None:
        if channel in self.channels:
            self.heard.append((channel, copy.deepcopy(data)))


class World:
    """시계를 손으로 돌리는 모의투자."""

    def __init__(self, market: HandMade, clock: str = "10:06:00", *, day=DAY, saved: Saved | None = None, index=None):
        self.now = at(clock, day) + 2  # 엔진의 시계는 지금보다 2초 늦다
        self.saved = saved or Saved(":memory:")
        self.hub = Listener()
        self.told: list[tuple[str, str]] = []
        self.lab = Lab(market, index or FlatIndex(), ScriptVM, now=lambda: self.now)
        self.law = Constitution(self.saved)
        self.shelf = RunShelf(self.saved)
        self.paper = Paper(self.lab, self.saved, self.shelf, self.hub, self.law.limits, self.hear, now=lambda: self.now)

    def hear(self, level: str, title: str, text: str, link: str = "") -> None:
        self.told.append((level, text))

    def until(self, clock: str, *, day=DAY, step: float = 1.0) -> None:
        while self.now < at(clock, day) + 2:
            self.now = min(self.now + step, at(clock, day) + 2)
            self.paper.tick()


def morning() -> HandMade:
    """삼성전자가 5초마다 거래돼 시세가 살아 있는 아침.

    한미반도체는 10:07 에 7주를 81,000원, 2주를 81,400원에 살 수 있다. 평균 81,088.9원이라 83,522원부터 3% 익절이다.
    """
    m = HandMade({HANMI: 80_000, HYNIX: 200_000, SAMSUNG: 70_000}, [DAY, NEXT])
    for second in range(0, 40 * 60, 5):
        m.trade(SAMSUNG, f"10:{second // 60:02}:{second % 60:02}", 70_000)
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_000, 7)], [(80_900, 100)])
    m.trade(HANMI, "10:07:08", 80_900, 2)
    m.trade(HANMI, "10:12:30", 81_500, 20)
    m.trade(HANMI, "10:21:00", 83_600, 1)
    m.book(HANMI, "10:21:00.1", [(83_600, 50)], [(83_500, 50)])
    m.trade(HANMI, "10:25:30", 83_000, 5)
    return m


def records(run) -> tuple:
    t = run.trader
    return t.journal.digest, [(o.t, o.side, o.status, tuple(o.fills)) for o in t.orders], [x.pnl for x in t.trades]


# ---- 지금 시각을 따라가기 ---------------------------------------------------------


def test_paper_trading_gives_the_same_record_as_a_backtest():
    world = World(morning(), "10:01:00")
    run = world.paper.start(1, "시험", BUYER)
    world.until("10:30:00", step=0.5)
    session, trader = world.lab.open(plan_of(BUYER, days=(DAY,)))
    session.advance(us("10:30:00"))
    assert records(run)[0] == trader.journal.digest
    assert [t.exit for t in run.trader.trades] == ["take_profit"]
    assert [o.status for o in run.trader.orders] == ["partial", "filled"]
    assert ("info", "한미반도체 7주를 81,000원에 샀어요(7/10주).") in world.told
    assert world.paper.account()["cash"] == session.account.cash


def test_status_tells_when_trading_stops_and_when_it_goes_on():
    world = World(morning(), "15:19:58")
    run = world.paper.start(1, "시험", BUYER)
    world.paper.tick()
    assert run.status() == ("running", "새 시세가 들어오지 않아 새로 사지 않아요.")
    world.until("15:20:01")
    assert run.status()[1] != "15:20부터는 종가 동시호가라서 오늘은 더 사고팔지 않아요."  # 새 체결이 없으면 저장이 늦는 것일 수 있어 10초까지 기다린다
    world.until("15:20:08")
    assert run.status() == ("running", "15:20부터는 종가 동시호가라서 오늘은 더 사고팔지 않아요.")
    world.until("15:31:10", step=60)
    assert run.status() == ("running", "장이 열리는 12월 23일 09:00부터 판단해요.")
    world.until("09:00:08", day=NEXT, step=3_600)
    assert run.status() == ("running", "") and run.out()["day"] == str(NEXT)


def test_decision_that_comes_too_late_makes_no_order():
    world = World(morning(), "10:06:50")
    run = world.paper.start(1, "시험", BUYER)
    world.paper.tick()
    world.now = at("10:07:20") + 2  # 서버가 30초 동안 멈춰 있었다
    world.paper.tick()
    assert run.trader.orders == []
    assert "18초 늦어서 주문을 내지 않았어요" in run.trader.journal.events[-1].text


def test_no_new_buys_while_the_feed_is_lost():
    m = HandMade({HANMI: 80_000, SAMSUNG: 70_000})
    for second in (*range(0, 60, 5), *range(120, 180, 5)):  # 10:01 부터 1분 동안은 체결이 하나도 들어오지 않는다
        m.trade(SAMSUNG, f"10:{second // 60:02}:{second % 60:02}", 70_000)
    m.trade(HANMI, "10:00:30", 81_000, 5)
    m.book(HANMI, "10:01:50", [(81_000, 100)], [(80_900, 100)])
    m.trade(HANMI, "10:01:59.9", 81_000, 5, late=1)  # 끊긴 줄 안 뒤에 온 체결로 봉이 닫힌다
    world = World(m, "10:00:10")
    run = world.paper.start(1, "시험", Script(lambda t, bars, ctx: [buy(HANMI, 81_000)] if t == at("10:02") else []))
    world.until("10:01:27")
    assert run.status() == ("running", "새 시세가 들어오지 않아 새로 사지 않아요.")
    world.until("10:03")
    kinds = [(e.kind, e.level) for e in run.trader.journal.events]
    assert kinds[:2] == [("data", "warn"), ("data", "good")] and run.status() == ("running", "")
    assert any("새 시세가 들어오지 않아" in text for _, text in world.told)


def test_run_started_after_the_close_waits_for_the_next_trading_day():
    m = morning()
    m.trade(HANMI, "15:30:10", 81_000)
    m.trade(HANMI, "10:06:30", 84_000, 20, day=NEXT)
    world = World(m, "16:00:00")
    run = world.paper.start(1, "시험", BUYER)
    world.paper.tick()
    assert run.status() == ("running", "장이 열리는 12월 23일 09:00부터 판단해요.") and run.out()["day"] == str(NEXT)
    order = world.paper.order("buy", HANMI, 1, None)
    assert order["status"] == "rejected" and "정규장(09:00~15:20)에만" in order["note"]


def test_trading_days_skip_weekends_and_holidays():
    from datetime import date
    days = trading_days(at("16:00", date(2026, 12, 24)))
    assert [next(days) for _ in range(3)] == [date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 30)]
    assert next(trading_days(at("15:30:30", date(2026, 12, 24)))) == date(2026, 12, 24)


# ---- 고장에 견디기 --------------------------------------------------------------


class Flaky:
    """부를 때마다 어느 정도는 실패하는 DB."""

    def __init__(self, store: HandMade, chance: float):
        self._store, self._chance, self._dice = store, chance, random.Random(3)
        self.failures = 0

    def __getattr__(self, name: str):
        found = getattr(self._store, name)
        if name not in ("trades", "minute_bars", "book_asof", "last_arrival"):
            return found

        def ask(*args, **options):
            if self._dice.random() < self._chance:
                self.failures += 1
                raise ConnectionError("시험용 끊김")
            return found(*args, **options)

        return ask


def test_database_hiccups_lose_and_repeat_nothing():
    calm = World(morning(), "10:01:00")
    expected = calm.paper.start(1, "시험", BUYER)
    calm.until("10:30:00")
    store = Flaky(morning(), 0)
    world = World(store, "10:01:00")
    run = world.paper.start(1, "시험", BUYER)
    store._chance = 0.3
    while world.now < at("10:30:00") + 2:
        world.now += 0.5
        try:
            world.paper.tick()
        except ConnectionError:
            continue
    store._chance = 0
    world.paper.tick()
    assert store.failures > 100
    assert records(run) == records(expected)
    assert world.paper.account() == calm.paper.account()


def test_long_outage_is_told_once():
    store = Flaky(morning(), 0)
    world = World(store, "10:01:00")
    world.paper.start(1, "시험", BUYER)
    store._chance = 1
    for _ in range(100):
        world.now += 1
        with pytest.raises(ConnectionError):
            world.paper.tick()
    assert [text for _, text in world.told] == ["시세 DB에 연결되지 않아서 사고파는 판단을 쉬고 있어요. 다시 연결되면 이어서 해요."]


def test_one_broken_strategy_does_not_stop_the_others():
    def explode(t, bars, ctx):
        raise KeyError("시험용 고장")

    world = World(morning(), "10:01:00")
    broken = world.paper.start(1, "고장", Script(explode))
    fine = world.paper.start(2, "정상", BUYER)
    world.until("10:22:00")
    assert broken.status()[0] == "stopped" and "오류가 나서 꺼졌어요" in broken.status()[1]
    assert world.shelf.get(broken.id)["status"] == "stopped" and world.paper.running(1) is None
    assert [t.exit for t in fine.trader.trades] == ["take_profit"]


# ---- 저장하지 못할 때 ------------------------------------------------------------


def on_a_disk(clock: str) -> tuple[World, Disk]:
    world = World(morning(), clock)
    world.paper.tick()
    return world, Disk(world.saved)


def tries(world: World, seconds: int) -> int:
    """seconds 초 동안 1초마다 움직여 보고, 저장하지 못한 횟수를 센다."""
    failed = 0
    for _ in range(seconds):
        world.now += 1
        try:
            world.paper.tick()
        except sqlite3.Error:
            failed += 1
    return failed


def test_an_order_that_could_not_be_saved_is_not_filled_later():
    """저장하지 못했다고 답한 주문이 메모리에 남아 있으면, 자리가 생긴 뒤에 체결돼서 사용자가 두 번 산다."""
    world, disk = on_a_disk("10:06:00")
    before, disk.room = world.paper.account(), 0
    for _ in range(3):
        with pytest.raises(sqlite3.Error):
            world.paper.order("buy", HANMI, 1, 81_000)
    disk.room = math.inf
    world.until("10:08:00")  # 그사이 이 가격에 살 수 있었다
    assert (world.paper.orders(10), world.paper.account(), world.told) == ([], before, [])
    assert world.paper.order("buy", HANMI, 1, 81_000)["status"] == "open"


@pytest.mark.parametrize("crashed", [False, True])
def test_nothing_happens_while_the_last_fill_cannot_be_saved(crashed):
    """돈과 주문은 언제나 함께 저장된다. 저장하지 못하는 동안은 멈춰 있다가, 다시 저장할 수 있게 되면 그 자리부터 이어 간다."""
    world, disk = on_a_disk("10:06:00")
    run = world.paper.start(1, "시험", BUYER)
    world.until("10:07:06")
    [order] = run.trader.orders
    assert (order.status, order.filled) == ("open", 7)
    world.told.clear()
    disk.room = 0
    assert tries(world, 300) > 290
    assert (order.status, order.filled) == ("open", 9)  # 10:07:08 에 산 2주를 저장하지 못했다. 남은 1주를 거둘 때가 지났지만 멈춰 있다
    assert world.told[1:] == [("warn", "저장하지 못해서 사고파는 일을 쉬고 있어요. 디스크에 남은 공간이 있는지 확인해 주세요.")]
    disk.room = math.inf
    if not crashed:
        assert tries(world, 1) == 0 and world.told[-1] == ("good", "다시 저장할 수 있어서 이어서 사고팔아요.")
    stored = World(morning(), "10:13:00", saved=world.saved).paper
    [order], account = stored.orders(10), stored.account()
    assert order["status"] == "partial"
    assert order["filled"] == sum(p["quantity"] for p in account["positions"]) == (7 if crashed else 9)
    assert account["cash"] == 10_000_000 - (567_000 + 85 if crashed else 729_800 + 109)


def test_an_unsaved_fill_is_told_even_when_no_strategy_runs():
    world, disk = on_a_disk("10:06:00")
    world.paper.order("buy", HANMI, 1, 81_000)
    disk.room = 0
    tries(world, 120)
    assert [level for level, text in world.told if "디스크에 남은 공간" in text] == ["warn"]


@pytest.mark.parametrize("room", [0, 1])  # 번호를 받을 때, 처음 모습을 적을 때
def test_a_run_that_could_not_be_saved_does_not_run(room):
    world, disk = on_a_disk("10:06:00")
    first = world.paper.start(1, "시험", BUYER)
    world.until("10:07:10")
    world.paper.stop(first)
    before, disk.room = world.paper.account(), room
    with pytest.raises(sqlite3.Error):
        world.paper.start(1, "시험", BUYER)
    assert (world.paper.runs, world.paper.session.traders, world.paper.account()) == ({}, {}, before)
    disk.room = math.inf
    world.until("10:22:00")
    assert [r["id"] for r in world.shelf.recent()] == [first.id] and len(world.paper.orders(10)) == 1
    run = world.paper.start(1, "시험", BUYER)
    assert world.paper.account()["positions"][0]["run_id"] == run.id


def test_what_could_not_be_withdrawn_stays_open():
    world, disk = on_a_disk("10:06:00")
    run = world.paper.start(1, "시험", BUYER)
    mine = world.paper.order("buy", HANMI, 1, 70_000)
    world.until("10:07:10")
    world.told.clear()
    disk.room = 0
    with pytest.raises(sqlite3.Error):
        world.paper.cancel(mine["id"])
    with pytest.raises(sqlite3.Error):
        world.paper.pause(run, True)
    waiting = [(o.run_id, o.status, o.remaining) for o in world.paper.session.broker.open]
    assert waiting == [(None, "open", 1), (run.id, "open", 1)] and run.status() == ("running", "") and world.told == []
    disk.room = math.inf
    assert world.paper.cancel(mine["id"])["note"] == "직접 취소했어요."
    world.paper.pause(run, True)
    assert world.paper.session.broker.open == [] and run.status()[0] == "paused"
    assert [(o["status"], o["note"]) for o in world.paper.orders(10)] == [
        ("partial", "9/10주만 체결. 새로 사지 않기로 해서 거뒀어요."), ("cancelled", "직접 취소했어요.")]


def test_withdrawing_never_saves_an_order_without_its_money():
    """체결을 아직 저장하지 못한 주문을 거두면서 주문만 적으면, 바로 뒤에 꺼졌을 때 산 주식이 계좌에 없다."""
    world, disk = on_a_disk("10:06:00")
    order = world.paper.order("buy", HANMI, 10, 81_000)
    disk.room = 0
    assert tries(world, 70) > 0  # 10:07:08 에 2주를 샀다
    disk.room = math.inf
    world.paper.cancel(order["id"])
    after_crash = World(morning(), "10:08:00", saved=world.saved).paper
    assert after_crash.orders(10)[0]["filled"] == after_crash.account()["positions"][0]["quantity"] == 2


def in_the_books(saved: Saved) -> tuple[int, int]:
    """저장된 주문을 모두 더해서 구한 (현금, 가진 주식 수)."""
    cash, shares = 10_000_000, 0
    for order in World(morning(), "10:02:00", saved=saved).paper.orders(1_000):
        sign = 1 if order["side"] == "buy" else -1
        cash -= sign * sum(f["price"] * f["quantity"] for f in order["fills"]) + order["fee"] + order["tax"]
        shares += sign * order["filled"]
    return cash, shares


@pytest.mark.parametrize("seed", range(20))
def test_money_and_orders_agree_whenever_the_server_dies(seed):
    """아무 일이나 시키고 아무 때나 저장이 실패한다. 그래도 저장된 돈과 저장된 주문은 언제나 맞아서, 언제 꺼져도 된다."""
    dice, (world, disk) = random.Random(seed), on_a_disk("10:06:30")
    paper = world.paper
    for _ in range(60):
        disk.room = dice.choice([math.inf, math.inf, 0, 0, 1])
        try:
            match dice.choice(["tick", "tick", "tick", "order", "order", "condition", "condition", "change",
                               "change", "cancel", "start", "stop", "pause", "reset"]):
                case "tick":
                    world.now += dice.choice([1, 3, 10])
                    paper.tick()
                case "order":
                    paper.order(dice.choice(["buy", "buy", "sell"]), HANMI, dice.randint(1, 9), None)
                case "condition":
                    trigger = Trigger(dice.choice([80_900, 81_000, 81_500]), dice.choice(["above", "below"]))
                    paper.order(dice.choice(["buy", "buy", "sell"]), HANMI, dice.randint(1, 9), None, trigger)
                case "change" if waiting := paper.session.broker.unfinished:
                    order = dice.choice(waiting)
                    trigger = order.trigger if order.armed else None
                    paper.change(order.id, dice.randint(1, 12), dice.choice([None, 80_900, 81_500]), trigger)
                case "cancel" if waiting := paper.session.broker.unfinished:
                    paper.cancel(dice.choice(waiting).id)
                case "start":
                    paper.start(1, "시험", BUYER)
                case "stop" if paper.runs:
                    paper.stop(*paper.runs.values())
                case "pause" if paper.runs:
                    paper.pause(*paper.runs.values(), True)
                case "reset":
                    paper.reset()
        except (sqlite3.Error, Refused, Mismatched):
            pass
        copy = Saved(":memory:")
        disk._db.backup(copy._db)
        if stored := copy.get("paper"):
            held = sum(h["quantity"] for h in stored["account"]["holdings"])
            assert in_the_books(copy) == (stored["account"]["cash"], held)


def test_a_run_can_be_stopped_even_when_that_cannot_be_saved():
    """멈추지 못하게 하는 것보다 나쁜 일은 없다. 저장은 할 수 있게 되면 한다."""
    world, disk = on_a_disk("10:06:00")
    run = world.paper.start(1, "시험", BUYER)
    world.until("10:07:10")
    disk.room = 0
    world.paper.stop(run)
    assert world.paper.running(1) is None and world.paper.session.broker.open == []
    assert world.paper.find(run.id) is run and run.status()[0] == "stopped"
    assert world.shelf.get(run.id)["status"] == "running"
    disk.room = math.inf
    assert tries(world, 1) == 0
    assert world.shelf.get(run.id)["status"] == "stopped" and world.paper.find(run.id) is None
    assert world.paper.orders(1)[0]["note"] == "9/10주만 체결. 전략이 꺼져서 거뒀어요."


def test_an_account_that_could_not_be_saved_is_not_reset():
    world, disk = on_a_disk("10:06:00")
    world.paper.order("buy", HANMI, 1, 81_000)
    world.until("10:07:10")
    world.paper.order("buy", HANMI, 1, 70_000)
    before, disk.room = (world.paper.account(), world.paper.orders(10)), 0
    world.told.clear()
    with pytest.raises(sqlite3.Error):
        world.paper.reset()
    assert (world.paper.account(), world.paper.orders(10)) == before and world.told == []
    assert [o.status for o in world.paper.session.broker.open] == ["open"]
    disk.room = 1  # 거둔 주문과 새 계좌를 한 번에 적는다. 하나만 적힌 채로 남을 수 없다
    assert world.paper.reset()["positions"] == [] and world.paper.orders(10) == []
    assert world.told == [("info", "한미반도체 1주 매수 주문: 계좌를 새로 시작해서 거뒀어요.")]
    assert World(morning(), "10:08:00", saved=world.saved).paper.account() == world.paper.account()


def test_a_lower_limit_works_at_once_even_when_the_account_cannot_be_saved():
    world, disk = on_a_disk("10:06:00")
    world.paper.order("buy", HANMI, 1, 81_000)
    world.until("10:07:10")
    world.paper.order("buy", HANMI, 1, 70_000)
    world.law.change({"daily_loss_limit": 1_000}, DAY)
    world.paper.session.account.of(None).flow -= 1_000  # 이미 1,000원을 잃었다
    disk.room = 0
    world.paper.limits_changed()  # 한도는 저장됐으므로 실패했다고 답하면 거짓말이다
    assert world.paper.session.account.halted and world.paper.session.broker.open == []
    disk.room = math.inf
    assert tries(world, 1) == 0 and world.saved.get("paper")["account"]["halted"]


@pytest.mark.parametrize("error, ours", [(sqlite3.OperationalError("database or disk is full"), False),
                                         (OperationalError("connection refused"), False), (KeyError("고장"), True)])
def test_a_failure_that_goes_on_is_logged_once(error, ours, caplog):
    """DB 가 꺼졌거나 디스크가 가득 찬 것은 까닭 한 줄이면 된다. 우리 코드의 잘못일 수 있을 때만 어디서 났는지까지 적는다."""
    tried = []

    def fail():
        tried.append(1)
        raise error

    ticker = Ticker("시험", 0.001, fail)
    ticker.start()
    while len(tried) < 5:
        time.sleep(0.001)
    ticker.stop()
    ticker.join()
    [line] = caplog.records
    assert str(error) in line.getMessage() and bool(line.exc_info) == ours


# ---- 껐다 켜기 ----------------------------------------------------------------


def test_restart_keeps_the_account_and_stops_the_runs():
    first = World(morning(), "10:06:00")
    run = first.paper.start(1, "하이닉스 따라 사기", BUYER)
    first.until("10:07:05")  # 7주를 샀고 3주는 아직 걸려 있다
    assert first.paper.orders(10)[0]["status"] == "open"
    before = first.paper.account()

    second = World(morning(), "10:15:00", saved=first.saved)
    stopped = second.shelf.get(run.id)
    [cut] = stopped["orders"]
    assert (stopped["status"], cut["status"], cut["note"]) == ("stopped", "partial", "서버가 꺼졌다 켜져서 남은 수량을 거뒀어요.")
    assert stopped["status_note"] == ("서버가 꺼졌다 켜져서 전략도 꺼졌어요. 산 종목 1개는 계좌에 남아 있고, 이제 익절·손절을 지키지 않아요. "
                                      "이어서 하려면 다시 켜 주세요.")
    assert second.told == [("warn", stopped["status_note"])]
    after = second.paper.account()
    assert (after["cash"], after["positions"][0]["quantity"], after["day_buy"]) == (before["cash"], 7, 567_000)
    assert after["positions"][0]["run_name"] == "하이닉스 따라 사기"
    [order] = second.paper.orders(10)
    assert (order["status"], order["filled"], order["note"]) == ("partial", 7, "서버가 꺼졌다 켜져서 남은 수량을 거뒀어요.")
    # 멈춰 있는 동안에는 익절하지 않는다
    second.until("10:22:00", step=5)
    assert second.paper.account()["positions"][0]["quantity"] == 7


def test_orders_made_after_a_reset_and_a_restart_are_listed():
    """번호를 저장된 주문의 다음부터 다시 세면, 새로 시작한 계좌의 주문이 지난 계좌의 것으로 숨는다."""
    first = World(morning(), "10:06:00")
    for _ in range(3):
        first.paper.reset()
    second = World(morning(), "10:07:00", saved=first.saved)
    order = second.paper.order("buy", HANMI, 1, 70_000)
    assert [o["id"] for o in second.paper.orders(10)] == [order["id"]]


def test_restarted_strategy_takes_over_its_stocks_and_its_used_limits():
    first = World(morning(), "10:06:00")
    program = replace(BUYER, guards=Guards(daily_buy_limit=1_000_000))
    first.paper.start(1, "시험", program)
    first.until("10:08:00")
    second = World(morning(), "10:15:00", saved=first.saved)
    greedy = replace(program, act=lambda t, bars, ctx: [buy(HYNIX, 200_000, 3)] if t == at("10:16") else [],
                     symbols=(HANMI, HYNIX, SAMSUNG), trade_symbols=(HANMI, HYNIX))
    run = second.paper.start(1, "시험", greedy)
    assert second.paper.account()["positions"][0]["run_id"] == run.id
    second.until("10:22:00", step=5)
    refused, sold = run.trader.orders
    assert refused.status == "rejected" and "전략에 적은 한도 1,000,000원" in refused.note  # 앞서 산 729,800원이 이어진다
    assert (sold.origin, sold.status) == ("take_profit", "filled")
    assert [t.no for t in run.trader.trades] == [1]
    other = second.paper.start(2, "다른 전략", BUYER)
    assert other.id != run.id and second.paper.session.account.bought_today(other.id) == 0


# ---- 켜고 끄기, 계좌 다루기 ---------------------------------------------------------


def test_a_strategy_is_on_once_and_the_account_is_reset_only_when_all_are_off():
    world = World(morning(), "10:06:00")
    run = world.paper.start(1, "시험", BUYER)
    with pytest.raises(Refused, match="이미 켜져 있는"):
        world.paper.start(1, "시험", BUYER)
    world.until("10:08:00")
    with pytest.raises(Refused, match="전략을 먼저 꺼"):
        world.paper.reset()
    world.paper.stop(run)
    world.paper.stop(run)  # 단추를 두 번 눌러도 괜찮다
    assert run.status() == ("stopped", "전략을 껐어요. 산 종목 1개는 계좌에 남아 있고, 이제 익절·손절을 지키지 않아요.")
    assert world.paper.orders(10) and world.shelf.get(run.id)["status"] == "stopped"
    fresh = world.paper.reset()
    assert fresh["cash"] == fresh["equity"] == 10_000_000 and fresh["positions"] == world.paper.orders(10) == []
    assert World(morning(), "10:09:00", saved=world.saved).paper.account() == fresh
    assert world.paper.order("buy", HANMI, 1, 80_900)["id"] > 1  # 지난 주문의 번호를 다시 쓰지 않는다


def test_switching_on_again_hands_the_shares_to_the_new_code():
    """산 종목과 오늘 쓴 한도는 새 실행이 이어받고, 나가 있던 주문은 거둔다. 꺼진 쪽은 남겨 둔 종목이 없다고 적는다."""
    world = World(morning(), "10:06:00")
    old = world.paper.start(1, "시험", BUYER)
    world.until("10:07:05")  # 7주를 샀고 3주는 아직 걸려 있다
    new = world.paper.start(1, "시험", replace(BUYER, act=lambda t, bars, ctx: []), again=True)
    assert world.paper.running(1) is new and list(world.paper.runs) == [new.id]
    kept = world.shelf.get(old.id)
    assert old.status() == (kept["status"], kept["status_note"]) == ("stopped", "고친 코드로 다시 켰어요.")
    [order] = world.paper.orders(10)
    assert (order["status"], order["note"]) == ("partial", "7/10주만 체결. 전략이 꺼져서 거뒀어요.")
    [position] = world.paper.account()["positions"]
    assert (position["run_id"], position["quantity"]) == (new.id, 7)
    assert world.paper.session.account.bought_today(new.id) == 567_000
    world.until("10:22:00", step=5)
    assert [(t.exit, t.sold) for t in new.trader.trades] == [("take_profit", 7)] and old.trader.trades == []


def test_the_lights_of_the_new_code_know_the_shares_it_took_over():
    """다시 켜면 오늘의 봉을 처음부터 넣는다. 신호등은 마지막 봉의 것이라 거기서는 가진 주식을 알아야 하고, 앞의 봉은 사기 전의 일이다."""
    world, seen = World(morning(), "10:06:00"), []

    def look(t, bars, ctx):
        held = ctx.position(HANMI)
        seen.append((t, held.quantity if held else 0))
        return []

    world.paper.start(1, "시험", BUYER)
    world.until("10:13:05")
    world.paper.start(1, "시험", replace(BUYER, act=look), again=True)
    assert seen[-1] == (at("10:13"), 9) and all(quantity == 0 for _, quantity in seen[:-1]) and len(seen) > 1
    seen.clear()
    world.paper.start(1, "시험", replace(BUYER, act=look, exits=()), again=True)  # 익절과 손절이 없는 코드는 이어받지 않는다
    assert seen[-1] == (at("10:13"), 0)


@pytest.mark.parametrize("room", [0, 1])  # 번호를 받을 때, 처음 모습을 적을 때
def test_a_strategy_that_cannot_be_switched_on_again_stays_on(room):
    world, disk = on_a_disk("10:06:00")
    run = world.paper.start(1, "시험", BUYER)
    world.until("10:07:05")
    disk.room = room
    with pytest.raises(sqlite3.Error):
        world.paper.start(1, "시험", BUYER, again=True)
    disk.room = math.inf
    assert list(world.paper.runs.values()) == [run]
    world.until("10:22:00")
    assert [(t.exit, t.sold) for t in run.trader.trades] == [("take_profit", 9)]  # 걸려 있던 3주 가운데 2주도 마저 샀다


def test_pause_stops_buying_but_keeps_the_exits():
    world = World(morning(), "10:06:00")
    always = replace(BUYER, act=lambda t, bars, ctx: [buy(HANMI, bars[HANMI].close, 2)] if HANMI in bars else [])
    run = world.paper.start(1, "시험", always)
    world.until("10:07:10")
    world.paper.pause(run, True)
    world.until("10:27:00")
    assert run.status()[0] == "paused"
    assert [(o.side, o.origin) for o in run.trader.orders] == [("buy", "strategy"), ("sell", "take_profit")]


def test_manual_orders_can_be_cancelled_until_they_end():
    world = World(morning(), "10:08:00")
    world.paper.tick()
    order = world.paper.order("buy", HANMI, 5, 79_000)
    assert (order["status"], order["origin"], order["run_id"]) == ("open", "manual", None)
    world.until("10:08:10")
    cancelled = world.paper.cancel(order["id"])
    assert (cancelled["status"], cancelled["note"]) == ("cancelled", "직접 취소했어요.")
    assert world.paper.orders(10) == [cancelled | {"run_name": "직접 주문"}]
    with pytest.raises(Refused, match="이미 끝난 주문"):
        world.paper.cancel(order["id"])
    assert world.paper.cancel(999) is None


def test_tightening_the_constitution_applies_to_the_very_next_order():
    world = World(morning(), "10:08:00")
    world.paper.tick()
    assert world.paper.order("buy", HANMI, 5, 81_000)["status"] == "open"
    world.law.change({"max_order_amount": 300_000}, DAY)
    assert "한 건 한도 300,000원" in world.paper.order("buy", HANMI, 5, 81_000)["note"]


def test_a_run_tells_which_stocks_met_every_condition_at_the_last_bar():
    """신호등은 조건마다 켜지므로, 모두 켜져 있어도 한 종목에서 다 맞은 것이 아닐 수 있다. 시작하기 전의 봉은 세지 않는다."""
    m = morning()
    m.trade(HYNIX, "10:06:20", 200_000, 5)
    m.trade(HYNIX, "10:08:20", 200_000, 5)
    both = {at("10:06"): [HANMI], at("10:07"): [HYNIX, HANMI, HANMI], at("10:09"): []}
    act = lambda t, bars, ctx: [buy(s, 1_000, 1) for s in both.get(t, [])]  # noqa: E731
    world = World(m, "10:06:10")
    run = world.paper.start(1, "시험", replace(BUYER, act=act, symbols=(HYNIX, HANMI), trade_symbols=(HYNIX, HANMI)))
    assert run.out()["met"] == {"t": None, "names": []}
    world.until("10:07:10")
    assert run.out()["met"] == {"t": at("10:07"), "names": ["SK하이닉스", "한미반도체"]}
    world.until("10:09:10")
    assert run.out()["met"] == {"t": at("10:09"), "names": []}
    drawer = world.paper.start(2, "그리기만", Script(trade_symbols=()))
    world.until("10:13:10")
    assert drawer.out()["met"] is None  # 사지 않는 전략


# ---- 바뀐 것만 보내기 ------------------------------------------------------------


class Painter(ScriptVM):
    """선, 배경, 표시, 신호등을 모두 내는 VM."""

    def step(self, close_t, bars, ctx, active, trace=False) -> StepResult:
        result = super().step(close_t, bars, ctx, active, trace)
        minute = int(close_t) // 60
        price = next(iter(bars.values())).close
        result.drawings = [Drawing("선", HANMI, price)]
        if minute % 7 < 4:
            result.drawings.append(Drawing("배경", HANMI, True))
        if minute % 5 == 0:
            result.drawings.append(Drawing("표시", HANMI, True))
        result.watches = [WatchValue("w1", minute % 3 == 0, f"지금 {price}원", {HANMI: (minute % 2 == 0, "예")})]
        return result


PLOTS = tuple(PlotSpec(name, kind, name, "red", "price", "price", (HANMI,), 1)
              for name, kind in {"선": "plot", "배경": "highlight", "표시": "mark"}.items())
WATCHES = (WatchSpec("w1", "시험 조건", None, True, 3),)


def merge(state: dict, patch: dict) -> None:
    """화면이 하는 일: 목록에는 덧붙이고, 주문은 번호로 바꾸고, 나머지는 통째로 바꾼다."""
    for key in ("clock", "status", "status_note", "speed", "lights", "met", "account", "market_pct"):
        if key in patch:
            state[key] = patch[key]
    state["events"] += patch.get("events", [])
    state["trades"] += patch.get("trades", [])
    changed = {o["id"]: o for o in patch.get("orders", [])}
    state["orders"] = [changed.pop(o["id"], o) for o in state["orders"]] + list(changed.values())
    for kind in ("plots", "highlights", "marks"):
        for one in patch.get("drawings", {}).get(kind, []):
            shown = state["drawings"][kind]
            mine = next((d for d in shown if d["id"] == one["id"] and d["symbol"] == one["symbol"]), None)
            if mine is None:
                state["drawings"][kind].append(one)
            elif kind == "highlights":
                mine["ranges"] = [list(r) for r in (dict(mine["ranges"]) | dict(one["ranges"])).items()]
            else:
                field = "points" if kind == "plots" else "times"
                mine[field] += one[field]


def test_patches_add_up_to_the_whole_state():
    m = morning()
    for minute in range(2, 30):
        m.trade(HANMI, f"10:{minute:02}:40", 81_000 + minute * 10, 3)
    world = World(m, "10:03:00")
    world.lab._make_vm = Painter
    run = world.paper.start(1, "시험", replace(BUYER, plots=PLOTS, watches=WATCHES))
    world.until("10:06:20")  # 아무도 보지 않는 동안
    world.hub.channels.add(f"run:{run.id}")
    state = run.open(world.hub)
    world.hub.heard.clear()
    world.until("10:15:00")
    middle = run.open(world.hub)  # 다른 화면이 열려도 이미 보던 화면은 아무것도 놓치지 않는다
    world.until("10:28:00")
    bars: dict[int, tuple] = {}
    for _, patch in world.hub.heard:
        merge(state, patch)
        bars |= {b["bar"][0]: b["bar"] for b in patch.get("bars", []) if b["symbol"] == HANMI}
    whole = run.out()
    # 10:27 분은 10:28:02 에 확정된다
    assert [t for t, _ in whole["market"]] == list(range(int(at("09:01")), int(at("10:28")), 60))
    del state["market"], whole["market"]  # 화면이 market_pct 를 이어 붙인다
    assert state == whole and len(state["trades"]) == 1 and middle["clock"] == at("10:15:00")
    whole = world.paper.session.day.candles(HANMI, int(at("10:07")), us("10:28:00"))
    assert [bars[b[0]] for b in whole] == whole


def test_account_is_published_only_when_it_changes():
    world = World(morning(), "10:06:00")
    world.hub.channels.add("account")
    world.paper.start(1, "시험", BUYER)
    world.until("10:07:00")
    assert len(world.hub.heard) == 1
    world.until("10:12:00")
    cash = [a["cash"] for _, a in world.hub.heard]
    assert cash == [10_000_000, 10_000_000 - 567_000 - 85, 10_000_000 - 729_800 - 109]  # 7주를 산 뒤, 2주를 더 산 뒤


def test_screens_hear_which_strategies_are_on_only_when_that_changes():
    world = World(morning(), "10:06:00")
    world.hub.channels.add("runs")

    def heard() -> list[list[tuple[int, str, int]]]:
        news = [[(r["strategy_id"], r["status"], r["pnl"]) for r in rows] for _, rows in world.hub.heard]
        world.hub.heard.clear()
        return news

    run = world.paper.start(1, "시험", BUYER)
    assert heard() == [[(1, "running", 0)]]  # 다음 tick 을 기다리지 않는다
    world.until("10:07:00")
    assert heard() == []  # 시계만 움직였다
    world.paper.pause(run, True)
    world.paper.pause(run, False)
    assert heard() == [[(1, "paused", 0)], [(1, "running", 0)]]
    world.until("10:07:05")
    # 81,000원에 7주를 샀고 가격은 그대로다. 살 때 낸 수수료 85원과, 팔 때 낼 수수료 85원과 세금 1,134원만큼 손해다
    assert heard()[-1] == [(1, "running", -85 - 85 - 1_134)]
    world.paper.stop(run)
    assert heard() == [[]]
    world.hub.channels.clear()
    world.until("10:08:00")
    world.hub.channels.add("runs")
    world.until("10:08:02")
    assert heard() == [[]]  # 새로 듣기 시작한 화면에는 그대로여도 한 번 알린다


def test_runs_of_one_strategy_are_found_behind_many_others():
    world = World(morning(), "10:06:00")
    for strategy in (1, *[2] * 21, 1):
        world.paper.stop(world.paper.start(strategy, "시험", BUYER))
    ids = lambda **which: [r["id"] for r in world.shelf.recent(**which)]  # noqa: E731
    assert ids() == list(range(23, 3, -1)) and ids(strategy_id=2) == list(range(22, 2, -1))
    assert ids(strategy_id=1) == ids(strategy_id=1, mode="paper") == [23, 1]
    assert ids(strategy_id=1, mode="replay") == ids(mode="replay") == ids(strategy_id=3) == []


# ---- 재생 -------------------------------------------------------------------


@pytest.fixture
def stopwatch(monkeypatch) -> Callable[[float], None]:
    """재생이 보는 흐른 시간을 손으로 넘긴다."""
    clock = [1000.0]
    monkeypatch.setattr(replay.time, "monotonic", lambda: clock[0])

    def wait(seconds: float) -> None:
        clock[0] += seconds

    return wait


def replays_of(world: World) -> Replays:
    return Replays(world.lab, world.shelf, world.hub)


def test_replay_runs_at_the_chosen_speed_and_pauses(stopwatch):
    world = World(morning(), "20:00:00")
    replays = replays_of(world)
    run = replays.start(1, "시험", plan_of(BUYER, days=(DAY,)), int(at("10:05")), 60)
    assert (run.out()["clock"], run.out()["start"]) == (at("10:05"), "10:05")
    for _ in range(5):
        stopwatch(0.2)
        replays.tick()
    assert run.out()["clock"] == at("10:06")
    run.paused = True
    stopwatch(5)
    replays.tick()
    assert (run.out()["clock"], run.status()[0]) == (at("10:06"), "paused")
    run.paused, run.speed = False, 300
    stopwatch(0.2)
    replays.tick()
    assert run.out()["clock"] == at("10:07") and run.trader.orders == []  # 판단은 10:07:02
    stopwatch(3_600)  # 컴퓨터가 잠들었다 깨도 시계가 한꺼번에 뛰지 않는다
    replays.tick()
    assert run.out()["clock"] == at("10:12")


def test_seeking_back_and_forth_ends_with_the_same_record_as_a_backtest(stopwatch):
    world = World(morning(), "20:00:00")
    plan = plan_of(BUYER, days=(DAY,))
    session, trader = world.lab.open(plan)
    session.advance(plan.until)
    replays = replays_of(world)
    run = replays.start(1, "시험", plan, int(at("10:00")), 300)
    world.hub.channels.add(f"run:{run.id}")
    mine = replays.get(run.id)
    for clock, orders in [("10:21:01", ["partial", "filled"]), ("10:07:03", ["open"]), ("10:24", ["partial", "filled"]),
                          ("09:00", []), ("10:21:00", ["partial"]), ("10:07:02", ["open"])]:
        mine.seek(int(at(clock)), world.hub)
        assert world.hub.heard[-1][1]["reload"] is True and run.out()["clock"] == at(clock)
        assert [o["status"] for o in run.out()["orders"]] == orders
    while replays.get(run.id).active:
        stopwatch(1)
        replays.tick()
    assert (run.status()[0], run.trader.journal.digest) == ("finished", trader.journal.digest)
    assert world.shelf.get(run.id)["status"] == "finished"
    mine.seek(int(at("10:07:03")), world.hub)  # 끝난 뒤에도 되감아 볼 수 있다
    assert run.status()[0] == "running"
    mine.seek(int(at("23:00")), world.hub)  # 끝까지 한 번에 옮겨도 끝난 것으로 저장된다
    replays.tick()
    assert world.shelf.get(run.id)["status"] == "finished"


def test_a_broken_replay_stops_alone_and_says_so(stopwatch):
    def explode(t, bars, ctx):
        raise KeyError("시험용 고장")

    world = World(morning(), "20:00:00")
    replays = replays_of(world)
    broken = replays.start(1, "고장", plan_of(Script(explode), days=(DAY,)), int(at("10:06")), 60)
    fine = replays.start(2, "정상", plan_of(BUYER, days=(DAY,)), int(at("10:06")), 60)
    for _ in range(3):
        stopwatch(1)
        replays.tick()
    assert broken.status()[0] == "stopped" and "오류가 나서 멈췄어요" in broken.status()[1]
    assert world.shelf.get(broken.id)["status"] == "stopped"
    assert fine.status()[0] == "running" and fine.out()["clock"] == at("10:09")


def test_old_replays_stop_when_too_many_are_open(stopwatch):
    world = World(morning(), "20:00:00")
    replays = replays_of(world)
    made = [replays.start(1, "시험", plan_of(BUYER, days=(DAY,)), int(at("10:00")), 1) for _ in range(5)]
    assert [r.status()[0] for r in made] == ["stopped", "stopped", "running", "running", "running"]
    replays.tick()
    assert world.shelf.get(made[0].id)["status_note"] == "다른 재생을 시작해서 끝냈어요."


def test_replays_go_on_when_they_cannot_be_saved(stopwatch):
    world = World(morning(), "20:00:00")
    replays, disk = replays_of(world), Disk(world.saved)
    runs = [replays.start(n, "시험", plan_of(BUYER, days=(DAY,)), int(at("10:06")), 60) for n in (1, 2)]
    world.hub.channels |= {f"run:{run.id}" for run in runs}
    disk.room = 0
    for _ in range(3):
        stopwatch(1)
        with pytest.raises(sqlite3.Error):
            replays.tick()
    assert [run.out()["clock"] for run in runs] == [at("10:09")] * 2
    assert [p["clock"] for _, p in world.hub.heard] == [at(f"10:0{m}") for m in (7, 7, 8, 8, 9, 9)]
    with pytest.raises(sqlite3.Error):
        replays.start(3, "시험", plan_of(BUYER, days=(DAY,)), int(at("10:06")), 60)
    replays.stop(replays.get(runs[0].id))
    assert runs[0].status()[0] == "stopped" and world.shelf.get(runs[0].id)["status"] == "running"
    disk.room = math.inf
    stopwatch(0)
    replays.tick()
    assert [(r["id"], r["status"]) for r in world.shelf.recent()] == [(runs[1].id, "running"), (runs[0].id, "stopped")]
    assert [len(world.shelf.get(run.id)["orders"]) for run in runs] == [1, 1]


# ---- 알림 -------------------------------------------------------------------


def test_alerts_are_kept_pushed_and_marked_read():
    hub = Listener("alerts")
    alerts = Alerts(Saved(":memory:"), hub, "")
    alerts.add("good", "시험", "10주를 샀어요.", "/runs/3")
    alerts.add("warn", "시험", "막았어요.")
    newest, oldest = alerts.recent()
    assert (newest["text"], newest["read"], oldest["link"]) == ("막았어요.", False, "/runs/3")
    assert [d for _, d in hub.heard] == [oldest, newest]
    alerts.read_all()
    assert all(a["read"] for a in alerts.recent())
    alerts.close()


def test_an_alert_that_cannot_be_saved_is_still_shown():
    """알림은 주문을 처리하는 도중에 만든다. 여기서 실패하면 체결된 주문이 끝나지 않은 채로 남는다."""
    hub, saved = Listener("alerts"), Saved(":memory:")
    alerts = Alerts(saved, hub, "")
    alerts.add("info", "시험", "하나")
    Disk(saved).room = 0
    alerts.add("info", "시험", "둘")
    alerts.add("info", "시험", "셋")
    assert [a["text"] for _, a in hub.heard] == ["하나", "둘", "셋"] and len({a["id"] for _, a in hub.heard}) == 3
    assert [a["text"] for a in alerts.recent()] == ["하나"]
    alerts.close()


def test_slack_failure_is_logged_once_without_the_secret_address(monkeypatch, caplog):
    import httpx

    sent = []
    secret = "https://hooks.slack.example/services/SECRET"

    def post(url, **options):
        sent.append((url, options["json"]["text"]))
        return httpx.Response(404, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    alerts = Alerts(Saved(":memory:"), Listener(), secret)
    for _ in range(3):
        alerts.add("info", "시험", "샀어요.")
    alerts._slack.shutdown(wait=True)
    assert sent == [(secret, "*시험*\n샀어요.")] * 3 and len(alerts.recent()) == 3
    assert len(caplog.records) == 1 and "SECRET" not in caplog.text
