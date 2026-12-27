"""언어의 실행: 손으로 계산한 값, 오류가 난 봉, 여러 종목과 날짜가 섞였을 때의 규칙."""
from __future__ import annotations

import random
import time
from collections.abc import Iterable

import pytest
from test_alchemy import HANMI, HYNIX, SAMSUNG, Market, bar, env, on, program_of

from app.alchemy import VM
from app.contracts import Bar, Intent, PositionView, Program, StepResult

THREE = 'a = stock("SK하이닉스")\nb = stock("한미반도체")\nc = stock("삼성전자")\nall = [a, b, c]\n'


def run(program: Program, steps: Iterable[list[Bar] | Bar], market: Market | None = None,
        active: set[str] | None = None) -> list[StepResult]:
    """한 시각에 닫힌 봉들을 차례로 넣는다."""
    vm, out = VM(program), []
    for bars in steps:
        bars = bars if isinstance(bars, list) else [bars]
        found = frozenset(program.trade_symbols if active is None else active)
        out.append(vm.step(bars[0].t + 60 * program.interval, {b.symbol: b for b in bars}, market or Market(), found))
    return out


def plotted(source: str, steps: Iterable[list[Bar] | Bar], market: Market | None = None) -> list[tuple]:
    """봉마다 그린 선의 값들. 오류가 없어야 한다."""
    results = run(program_of(source), steps, market)
    assert not any(r.error for r in results), results
    return [tuple(d.value for d in r.drawings) for r in results]


def closes(*prices: int) -> list[Bar]:
    return [bar(SAMSUNG, i, p) for i, p in enumerate(prices)]


# ---- 손으로 계산한 값 -------------------------------------------------------------


@pytest.mark.parametrize("text, prices, values", [
    ("sma(close[1], 3)", (100, 102, 101, 103, 102), (None, None, None, 101, 102)),
    ("ema(close, 3)", (100, 102, 104, 106), (None, None, 102, 104)),  # 처음 셋의 평균 102, 그다음 106×½ + 102×½
    ("rsi(close, 2)", (100, 110, 105, 115), (None, None, 66.666667, 85.714286)),  # 5 : 2.5, 그다음 7.5 : 1.25
    ("rsi(close, 14)", (100,) * 15, (None,) * 14 + (50,)),  # 움직이지 않으면 오르는 힘과 내리는 힘이 같다
    ("stdev(close, 8)", (102, 104, 104, 104, 105, 105, 107, 109), (None,) * 7 + (2,)),
    ("highest(close, 2) - lowest(close, 2)", (5, 3, 9, 9), (None, 2, 6, 0)),
    ("tick_size(close)", (1_999, 2_000, 5_000, 20_000, 50_000, 200_000, 500_000), (1, 5, 10, 50, 100, 500, 1_000)),
    ("close / 3 * 3", (100,), (99.999999,)),  # 연산마다 소수 6자리로 반올림한다
    ("close * 0.000001 * 0.5", (1, 3, 5), (0, 0.000002, 0.000002)),  # 정확히 절반이면 짝수
    ("(0KRW - close) * 0.000001 * 0.5", (1, 3, 5), (0, -0.000002, -0.000002)),
    ("max(close, close[1]) - min(close, 101KRW)", (100, 103, 99), (None, 2, 4)),
])
def test_values_worked_out_by_hand(text, prices, values):
    assert plotted(on(f"plot({text})"), closes(*prices)) == [(v,) for v in values]


def test_v0_example_signals_on_the_fourth_bar():
    """v0 README: 앞선 세 봉의 평균보다 종가가 높으면 신호를 낸다."""
    results = run(program_of(on("signal up = close > sma(close[1], 3)")), closes(100, 102, 101, 103, 102))
    assert [len(r.drawings) for r in results] == [0, 0, 0, 1, 0]


def test_change_can_be_measured_from_three_places():
    """v0 README: 전 거래일 종가 10,000원, 앞 봉 10,300원, 지금 10,500원."""
    source = on("plot(change_from_prev_close_pct)", "plot(close / close[1] - 100%)", "plot(close - prev_day_close)")
    assert plotted(source, closes(10_300, 10_500), Market(prev={SAMSUNG: 10_000}))[1] == (0.05, 0.019417, 500)


def test_today_starts_over_every_day_but_bars_continue():
    first = bar(SAMSUNG, 0, 71_000, open=70_000, high=72_000, low=69_500, volume=80, value=80 * 71_000)
    second = bar(SAMSUNG, 1, 71_500, volume=20)
    next_day = bar(SAMSUNG, 0, 73_000, day=1, open=74_000, volume=5)
    names = ("day_open", "day_high", "day_low", "day_volume", "day_traded_value", "vwap", "close[1]")
    values = plotted(on(*(f"plot({n})" for n in names)), [first, second, next_day])
    assert values[0] == (70_000, 72_000, 69_500, 80, 5_680_000, 71_000, None)
    assert values[1] == (70_000, 72_000, 69_500, 100, 7_110_000, 71_100, 71_000)
    assert values[2] == (74_000, 74_000, 73_000, 5, 365_000, 73_000, 71_500)


def test_todays_values_do_not_reach_back_to_yesterday():
    """close[1] 은 날짜를 넘어 이어지지만, day_high[1] 이 어제 봉이면 오늘 고가가 아니라서 값없음이다."""
    bars = [bar(SAMSUNG, 0, 100, high=130, volume=10), bar(SAMSUNG, 1, 110, volume=10),
            bar(SAMSUNG, 0, 105, day=1, high=107, low=101, volume=20), bar(SAMSUNG, 1, 106, day=1, volume=20),
            bar(SAMSUNG, 2, 109, day=1, volume=10)]
    names = ("day_open", "day_high", "day_low", "day_volume", "day_traded_value", "vwap")
    before = plotted(on(*(f"plot({n}[1])" for n in names)), bars)
    assert before == [(None,) * 6, (100, 130, 100, 10, 1_000, 100), (None,) * 6, (105, 107, 101, 20, 2_100, 105),
                      (105, 107, 101, 40, 4_220, 105.5)]
    two = plotted(on("plot(day_high[2])", "plot(close[2])", "x = day_low[1]", "plot(x[1])"), bars)
    assert two == [(None,) * 3, (None,) * 3, (None, 100, None), (None, 110, None), (107, 105, 101)]


def test_yesterdays_high_is_not_a_breakout_today():
    """전에는 오늘 첫 봉이 어제 고가를 넘기만 해도 "오늘 고가를 넘음"이 참이었다."""
    source = on("signal up = crosses_above(close, day_high[1])", every="5m")
    yesterday = [bar(SAMSUNG, 0, 100), bar(SAMSUNG, 5, 99), bar(SAMSUNG, 10, 99)]
    for gap in (1, 4):  # 이어진 날과, 며칠 쉬고 온 날
        today = [bar(SAMSUNG, minute, price, day=gap) for minute, price in ((0, 120), (5, 121), (10, 119), (15, 122))]
        results = run(program_of(source), yesterday + today)
        assert [bool(r.drawings and r.drawings[0].value) for r in results] == [False] * 6 + [True]


def test_todays_bars_are_counted_per_stock_and_without_the_failed_ones():
    source = THREE + on("x = 100KRW / (a.close - 101KRW)", "plot(a.day_high[1])", "plot(a.day_high[2])", "plot(b.day_high[1])")
    steps = [[bar(HYNIX, 0, 90), bar(HANMI, 0, 50)], [bar(HYNIX, 1, 95), bar(HANMI, 1, 55)],
             [bar(HYNIX, 0, 110, day=1)], [bar(HYNIX, 1, 101, day=1, high=140)], [bar(HYNIX, 2, 120, day=1)],
             [bar(HYNIX, 3, 121, day=1), bar(HANMI, 3, 60, day=1)], [bar(HANMI, 4, 61, day=1)]]
    results = run(program_of(source), steps)
    assert [bool(r.error) for r in results] == [n == 3 for n in range(7)]
    values = [tuple(d.value for d in r.drawings) for r in results if not r.error]
    assert values[2:4] == [(None, None), (110, None)]  # 버린 봉(101원)은 세지 않는다
    assert [v[-1] for v in values[4:]] == [None, 60]


def test_price_limits_are_what_the_engine_uses_for_orders():
    """상장 첫날처럼 폭이 다른 날이 있어서 전일 종가로 다시 계산하지 않는다. 읽지 않는 코드는 묻지도 않는다."""
    source = on("plot(upper_limit_price)", "plot(lower_limit_price)")
    assert plotted(source, closes(10_000), Market(prev={SAMSUNG: 9_990})) == [(12_980, 7_000)]

    class FirstDay(Market):
        def price_limits(self, symbol):
            return 6_000, 40_000

    assert plotted(source, closes(10_000), FirstDay(prev={SAMSUNG: 10_000})) == [(40_000, 6_000)]
    assert plotted(source, closes(10_000)) == [(None, None)]

    class Unasked(Market):
        def price_limits(self, symbol):
            raise AssertionError("읽지 않는 값을 물었다")

    assert plotted(on("plot(close)"), closes(10_000), Unasked()) == [(10_000,)]


def test_position_values():
    source = on(*(f"plot(position(stock).{n})" for n in ("quantity", "avg_price", "return_pct")),
                "signal long = position(stock).held >= 30m")
    held = PositionView(10, 100_000 * 1_000_000, opened_at=closes(0)[0].t - 29 * 60)
    results = run(program_of(source), closes(103_000), Market(positions={SAMSUNG: held}))
    assert [d.value for d in results[0].drawings] == [10, 100_000, 0.03, True]
    assert plotted(source, closes(103_000)) == [(0, None, None)]


@pytest.mark.parametrize("text", [
    "close[3]", "sma(close, 5)", "sma(close[2], 5)", "stdev(volume, 6)", "sma(close, 4)[3]", "highest(high[1], 20)",
    "sma(close, 3) - lowest(low, 9)",
])
def test_warmup_is_the_first_bar_with_a_value(text):
    program = program_of(on(f"plot({text})"))
    values = [r.drawings[0].value for r in run(program, closes(*range(100, 130)))]
    assert values.index(next(v for v in values if v is not None)) + 1 == program.warmup_bars


@pytest.mark.parametrize("text", ["ema(close, 20)", "rsi(close, 14)", "ema(sma(close, 3), 9)[2]", "ema(rsi(close, 5), 4)"])
def test_after_the_warmup_the_start_does_not_matter(text):
    """ema 와 rsi 는 앞의 값을 이어받는다. 준비할 봉을 넣은 뒤에는 훨씬 앞에서 시작한 것과 표시하는 자리까지 같아야 한다."""
    dice = random.Random(14)
    price, prices = 170_000, []
    for _ in range(900):
        price += dice.choice((-500, -100, 0, 100, 500))
        prices.append(price)
    program = program_of(on(f"plot({text})"))
    late = 900 - program.warmup_bars - 50
    whole, short = ([r.drawings[0].value for r in run(program, closes(*prices))][-50:],
                    [r.drawings[0].value for r in run(program, closes(*prices[late:]))][-50:])
    assert late > 300 and max(abs(a - b) for a, b in zip(whole, short, strict=True)) < 0.05


# ---- 오류가 난 봉 ---------------------------------------------------------------


def test_a_failed_bar_leaves_nothing_behind_but_todays_totals():
    source = on("x = 100KRW / (close - 101KRW)", "plot(sma(close, 2))", "plot(close[1])", "plot(day_volume)",
                "signal up = crosses_above(close, 100KRW)")
    first, failed, third = run(program_of(source), closes(100, 101, 103))
    assert failed.error == "2행: 0으로 나눌 수 없어요." and not failed.drawings
    assert [d.value for d in first.drawings] == [None, None, 10]
    assert [d.value for d in third.drawings] == [101.5, 100, 30, True]  # 101원 봉은 없던 것이 되고, 거래량만 오늘에 더해졌다


def test_a_failed_bar_stays_forgotten_when_the_day_changes():
    """날이 바뀌면 지금 값을 새로 읽는다. 그때도 버린 봉(09:06에 닫힌 b)이 아니라 그 앞의 봉(09:01)에서 읽어야 한다."""
    source = THREE + on("x = 100KRW / (b.close - 101KRW)", "highlight(a.bar_open_time[1] >= b.bar_close_time)")
    steps = [bar(HANMI, 0, 100), bar(HYNIX, 1, 100), bar(HANMI, 5, 101), bar(HYNIX, 0, 100, day=1)]
    results = run(program_of(source), steps)
    assert [bool(r.error) for r in results] == [False, False, True, False]
    assert [d.value for d in results[3].drawings] == [True]


def test_a_number_beyond_64_bits_fails_the_bar():
    results = run(program_of(on("plot(close * 90000000000)")), closes(100, 200))
    assert [r.error for r in results] == ["", "2행: 숫자가 너무 커서 계산할 수 없어요."]


def test_skipped_conditions_cannot_fail_but_indicators_always_run():
    skipped = on("signal up = close > 1000KRW and 100KRW / (close - 101KRW) > 1%")
    assert [r.error for r in run(program_of(skipped), closes(101))] == [""]
    indicator = on("signal up = close > 1000KRW and ema(100KRW / (close - 101KRW), 2) > 1%")
    assert [bool(r.error) for r in run(program_of(indicator), closes(101))] == [True]


def test_a_name_inside_a_skipped_if_is_calculated_only_for_an_indicator_that_moves():
    """교차는 두 종목 모두에 새 봉이 있어야 움직인다. 둘째 봉에서는 x 를 쓸 곳이 없어서 0 으로 나눌 일도 없다."""
    source = THREE + on("if a.close > 1000KRW {", "    x = 100KRW / (a.close - b.close)",
                        "    signal up = crosses_above(x, 1%)", "}")
    steps = [[bar(HYNIX, 0, 100), bar(HANMI, 0, 90)], [bar(HANMI, 1, 100)], [bar(HYNIX, 2, 100), bar(HANMI, 2, 100)]]
    assert [r.error for r in run(program_of(source), steps)] == ["", "", "7행: 0으로 나눌 수 없어요."]


def test_bars_must_come_in_order():
    vm = VM(program_of(on("plot(close)")))
    vm.step(120, {}, Market(), frozenset())
    with pytest.raises(ValueError):
        vm.step(120, {}, Market(), frozenset())


# ---- 여러 종목 -----------------------------------------------------------------

BUY_TWO = ("plot(count(all where close > open))", "if a.close > 0KRW {", "    buy(top(all, 2, by=volume), 1shares)",
           "}", "stop_loss(all, 2%)")


def rising(symbol: str, minute: int, volume: int, close: int = 110) -> Bar:
    return bar(symbol, minute, close, open=100, volume=volume)


def test_members_that_may_not_be_traded_today_are_out_of_the_set():
    program = program_of(THREE + on(*BUY_TWO))
    bars = [rising(HYNIX, 0, 1), rising(HANMI, 0, 2), rising(SAMSUNG, 0, 9)]
    everyone, without = run(program, [bars])[0], run(program, [bars], active={HYNIX, HANMI})[0]
    assert (everyone.drawings[0].value, [i.symbol for i in everyone.intents]) == (3, [SAMSUNG, HANMI])
    assert (without.drawings[0].value, [i.symbol for i in without.intents]) == (2, [HANMI, HYNIX])


def test_ranking_breaks_ties_by_code_and_skips_the_unknown():
    program = program_of(THREE + on("if a.close > 0KRW { buy(top(all, 2, by=close - close[1]), 1shares) }",
                                    "stop_loss(all, 2%)"))
    steps = [[rising(HYNIX, 0, 1), rising(HANMI, 0, 1)],
             [rising(HYNIX, 1, 1), rising(HANMI, 1, 1), rising(SAMSUNG, 1, 1)]]
    assert [[i.symbol for i in r.intents] for r in run(program, steps)] == [[], [HYNIX, HANMI]]  # 삼성전자는 앞 봉이 없다


def test_an_error_in_a_member_outside_the_set_does_not_matter():
    """그날 살 수 없는 종목 때문에 봉을 버리지 않는다. 지표는 계속 갱신해 두어서, 살 수 있게 된 날 바로 쓴다."""
    condition = "sma(close, 2) > 100KRW and ema(volume / (volume - 7shares), 1) > 0%"
    program = program_of(THREE + on(f"if a.close > 0KRW {{ buy(top(all where {condition}, 3, by=close), 1shares) }}",
                                    "stop_loss(all, 2%)"))
    steps = [[rising(s, m, v) for s, v in ((HYNIX, 1), (HANMI, 9), (SAMSUNG, volume))]
             for m, volume in enumerate((8, 7, 8))]
    outside = run(program, steps, active={HYNIX, HANMI})
    assert [r.error for r in outside] == ["", "", ""] and [i.symbol for i in outside[2].intents] == [HANMI]
    assert [bool(r.error) for r in run(program, steps)] == [False, True, False]


def test_an_indicator_of_a_member_also_moves_with_the_other_stock_it_reads():
    """하이닉스와 한미반도체의 차이는 0, 10, 20, 30, 50원이다. 한미반도체에 새 봉이 없던 둘째와 셋째 봉도 센다."""
    average = "sma(close - a.close, 2)"
    source = THREE + on(*(f"signal {name} = count(all where {average} == {won}KRW) == 1"
                          for name, won in (("both", 25), ("alone", 15), ("last", 40))))
    prices = [(100, 100), (90, None), (80, None), (None, 110), (70, 120)]
    steps = [[bar(s, m, p) for s, p in ((HYNIX, a), (HANMI, b)) if p] for m, (a, b) in enumerate(prices)]
    program = program_of(source)
    names = {p.id: p.name for p in program.plots}
    assert [[names[d.id] for d in r.drawings] for r in run(program, steps)] == [[], [], [], ["both"], ["last"]]


def test_a_stock_without_a_new_bar_neither_crosses_nor_trades():
    source = THREE + on("signal up = crosses_above(b.close, 100KRW)", "if a.close > 0KRW { buy(b, 1shares) }",
                        "stop_loss(b, 2%)")
    steps = [[bar(HYNIX, 0, 100), bar(HANMI, 0, 99)], [bar(HYNIX, 1, 100)], [bar(HANMI, 2, 101)], [bar(HYNIX, 3, 100)]]
    results = run(program_of(source), steps)
    assert [len(r.drawings) for r in results] == [0, 0, 1, 0]
    assert [[(i.symbol, i.signal_price) for i in r.intents] for r in results] == [[(HANMI, 99)], [], [(HANMI, 101)], []]


# ---- 주문과 그림 ----------------------------------------------------------------


def test_intents_carry_everything_the_order_says():
    source = on("if close > open {", "    buy(stock, 3shares, max_slip=0.7%)", "}", "if close < open {",
                "    sell(stock, 50%, if_unfilled=reprice)", "}", "stop_loss(stock, 2%)")
    up, down = run(program_of(source), [bar(SAMSUNG, 0, 110, open=100), bar(SAMSUNG, 1, 90, open=100)])
    (buy,), (sell,) = up.intents, down.intents
    assert buy == Intent("buy", SAMSUNG, 110, 7_000, buy.rule, line=3, quantity=3, if_unfilled="alert")
    assert sell == Intent("sell", SAMSUNG, 90, 10_000, sell.rule, line=6, fraction_micro=500_000, if_unfilled="reprice")
    assert buy.rule != sell.rule  # 안 쓴 max_slip 은 팔 때 1%다


def test_alert_rings_only_when_a_known_false_turns_true():
    program = program_of(on('alert(close > close[1], "오름")'))
    results = run(program, closes(10, 11, 10, 12, 13, 12, 13))  # 두 번째 봉은 처음으로 안 상태라 울리지 않는다
    assert [[text for _, text in r.alerts] for r in results] == [[], [], [], ["오름"], [], [], ["오름"]]


def test_a_skipped_if_breaks_its_lines_and_resets_its_alerts():
    source = on("if close > 100KRW {", "    plot(close)", '    alert(close > open, "양봉")', "}")
    bars = [bar(SAMSUNG, m, c, open=o)
            for m, (c, o) in enumerate([(101, 102), (103, 102), (104, 102), (99, 98), (105, 102)])]
    results = run(program_of(source), bars)
    assert [r.drawings[0].value for r in results] == [101, 103, 104, None, 105]
    assert [len(r.alerts) for r in results] == [0, 1, 0, 0, 1]


# ---- 속도 --------------------------------------------------------------------


def test_a_fifteen_stock_strategy_is_fast_enough_for_a_backtest():
    """22거래일은 8,600봉쯤이다. 한 봉에 1ms 안쪽이어야 몇 초 안에 끝난다. 평소에는 0.1ms 남짓 걸린다."""
    names = [s.name for s in env().universe.by_symbol.values()][:15]
    head = "all = [" + ", ".join(f'stock("{n}")' for n in names) + "]\n"
    program = program_of(head + on(
        "picks = all where volume > sma(volume[1], 20) * 3 and crosses_above(close, highest(high[1], 20))",
        "if count(all where close > open) > 3 { buy(top(picks, 2, by=volume), 1shares) }",
        "stop_loss(all, 2%)"))
    steps = [[bar(s, m, 1_000 + (m * k) % 37, volume=1 + (m + k) % 11) for k, s in enumerate(program.symbols)]
             for m in range(390)]
    began = time.process_time()  # 컴퓨터가 다른 일로 바빠도 달라지지 않는 시간
    assert not any(r.error for r in run(program, steps))
    assert (time.process_time() - began) / len(steps) < 0.001
