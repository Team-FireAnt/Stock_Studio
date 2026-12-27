"""체결 규칙(docs/engine.md 의 "체결"과 "익절과 손절"). 기대값은 모두 손으로 만든 호가와 체결에서 손으로 계산했다."""
from __future__ import annotations

import pytest
from test_engine_tape import DAY, HANMI, NEXT, FlatIndex, HandMade, Script, ScriptVM, at, buy, us

from app.contracts import MICRO, ExitRule, Intent, Limits
from app.engine.account import Account, Costs
from app.engine.broker import Fill
from app.engine.session import Session
from app.engine.tape import Tape
from app.engine.trader import Trader
from app.market import rules

ROOMY = Limits(daily_buy_limit=100_000_000, daily_loss_limit=50_000_000, max_order_amount=100_000_000,
               max_weight_pct=100)


def rule(kind: str, value: float, *, unfilled: str = "alert", slip: float = 0.01) -> ExitRule:
    """value 는 비율, 보유 시간이면 분."""
    return ExitRule(kind, kind, frozenset({HANMI}), round(value * MICRO), unfilled, round(slip * MICRO), 9)


def play(market: HandMade, act, *, until: str = "15:40", day=DAY, exits=(), cash: int = 10_000_000,
         limits: Limits = ROOMY, days=(DAY,), **program):
    """전략 하나를 until 까지 돌린다. (세션, 전략)을 준다."""
    script = Script(act, exits=tuple(exits), **program)
    session = Session(Tape(market, FlatIndex()), Account.new(cash), market.universe, lambda _d: limits, iter(days))
    trader = Trader(script, ScriptVM(script))
    session.attach(trader)
    session.advance(us(until, day))
    return session, trader


def once(clock: str, *intents: Intent, day=DAY):
    """clock 에 닫힌 봉에서 한 번만 주문하는 전략."""
    return lambda t, bars, ctx: list(intents) if t == int(at(clock, day)) else []


def quiet_market() -> HandMade:
    """10:06 봉의 종가가 81,000원이고 주문이 도착하는 10:07:02.3 전후의 호가가 있는 시장."""
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_100, 4), (81_300, 5), (81_500, 10)], [(81_000, 6), (80_900, 30)])
    m.book(HANMI, "10:07:02.4", [(81_000, 999)], [(80_900, 999)])  # 주문이 도착한 뒤의 호가라 쓰면 안 된다
    return m


# ---- 매수 ----


def test_buy_eats_the_book_up_to_the_limit_then_waits_for_cheaper_trades():
    m = quiet_market()
    m.trade(HANMI, "10:07:05", 81_400, 500)  # 한도와 같은 가격: 앞에 선 주문이 먼저다
    m.trade(HANMI, "10:07:06", 81_300, 3)
    session, trader = play(m, once("10:07", buy(HANMI, 81_000, 10)), until="10:08")
    [order] = trader.orders
    assert order.limit == 81_400  # 81,000 × 1.005 = 81,405 를 호가 단위 100원으로 내림
    assert (order.t, order.arrives) == (us("10:07:02"), us("10:07:02.3"))
    assert order.fills == [Fill(us("10:07:02.3"), 81_100, 4, "book"), Fill(us("10:07:02.3"), 81_300, 5, "book"),
                           Fill(us("10:07:06.05"), 81_400, 1, "limit")]
    amount = 4 * 81_100 + 5 * 81_300 + 81_400
    assert (order.status, order.amount, order.fee) == ("filled", amount, int(amount * 0.00015))
    assert session.account.cash == 10_000_000 - amount - order.fee
    holding = session.account.holdings[1, HANMI]
    assert (holding.quantity, holding.avg_micro, holding.cost) == (10, amount * MICRO // 10, amount + order.fee)
    assert holding.trade.signal_price == 81_000


def test_buy_leftover_is_cancelled_after_thirty_seconds():
    m = quiet_market()
    m.trade(HANMI, "10:07:32.2", 81_000, 1)  # 도착 32.25초, 기한은 32.3초
    m.trade(HANMI, "10:07:32.3", 81_000, 50)  # 기한이 지난 뒤에 도착
    _, trader = play(m, once("10:07", buy(HANMI, 81_000, 12)), until="10:09")
    [order] = trader.orders
    assert (order.status, order.filled) == ("partial", 10)
    assert order.note.startswith("10/12주만 체결.")
    cancel = [e for e in trader.journal.events if e.kind == "cancel"]
    assert [(e.t, e.level) for e in cancel] == [(us("10:07:32.3"), "warn")]
    assert "10/12주만 샀어요" in cancel[0].text


def test_buy_that_never_fills_costs_nothing():
    m = quiet_market()
    # 81,000원까지만 사려는데 1호가가 81,100원
    session, trader = play(m, once("10:07", buy(HANMI, 81_000, 5, slip=0)), until="10:09")
    assert (trader.orders[0].status, trader.orders[0].fills) == ("cancelled", [])
    assert session.account.cash == 10_000_000 and not session.account.holdings


def test_buy_limit_never_exceeds_the_upper_price_limit():
    m = HandMade({HANMI: 80_000})  # 상한가 104,000원
    m.trade(HANMI, "10:06:30", 103_900, 20)
    _, trader = play(m, once("10:07", buy(HANMI, 103_900, 1)), until="10:07:03")
    assert trader.orders[0].limit == 104_000


def test_without_a_recent_book_only_the_last_minute_volume_fills_one_tick_worse():
    m = HandMade({HANMI: 80_000})
    m.book(HANMI, "10:06:01", [(80_100, 999)], [(80_000, 999)])  # 60초가 넘어 쓰지 않는다
    m.trade(HANMI, "10:05:59", 80_900, 100)
    m.trade(HANMI, "10:06:30", 81_000, 4)
    m.trade(HANMI, "10:06:59", 81_000, 3)
    _, trader = play(m, once("10:07", buy(HANMI, 81_000, 10)), until="10:09")
    [order] = trader.orders
    assert order.fills == [Fill(us("10:07:02.3"), 81_100, 7, "trade")]
    assert (order.status, order.filled) == ("partial", 7)


def test_buy_by_amount_never_spends_more_than_the_amount():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_100, 100)], [(81_000, 6)])
    _, trader = play(m, once("10:07", buy(HANMI, 81_000, amount=500_000)), until="10:08")
    assert trader.orders[0].quantity == 500_000 // 81_400 == 6
    _, trader = play(m, once("10:07", buy(HANMI, 81_000, amount=80_000)), until="10:08")
    assert trader.orders[0].status == "rejected" and "한 주(81,400원)도 살 수 없어요" in trader.orders[0].note


# ---- 익절과 손절 ----


def bought_at_81000(m: HandMade) -> HandMade:
    """10:07:02.3 에 10주를 81,000원에 살 수 있는 시장."""
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_000, 100)], [(80_900, 100)])
    return m


ENTRY = once("10:07", buy(HANMI, 81_000, 10))


def test_stop_loss_is_judged_on_each_trade_between_bars():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:07:20", 79_800, 1)  # 81,000 × 0.985 = 79,785 보다 높다
    m.trade(HANMI, "10:07:31", 79_700, 1)  # 여기서 닿는다
    m.trade(HANMI, "10:07:40", 81_500, 1)  # 봉의 종가만 봤다면 손절하지 않았을 것이다. 걸어 둔 매도 1주는 여기서 팔린다
    m.book(HANMI, "10:07:31.2", [(79_700, 5)], [(79_500, 4), (79_300, 3), (78_900, 50)])
    session, trader = play(m, ENTRY, until="10:08", exits=[rule("stop_loss", 0.015)])
    sell = trader.orders[1]
    assert (sell.origin, sell.t, sell.arrives) == ("stop_loss", us("10:07:31.05"), us("10:07:31.35"))
    assert sell.limit == 79_000  # 79,700 × 0.99 = 78,903 을 100원 단위로 올림
    assert [(f.price, f.quantity) for f in sell.fills] == [(79_500, 4), (79_300, 3), (79_000, 1)]  # 78,900원은 한도 아래다
    assert (sell.status, sell.remaining) == ("open", 2)
    amount = 4 * 79_500 + 3 * 79_300 + 79_000
    assert (sell.fee, sell.tax) == (int(amount * 0.00015), int(amount * 0.002))
    paid = 810_000 + 121  # 수수료 121.5원에서 원 미만은 버린다
    assert sell.pnl == amount - sell.fee - sell.tax - paid * 8 // 10
    assert session.account.holdings[1, HANMI].quantity == 2


def test_take_profit_touches_exactly_at_the_line():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:20:00", 83_400, 1)  # 81,000 × 1.03 = 83,430 에 못 미친다
    m.trade(HANMI, "10:21:00", 83_500, 1)
    m.book(HANMI, "10:21:00.1", [(83_500, 5)], [(83_400, 50)])
    session, trader = play(m, ENTRY, exits=[rule("take_profit", 0.03)])
    [trade] = trader.trades
    assert (trade.exit, trade.buy_t, trade.sell_t) == ("take_profit", us("10:07:02.3"), us("10:21:00.35"))
    costs = 121 + 834_000 * 15 // 100_000 + 834_000 * 2 // 1_000
    assert (trade.paid, trade.received, trade.costs, trade.pnl) == (810_000, 834_000, costs, 24_000 - costs)
    assert session.account.cash == 10_000_000 + trade.pnl


def test_max_hold_sells_on_the_first_trade_after_the_time_is_up():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "11:07:02", 81_200, 1)  # 60분이 되기 0.25초 전에 도착
    m.trade(HANMI, "11:07:09", 81_100, 1)
    m.book(HANMI, "11:07:05", [(81_200, 5)], [(81_100, 50)])
    _, trader = play(m, ENTRY, exits=[rule("max_hold", 60)])
    assert (trader.trades[0].exit, trader.orders[1].t) == ("max_hold", us("11:07:09.05"))


def test_the_trade_that_touched_before_we_bought_does_not_count():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.trade(HANMI, "10:07:02.1", 70_000, 1)  # 주문이 도착하기 전의 체결
    m.book(HANMI, "10:07:01", [(81_000, 100)], [(80_900, 100)])
    _, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015)])
    assert len(trader.orders) == 1


def test_unsold_shares_rest_at_the_limit_and_alert_once():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:10:00", 79_000, 1)
    m.book(HANMI, "10:10:00.1", [(79_000, 5)], [(77_000, 50)])  # 78,210원 위로는 살 사람이 없다
    m.trade(HANMI, "10:12:00", 78_300, 50)  # 한도와 같은 가격의 체결은 세지 않는다
    m.trade(HANMI, "10:13:00", 78_400, 4)
    m.trade(HANMI, "10:14:00", 78_500, 50)
    session, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015)])
    sell = trader.orders[1]
    assert sell.limit == 78_300
    assert [(f.t, f.price, f.quantity) for f in sell.fills] == [
        (us("10:13:00.05"), 78_300, 4), (us("10:14:00.05"), 78_300, 6)]
    assert [(e.t, e.kind) for e in trader.journal.events if e.kind == "alert"] == [(us("10:10:30.35"), "alert")]
    assert not session.account.holdings


def test_reprice_follows_the_best_bid_every_thirty_seconds():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:10:00", 79_000, 1)
    m.book(HANMI, "10:10:00.1", [(79_000, 5)], [(77_000, 50)])
    m.book(HANMI, "10:10:30", [(77_100, 5)], [(76_800, 4), (76_700, 50)])
    m.book(HANMI, "10:11:00", [(76_800, 5)], [(76_500, 50)])
    _, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015, unfilled="reprice")])
    sell = trader.orders[1]
    # 30.35초에 76,800원으로 고쳐 0.3초 뒤 도착해 4주, 그 30초 뒤 다시 76,500원으로 고쳐 나머지
    assert [(f.t, f.price, f.quantity) for f in sell.fills] == [
        (us("10:10:30.65"), 76_800, 4), (us("10:11:00.95"), 76_500, 6)]
    assert (sell.status, trader.trades[0].exit) == ("filled", "stop_loss")
    assert sum(e.kind == "alert" for e in trader.journal.events) == 1


def test_exit_cancels_the_part_that_is_still_being_bought():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_000, 4)], [(80_900, 100)])
    m.trade(HANMI, "10:07:10", 79_000, 5)  # 걸어 둔 매수가 더 싼 체결로 5주 채워지고, 같은 순간 손절에도 닿는다
    m.book(HANMI, "10:07:10.1", [(79_000, 5)], [(78_900, 50)])
    session, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015)], until="10:08")
    first, sell = trader.orders
    assert (first.status, first.filled, first.note) == ("partial", 4, "4/10주만 체결. 팔기로 해서 거뒀어요.")  # 손절 판단이 매수 체결보다 먼저다
    assert (sell.quantity, sell.status) == (4, "filled")
    assert not session.account.holdings


def resting_take_profit() -> HandMade:
    """10:10 에 익절선(83,430원)에 닿아 82,700원에 내놓지만, 살 사람이 78,000원에만 있어 팔리지 않는 시장."""
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:10:00", 83_500, 1)
    m.book(HANMI, "10:10:00.1", [(83_500, 5)], [(78_000, 50)])
    return m


BOTH = (rule("take_profit", 0.03), rule("stop_loss", 0.015))


def test_stop_loss_replaces_a_take_profit_that_is_still_waiting():
    m = resting_take_profit()
    m.trade(HANMI, "10:12:00", 79_700, 1)
    m.book(HANMI, "10:12:00.1", [(79_700, 5)], [(79_600, 50)])
    session, trader = play(m, ENTRY, exits=BOTH)
    _, profit, loss = trader.orders
    assert (profit.limit, profit.status, profit.note) == (82_700, "cancelled", "산 가격보다 1.6% 내려 지금 가격에 다시 팔려고 거뒀어요.")
    assert (loss.origin, loss.signal_price, loss.fills) == (
        "stop_loss", 79_700, [Fill(us("10:12:00.35"), 79_600, 10, "book")])
    assert not session.account.holdings and trader.trades[0].exit == "stop_loss"


def test_stop_loss_after_a_part_was_sold_sells_only_what_is_left():
    m = resting_take_profit()
    m.trade(HANMI, "10:11:00", 82_800, 4)  # 걸어 둔 익절 주문이 4주 팔린다
    m.trade(HANMI, "10:12:00", 79_700, 1)
    m.book(HANMI, "10:12:00.1", [(79_700, 5)], [(79_600, 50)])
    _, trader = play(m, ENTRY, exits=BOTH)
    _, profit, loss = trader.orders
    assert (profit.status, profit.filled, loss.quantity, loss.filled) == ("partial", 4, 6, 6)


def test_max_hold_replaces_a_waiting_take_profit_but_nothing_replaces_a_waiting_stop_loss():
    m = resting_take_profit()
    m.trade(HANMI, "10:38:00", 82_000, 1)  # 산 지 30분이 지났다
    m.book(HANMI, "10:38:00.1", [(82_000, 5)], [(78_500, 50)])
    m.trade(HANMI, "10:50:00", 79_500, 1)  # 81,200원에 걸려 있는데 손절선에 닿았다
    m.book(HANMI, "10:50:00.1", [(79_500, 5)], [(77_000, 50)])
    m.trade(HANMI, "10:55:00", 78_700, 1)  # 한도와 같은 가격이라 아직 팔리지 않는다. 더 내려도 새로 내지 않는다
    m.trade(HANMI, "10:56:00", 78_000, 1)
    _, trader = play(m, ENTRY, exits=(*BOTH, rule("max_hold", 30)), until="11:00")
    assert [(o.origin, o.limit, o.status) for o in trader.orders[1:]] == [
        ("take_profit", 82_700, "cancelled"), ("max_hold", 81_200, "cancelled"), ("stop_loss", 78_800, "open")]


def test_an_exit_line_touched_before_the_waiting_order_arrived_does_not_count():
    """주문은 0.3초 뒤에 도착한다. 그 전에 온 체결로 거두면 시장에 닿지도 않은 주문을 거두게 된다."""
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:10:00", 83_500, 1)
    m.trade(HANMI, "10:10:00.2", 79_700, 1)
    m.book(HANMI, "10:10:00.1", [(83_500, 5)], [(83_400, 50)])
    _, trader = play(m, ENTRY, exits=BOTH)
    assert [(o.origin, o.status) for o in trader.orders[1:]] == [("take_profit", "filled")]


@pytest.mark.parametrize("last", [103_900, 104_000])
def test_without_a_book_the_price_never_leaves_the_daily_limits(last):
    m = HandMade({HANMI: 80_000})  # 상한가 104,000원. 한 호가 불리한 가격은 104,100원이라 있을 수 없다
    m.trade(HANMI, "10:06:30", last, 20)
    _, trader = play(m, once("10:07", buy(HANMI, last, 2)), until="10:09")
    assert trader.orders[0].fills == [Fill(us("10:07:02.3"), 104_000, 2, "trade")]


def test_a_manual_sell_ends_when_the_strategy_has_sold_everything():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:12:00", 79_700, 1)
    m.book(HANMI, "10:12:00.1", [(79_700, 5)], [(79_600, 50)])
    session, trader = play(m, ENTRY, exits=BOTH, until="10:08")
    mine = session.manual("sell", HANMI, 10, 90_000)
    session.advance(us("10:13"))
    assert (mine.status, mine.note) == ("cancelled", "팔 주식이 남아 있지 않아 거뒀어요.")
    assert trader.trades[0].exit == "stop_loss" and not session.broker.open


# ---- 전략이 파는 주문 ----


def test_strategy_sells_a_part_and_the_average_price_stays():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "10:20:30", 82_000, 5)
    m.trade(HANMI, "10:21:01", 82_100, 5)  # 판단하는 순간의 가격
    m.book(HANMI, "10:21:01.5", [(82_200, 5)], [(82_000, 50)])
    half = Intent("sell", HANMI, 82_000, 10_000, "s1", 11, fraction_micro=MICRO // 2)
    both = lambda t, bars, ctx: ENTRY(t, bars, ctx) + once("10:21", half)(t, bars, ctx)  # noqa: E731
    session, trader = play(m, both, until="10:22")
    sell = trader.orders[1]
    assert (sell.quantity, sell.signal_price, sell.limit) == (5, 82_100, 81_300)  # 82,100 × 0.99 = 81,279 를 올림
    holding = session.account.holdings[1, HANMI]
    assert (holding.quantity, holding.avg_micro) == (5, 81_000 * MICRO)
    assert trader.trades == []  # 다 팔 때까지는 끝난 거래가 아니다


def test_nothing_to_sell_makes_no_order():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    _, trader = play(m, once("10:07", Intent("sell", HANMI, 81_000, 10_000, "s1", 3, fraction_micro=MICRO)))
    assert trader.orders == [] and trader.journal.events == []


# ---- 하루의 끝 ----


def test_closing_auction_price_does_not_trigger_an_exit():
    m = bought_at_81000(HandMade({HANMI: 80_000}))
    m.trade(HANMI, "15:19:59.9", 79_000, 1, late=0.2)  # 동시호가가 시작된 뒤에 도착했다
    m.trade(HANMI, "15:30:10", 78_000, 500)
    m.book(HANMI, "15:30:10.1", [(78_100, 100)], [(77_900, 100)])
    session, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015)])
    assert len(trader.orders) == 1 and session.account.holdings[1, HANMI].quantity == 10


def test_new_buys_stop_at_three_twenty():
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "15:19:30", 81_000, 20)
    m.book(HANMI, "15:19:59", [(81_000, 100)], [(80_900, 100)])
    _, trader = play(m, once("15:20", buy(HANMI, 81_000, 10)))
    assert trader.orders[0].status == "rejected" and "15:20" in trader.orders[0].note


def test_position_is_carried_over_and_judged_at_the_first_trade_of_the_next_day():
    m = bought_at_81000(HandMade({HANMI: 80_000}, [DAY, NEXT]))
    m.trade(HANMI, "15:30:10", 80_500, 500)
    m.trade(HANMI, "09:00:03", 78_000, 100, day=NEXT)  # 밤사이 내려서 시작했다
    m.book(HANMI, "09:00:03.2", [(78_100, 100)], [(77_900, 100)], day=NEXT)
    session, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015)], days=(DAY, NEXT), until="15:40")
    assert session.account.holdings[1, HANMI].quantity == 10 and not session.finished
    assert session.account.equity(session.price) == session.account.cash + 805_000 - 120 - 1_610  # 종가 80,500원에 판 셈
    session.advance(us("09:30", NEXT))
    [trade] = trader.trades
    assert (trade.exit, trade.sell_t, trade.received) == ("stop_loss", us("09:00:03.35", NEXT), 779_000)
    # 오늘 손익은 어제 종가에서부터 센다
    received = 779_000 - 116 - 1_558
    assert session.account.day_pnl(session.price) == received - (805_000 - 120 - 1_610)


def test_unsold_order_at_the_close_moves_to_the_next_day():
    m = bought_at_81000(HandMade({HANMI: 80_000}, [DAY, NEXT]))
    m.trade(HANMI, "15:19:50", 79_000, 1)
    m.book(HANMI, "15:19:50.1", [(79_000, 5)], [(70_000, 50)])
    m.trade(HANMI, "09:00:02", 79_100, 10, day=NEXT)
    m.book(HANMI, "09:00:02.1", [(79_200, 5)], [(79_100, 50)], day=NEXT)
    _, trader = play(m, ENTRY, exits=[rule("stop_loss", 0.015)], days=(DAY, NEXT), day=NEXT, until="10:00")
    _, late, again = trader.orders
    assert (late.status, late.note) == ("cancelled", "장이 끝날 때까지 팔리지 않아 다음 거래일로 넘겼어요.")
    assert (again.t, again.status) == (us("09:00:02.05", NEXT), "filled")


def test_a_day_that_could_not_start_starts_again_from_scratch():
    """전일 종가를 읽다가 DB 가 끊겨도, 다시 시작하면 오늘 손익을 어제 종가에서부터 바르게 센다."""
    def broken(_symbol: str) -> int:
        raise ConnectionError("시험용 끊김")

    session, _ = play(bought_at_81000(HandMade({HANMI: 80_000}, [DAY, NEXT])), ENTRY, days=(DAY, NEXT), until="15:20")
    with pytest.raises(ConnectionError):
        session.account.start_day(NEXT, broken, broken)
    session.account.start_day(NEXT, lambda _symbol: 80_500, broken)
    assert session.account.holdings and session.account.day_pnl(lambda _symbol: 80_500) == 0


# ---- 비용 ----


def test_fee_is_rounded_once_per_order_and_tax_only_on_sells():
    costs = Costs()
    assert (costs.fee(1_000_000), costs.fee(6_666), costs.tax(1_000_000, DAY)) == (150, 0, 2_000)
    assert Costs(fee_micro=10_000).fee(123_456) == 1_234
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_000, 1), (81_100, 1), (81_200, 1)], [(80_900, 100)])
    _, trader = play(m, once("10:07", buy(HANMI, 81_000, 3)), until="10:08")
    # 한 주씩 버리면 12 + 12 + 12 = 36원, 주문 전체로 한 번만 버리면 243,300 × 0.00015 = 36.495 → 36원
    assert trader.orders[0].fee == 243_300 * 15 // 100_000


def test_sell_tax_follows_the_year():
    assert rules.sell_tax_rate(DAY) == 0.002
