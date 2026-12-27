"""거래 헌법: 규칙 하나하나, 늘리는 것은 다음 거래일부터, 그리고 모든 주문이 같은 문을 지나는지."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from test_engine_fills import ENTRY, bought_at_81000, play, rule
from test_engine_tape import DAY, HANMI, HYNIX, NEXT, FlatIndex, HandMade, Script, ScriptVM, at, buy, us

from app.contracts import Guards, Limits
from app.engine.account import Account
from app.engine.constitution import Ask, Constitution, check
from app.engine.runs import Run
from app.engine.session import Session
from app.engine.tape import Tape
from app.engine.trader import Trader
from app.saved import Saved

LIMITS = Limits()  # 기본값: 500만 원, 10만 원, 200만 원, 30%, 10분
FREE = Guards()
OK = Ask("buy", amount=1_000_000, fee=150, cash=10_000_000, equity=10_000_000)


def blocked(ask: Ask, limits: Limits = LIMITS, guards: Guards = FREE) -> str | None:
    found = check(ask, limits, guards)
    return found.rule if found else None


# ---- 규칙 하나하나: 딱 한도까지는 되고 1원이라도 넘으면 막는다 ----


@pytest.mark.parametrize(("inside", "outside", "rule_id"), [
    ({"amount": 2_000_000}, {"amount": 2_000_001}, "max_order_amount"),
    ({"day_bought": 4_000_000}, {"day_bought": 4_000_001}, "daily_buy_limit"),
    ({"day_pnl": -99_999}, {"day_pnl": -100_000}, "daily_loss_limit"),
    ({"day_pnl": 50_000}, {"day_pnl": 50_000, "halted": True}, "daily_loss_limit"),  # 한 번 닿으면 손익이 돌아와도 그날은 끝이다
    ({"symbol_value": 2_000_000}, {"symbol_value": 2_000_001}, "max_weight_pct"),
    ({"minutes_since_buy": 10.0}, {"minutes_since_buy": 9.99}, "repeat_window_min"),
    ({}, {"busy": True}, "repeat_window_min"),
    ({"cash": 1_000_150}, {"cash": 1_000_149}, "cash"),
])
def test_each_rule_blocks_only_past_its_limit(inside, outside, rule_id):
    assert blocked(replace(OK, **inside)) is None
    assert blocked(replace(OK, **outside)) == rule_id


def test_selling_is_never_blocked():
    worst = Ask("sell", halted=True, day_pnl=-10_000_000, day_bought=10**9, busy=True, minutes_since_buy=0,
                run_halted=True)
    assert blocked(worst, guards=Guards(1, 1, 1)) is None


@pytest.mark.parametrize(("over", "text"), [
    ({"symbol_value": 2_000_001}, "이 종목의 비중이 30.00001%가 되어 한도 30%를 넘어요."),
    ({"symbol_value": 2_010_000}, "이 종목의 비중이 30.1%가 되어 한도 30%를 넘어요."),
    ({"day_pnl": -100_500}, "오늘 손실이 100,500원이라 한도 100,000원에 닿아서 새로 사지 않아요."),
    ({"day_pnl": -40_000, "halted": True},
     "오늘 손실이 한도에 닿은 적이 있어서 다음 거래일까지 새로 사지 않아요. 지금은 손실 40,000원이에요."),
])
def test_the_reason_agrees_with_its_own_numbers(over, text):
    assert check(replace(OK, **over), LIMITS, FREE).text == text


def test_guard_only_tightens_and_only_looks_at_its_own_strategy():
    own = replace(OK, run_day_bought=500_000, run_day_pnl=-20_000)
    assert blocked(own, guards=Guards(daily_loss_limit=20_000)) == "daily_loss_limit"
    assert blocked(own, guards=Guards(daily_loss_limit=20_001)) is None
    assert blocked(own, guards=Guards(daily_buy_limit=1_499_999)) == "daily_buy_limit"
    # 다른 전략이 산 것은 세지 않는다
    assert blocked(replace(OK, day_bought=3_000_000), guards=Guards(daily_buy_limit=1_000_000)) is None
    assert blocked(OK, guards=Guards(max_order_amount=999_999)) == "max_order_amount"
    # 헌법보다 느슨한 값은 소용없다
    assert blocked(replace(OK, amount=2_500_000), guards=Guards(max_order_amount=3_000_000)) == "max_order_amount"


# ---- 고치기 ----

THURSDAY, HOLIDAY, MONDAY = date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 28)


def test_tightening_is_immediate_and_loosening_waits_for_the_next_trading_day():
    saved = Saved(":memory:")
    law = Constitution(saved)
    values = {"max_order_amount": 500_000, "daily_loss_limit": 300_000, "repeat_window_min": 5, "max_weight_pct": 12.5}
    law.change(values, THURSDAY)
    now = law.limits(THURSDAY)
    assert (now.max_order_amount, now.max_weight_pct) == (500_000, 12.5)
    assert (now.daily_loss_limit, now.repeat_window_min) == (100_000, 10)  # 손실 한도를 늘리는 것과 시간을 줄이는 것은 느슨해지는 쪽이다
    assert law.pending(THURSDAY) == ({"daily_loss_limit": 300_000, "repeat_window_min": 5}, MONDAY)  # 25일은 쉬는 날
    assert law.limits(HOLIDAY) == now
    for later in (law, Constitution(saved)):  # 서버를 다시 켜도 같다
        assert later.limits(MONDAY) == Limits(5_000_000, 300_000, 500_000, 12.5, 5)
        assert later.pending(MONDAY) == ({}, None)


def test_a_stricter_value_cancels_the_waiting_one():
    law = Constitution(Saved(":memory:"))
    law.change({"daily_loss_limit": 900_000}, THURSDAY)
    law.change({"daily_loss_limit": 50_000}, THURSDAY)
    assert law.pending(THURSDAY) == ({}, None)
    assert law.limits(MONDAY).daily_loss_limit == 50_000


def test_waiting_value_survives_a_change_to_another_rule_after_it_took_effect():
    law = Constitution(Saved(":memory:"))
    law.change({"daily_loss_limit": 900_000}, THURSDAY)
    law.change({"max_order_amount": 3_000_000}, MONDAY)
    assert law.limits(MONDAY).daily_loss_limit == 900_000 and law.limits(MONDAY).max_order_amount == 2_000_000
    assert law.limits(date(2026, 12, 29)).max_order_amount == 3_000_000


@pytest.mark.parametrize("bad", [
    {"daily_loss_limit": 0}, {"max_weight_pct": 101}, {"repeat_window_min": 1.5}, {"없는 규칙": 1},
    {"max_order_amount": "많이"}, {"max_order_amount": True}, {"max_order_amount": float("nan")},
])
def test_wrong_values_change_nothing(bad):
    law = Constitution(Saved(":memory:"))
    with pytest.raises(ValueError):
        law.change({"daily_buy_limit": 1_000_000} | bad, THURSDAY)
    assert law.limits(THURSDAY) == Limits()


def test_the_waiting_value_is_used_at_once_when_the_clock_is_turned_back():
    """`./run.sh live` 는 언제나 같은 날에서 시작해서, 기다리는 다음 거래일이 오지 않는다."""
    saved = Saved(":memory:")
    law = Constitution(saved)
    law.apply_waiting()
    assert law.limits(THURSDAY) == Limits() and saved.get(Constitution.KEY) is None
    law.change({"max_order_amount": 500_000}, THURSDAY)
    law.change({"max_order_amount": 2_000_000}, THURSDAY)
    assert law.limits(THURSDAY).max_order_amount == 500_000
    law.apply_waiting()
    for same in (law, Constitution(saved)):
        assert same.limits(THURSDAY).max_order_amount == 2_000_000 and same.pending(THURSDAY) == ({}, None)


# ---- 세션 안에서 ----


def test_loss_limit_stops_buying_for_the_day_but_exits_keep_working():
    m = HandMade({HANMI: 80_000, HYNIX: 200_000}, [DAY, NEXT])
    for day in (DAY, NEXT):
        m.trade(HANMI, "10:06:30", 81_000, 20, day=day)
        m.trade(HYNIX, "10:06:30", 200_000, 20, day=day)
        m.book(HANMI, "10:07:01", [(81_000, 100)], [(80_900, 100)], day=day)
        m.book(HYNIX, "10:07:01", [(200_000, 100)], [(199_500, 100)], day=day)
        if day == NEXT:
            break
        m.trade(HYNIX, "10:30:00", 185_000, 1)  # 5주에서 75,000원 손해. 아직 한도 전이다
        m.trade(HANMI, "10:31:00", 78_000, 1)  # 10주에서 30,000원이 더해져 한도 100,000원에 닿는다
        m.trade(HANMI, "10:40:30", 78_000, 20)
        m.trade(HANMI, "10:50:00", 77_000, 1)  # 손절
        m.book(HANMI, "10:50:00.1", [(77_000, 100)], [(76_900, 100)])

    def act(t, bars, ctx):
        if t == at("10:07") or t == at("10:07", NEXT):
            return [buy(HYNIX, 200_000, 5), buy(HANMI, 81_000, 10)]
        return [buy(HANMI, 78_000, 1)] if t == at("10:41") else []

    session, trader = play(m, act, exits=[rule("stop_loss", 0.045)], days=(DAY, NEXT), limits=LIMITS,
                           symbols=(HANMI, HYNIX), trade_symbols=(HANMI, HYNIX), until="10:45")
    halts = [e for e in trader.journal.events if e.kind == "halt"]
    assert [(e.t, e.level) for e in halts] == [(us("10:31:02"), "bad")]  # 한 분이 확정될 때마다 본다
    assert session.account.halted
    assert trader.orders[-1].status == "rejected"
    assert trader.orders[-1].note == "오늘 손실이 108,936원이라 한도 100,000원에 닿아서 새로 사지 않아요."
    session.advance(us("15:40"))
    assert [t.exit for t in trader.trades] == ["stop_loss"]
    session.advance(us("10:08", NEXT))
    assert not session.account.halted
    assert trader.orders[-1].symbol == HANMI and trader.orders[-1].status == "filled"  # 다음 거래일에는 다시 산다


def test_guard_loss_limit_stops_only_that_strategy():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:30:00", 78_900, 1)
    m.book(HANMI, "10:40:01", [(79_000, 100)], [(78_900, 100)])
    scripts = [Script(ENTRY, guards=Guards(daily_loss_limit=20_000)), Script(lambda *_: [])]
    session = Session(Tape(m, FlatIndex()), Account.new(10_000_000), m.universe, lambda _d: LIMITS, iter([DAY]))
    traders = [Trader(s, ScriptVM(s), run_id=n) for n, s in enumerate(scripts, 1)]
    for trader in traders:
        session.attach(trader)
    session.advance(us("11:00"))
    assert [session.account.halted_today(t.run_id) for t in traders] == [True, False]
    assert not session.account.halted
    assert [e.kind for e in traders[1].journal.events] == []


def test_a_strategy_that_only_draws_is_not_stopped_by_the_loss_limit():
    """사지 않는 전략은 한도에 닿아도 그림과 알림을 이어 간다. 멈췄다고 적으면 틀린 말이다."""
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:30:00", 65_000, 1)
    scripts = [Script(ENTRY), Script(lambda *_: [], trade_symbols=())]
    session = Session(Tape(m, FlatIndex()), Account.new(10_000_000), m.universe, lambda _d: LIMITS, iter([DAY]))
    traders = [Trader(s, ScriptVM(s), run_id=n) for n, s in enumerate(scripts, 1)]
    for trader in traders:
        session.attach(trader)
    session.advance(us("11:00"))
    runs = [Run(t.run_id, t.run_id, "paper", session, t, str) for t in traders]
    assert session.account.halted and [run.status()[0] for run in runs] == ["halted", "running"]
    assert runs[1].status() == ("running", "") and traders[1].journal.events == []
    session.advance(us("15:25"))
    assert runs[1].status() == ("running", "")


def test_strategy_that_keeps_asking_is_refused_once_a_day():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    for minute in range(10, 40):
        m.trade(HANMI, f"10:{minute}:30", 81_000, 20)
    _, trader = play(m, lambda t, bars, ctx: [buy(HANMI, 81_000, 10)], until="10:41", limits=LIMITS)
    assert [o.status for o in trader.orders] == ["filled", "rejected"]
    assert "이미 갖고 있거나" in trader.orders[1].note
    assert trader.blocked == {"repeat_window_min": 1}


def test_same_stock_waits_for_the_repeat_window_after_selling():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:08:00", 79_000, 1)
    m.book(HANMI, "10:08:00.1", [(79_000, 100)], [(78_900, 100)])
    for minute in range(9, 25):
        m.trade(HANMI, f"10:{minute:02}:30", 79_000, 20)
        m.book(HANMI, f"10:{minute:02}:59", [(79_000, 100)], [(78_900, 100)])
    def act(t, bars, ctx):
        return [] if ctx.position(HANMI) else [buy(HANMI, 79_000 if t > at("10:08") else 81_000, 10)]

    _, trader = play(m, act, exits=[rule("stop_loss", 0.015)], until="10:25", limits=LIMITS)
    bought = [o.t for o in trader.orders if o.side == "buy" and o.status != "rejected"]
    assert bought == [us("10:07:02"), us("10:17:02")]
    assert [o.note for o in trader.orders if o.status == "rejected"] == [
        "2분 전에 매수 주문을 낸 종목이에요. 10분 안에는 다시 사지 않아요."]


def test_open_orders_count_against_every_limit():
    """체결되지 않은 주문도 다 산 것으로 치므로, 같은 순간의 주문 여러 개로 한도를 넘을 수 없다."""
    m = HandMade({HANMI: 80_000, HYNIX: 200_000})
    for symbol, price in ((HANMI, 81_000), (HYNIX, 200_000)):
        m.trade(symbol, "10:06:30", price, 20)
        m.book(symbol, "10:07:01", [(price, 100)], [(price - 500, 100)])
    act = lambda t, bars, ctx: [buy(HYNIX, 200_000, 9, slip=0), buy(HANMI, 81_000, 12, slip=0)]  # noqa: E731
    program = {"symbols": (HANMI, HYNIX), "trade_symbols": (HANMI, HYNIX), "until": "10:08"}
    session, trader = play(m, act, cash=2_700_000, limits=replace(LIMITS, max_weight_pct=100), **program)
    assert [o.status for o in trader.orders] == ["filled", "rejected"] and "현금이 모자라요" in trader.orders[1].note
    assert session.account.cash == 2_700_000 - 1_800_000 - 270
    _, trader = play(m, act, limits=replace(LIMITS, daily_buy_limit=2_771_999), **program)
    assert [o.status for o in trader.orders] == ["filled", "rejected"] and "하루 한도" in trader.orders[1].note
    _, trader = play(m, act, limits=replace(LIMITS, daily_buy_limit=2_772_000), **program)
    assert [o.status for o in trader.orders] == ["filled", "filled"]


def test_manual_orders_pass_the_same_door():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.book(HANMI, "10:09:59", [(81_000, 100)], [(80_900, 100)])
    session, trader = play(m, ENTRY, until="10:10", limits=LIMITS)
    too_big = session.manual("buy", HANMI, 30, None)
    assert too_big.status == "rejected" and "한 건 한도 2,000,000원" in too_big.note
    heavy = session.manual("buy", HANMI, 24, 81_000)  # 810,000 + 1,944,000 은 27.5%
    assert heavy.status == "open"
    more = session.manual("buy", HANMI, 10, 81_000)  # 아직 체결 전이지만 비중에 들어간다
    assert more.status == "rejected" and "비중이" in more.note
    session.advance(us("10:11"))
    assert heavy.status == "filled"
    # 손으로 판 주문은 손으로 산 것부터 판다. 전략이 가진 10주는 그다음이다
    assert session.manual("sell", HANMI, 35, None).status == "rejected"
    sold = session.manual("sell", HANMI, 26, 80_900)
    m.book(HANMI, "10:11:00", [(81_000, 100)], [(80_900, 100)])
    session.advance(us("10:12"))
    assert sold.status == "filled" and (None, HANMI) not in session.account.holdings
    assert session.account.holdings[1, HANMI].quantity == 8
