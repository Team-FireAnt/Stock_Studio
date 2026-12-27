"""조건주문과 정정(docs/engine.md 의 "체결" 7~9). 기대값은 손으로 만든 체결과 호가에서 따로 셈했다."""
from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import asdict

import pytest
from test_core import Disk
from test_engine_fills import ROOMY
from test_engine_paper import HOLDER, alive, held_at_80000
from test_engine_runs import SAMSUNG, World
from test_engine_tape import DAY, HANMI, HYNIX, NEXT, FlatIndex, HandMade, at, us

from app.contracts import Limits
from app.engine.account import Account
from app.engine.broker import Trigger
from app.engine.paper import Mismatched, Refused
from app.engine.session import Session
from app.engine.tape import Tape
from app.saved import Saved

UP, DOWN = "above", "below"


def market(prices: dict[str, int] | None = None, *, last: str = "10:40:00", days=(DAY,)) -> HandMade:
    """한미반도체가 80,000원에 거래되고, prices 의 시각마다 그 가격에 5주가 체결되는 시장. 체결은 0.05초 뒤에 도착한다.

    그때마다 0.2초 뒤에, 그 가격에 살 수 있고 한 호가 아래에 팔 수 있는 호가가 온다.
    """
    m = alive(HandMade({HANMI: 80_000, HYNIX: 200_000, SAMSUNG: 70_000}, days), last=last)
    for clock, price in ({"10:00:30": 80_000} | (prices or {})).items():
        m.trade(HANMI, clock, price, 5)
        m.book(HANMI, clock + ".2", [(price, 100)], [(price - 100, 100)])
    return m


def holding(prices: dict[str, int] | None = None, quantity: int = 10, **options) -> World:
    """10:01:00 에 한미반도체 10주를 80,000원에 들고 있는 계좌."""
    world = World(market(prices, **options), "10:00:50")
    world.paper.order("buy", HANMI, quantity, None)
    world.until("10:01:00")
    assert world.paper.account()["cash"] == 10_000_000 - quantity * 80_000 - quantity * 80_000 * 15 // 100_000
    world.told.clear()
    return world


def shown(world: World, order: dict) -> dict:
    """주문 목록에 있는 그 주문. 누가 냈는지(run_name)는 목록에만 있어서 뺀다."""
    found = next(o for o in world.paper.orders(500) if o["id"] == order["id"])
    return {key: value for key, value in found.items() if key != "run_name"}


def ends(world: World, order: dict) -> tuple:
    now = shown(world, order)
    return now["status"], now["filled"], now["note"]


# ---- 조건이 맞을 때 --------------------------------------------------------------


@pytest.mark.parametrize(("side", "when", "line", "limit", "prices", "touched", "sent_at", "fill"), [
    # 80,900원은 모자라고 81,000원에 닿는다. 그 순간의 매도 호가 81,000원에 산다
    ("buy", UP, 81_000, None, {"10:02:00": 80_900, "10:03:00": 81_000}, 81_800, "10:03:00", 81_000),
    ("buy", DOWN, 79_000, None, {"10:02:00": 79_100, "10:03:00": 79_000}, 79_700, "10:03:00", 79_000),
    ("sell", UP, 81_000, None, {"10:02:00": 80_900, "10:03:00": 81_000}, 80_200, "10:03:00", 80_900),
    ("sell", DOWN, 79_000, None, {"10:02:00": 79_100, "10:03:00": 79_000}, 78_300, "10:03:00", 78_900),
    # 건너뛰어 닿으면 닿은 가격에서 1%를 셈한다: 82,000 × 1.01 = 82,820
    ("buy", UP, 81_000, None, {"10:03:00": 82_000}, 82_800, "10:03:00", 82_000),
    # 지정가는 조건이 맞은 뒤에 그 가격으로 기다린다
    ("buy", DOWN, 79_000, 78_500, {"10:03:00": 79_000, "10:04:00": 78_400}, 78_500, "10:03:00", 78_500),
    ("sell", UP, 81_000, 81_500, {"10:03:00": 81_000, "10:04:00": 81_600}, 81_500, "10:03:00", 81_500),
    ("buy", UP, 81_000, 81_500, {"10:03:00": 81_000}, 81_500, "10:03:00", 81_000),
    ("sell", DOWN, 79_000, 78_500, {"10:03:00": 79_000}, 78_500, "10:03:00", 78_900),
])
def test_the_first_trade_that_touches_sends_the_order(side, when, line, limit, prices, touched, sent_at, fill):
    world = holding(prices)
    order = world.paper.order(side, HANMI, 2, limit, Trigger(line, when))
    assert (order["status"], order["limit_price"]) == ("open", limit)
    assert order["trigger"] == {"price": line, "when": when, "t": None}
    world.until("10:02:30")
    assert shown(world, order) == order
    broker, sent = world.paper.session.broker, []
    broker.submit = lambda o: (sent.append(o.limit), type(broker).submit(broker, o))
    before = world.paper.account()["cash"]
    world.until("10:05:00")
    done = shown(world, order)
    assert (done["id"], done["status"], done["limit_price"], sent) == (order["id"], "filled", limit, [touched])
    assert done["trigger"] == {"price": line, "when": when, "t": at(sent_at)} and done["signal_price"] is None
    assert [f["price"] for f in done["fills"]] == [fill]
    assert done["t"] == order["t"]  # 주문을 건 때는 그대로다
    amount = 2 * fill
    fee, tax = amount * 15 // 100_000, amount * 2 // 1_000 if side == "sell" else 0
    assert (done["fee"], done["tax"]) == (fee, tax)
    assert world.paper.account()["cash"] == before + (amount - fee - tax if side == "sell" else -amount - fee)
    price = next(p for clock, p in prices.items() if clock == sent_at)
    moved, what = ("올라서" if when == UP else "내려서"), ("매수" if side == "buy" else "매도")
    assert world.told[0] == ("info", f"한미반도체가 {price:,}원까지 {moved} 2주 {what} 주문을 냈어요.")


def test_an_order_reaches_the_market_three_tenths_after_its_condition_was_met():
    world = holding({"10:03:00": 81_000})
    order = world.paper.order("buy", HANMI, 1, None, Trigger(81_000, UP))
    world.until("10:03:00", step=0.5)
    world.now = at("10:03:00.2") + 2
    m = world.lab._store
    m.trade(SAMSUNG, "10:03:00.14", 70_000)
    world.paper.tick()
    [sent] = world.paper.session.broker.open
    assert (sent.id, sent.trigger.t, sent.arrives, sent.signal_price) == (
        order["id"], us("10:03:00.05"), us("10:03:00.35"), 81_000)
    assert world.paper.session.broker.armed == []


@pytest.mark.parametrize(("line", "when"), [(79_000, UP), (80_000, UP), (81_000, DOWN), (80_000, DOWN)])
def test_a_condition_that_is_already_true_goes_out_at_once(line, when):
    world = holding()
    asked = world.now
    order = world.paper.order("buy", HANMI, 1, None, Trigger(line, when))
    world.until("10:01:10")  # 새 체결이 없어도, 몇 초 늦은 엔진의 시계가 주문한 순간에 닿으면 나간다
    now = shown(world, order)
    assert now["trigger"]["t"] == asked == at("10:01:02") and now["limit_price"] is None
    assert ends(world, order) == ("filled", 1, f"80,000원까지 {'올라서' if when == UP else '내려서'} 낸 주문")


def just_before(*prices: tuple[str, int]) -> World:
    """10:01:10 에 주문하려는 계좌. 엔진의 시계는 아직 10:01:05 다. prices 는 그사이와 그 뒤에 한미반도체가 체결된 가격이다."""
    world = World(market(dict(prices)), "10:01:08")
    assert (world.now, world.paper.session.clock) == (at("10:01:10"), us("10:01:05.05"))
    return world


@pytest.mark.parametrize(("line", "when", "spike"), [(80_500, UP, 80_500), (79_500, DOWN, 79_400)])
def test_a_price_that_came_and_went_before_the_order_does_not_count(line, when, spike):
    """엔진의 시계는 지금보다 몇 초 늦다. 그 몇 초 사이에 닿았다가 돌아온 가격은 주문하기 전의 일이다."""
    world = just_before(("10:01:07", spike), ("10:01:09", 80_000), ("10:03:00", line))
    order = world.paper.order("buy", HANMI, 1, None, Trigger(line, when))
    changed = world.paper.order("buy", HANMI, 1, None, Trigger(90_000, UP))
    world.paper.change(changed["id"], 1, None, Trigger(line, when))
    world.until("10:02:50")
    assert [shown(world, o)["trigger"]["t"] for o in (order, changed)] == [None, None]
    world.until("10:03:10")
    assert [shown(world, o)["trigger"]["t"] for o in (order, changed)] == [at("10:03:00")] * 2


def test_whether_it_is_already_true_is_judged_at_the_moment_of_the_order():
    """엔진의 시계로는 80,000원이지만 주문한 순간에는 80,600원이다."""
    world = just_before(("10:01:09", 80_600))
    reached = world.paper.order("buy", HANMI, 1, None, Trigger(80_500, UP))
    left = world.paper.order("buy", HANMI, 1, None, Trigger(80_000, DOWN))
    world.until("10:01:20")
    assert shown(world, reached)["trigger"]["t"] == at("10:01:10")
    assert shown(world, reached)["note"] == "80,600원까지 올라서 낸 주문"
    assert shown(world, left)["trigger"]["t"] is None


def test_a_change_that_keeps_the_condition_keeps_watching():
    """조건은 그대로 두고 수량만 고쳤다. 고치기 3초 전에 닿은 가격을 놓치면 걸어 둔 손절이 나가지 않는다."""
    world = World(market({"10:01:07": 79_400, "10:01:09": 80_000}), "10:01:00")
    order = world.paper.order("buy", HANMI, 1, None, Trigger(79_500, DOWN))
    world.until("10:01:08")
    assert world.paper.session.clock < us("10:01:07") < us("10:01:10") == world.now * 1_000_000
    world.paper.change(order["id"], 2, None, Trigger(79_500, DOWN))
    world.until("10:01:20")
    assert shown(world, order)["trigger"]["t"] == at("10:01:07") and shown(world, order)["quantity"] == 2


def test_a_price_from_before_the_order_does_not_count():
    world = holding({"10:02:00": 82_000, "10:02:30": 80_000, "10:06:00": 81_000})
    world.until("10:03:00")
    order = world.paper.order("buy", HANMI, 1, None, Trigger(81_000, UP))
    world.until("10:05:50")
    assert shown(world, order)["trigger"]["t"] is None
    world.until("10:06:10")
    assert shown(world, order)["trigger"]["t"] == at("10:06:00")


def test_how_often_the_clock_moves_changes_nothing():
    prices = {f"10:{m:02}:{s:02}": 80_000 + 100 * ((m * 7 + s) % 23 - 11) for m in range(2, 12) for s in (3, 21, 47)}
    seen = []
    start, end = us("10:01"), us("10:12")
    for steps in ([end], range(start, end, 400_000), range(start, end, 7_300_000)):
        m = market(prices)
        session = Session(Tape(m, FlatIndex()), Account.new(10_000_000), m.universe, lambda _d: ROOMY, iter((DAY,)))
        session.advance(us("10:00:50"))
        orders = [session.manual("buy", HANMI, 9, None)]
        session.advance(us("10:01"))
        for line, when, side, limit in (
                (80_900, UP, "buy", None), (79_200, DOWN, "buy", 79_100), (81_000, UP, "sell", 81_000),
                (79_000, DOWN, "sell", None), (79_000, DOWN, "sell", None)):
            orders.append(session.manual(side, HANMI, 4, limit, Trigger(line, when)))
        for t in steps:
            session.advance(t)
        session.advance(us("10:12"))
        seen.append((session.account.cash, [(o.id, o.status, o.filled, o.limit, o.trigger, o.fills)
                                            for o in sorted(session.touched.values(), key=lambda o: o.id)]))
    assert seen[0] == seen[1] == seen[2]
    assert sum(trigger.t is not None for *_, trigger, _ in seen[0][1] if trigger) == 5


# ---- 기다리는 동안 ---------------------------------------------------------------


def test_waiting_for_a_condition_holds_back_neither_money_nor_shares():
    world = holding()
    broker, account = world.paper.session.broker, world.paper.account()
    for line, when in ((85_000, UP), (75_000, DOWN)):  # 같은 10주에 익절과 손절을 함께 건다
        assert world.paper.order("sell", HANMI, 10, None, Trigger(line, when))["status"] == "open"
    for _ in range(5):  # 모두 합하면 하루 한도 5,000,000원도, 한 종목 30%도 넘는다
        assert world.paper.order("buy", HANMI, 20, None, Trigger(90_000, UP))["status"] == "open"
    assert (broker.reserved(), broker.buying(), broker.selling(None, HANMI)) == (0, 0, 0)
    assert world.paper.account() == account
    assert world.paper.order("sell", HANMI, 10, 90_000)["status"] == "open"  # 보통 주문을 막지 않는다
    assert world.paper.order("buy", HANMI, 5, 70_000)["status"] == "open"


def test_when_everything_is_sold_the_other_condition_is_withdrawn():
    world = holding({"10:03:00": 85_000, "10:06:00": 75_000})
    profit = world.paper.order("sell", HANMI, 10, None, Trigger(85_000, UP))
    loss = world.paper.order("sell", HANMI, 10, None, Trigger(75_000, DOWN))
    again = world.paper.order("buy", HANMI, 1, None, Trigger(75_000, DOWN))  # 사는 조건은 남는다
    world.until("10:04:00")
    assert ends(world, profit)[:2] == ("filled", 10)
    assert ends(world, loss) == ("cancelled", 0, "팔 주식이 남아 있지 않아 거뒀어요.")
    assert world.told[-1] == ("warn", "한미반도체 10주 매도 조건주문: 팔 주식이 남아 있지 않아 거뒀어요.")
    world.until("10:07:00")
    assert ends(world, again)[:2] == ("filled", 1) and shown(world, loss)["trigger"]["t"] is None


def test_the_second_of_two_orders_for_the_same_shares_is_refused_when_it_is_due():
    world = holding({"10:03:00": 85_000})
    first = world.paper.order("sell", HANMI, 10, 90_000, Trigger(85_000, UP))
    second = world.paper.order("sell", HANMI, 10, None, Trigger(85_000, UP))
    world.until("10:04:00")
    assert shown(world, first)["status"] == "open" and shown(world, first)["trigger"]["t"] == at("10:03:00")
    assert ends(world, second) == ("rejected", 0, "지금 팔 수 있는 수량은 0주예요.")
    assert world.told == [
        ("info", "한미반도체가 85,000원까지 올라서 10주 매도 주문을 냈어요."),
        ("warn", "한미반도체가 85,000원까지 올라서 조건이 맞았지만 10주 매도 주문을 내지 못했어요. 지금 팔 수 있는 수량은 0주예요.")]


def test_a_stop_loss_at_the_same_instant_goes_first():
    """같은 체결이 전략의 손절과 내 조건을 함께 건드린다. 주식은 한 번만 팔린다."""
    world = World(held_at_80000(prices={"10:05:00": 78_800}), "10:00:50")
    run = world.paper.start(1, "시험", HOLDER)
    world.until("10:02:00")
    mine = world.paper.order("sell", HANMI, 10, None, Trigger(78_800, DOWN))
    world.until("10:05:10")
    stop = run.trader.orders[1]
    assert (stop.origin, stop.t, stop.filled) == ("stop_loss", us("10:05:00.05"), 10)
    assert ends(world, mine) == ("rejected", 0, "지금 팔 수 있는 수량은 0주예요.")
    assert shown(world, mine)["trigger"]["t"] == stop.t // 1_000_000
    assert world.paper.account()["positions"] == []


def test_the_gate_is_asked_when_it_is_placed():
    world = holding()

    def said(side, quantity, limit, line, when=UP) -> str:
        order = world.paper.order(side, HANMI, quantity, limit, Trigger(line, when))
        assert (order["status"], order["trigger"]["t"]) == ("rejected", None)
        return order["note"]

    band = "이 종목은 오늘 하한가 56,000원에서 상한가 104,000원 사이에서만 주문할 수 있어요."
    assert said("buy", 1, None, 104_100) == said("sell", 1, None, 55_900, DOWN) == band
    assert said("buy", 1, 104_100, 81_000) == band
    assert said("sell", 11, None, 85_000) == "지금 팔 수 있는 수량은 10주예요."
    # 시장가는 조건 가격보다 1% 불리한 데까지 셈한다: 90,000 × 1.01 = 90,900
    assert said("buy", 23, None, 90_000) == "주문 금액 2,090,700원이 거래 헌법의 한 건 한도 2,000,000원을 넘어요."
    assert world.paper.order("buy", HANMI, 22, None, Trigger(90_000, UP))["status"] == "open"
    assert "한 건 한도" in said("buy", 23, 90_000, 85_000)
    assert world.paper.session.broker.open == [] and world.told == []


def test_the_daily_limits_stay_known_right_after_the_first_order():
    """처음 지켜보는 종목은 전일 종가를 한 번 더 확인하면서 가격 제한폭도 새로 읽는다. 그 몇 초 동안에도 제한폭을 지킨다."""
    world = World(market(), "10:00:50")
    order = world.paper.order("buy", HANMI, 1, 70_000)
    world.paper.tick()
    assert world.paper.order("buy", HANMI, 1, 50_000)["status"] == "rejected"
    with pytest.raises(Refused, match="하한가 56,000원"):
        world.paper.change(order["id"], 1, 50_000, None)


def test_an_order_that_became_impossible_is_refused_when_its_condition_is_met():
    world = holding({"10:03:00": 81_000})
    order = world.paper.order("buy", HANMI, 20, None, Trigger(81_000, UP))
    world.law.change({"max_order_amount": 500_000}, DAY)
    world.until("10:04:00")
    note = "주문 금액 1,636,000원이 거래 헌법의 한 건 한도 500,000원을 넘어요."  # 81,000 × 1.01 = 81,810 → 81,800
    assert ends(world, order) == ("rejected", 0, note) and world.paper.account()["day_buy"] == 800_000
    assert world.told == [("warn", f"한미반도체가 81,000원까지 올라서 조건이 맞았지만 20주 매수 주문을 내지 못했어요. {note}")]


# ---- 조건이 맞지 않고 끝날 때 -------------------------------------------------------


def late_market(**options) -> HandMade:
    m = alive(market(last="10:01:00", **options), "15:17:00", "15:22:00")
    m.trade(HANMI, "15:17:30", 80_000, 5)
    return m


def test_the_condition_lasts_until_three_twenty():
    m = late_market(days=(DAY, NEXT))
    m.trade(HANMI, "15:20:00", 85_000, 5)  # 15:20:00.05 에 도착했다
    alive(m, "09:00:00", "09:05:00", day=NEXT)
    m.trade(HANMI, "09:01:00", 86_000, 5, day=NEXT)
    world = World(m, "15:18:00")
    order = world.paper.order("buy", HANMI, 1, None, Trigger(85_000, UP))
    world.until("15:21:00")
    assert ends(world, order) == ("cancelled", 0, "15:20까지 조건이 맞지 않아 거뒀어요.")
    assert shown(world, order)["limit_price"] is None
    assert world.told == [("warn", "한미반도체 1주 매수 조건주문: 15:20까지 조건이 맞지 않아 거뒀어요.")]
    world.until("09:00:00", day=NEXT, step=3_600)
    world.until("09:02:00", day=NEXT)
    assert ends(world, order)[0] == "cancelled" and world.paper.account()["positions"] == []


def test_a_condition_met_just_before_the_close_is_withdrawn_with_the_other_orders():
    m = late_market()
    m.trade(HANMI, "15:19:59.9", 85_000, 5)
    world = World(m, "15:18:00")
    order = world.paper.order("buy", HANMI, 1, None, Trigger(85_000, UP))
    world.until("15:21:00")
    now = shown(world, order)
    assert (now["status"], now["note"], now["trigger"]["t"]) == ("cancelled", "종가 동시호가가 시작돼 거뒀어요.", at("15:19:59"))


def test_restart_withdraws_waiting_conditions_and_says_so():
    first = holding({"10:06:00": 85_000})
    armed = [first.paper.order("sell", HANMI, 10, None, t) for t in (Trigger(85_000, UP), Trigger(75_000, DOWN))]
    plain = first.paper.order("buy", HANMI, 1, 70_000)
    account = first.paper.account()
    second = World(first.lab._store, "10:05:00", saved=first.saved)
    assert [ends(second, o) for o in armed] == [("cancelled", 0, "서버가 꺼졌다 켜져서 거뒀어요.")] * 2
    assert ends(second, plain) == ("cancelled", 0, "서버가 꺼졌다 켜져서 남은 수량을 거뒀어요.")
    assert second.told == [("warn", "서버가 꺼졌다 켜져서 기다리던 조건주문 2건을 거뒀어요. 필요하면 다시 걸어 주세요.")]
    second.until("10:06:30")
    now = second.paper.account()
    assert (now["positions"][0]["quantity"], now["cash"]) == (10, account["cash"])
    assert World(first.lab._store, "10:08:00", saved=first.saved).told == []  # 한 번만 알린다


def test_a_condition_that_was_met_before_the_restart_ends_like_any_other_order():
    first = holding({"10:03:00": 81_000})
    order = first.paper.order("buy", HANMI, 1, 79_000, Trigger(81_000, UP))
    first.until("10:04:00")
    second = World(first.lab._store, "10:05:00", saved=first.saved)
    assert ends(second, order) == ("cancelled", 0, "서버가 꺼졌다 켜져서 남은 수량을 거뒀어요.") and second.told == []
    assert shown(second, order)["trigger"]["t"] == at("10:03:00")


def test_starting_the_account_over_withdraws_waiting_conditions():
    world = holding({"10:06:00": 85_000})
    order = world.paper.order("sell", HANMI, 10, None, Trigger(85_000, UP))
    world.paper.reset()
    assert world.told == [("info", "한미반도체 10주 매도 조건주문: 계좌를 새로 시작해서 거뒀어요.")]
    [kept] = world.saved.rows("SELECT body FROM paper_orders WHERE id = ?", (order["id"],))
    assert (json.loads(kept["body"])["status"], world.paper.orders(10)) == ("cancelled", [])
    world.until("10:07:00")
    assert world.paper.account()["cash"] == 10_000_000 and len(world.told) == 1


def test_a_loss_limit_withdraws_only_the_buys():
    world = holding({"10:03:00": 78_900, "10:06:00": 70_000})
    world.law.change({"daily_loss_limit": 10_000}, DAY)
    buys = [world.paper.order("buy", HANMI, 1, None, Trigger(70_000, DOWN)), world.paper.order("buy", HANMI, 1, 70_000)]
    sell = world.paper.order("sell", HANMI, 10, None, Trigger(70_000, DOWN))
    world.until("10:04:05")  # 10주 × 1,100원에 비용을 더해 손실 11,000원이 넘는다
    assert [ends(world, o) for o in buys] == [("cancelled", 0, "손실 한도에 닿아서 거뒀어요.")] * 2
    refused = world.paper.order("buy", HANMI, 1, None, Trigger(90_000, UP))
    assert refused["status"] == "rejected" and "한도 10,000원에 닿아서" in refused["note"]
    world.until("10:06:10")
    assert ends(world, sell)[:2] == ("filled", 10)


def test_a_waiting_condition_can_be_cancelled():
    world = holding({"10:03:00": 85_000})
    order = world.paper.order("sell", HANMI, 10, None, Trigger(85_000, UP))
    gone = world.paper.cancel(order["id"])
    assert (gone["status"], gone["note"], gone["limit_price"]) == ("cancelled", "직접 취소했어요.", None)
    assert world.told == [("info", "한미반도체 10주 매도 조건주문: 직접 취소했어요.")]
    world.until("10:04:00")
    assert shown(world, order) == gone
    with pytest.raises(Refused, match="이미 끝난 주문이라 취소할 수 없어요"):
        world.paper.cancel(order["id"])


def test_prices_that_passed_while_the_server_stood_still_do_not_trigger():
    """컴퓨터가 30초 넘게 잠들었다. 그사이에 닿았다가 돌아온 가격에 낸 것처럼 꾸미지 않는다. 깬 뒤의 체결부터 본다."""
    world = holding({"10:02:00": 85_000, "10:02:20": 80_000, "10:03:30": 85_000})
    order = world.paper.order("sell", HANMI, 10, None, Trigger(85_000, UP))
    world.until("10:01:50")
    world.now = at("10:02:40") + 2
    world.paper.tick()
    world.until("10:03:20")
    assert shown(world, order)["trigger"]["t"] is None and world.told == []
    world.until("10:03:40")
    assert shown(world, order)["trigger"]["t"] == at("10:03:30")


def test_a_condition_already_true_when_the_computer_fell_asleep_waits_for_a_new_trade():
    world = holding({"10:03:30": 79_000, "10:04:00": 81_000})
    order = world.paper.order("sell", HANMI, 10, None, Trigger(79_500, UP))
    world.now = at("10:02:40") + 2
    world.paper.tick()
    world.until("10:03:50")
    assert shown(world, order)["trigger"]["t"] is None
    world.until("10:04:10")
    assert shown(world, order)["trigger"]["t"] == at("10:04:00")


def test_the_stock_of_a_waiting_condition_is_watched():
    world = World(market(), "10:00:50")
    order = world.paper.order("buy", HANMI, 1, None, Trigger(90_000, UP))
    assert world.paper.session.watched() == {HANMI}
    world.paper.cancel(order["id"])
    assert world.paper.session.watched() == set()


# ---- 정정 --------------------------------------------------------------------


def test_a_new_price_travels_to_the_market_again():
    """80,000원에 살 수 있는 시장. 79,000원에 기다리던 주문을 80,000원으로 고치면 0.3초 뒤 그 순간의 호가를 만난다."""
    world = holding({"10:02:00": 80_000, "10:03:00": 79_900})
    order = world.paper.order("buy", HANMI, 2, 79_000)
    world.until("10:02:10")
    changed = world.paper.change(order["id"], 3, 80_000, None)
    assert {k: v for k, v in changed.items() if order[k] != v} == {"limit_price": 80_000, "quantity": 3}
    [now] = world.paper.session.broker.open
    clock = world.paper.session.clock
    assert (now.arrived, now.arrives, world.paper.session.broker.reserved()) == (False, clock + 300_000, 240_000 + 36)
    world.until("10:02:15")
    done = shown(world, order)
    assert (done["status"], done["fills"]) == (
        "filled", [{"t": (clock + 300_000) // 1_000_000, "price": 80_000, "quantity": 3, "basis": "book"}])
    lowered = world.paper.order("buy", HANMI, 2, 79_500)
    world.until("10:02:20")
    world.paper.change(lowered["id"], 2, 79_000, None)
    world.until("10:03:10")  # 79,900원의 체결은 79,000원보다 비싸다
    assert shown(world, lowered)["status"] == "open" and shown(world, lowered)["limit_price"] == 79_000


def test_fewer_shares_at_the_same_price_keep_their_place():
    world = holding()
    order = world.paper.order("sell", HANMI, 8, 82_000)
    world.until("10:01:10")
    [before] = world.paper.session.broker.open
    world.paper.change(order["id"], 5, 82_000, None)
    [after] = world.paper.session.broker.open
    assert (after.quantity, after.arrived, after.arrives, after.seen) == (5, True, before.arrives, before.seen)
    world.paper.change(order["id"], 6, 82_000, None)  # 늘리면 다시 줄을 선다
    assert not world.paper.session.broker.open[0].arrived


def test_changing_nothing_does_nothing():
    world = holding()
    plain = world.paper.order("sell", HANMI, 5, 82_000)
    armed = world.paper.order("sell", HANMI, 5, None, Trigger(85_000, UP))
    world.until("10:01:10")
    before = list(world.paper.session.broker.unfinished)
    disk = Disk(world.saved)
    disk.room = 0  # 저장할 것도 없다
    assert world.paper.change(plain["id"], 5, 82_000, None) == shown(world, plain)
    assert world.paper.change(armed["id"], 5, None, Trigger(85_000, UP)) == shown(world, armed)
    assert all(a is b for a, b in zip(before, world.paper.session.broker.unfinished, strict=True))


def test_an_empty_price_turns_the_rest_into_a_market_order():
    m = market()
    m.book(HANMI, "10:02:00", [(80_100, 3), (81_000, 100)], [(80_000, 100)])
    world = World(m, "10:00:50")
    order = world.paper.order("buy", HANMI, 5, 70_000)
    world.until("10:02:05")
    changed = world.paper.change(order["id"], 5, None, None)
    assert changed["limit_price"] is None and world.paper.session.broker.open[0].limit == 80_800
    world.until("10:02:30")
    assert ends(world, order)[:2] == ("open", 3)
    world.until("10:02:40")  # 시장가 주문처럼 30초만 기다린다
    assert ends(world, order) == ("partial", 3, "3/5주만 체결. 30초 안에 체결되지 않아 취소했어요.")


def test_saving_a_market_order_as_it_is_shown_leaves_it_alone():
    """10주를 시장가로 사는데 3주만 체결됐다. 보이는 그대로 저장하면 남은 7주는 30초 뒤에 거둔다."""
    m = market()
    m.book(HANMI, "10:02:00", [(80_000, 3)], [(79_900, 100)])
    m.book(HANMI, "10:02:20", [(81_500, 100)], [(79_900, 100)])
    world = World(m, "10:02:01")
    order = world.paper.order("buy", HANMI, 10, None)
    world.until("10:02:10")
    now = shown(world, order)
    assert (now["status"], now["filled"], now["limit_price"]) == ("open", 3, None)
    assert world.paper.change(order["id"], now["quantity"], now["limit_price"], None) == now
    world.until("10:02:40")
    assert ends(world, order) == ("partial", 3, "3/10주만 체결. 30초 안에 체결되지 않아 취소했어요.")


def test_a_market_order_never_shows_a_price_the_user_did_not_choose():
    world = holding({"10:03:00": 81_000})
    limit, market_now = world.paper.order("sell", HANMI, 1, 85_000), world.paper.order("sell", HANMI, 1, None)
    waiting = [world.paper.order("sell", HANMI, 1, price, Trigger(81_000, UP)) for price in (None, 85_000)]
    assert [o["limit_price"] for o in (limit, market_now, *waiting)] == [85_000, None, None, 85_000]
    world.until("10:03:10")
    assert [shown(world, o)["limit_price"] for o in waiting] == [None, 85_000]
    assert world.paper.change(limit["id"], 1, None, None)["limit_price"] is None


def partly() -> tuple[World, dict]:
    """79,000원에 10주를 사려고 걸어 둔 주문이 4주 체결됐다."""
    m = market()
    m.trade(HANMI, "10:02:00", 78_900, 4)
    m.book(HANMI, "10:02:01", [(79_500, 100)], [(78_900, 100)])
    world = World(m, "10:00:50")
    order = world.paper.order("buy", HANMI, 10, 79_000)
    world.until("10:02:10")
    assert ends(world, order)[:2] == ("open", 4)
    return world, order


def test_a_partly_filled_order_can_only_shrink_to_more_than_its_fills():
    world, order = partly()
    before = shown(world, order)
    for quantity in (4, 3, 1):
        with pytest.raises(Refused, match="^이미 4주가 체결됐어요. 전체 수량은 5주부터 정할 수 있어요.$"):
            world.paper.change(order["id"], quantity, 79_000, None)
    assert shown(world, order) == before
    assert world.paper.change(order["id"], 5, 79_000, None)["quantity"] == 5
    assert world.paper.session.broker.reserved() == 79_000 + (5 * 79_000 * 15 // 100_000 - 4 * 79_000 * 15 // 100_000)


def test_money_of_a_partly_filled_order_is_counted_once():
    world, order = partly()
    assert world.paper.change(order["id"], 6, 79_500, None)["status"] == "open"
    world.until("10:02:20")
    done = shown(world, order)
    amount = 4 * 79_000 + 2 * 79_500
    assert (done["status"], done["filled"], done["avg_price"], done["fee"]) == (
        "filled", 6, round(amount / 6, 2), amount * 15 // 100_000)
    account = world.paper.account()
    assert (account["cash"], account["day_buy"]) == (10_000_000 - amount - amount * 15 // 100_000, amount)


def test_the_limit_of_one_order_counts_what_it_already_bought():
    """4주 316,000원을 산 뒤다. 한도 2,000,000원에서 남은 것은 1,684,000원이라 79,000원에 21주까지다."""
    world, order = partly()
    with pytest.raises(Refused, match="주문 금액 2,054,000원이 거래 헌법의 한 건 한도 2,000,000원을 넘어요"):
        world.paper.change(order["id"], 26, 79_000, None)
    assert world.paper.change(order["id"], 25, 79_000, None)["quantity"] == 25


def test_its_own_reservation_does_not_count_against_a_change():
    """한 종목 비중 30%는 처음 계좌에서 3,000,000원, 하루 한도는 5,000,000원이다."""
    world = World(market(), "10:00:50")
    first = world.paper.order("buy", HANMI, 24, 75_000)  # 1,800,000원
    second = world.paper.order("buy", HANMI, 15, 75_000)  # 1,125,000원
    assert world.paper.order("buy", HANMI, 2, 75_000)["status"] == "rejected"
    assert world.paper.change(first["id"], 25, 75_000, None)["quantity"] == 25  # 합쳐서 정확히 3,000,000원
    with pytest.raises(Refused, match="한도 30%를 넘어요"):
        world.paper.change(second["id"], 16, 75_000, None)
    assert shown(world, second)["quantity"] == 15


def test_the_money_it_held_back_can_be_used_for_the_change():
    """다른 주문이 2,800,000원과 수수료 420원을 묶었다. 남은 7,199,580원으로 95주까지 된다: 7,125,000 + 1,068원."""
    saved = Saved(":memory:")
    loose = {"daily_buy_limit": 99_000_000, "max_order_amount": 99_000_000, "max_weight_pct": 100.0}
    saved.put("constitution", {"now": asdict(Limits()) | loose, "next": {}, "from": None})
    world = World(market(), "10:00:50", saved=saved)
    world.paper.order("buy", HYNIX, 20, 140_000)
    order = world.paper.order("buy", HANMI, 90, 75_000)
    assert world.paper.change(order["id"], 95, 75_000, None)["quantity"] == 95
    assert world.paper.session.broker.reserved() == 2_800_420 + 7_126_068
    with pytest.raises(Refused, match="현금이 모자라요. 7,201,080원이 필요한데 7,199,580원 남았어요."):
        world.paper.change(order["id"], 96, 75_000, None)


def test_a_refused_change_leaves_the_order_as_it_was_and_it_still_fills():
    world = holding({"10:03:00": 78_900})
    order = world.paper.order("buy", HANMI, 2, 79_000)
    world.until("10:02:00")
    [before] = world.paper.session.broker.open
    kept = shown(world, order)
    for quantity, price, reason in ((26, 79_000, "한 건 한도"), (2, 110_000, "상한가")):
        with pytest.raises(Refused, match=reason):
            world.paper.change(order["id"], quantity, price, None)
    assert world.paper.session.broker.open[0] is before and shown(world, order) == kept and world.told == []
    world.until("10:03:10")
    assert (shown(world, order)["status"], shown(world, order)["avg_price"]) == ("filled", 79_000)


def test_a_sell_can_grow_only_to_the_shares_that_are_free():
    world = holding()
    first = world.paper.order("sell", HANMI, 6, 82_000)
    other = world.paper.order("sell", HANMI, 3, 83_000)
    with pytest.raises(Refused, match="지금 팔 수 있는 수량은 7주예요."):
        world.paper.change(first["id"], 8, 82_000, None)
    assert world.paper.change(first["id"], 7, 82_000, None)["quantity"] == 7
    assert world.paper.change(other["id"], 3, 84_000, None)["limit_price"] == 84_000


def test_only_open_orders_placed_by_hand_can_change():
    world = World(held_at_80000(), "10:00:50")
    m = world.lab._store
    m.book(HANMI, "10:01:02.1", [(80_300, 3)], [(79_900, 100)])
    run = world.paper.start(1, "시험", HOLDER)
    world.until("10:01:05")
    with pytest.raises(Refused, match="전략이 낸 주문은 고칠 수 없어요"):
        world.paper.change(run.trader.orders[0].id, 5, 80_000, None)
    order = world.paper.order("buy", HANMI, 1, 70_000)
    world.paper.cancel(order["id"])
    with pytest.raises(Refused, match="이미 끝난 주문이라 고칠 수 없어요."):
        world.paper.change(order["id"], 2, 70_000, None)
    assert world.paper.change(999, 2, 70_000, None) is None


def test_a_trigger_belongs_only_to_an_order_that_waits_for_one():
    world = holding({"10:03:00": 81_000})
    plain = world.paper.order("sell", HANMI, 1, 82_000)
    armed = world.paper.order("sell", HANMI, 1, 83_000, Trigger(81_000, UP))
    with pytest.raises(Mismatched, match="조건주문이 아니라서"):
        world.paper.change(plain["id"], 2, 82_000, Trigger(85_000, UP))
    with pytest.raises(Mismatched, match="조건 가격도 함께"):
        world.paper.change(armed["id"], 2, 83_000, None)
    world.until("10:03:10")
    with pytest.raises(Mismatched, match="이미 조건이 맞아서"):
        world.paper.change(armed["id"], 2, 83_000, Trigger(85_000, UP))
    assert world.paper.change(armed["id"], 2, 84_000, None)["trigger"]["t"] == at("10:03:00")


def test_a_waiting_condition_can_change_everything():
    world = holding({"10:03:00": 82_000, "10:04:00": 85_000})
    order = world.paper.order("sell", HANMI, 1, None, Trigger(82_000, UP))
    changed = world.paper.change(order["id"], 3, 84_500, Trigger(85_000, UP))
    assert (changed["quantity"], changed["limit_price"], changed["trigger"]) == (
        3, 84_500, {"price": 85_000, "when": UP, "t": None})
    with pytest.raises(Refused, match="10주예요"):
        world.paper.change(order["id"], 11, None, Trigger(85_000, UP))
    with pytest.raises(Refused, match="하한가 56,000원"):
        world.paper.change(order["id"], 1, None, Trigger(50_000, DOWN))
    world.until("10:03:30")
    assert shown(world, order) == changed
    world.until("10:04:10")
    assert (ends(world, order)[:2], shown(world, order)["avg_price"]) == (("filled", 3), 84_900)


def test_a_new_condition_that_is_already_true_goes_out_at_once():
    world = holding()
    order = world.paper.order("sell", HANMI, 1, None, Trigger(82_000, UP))
    world.until("10:01:30")
    asked = world.now
    world.paper.change(order["id"], 1, None, Trigger(80_000, UP))
    world.until("10:01:40")
    assert shown(world, order)["trigger"]["t"] == asked == at("10:01:32")


# ---- 저장하지 못할 때 -------------------------------------------------------------


def snapshot(world: World) -> tuple:
    broker = world.paper.session.broker
    waiting = [(id(o), repr(o)) for o in broker.unfinished]
    return world.paper.orders(100), world.paper.account(), waiting, broker.reserved()


def test_what_could_not_be_saved_did_not_happen():
    world = holding({"10:06:00": 78_000, "10:06:30": 85_000})
    plain = world.paper.order("buy", HANMI, 1, 79_000)
    armed = world.paper.order("sell", HANMI, 2, None, Trigger(85_000, UP))
    world.until("10:02:00")
    before, disk = snapshot(world), Disk(world.saved)
    disk.room = 0
    for job in (lambda: world.paper.order("buy", HANMI, 1, None, Trigger(79_000, DOWN)),
                lambda: world.paper.order("buy", HANMI, 1, None, Trigger(81_000, DOWN)),  # 이미 맞은 조건
                lambda: world.paper.change(plain["id"], 5, 80_000, None),
                lambda: world.paper.change(armed["id"], 5, 70_000, Trigger(80_000, UP)),
                lambda: world.paper.cancel(armed["id"]), world.paper.reset):
        with pytest.raises(sqlite3.Error):
            job()
        assert snapshot(world) == before and not world.paper.session.touched
    disk.room = math.inf
    world.told.clear()
    world.until("10:07:00")
    assert len(world.paper.orders(100)) == 3  # 하지 못했다고 답한 주문이 뒤늦게 나가지 않는다
    assert (ends(world, plain)[:2], shown(world, plain)["avg_price"]) == (("filled", 1), 79_000)
    assert ends(world, armed)[:2] == ("filled", 2)


@pytest.mark.parametrize("crashed", [False, True])
def test_a_trigger_that_cannot_be_saved_stops_the_clock_until_it_can(crashed):
    world = holding({"10:03:00": 81_000})
    order = world.paper.order("sell", HANMI, 10, None, Trigger(81_000, UP))
    world.until("10:02:59")
    disk = Disk(world.saved)
    disk.room = 0
    failed = 0
    for _ in range(20):
        world.now += 1
        try:
            world.paper.tick()
        except sqlite3.Error:
            failed += 1
    assert failed > 15 and shown(world, order)["trigger"]["t"] is None
    disk.room = math.inf
    if crashed:  # 마지막으로 저장한 모습, 곧 아직 조건을 기다리던 때로 돌아간다
        world = World(world.lab._store, "10:05:00", saved=world.saved)
        assert ends(world, order) == ("cancelled", 0, "서버가 꺼졌다 켜져서 거뒀어요.")
        assert world.paper.account()["positions"][0]["quantity"] == 10
    else:
        world.until("10:03:30")
        assert ends(world, order)[:2] == ("filled", 10) and shown(world, order)["trigger"]["t"] == at("10:03:00")
        assert world.paper.account()["positions"] == []


def test_orders_stored_before_there_were_conditions_have_none():
    first = holding()
    [row] = first.saved.rows("SELECT id, body FROM paper_orders")
    old = {k: v for k, v in json.loads(row["body"]).items() if k != "trigger"} | {"status": "open", "filled": 0}
    first.saved.run("UPDATE paper_orders SET status = 'open', body = ? WHERE id = ?", (json.dumps(old), row["id"]))
    second = World(first.lab._store, "10:05:00", saved=first.saved)
    [order] = second.paper.orders(10)
    assert (order["trigger"], order["status"]) == (None, "cancelled") and second.told == []


def test_waiting_orders_are_listed_however_many_came_after_them():
    world = holding()
    old = [world.paper.order("buy", HANMI, 1, 70_000), world.paper.order("sell", HANMI, 1, None, Trigger(90_000, UP))]
    for _ in range(4):
        assert world.paper.order("buy", HANMI, 999, 70_000)["status"] == "rejected"
    ids = [o["id"] for o in world.paper.orders(500)]
    assert [o["id"] for o in world.paper.orders(3)] == [*ids[:3], old[1]["id"], old[0]["id"]]
    assert [o["id"] for o in world.paper.orders(6)] == ids[:6]  # 최근 것에 이미 있으면 두 번 주지 않는다
    world.paper.cancel(old[1]["id"])
    assert [o["id"] for o in world.paper.orders(3)] == [*ids[:3], old[0]["id"]]
    world.paper.reset()
    assert world.paper.orders(3) == []


def test_a_database_that_is_silent_is_told_when_a_condition_waits():
    class Broken(HandMade):
        broken = False

        def trades(self, *args, **options):
            if self.broken:
                raise ConnectionError("시험용 끊김")
            return super().trades(*args, **options)

    world = holding()
    store = world.lab._store
    store.__class__ = Broken
    world.paper.order("sell", HANMI, 1, None, Trigger(85_000, UP))
    Broken.broken = True
    for _ in range(40):
        world.now += 1
        with pytest.raises(ConnectionError):
            world.paper.tick()
    assert [text for _, text in world.told] == ["시세 DB에 연결되지 않아서 사고파는 판단을 쉬고 있어요. 다시 연결되면 이어서 해요."]
