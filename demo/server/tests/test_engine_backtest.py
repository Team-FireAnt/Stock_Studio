"""백테스트의 숫자와 말, 디버거, 뒤에서 돌리고 보관하는 일. 기대값은 손으로 계산했다."""
from __future__ import annotations

import math
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest
from test_core import Disk
from test_engine_fills import ROOMY, rule
from test_engine_tape import DAY, HANMI, HYNIX, JUSUNG, NEXT, STOCKS, FlatIndex, HandMade, Script, ScriptVM, at, buy, us

from app.contracts import Limits, WatchSpec
from app.engine import backtest
from app.engine.account import Costs, Trade
from app.engine.debugger import Changed, _moments, debug
from app.engine.jobs import BacktestJobs
from app.engine.lab import Lab, Plan, close_of
from app.engine.summary import describe
from app.graph.relations import RelationBook, ThemeDef, ThemeMember
from app.saved import Saved

SAMSUNG = "005930"


def two_days() -> HandMade:
    """첫날 한 번 벌고, 다음 날 한 번 잃고, 마지막으로 산 것은 끝까지 갖고 있는 시장."""
    m = HandMade({HANMI: 80_000, HYNIX: 200_000, JUSUNG: 40_000, SAMSUNG: 70_000}, [DAY, NEXT])
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_000, 100)], [(80_900, 100)])
    m.trade(HANMI, "10:21:00", 83_500, 1)
    m.book(HANMI, "10:21:00.1", [(83_500, 50)], [(83_400, 50)])
    for symbol, price in ((HYNIX, 200_000), (JUSUNG, 40_000), (SAMSUNG, 70_000)):
        m.trade(symbol, "15:30:05", price)
    m.trade(HANMI, "10:06:30", 84_000, 20, day=NEXT)
    for symbol, price in ((HYNIX, 197_000), (JUSUNG, 39_500), (SAMSUNG, 71_000)):
        m.trade(symbol, "10:06:40", price, day=NEXT)
    m.book(HANMI, "10:07:01", [(84_000, 100)], [(83_900, 100)], day=NEXT)
    m.trade(HANMI, "10:10:30", 83_900, 5, day=NEXT)
    m.trade(HANMI, "10:20:30", 83_700, 5, day=NEXT)
    m.trade(HANMI, "10:30:00", 82_000, 1, day=NEXT)
    m.book(HANMI, "10:30:00.1", [(82_000, 50)], [(81_900, 50)], day=NEXT)
    m.trade(HANMI, "11:06:30", 82_000, 20, day=NEXT)
    m.book(HANMI, "11:07:01", [(82_000, 100)], [(81_900, 100)], day=NEXT)
    m.trade(HANMI, "15:30:10", 82_500, 100, day=NEXT)
    return m


SIGNALS = {at("10:07"): 81_000, at("10:07", NEXT): 84_000, at("11:07", NEXT): 82_000}
BUYER = Script(lambda t, bars, ctx: [buy(HANMI, SIGNALS[t])] if t in SIGNALS and HANMI in bars else [],
               exits=(rule("take_profit", 0.03), rule("stop_loss", 0.015)))
FALLING = np.where(np.arange(391) < 75, -0.012, -0.016)  # 10:15 부터 더 내린 시장
INDEX = {DAY: (-0.01, 0.0), NEXT: (FALLING, 0.0)}


class Unlit(ScriptVM):
    def states(self) -> dict[str, bool | None]:
        return {}


def lab_of(market: HandMade, index=None) -> Lab:
    return Lab(market, FlatIndex(INDEX if index is None else index), Unlit, now=lambda: at("20:00", NEXT))


def plan_of(program=BUYER, days=(DAY, NEXT), until: int | None = None, limits: Limits = ROOMY,
            cash: int = 10_000_000) -> Plan:
    return Plan(program, days, until or close_of(days[-1]), cash, Costs(), limits)


def ran(plan: Plan | None = None, market: HandMade | None = None) -> dict:
    return backtest.run(lab_of(market or two_days()), plan or plan_of(), lambda _part: None)


# ---- 숫자 -------------------------------------------------------------------


def test_every_number_matches_a_calculation_by_hand():
    out = ran()
    first = 834_000 - 810_000 - (121 + 125 + 1_668)
    second = 819_000 - 840_000 - (126 + 122 + 1_638)
    held = 825_000 - 820_000 - (123 + 123 + 1_650)
    assert [(t["no"], t["pnl"], t["exit"], t["cost"]) for t in out["trades"]] == [
        (1, first, "take_profit", 1_914), (2, second, "stop_loss", 1_886), (3, held, "open", 1_896)]
    last = out["trades"][2]
    assert (last["sell_t"], last["sell_price"], last["buy_price"], last["quantity"]) == (None, None, 82_000, 10)
    s = out["summary"]
    assert (s["pnl"], s["trades"], s["wins"], s["win_rate_pct"], s["days"]) == (first + second + held, 2, 1, 50, 2)
    assert s["return_pct"] == round((first + second + held) / 100_000, 6)
    assert (s["fees"], s["taxes"]) == (121 + 125 + 126 + 122 + 123, 1_668 + 1_638)  # 아직 안 판 것의 비용은 낸 돈이 아니다
    assert (s["avg_win_pct"], s["avg_loss_pct"]) == (round(100 * first / 810_121, 6), round(100 * second / 840_126, 6))
    assert s["profit_factor"] == round(first / -second, 4)
    assert s["slippage_pct"] == 0


def test_equity_is_marked_every_five_minutes_only_while_it_can_change():
    out = ran()
    curve = dict(out["equity"])
    times = [t for t, _ in out["equity"]]
    assert times[0] == at("09:00") and times[-1] == at("15:30", NEXT) and times == sorted(set(times))
    assert out["equity"][0][1] == 10_000_000 and out["equity"][-1][1] == 10_000_000 + out["summary"]["pnl"]
    assert [t for t in times if at("09:00") < t < at("15:30")] == [at("10:10"), at("10:15"), at("10:20"), at("10:25")]
    assert at("15:25", NEXT) in curve and at("10:55", NEXT) not in curve
    # 10:20 에는 81,000원에 산 10주를 들고 있다. 지금 팔면 받을 돈으로 센다
    assert curve[at("10:20")] == 10_000_000 - 810_121 + (810_000 - 121 - 1_620)
    top, bottom = 10_000_000 + 22_086, 10_000_000 + 22_086 - 22_886 - 820_123 + (820_000 - 123 - 1_640)
    assert out["summary"]["mdd_pct"] == round(100 * (bottom / top - 1), 6)
    assert out["summary"]["mdd_t"] == at("11:07:02", NEXT)  # 마지막으로 산 순간. 그 뒤로 같은 금액이 이어져도 처음 때를 적는다


def test_deepest_fall_is_seen_between_the_five_minute_marks():
    """5분마다 보면 놓치는 바닥: 분이 끝날 때와 체결될 때도 본다."""
    def held(price: int) -> int:
        return 10_000_000 - 810_121 + price * 10 - price * 10 * 15 // 100_000 - price * 10 // 500

    m = two_days()
    m.trade(HANMI, "10:12:30", 80_000, 5)  # 10:10 과 10:15 사이에만 내려갔다
    m.trade(HANMI, "10:13:30", 81_000, 5)
    out = ran(plan_of(days=(DAY,)), m)
    marks = dict(out["equity"])
    assert marks[at("10:10")] == marks[at("10:15")] == held(81_000)
    assert out["summary"]["mdd_pct"] == round(100 * (held(80_000) / 10_000_000 - 1), 6)
    assert out["summary"]["mdd_t"] == at("10:13")

    m = two_days()
    m.trade(HANMI, "10:12:10", 79_700, 1)  # 손절한 뒤 1분 안에 다시 올랐다. 판 순간의 금액이 가장 낮다
    m.book(HANMI, "10:12:10.1", [(79_700, 50)], [(79_600, 50)])
    m.trade(HANMI, "10:12:40", 81_000, 1)
    out = ran(plan_of(days=(DAY,)), m)
    assert out["trades"][0]["exit"] == "stop_loss" and out["trades"][0]["sell_price"] == 79_600
    assert out["summary"]["mdd_pct"] == round(100 * (held(79_600) / 10_000_000 - 1), 6)
    assert out["summary"]["mdd_t"] == at("10:12:10")


def test_a_fall_that_comes_with_the_closing_price_is_placed_at_the_end_of_the_curve():
    """종가가 도착하기를 기다리느라 15:32 에 재지만, 곡선은 15:30 에 끝난다."""
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 81_000, 20)
    m.book(HANMI, "10:07:01", [(81_000, 100)], [(80_900, 100)])
    m.trade(HANMI, "15:30:05", 75_000, 100)
    out = ran(plan_of(days=(DAY,)), m)
    assert out["trades"][0]["exit"] == "open" and out["summary"]["mdd_pct"] < -0.6
    assert out["summary"]["mdd_t"] == out["equity"][-1][0] == at("15:30")


def test_there_is_no_time_when_the_money_never_fell():
    summary = ran(plan_of(Script()))["summary"]
    assert (summary["mdd_pct"], summary["mdd_t"]) == (0, None)


def test_each_condition_counts_the_bars_on_which_it_was_on():
    states = {at("10:07"): (True, None), at("10:11", NEXT): (False, True), at("10:21", NEXT): (True, True)}

    class Lights(ScriptVM):
        def states(self):
            return {f"w{n}": state for n, state in enumerate(states.get(self.seen[-1][0], (False, False)))}

    watches = tuple(WatchSpec(f"w{n}", "조건", HANMI, False, 1) for n in range(3))  # w2 는 한 번도 켜지지 않는다
    lab = Lab(two_days(), FlatIndex(INDEX), Lights, now=lambda: at("20:00", NEXT))
    out = backtest.run(lab, plan_of(replace(BUYER, watches=watches)), lambda _part: None)
    # 한미반도체의 체결이 있던 분은 첫날 2개, 다음 날 6개다. 체결이 없는 분은 판단하지 않는다
    assert out["watch_hits"] == {"bars": 8, "on": {"w0": 2, "w1": 2, "w2": 0}}
    assert out["digest"] == ran()["digest"]


def test_notes_name_the_stocks_that_had_no_trades_in_the_period():
    notes = ran(replace(plan_of(), left_out=(JUSUNG, SAMSUNG)))["notes"]
    assert "시세가 없어서 뺀 종목: 주성엔지니어링, 삼성전자" in notes
    notes = ran(replace(plan_of(), left_out=(JUSUNG, SAMSUNG) * 4))["notes"]
    assert "시세가 없어서 뺀 종목: 주성엔지니어링, 삼성전자, 주성엔지니어링, 삼성전자, 주성엔지니어링 외 3개" in notes
    assert not any("뺀 종목" in note for note in ran()["notes"])


def test_index_line_compounds_over_days():
    out = ran()
    index = dict(out["index"])
    # 갖고 있는 종목이 없어도 5분마다 적는다. 09:00 부터 15:25 까지 78번과 15:30
    assert list(index) == [int(at("09:00", day)) + 300 * n for day in (DAY, NEXT) for n in range(79)]
    assert index.keys() >= dict(out["equity"]).keys()
    assert index[at("10:10", NEXT)] == round(100 * (0.99 * 0.988 - 1), 6)  # 이때는 아무것도 갖고 있지 않다
    assert index[at("09:00")] == 0  # 아직 끝난 분이 없다
    assert index[at("15:30")] == -1.0
    assert index[at("15:30", NEXT)] == round(100 * (0.99 * 0.984 - 1), 6)


def test_a_day_that_is_not_over_stops_at_the_last_known_moment():
    out = ran(plan_of(until=us("10:12:30", NEXT)))
    assert out["equity"][-1][0] == at("10:12:30", NEXT)
    assert [t["exit"] for t in out["trades"]] == ["take_profit", "open"]
    assert out["trades"][1]["pnl"] == 839_000 - 840_000 - (126 + 125 + 1_678)  # 10:10 에 83,900원
    assert "마지막 날은 10:12까지의 시세로 돌렸어요." in out["notes"]


def test_same_input_gives_the_same_result_every_time():
    a, b = ran(), ran()
    assert a["digest"] == b["digest"] and {**a, "elapsed_ms": 0} == {**b, "elapsed_ms": 0}
    assert ran(plan_of(cash=9_000_000))["digest"] == a["digest"]  # 사고판 기록이 같으면 해시도 같다
    assert ran(plan_of(replace(BUYER, exits=(rule("stop_loss", 0.015),))))["digest"] != a["digest"]


def test_notes_say_what_the_numbers_leave_out():
    tight = replace(ROOMY, max_order_amount=830_000)  # 10주에 840,000원인 두 번째 매수가 막힌다
    out = ran(plan_of(limits=tight))
    assert out["summary"]["blocked"] == 1 and out["summary"]["trades"] == 1
    notes = " ".join(out["notes"])
    assert "주문 한 건의 최대 금액 1번" in notes and "팔지 않은 종목(한미반도체)" in notes
    [refused] = [o for o in out["orders"] if o["status"] == "rejected"]
    assert "한 건 한도 830,000원" in refused["note"] and refused["filled"] == 0


@pytest.mark.parametrize(("limits", "price", "line"), [
    (ROOMY, 0, "매수 조건이 맞은 때가 없어서"),
    (replace(ROOMY, max_order_amount=10_000), 81_000, "주문이 모두 막혀서"),
    (ROOMY, 80_000, "체결되지 않아 한 번도 사지 못했어요"),
])
def test_line_explains_why_nothing_was_bought(limits, price, line):
    script = Script(lambda t, bars, ctx: [buy(HANMI, price)] if price and t == at("10:07") else [])
    assert line in ran(plan_of(script, days=(DAY,), limits=limits))["line"]


# ---- 말 --------------------------------------------------------------------


def trade(pnl: int, market: float, *, symbol: str = HANMI, prev: int = 99_000) -> Trade:
    """100,000원에 10주를 사서 30분 뒤에 판 거래. market 은 살 때의 시장 등락률(%), prev 는 전날 종가."""
    return Trade(1, symbol, 100_000, us("10:00"), prev, round(market * 10_000), 10, 1_000_000, 0,
                 10, 1_000_000 + pnl, 0, us("10:30"), "take_profit" if pnl > 0 else "stop_loss")


def said(trades: list[Trade]) -> tuple[str, list[str]]:
    return describe(trades, STOCKS.name, lambda s: STOCKS.get(s).market)


def test_line_picks_the_fact_that_splits_wins_and_losses_most():
    losses = [trade(-9_000, -1.2)] * 5 + [trade(-9_000, 0.4)]
    wins = [trade(20_000, 0.5)] * 7 + [trade(20_000, -0.3)]
    line, facts = said(losses + wins)
    assert line == "손실 거래 6번 가운데 5번은 코스피가 전날보다 내린 때에 샀어요."
    assert facts[0] == "이익 거래 8번 가운데 그런 거래는 1번이에요."
    assert "판 방법은 익절 8번, 손절 6번이에요." in facts
    line, _ = said([replace(t, symbol=JUSUNG) for t in losses + wins])
    assert "코스닥이 전날보다 내린" in line


def test_line_can_be_about_what_the_winning_trades_shared():
    line, facts = said([trade(20_000, 1.1)] * 7 + [trade(-9_000, 0.6)] * 2 + [trade(-9_000, -0.4)] * 2)
    assert line == "이익 거래 7번은 모두 코스피가 전날보다 오른 때에 샀어요."
    assert facts[0] == "손실 거래 4번 가운데 그런 거래는 2번이에요."


def test_line_stays_neutral_when_nothing_stands_out():
    even = [trade(pnl, market) for pnl in (-9_000, 20_000) for market in (-1.0, 1.0, 1.0)]
    assert said(even)[0] == "6번 사고팔아 3번 벌고 3번 잃었어요. 수수료와 세금까지 빼면 33,000원을 벌었어요."
    few = [trade(-9_000, -1.0), trade(-9_000, -1.0), trade(20_000, 1.0)]  # 손실이 두 번뿐이라 치우쳤다고 하지 않는다
    assert said(few)[0] == "3번 사고팔아 1번 벌고 2번 잃었어요. 수수료와 세금까지 빼면 2,000원을 벌었어요."
    assert said([trade(-9_000, -1.0)] * 4)[0].startswith("4번 사고팔아 모두 잃었어요.")  # 견줄 이익 거래가 없다
    assert said([trade(20_000, 1.0)])[0].startswith("1번 사고팔아 벌었어요.")


def test_line_can_be_about_one_stock_or_the_price_already_being_high():
    line, _ = said([trade(-9_000, 1, symbol=HYNIX)] * 3 + [trade(20_000, 1)] * 4)
    assert line == "손실 거래 3번은 모두 SK하이닉스 거래였어요."
    line, _ = said([trade(-9_000, 1, prev=94_000)] * 3 + [trade(20_000, 1)] * 4)
    assert line == "손실 거래 3번은 모두 전날 종가보다 5% 넘게 오른 값에 샀어요."


# ---- 디버거 ------------------------------------------------------------------


def themes(*symbols: str) -> RelationBook:
    known = date(2026, 1, 2)
    members = tuple(ThemeMember(s, "", "", "", known, known, True) for s in symbols)
    return RelationBook([], [ThemeDef("시험 테마", "", (), members)])


def test_debugger_replays_the_day_and_stops_right_before_the_buy():
    out = ran()
    film = debug(lab_of(two_days()), plan_of(), out["trades"][1], themes(HANMI, HYNIX, JUSUNG, SAMSUNG))
    assert film["day"] == str(NEXT) and film["trade"] == out["trades"][1]
    frames = film["frames"]
    assert [f["t"] for f in frames] == [at(c, NEXT) for c in ("10:07", "10:11", "10:21", "10:31", "11:07", "15:31")]
    assert film["start"] == 0 and frames[0]["position"] is None
    assert [e["kind"] for e in frames[0]["events"]] == ["decision", "order"]
    assert [e["kind"] for e in frames[1]["events"]] == ["fill"]
    change = round(100 * (83_900 / 84_000 - 1), 6)
    assert frames[1]["position"] == {"quantity": 10, "avg_price": 84_000, "return_pct": change}
    assert [e["kind"] for e in frames[3]["events"]] == ["decision", "order", "fill"] and frames[3]["position"] is None
    assert frames[2]["market_pct"] == {"KOSPI": -1.6, "KOSDAQ": 0}
    assert [f["at"] - f["t"] for f in frames] == [2] * 6 and film["interval"] == 1
    assert [o["signal_price"] for o in film["orders"]] == [84_000, 82_000]
    assert [(o["side"], o["status"]) for o in film["orders"]] == [("buy", "filled"), ("sell", "filled")]


def test_debugger_moments_and_findings_state_what_happened_together():
    film = debug(lab_of(two_days()), plan_of(), ran()["trades"][1], themes(HANMI, HYNIX, JUSUNG, SAMSUNG))
    assert [(m["kind"], m["frame"], m["title"]) for m in film["moments"]] == [
        ("before", 0, "10:07 매수 직전"), ("buy", 1, "10:07 매수 10주"),
        ("market", 2, "10:21 시장이 더 내림"), ("sell", 3, "10:30 손해 보고 매도")]
    assert film["moments"][0]["detail"] == "살 조건이 맞은 순간이에요."
    assert film["moments"][2]["detail"] == "코스피 −1.6%(살 때 −1.2%), 한미반도체 산 가격보다 −0.4%"
    assert film["moments"][3]["detail"] == "산 가격보다 2.5% 내려 81,900원에 팔았어요."
    assert film["findings"] == [
        {"text": "살 때 코스피는 전날보다 1.2% 내려 있었어요. 이 전략의 조건에는 시장 등락률이 없어요.", "tone": "warn"},
        {"text": "살 때 '시험 테마' 테마의 다른 종목 3개 가운데 2개가 전날보다 내려 있었어요.", "tone": "warn"}]
    # 시장을 이미 보는 전략에는 시장 이야기를, 전략이 다 보는 테마에는 테마 이야기를 하지 않는다
    whole = (HANMI, HYNIX, JUSUNG, SAMSUNG)
    aware = plan_of(replace(BUYER, uses_index=True, symbols=whole))
    assert debug(lab_of(two_days()), aware, ran(aware)["trades"][1], themes(*whole))["findings"] == []


@pytest.mark.parametrize(("exit_", "sold", "words"), [
    ("stop_loss", 312_388.89, "산 가격보다 0.3% 올라 평균 312,388.9원에 팔았어요."),  # 나누어 팔다가 마지막 1주만 손절했다
    ("take_profit", 311_000, "산 가격보다 0.2% 내려 311,000원에 팔았어요."),
    ("stop_loss", 311_600, "산 가격과 거의 같은 311,600원에 팔았어요."),
    ("max_hold", 311_000, "정한 보유 시간이 지나 311,000원에 팔았어요."),
])
def test_the_sentence_about_the_sale_follows_the_prices(exit_, sold, words):
    stored = {"buy_t": at("10:07"), "buy_price": 311_500, "signal_price": 311_500, "quantity": 9,
              "symbol": HANMI, "name": "한미반도체", "sell_t": at("10:20"), "sell_price": sold,
              "exit": exit_, "pnl": 1, "market_buy_pct": None}
    session, _ = lab_of(two_days()).open(plan_of())
    frames = [{"t": at("10:07"), "position": None}, {"t": at("10:21"), "position": None}]
    bought = Trade(1, HANMI, 311_500, us("10:07:02"), sell_t=us("10:20"))
    assert _moments(session, bought, stored, frames, 0)[-1]["detail"] == words


def test_debugger_names_a_theme_only_if_the_stock_was_known_to_belong_to_it():
    """다른 종목들은 이미 알려져 있었어도, 이 종목이 그 테마에 든다는 것은 산 날 아직 아무도 몰랐다."""
    book = themes(HANMI, HYNIX, JUSUNG, SAMSUNG)
    [theme] = book.themes_of(HANMI)
    later = replace(theme, members=(replace(theme.members[0], since=NEXT + timedelta(1)), *theme.members[1:]))
    film = debug(lab_of(two_days()), plan_of(), ran()["trades"][1], RelationBook([], [later]))
    assert not any("테마" in f["text"] for f in film["findings"])


def test_debugger_shows_a_trade_that_was_not_sold_that_day():
    film = debug(lab_of(two_days()), plan_of(), ran()["trades"][2], themes())
    assert film["moments"][-1]["title"] == "15:31 이날은 팔지 않음" and film["moments"][-1]["frame"] == len(film["frames"]) - 1
    assert film["start"] == 4 and film["findings"][0]["text"].startswith("살 때 코스피는 전날보다 1.6% 내려")


def test_debugger_refuses_to_show_a_different_past():
    stored = ran()["trades"][1]
    m = two_days()
    m.trade(HANMI, "10:06:50", 84_100, 1, day=NEXT, late=0.01)  # 나중에 채워 넣은 체결 때문에 신호 가격은 같아도 결과가 달라진다
    m.book(HANMI, "10:07:02", [(84_100, 100)], [(83_900, 100)], day=NEXT)
    with pytest.raises(Changed):
        debug(lab_of(m), plan_of(), stored, themes())


# ---- 뒤에서 돌리고 보관하기 --------------------------------------------------------


REQUEST = {"strategy_id": 7, "from": str(DAY), "to": str(NEXT), "cash": 10_000_000, "fee_pct": 0.015}


def wait_until_done(jobs: BacktestJobs, number: int) -> dict:
    deadline = time.monotonic() + 5
    while (found := jobs.get(number)) and found["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.01)
    return found


def test_finished_backtests_survive_a_restart():
    saved = Saved(":memory:")
    jobs = BacktestJobs(saved, lab_of(two_days()))
    number = jobs.start("시험", REQUEST, plan_of())
    done = wait_until_done(jobs, number)
    assert (done["status"], done["progress"], done["error"], done["request"]) == ("done", 1.0, "", REQUEST)
    jobs.close()
    again = BacktestJobs(saved, lab_of(two_days()))
    assert again.get(number) == done
    [row] = again.rows()
    assert (row["from"], row["to"], row["summary"]) == (str(DAY), str(NEXT), done["result"]["summary"])
    assert again.last_of(7) == {"id": number, "return_pct": done["result"]["summary"]["return_pct"], "trades": 2}
    assert again.last_of(8) is None
    assert again.frozen(number)["days"] == [str(DAY), str(NEXT)]
    again.forget_after(done["created"])
    assert again.get(number) == done
    again.forget_after(done["created"] - 1)
    assert again.get(number) is None and again.rows() == []
    again.close()


def test_an_older_backtest_does_not_know_when_it_fell_most():
    """때를 적기 전에 돌린 백테스트에는 그 칸이 없다. 떨어진 적이 없는 것과는 mdd_pct 로 갈린다."""
    saved = Saved(":memory:")
    jobs = BacktestJobs(saved, lab_of(two_days()))
    number = jobs.start("옛 백테스트", REQUEST, plan_of())
    fall = wait_until_done(jobs, number)["result"]["summary"]["mdd_pct"]
    saved.run("UPDATE backtests SET summary = json_remove(summary, '$.mdd_t'),"
              " result = json_remove(result, '$.summary.mdd_t')")
    for summary in (jobs.rows()[0]["summary"], jobs.get(number)["result"]["summary"]):
        assert (summary["mdd_pct"], summary["mdd_t"]) == (fall, None) and fall < 0
    jobs.close()


def test_a_crash_is_reported_in_words_and_does_not_stop_the_next_one():
    def explode(t, bars, ctx):
        raise ZeroDivisionError

    jobs = BacktestJobs(Saved(":memory:"), lab_of(two_days()))
    broken = wait_until_done(jobs, jobs.start("고장", REQUEST, plan_of(Script(explode))))
    assert broken["status"] == "failed" and "오류가 나서 멈췄어요" in broken["error"] and broken["result"] is None
    assert wait_until_done(jobs, jobs.start("정상", REQUEST, plan_of()))["status"] == "done"
    jobs.close()


def test_a_result_that_cannot_be_saved_is_a_failure_with_its_own_words():
    """실패했다는 것조차 적지 못해도, 끝나지 않는 진행 막대를 보여 주지 않는다."""
    saved = Saved(":memory:")
    jobs, disk = BacktestJobs(saved, lab_of(two_days())), Disk(saved)
    disk.room = 1  # 시작한 것까지만 적을 수 있다
    number = jobs.start("시험", REQUEST, plan_of())
    found = wait_until_done(jobs, number)
    assert (found["status"], found["result"], jobs.rows()[0]["status"]) == ("failed", None, "failed")
    assert found["error"] == "결과를 저장하지 못했어요. 디스크에 남은 공간이 있는지 확인하고 다시 돌려 주세요."
    with pytest.raises(sqlite3.Error):
        jobs.start("시험", REQUEST, plan_of())
    disk.room = math.inf
    jobs.delete(number)
    assert jobs.rows() == []
    jobs.close()


def test_a_running_backtest_goes_on_when_it_cannot_be_deleted():
    saved = Saved(":memory:")
    jobs, disk = BacktestJobs(saved, lab_of(two_days())), Disk(saved)
    go = threading.Event()
    number = jobs.start("시험", REQUEST, plan_of(Script(lambda t, bars, ctx: go.wait(5) and [])))
    disk.room = 0
    with pytest.raises(sqlite3.Error):
        jobs.delete(number)
    disk.room = math.inf
    go.set()
    assert wait_until_done(jobs, number)["status"] == "done"
    jobs.close()


def test_a_backtest_cut_off_by_a_shutdown_is_marked_failed():
    saved = Saved(":memory:")
    jobs = BacktestJobs(saved, lab_of(two_days()))
    slow = Script(lambda t, bars, ctx: time.sleep(0.05) or [])
    number = jobs.start("느린 것", REQUEST, plan_of(slow))
    jobs.close()  # 다음 표시 시각에서 멈춘다. 끝까지 기다리지 않는다
    assert jobs.get(number)["status"] == "running"
    assert "서버가 꺼져서" in BacktestJobs(saved, lab_of(two_days())).get(number)["error"]


def test_deleting_a_running_backtest_stops_it():
    jobs = BacktestJobs(Saved(":memory:"), lab_of(two_days()))
    slow = Script(lambda t, bars, ctx: time.sleep(0.05) or [])
    number = jobs.start("느린 것", REQUEST, plan_of(slow))
    jobs.delete(number)
    deadline = time.monotonic() + 5
    while jobs._jobs and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not jobs._jobs and jobs.get(number) is None
    jobs.close()
