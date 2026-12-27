"""데모에서 더한 문법과 컴파일러의 약속을 문서만 읽고 확인한다. 기대값은 문서의 숫자이거나 손으로 계산한 것이다.

주석의 문서 이름은 test_spec_v0.py 와 같다. [데모 N장]은 docs/alchemy.md, [엔진]은 docs/engine.md 다.
관계, 가격, 거래량은 모두 시험하려고 지어낸 값이다.
"""
import random
import re
import statistics
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import date
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest

from app.contracts import (
    MICRO, Bar, Card, Chip, CompileResult, Diagnostic, Guards, Limits, PositionView, Span, StepResult,
)
from spec_env import (
    DAY, ENV, HANMI, HYNIX, JUSUNG, NEXT_DAY, PRICES, SAMSUNG, TECHWING, TYPE_CODES, FakeContext, accept, bar, candles,
    code, compile_alchemy, cut, draw, edited, errors, micro, misjudged, mistakes, reject, repaired, replay, truth,
    utf16, values,
)

DOC = (Path(__file__).resolve().parents[2] / "docs" / "alchemy.md").read_text(encoding="utf-8")
# [데모 1장]의 예시 두 개를 문서에서 그대로 읽는다. 문서와 구현이 어긋나면 여기서 걸린다.
FOLLOW, SUPPLY = [block for block in re.findall(r"```text\n(.*?)```", DOC, re.S) if "on bar_close" in block][:2]

LEADER, TARGET, SUPPLIERS = 'leader = stock("SK하이닉스")', 'target = stock("한미반도체")', "targets = leader.suppliers"
KNOWN_SINCE = {JUSUNG: date(2026, 12, 10), HANMI: date(2023, 9, 1), TECHWING: date(2024, 3, 15)}  # spec_env 의 관계
UP, DOWN = dict(open=100, close=110), dict(open=110, close=100)
HELD = FakeContext(positions={HANMI: PositionView(quantity=10, avg_price_micro=100_000 * MICRO, opened_at=0)})


def strategy(order: str = "buy(target, 10shares)", when: str = "target.close > target.open",
             rest: Sequence[str] = ("stop_loss(target, 1.5%)",), top: Sequence[str] = (TARGET,)) -> str:
    """조건 하나로 사는 가장 짧은 전략. 시험마다 필요한 곳만 바꿔 쓴다."""
    return code(f"if {when} {{ {order} }}", *rest, top=top)


# ---- [데모 1장] 문서의 예시 ----


def test_first_example_is_the_strategy_it_describes():
    program = accept(FOLLOW)
    assert (program.name, program.interval, program.uses_index) == ("하이닉스 따라 사기", 1, True)
    assert (set(program.symbols), program.trade_symbols, dict(program.since)) == ({HYNIX, HANMI}, (HANMI,), {})
    assert program.guards == Guards(daily_loss_limit=30_000)
    exits = {rule.kind: (rule.symbols, rule.value_micro) for rule in program.exits}
    assert exits == {"take_profit": ({HANMI}, 30_000), "stop_loss": ({HANMI}, 15_000)}
    accept(FOLLOW, replace(ENV, symbol=None, price_of=lambda _symbol: None))  # 차트에 띄운 종목과 가격은 없어도 된다


def test_second_example_trades_every_known_supplier():
    program = accept(SUPPLY)
    assert (set(program.symbols), set(program.trade_symbols)) == ({HYNIX, *KNOWN_SINCE}, set(KNOWN_SINCE))
    assert dict(program.since) == KNOWN_SINCE
    assert {rule.kind: rule.symbols for rule in program.exits} == dict.fromkeys(
        ("take_profit", "stop_loss"), set(KNOWN_SINCE))


SURGE = 21  # 하이닉스가 급등하는 분. 앞에 봉이 21개 있어야 바로 앞 봉에도 20봉 고점이 있다
CALM = FakeContext(prev={HYNIX: 200_000, HANMI: 100_000}, index={"KOSPI": 1_000})


def follow_day(delay: int) -> list[list[Bar]]:
    """SURGE 분에만 하이닉스의 거래량이 평소의 3배를 넘으며 3% 오르고, delay 분 뒤에 한미반도체가 20봉 고점을 넘는다."""
    steps = []
    for minute in range(SURGE + 14):
        leader = 206_000 if minute >= SURGE else 200_000
        target, high = (100_200, 100_200) if minute >= SURGE + delay else (100_000, 100_100)
        steps.append([bar(minute, leader, volume=301 if minute == SURGE else 100, symbol=HYNIX),
                      bar(minute, target, high=high, symbol=HANMI)])
    return steps


def test_first_example_buys_once_within_ten_minutes():
    """within 의 창은 (지금−10분, 지금]이다. 같은 봉은 들어가고 정확히 10분 전 봉은 빠진다."""
    bought = {delay: replay(FOLLOW, follow_day(delay), CALM).bought() for delay in (0, 3, 9, 10)}
    assert bought == {0: [(SURGE + 1, HANMI)], 3: [(SURGE + 4, HANMI)], 9: [(SURGE + 10, HANMI)], 10: []}


def test_first_example_order_and_highlight():
    run = replay(FOLLOW, follow_day(3), CALM)
    [(_, order)] = run.orders()
    assert (order.side, order.signal_price, order.max_slip_micro) == ("buy", 100_200, 5_000)  # 그 봉의 종가, 0.5%
    assert (order.quantity, order.amount, order.fraction_micro) == (10, None, None)
    assert order.line == FOLLOW[:FOLLOW.index("buy(")].count("\n") + 1
    [highlight] = [plot for plot in run.program.plots if plot.kind == "highlight"]
    assert highlight.symbols == (HYNIX,)  # trigger 는 하이닉스만 읽는다
    assert [minute for minute, value in enumerate(run.drawn(highlight)) if value is True] == [SURGE]


def test_first_example_needs_every_condition():
    """코스피가 오르지 않았거나 모르면, 이미 갖고 있거나 주문이 나가 있으면 사지 않는다."""
    pending = PositionView(quantity=0, avg_price_micro=0, opened_at=0, pending=True)
    for change in (dict(index={"KOSPI": 0}), dict(index={}), dict(positions=HELD.positions),
                   dict(positions={HANMI: pending})):
        assert replay(FOLLOW, follow_day(3), replace(CALM, **change)).orders() == [], change


def supply_day(volumes: dict[str, int]) -> list[list[Bar]]:
    """SURGE 분에 하이닉스가 3% 오르고 공급사가 모두 20봉 고점을 넘는다. 그때의 거래량만 다르고 평소에는 100주다."""
    quiet = [[bar(minute, 200_000, symbol=HYNIX),
              *(bar(minute, PRICES[s], high=PRICES[s] + 100, symbol=s) for s in volumes)] for minute in range(SURGE)]
    return [*quiet, [bar(SURGE, 206_000, symbol=HYNIX),
                     *(bar(SURGE, PRICES[s] + 200, volume=volume, symbol=s) for s, volume in volumes.items())]]


@pytest.mark.parametrize("volumes, active, expected", [
    ({HANMI: 1_000, JUSUNG: 2_000, TECHWING: 3_000}, KNOWN_SINCE, {TECHWING, JUSUNG}),
    ({HANMI: 1_000, JUSUNG: 1_000, TECHWING: 1_000}, KNOWN_SINCE, {JUSUNG, HANMI}),  # 036930, 042700, 089030 순서
    ({HANMI: 1_000, JUSUNG: 300, TECHWING: 300}, KNOWN_SINCE, {HANMI}),  # 정확히 3배는 넘은 것이 아니다
    ({HANMI: 1_000, JUSUNG: 2_000, TECHWING: 3_000}, {HANMI, JUSUNG}, {JUSUNG, HANMI}),
], ids=["largest-volume", "tie-by-code", "fewer-than-two", "relation-not-known-yet"])
def test_second_example_buys_the_two_busiest_suppliers(volumes, active, expected):
    run = replay(SUPPLY, supply_day(volumes), CALM, active=active)
    assert sorted(run.bought()) == sorted((SURGE + 1, symbol) for symbol in expected)
    assert len({order.rule for _, order in run.orders()}) == 1  # 한 주문 문장에서 나온 주문


# ---- [데모 2장] 문법 ----


def test_line_starting_with_and_or_where_continues_the_line_above():
    bars = [bar(0, **UP), bar(1, **DOWN, volume=300), bar(2, **UP, volume=300), bar(3, **DOWN)]
    run = replay(code("signal both = close > open", "    and volume > 200shares",
                      "signal either = close > open", "    or volume > 200shares"), bars)
    assert (run.fired("both"), run.fired("either")) == ([3], [1, 2, 3])
    source = code("rising = targets", "    where close > open",
                  "if count(rising) > 0 { buy(top(rising, 3, by=volume), 1shares) }", "stop_loss(targets, 2%)",
                  top=(LEADER, SUPPLIERS))
    step = [bar(0, 100, symbol=HYNIX), bar(0, **UP, symbol=HANMI), bar(0, **DOWN, symbol=JUSUNG)]
    assert replay(source, [step]).bought() == [(1, HANMI)]


def test_functions_are_expanded_where_they_are_called():
    top = ("fn gap(a, b) = (a - b) / b", "fn surge(x, n) = x > sma(x[1], n) * 2")
    gaps = {"gap(high, low) == 37.5%": True, "gap(close, open) == 11.1111%": True}  # 30/80, 10/90
    assert mistakes(gaps, top=top) == {}
    bars = [bar(0, 100), bar(1, 100), bar(2, 100, volume=300), bar(3, 300)]
    run = replay(code("signal busy = surge(volume, 2)", "signal jump = surge(close, 2)", top=top), bars)
    assert (run.fired("busy"), run.fired("jump")) == ([3], [4])  # 부른 자리마다 평균을 따로 센다


def test_function_mistakes():
    reject(code("x = f(close)", top=("fn f(a) = f(a)",)))  # 재귀
    reject(code("x = f(close)", top=("fn f(a) = g(a)", "fn g(a) = f(a)")))
    reject(code("x = gap(close)", top=("fn gap(a, b) = (a - b) / b",)), *TYPE_CODES)


def test_constants_may_stand_above_the_handler():
    top = ("bars = 3", "rate = 3%")
    assert values("sma(close, bars) + close * rate", candles(100, 100, 100), top=top) == [None, None, 103]


def test_ifs_may_be_nested():
    source = code("if target.close > target.open {", "    if target.volume > 200shares {",
                  "        buy(target, 1shares)", "    }", "}", "stop_loss(target, 2%)", top=(TARGET,))
    bars = [bar(minute, **move, volume=volume, symbol=HANMI)
            for minute, (move, volume) in enumerate([(UP, 100), (UP, 300), (DOWN, 300)])]
    assert replay(source, bars).bought() == [(2, HANMI)]


def test_strategy_name_is_kept_as_written():
    result = compile_alchemy('strategy "따라 \\"사기\\" // 2"\n' + strategy(), ENV)
    assert (result.name, result.program.name) == ('따라 "사기" // 2',) * 2


# ---- [데모 3장] 종목과 관계 ----


def test_stock_by_name_and_by_code_is_the_same():
    assert accept(strategy()).trade_symbols == accept(strategy().replace("한미반도체", HANMI)).trade_symbols == (HANMI,)


def test_unknown_stock_suggests_a_similar_name():
    error = reject(strategy().replace("한미반도체", "한미반도채"), "E_STOCK")
    assert "한미반도체" in " ".join([error.message, error.hint, *(e.text for fix in error.fixes for e in fix.edits)])


def test_stock_without_market_data_is_rejected():
    reject(strategy(), "E_STOCK", env=replace(ENV, has_data=lambda symbol: symbol != HANMI))


def counting(*top: str) -> str:
    """targets 라는 묶음을 세기만 하는 프로그램."""
    return code("signal any = count(targets) > 0", top=top)


def test_list_holds_one_to_thirty_different_stocks():
    def many(*stocks: str) -> str:
        return counting(f"targets = [{', '.join(f'stock("{s}")' for s in stocks)}]")

    symbols = sorted(ENV.universe.by_symbol)[:31]
    accept(many(symbols[0]))
    accept(many(*symbols[:30]))
    assert misjudged([many(*symbols), many("한미반도체", "테크윙", "042700"), many()]) == {}  # 31개, 이름과 코드로 두 번, 0개


def test_theme_members_and_unknown_themes():
    since = dict(accept(counting('targets = theme("HBM").members')).since)
    assert since == {HYNIX: date(2022, 6, 1), HANMI: date(2022, 6, 1)}
    error = reject(counting('targets = theme("없는테마").members'), "E_GRAPH")
    assert all(name in error.message + error.hint for name in ("HBM", "유리기판"))  # 있는 테마 목록


def test_market_index_has_one_field():
    known = FakeContext(index={"KOSPI": 1_000, "KOSDAQ": -2_500})
    assert mistakes({
        "close > 0KRW and kospi.change_from_prev_close_pct == 0.1%": True,
        "close > 0KRW and kosdaq.change_from_prev_close_pct == -0.25%": True,
    }, ctx=known) == {}
    assert truth("close > 0KRW and kospi.change_from_prev_close_pct > 0%") is None  # 지수를 모르는 때
    reject(code("signal up = kospi.close > 0KRW"))


def test_bare_field_needs_exactly_one_stock():
    """종목을 선언하면 close 만으로는 어느 종목인지 모른다. 선언하지 않으면 차트에 띄운 종목이고 이름은 stock 이다."""
    reject(code("signal up = close > open", top=(TARGET,)), "E_NAME")
    source = code("if close > open { buy(stock, 10shares) }", "stop_loss(stock, 1.5%)")
    assert replay(source, [bar(0, **UP)]).bought() == [(1, SAMSUNG)]


def test_where_and_count_skip_stocks_without_a_new_bar_or_relation():
    """둘 이상 올라야 산다. 셋째 분부터 테크윙은 체결이 없다. 바로 앞 봉은 올랐지만 셋째 분에는 세지 않는다."""
    source = code("rising = targets where close > open",
                  "if count(rising) >= 2 { buy(top(rising, 3, by=volume), 1shares) }", "stop_loss(targets, 2%)",
                  top=(LEADER, SUPPLIERS))
    minutes = [{HANMI: UP, JUSUNG: DOWN, TECHWING: DOWN}, {HANMI: UP, JUSUNG: DOWN, TECHWING: UP},
               {HANMI: UP, JUSUNG: DOWN}, {HANMI: UP, JUSUNG: UP}]
    steps = [[bar(minute, 100, symbol=HYNIX), *(bar(minute, **move, symbol=s) for s, move in moves.items())]
             for minute, moves in enumerate(minutes)]
    assert sorted(replay(source, steps).bought()) == [(2, HANMI), (2, TECHWING), (4, JUSUNG), (4, HANMI)]
    assert sorted(replay(source, steps, active={HANMI, JUSUNG}).bought()) == [(4, JUSUNG), (4, HANMI)]


def test_top_passes_over_stocks_it_cannot_buy_now():
    """첫 분에는 앞 봉이 없어 순서를 매길 수 없다. 셋째 분에는 1등이던 테크윙이 체결이 없으므로 자리를 다음 종목에 넘긴다."""
    source = code("if leader.close > 0KRW { buy(top(targets, 2, by=volume[1]), 1shares) }", "stop_loss(targets, 2%)",
                  top=(LEADER, SUPPLIERS))
    volumes = {TECHWING: 900, JUSUNG: 500, HANMI: 300}
    steps = [[bar(minute, 100, symbol=HYNIX), *(bar(minute, 100, volume=volume, symbol=s)
                                                for s, volume in volumes.items() if (s, minute) != (TECHWING, 2))]
             for minute in range(3)]
    assert replay(source, steps).bought() == [(2, TECHWING), (2, JUSUNG), (3, JUSUNG), (3, HANMI)]


def test_a_set_that_is_only_counted_holds_the_relations_known_that_day():
    """주성엔지니어링이 공급사로 알려진 날은 12월 10일이다. 사지 않는 묶음도 그날부터 세고, 새 봉이 없는 테크윙도 센다."""
    source = code("signal two = count(targets) == 2", "signal three = count(targets) == 3", top=(LEADER, SUPPLIERS))
    steps = [[bar(0, 100, symbol=symbol, day=date(2026, 12, day)) for symbol in (HYNIX, HANMI)] for day in (9, 10)]
    run = replay(source, steps)
    assert (run.fired("two"), run.fired("three")) == ([1], [2])


def test_related_stocks_without_market_data_are_left_out_with_a_warning():
    source = counting(LEADER, SUPPLIERS)
    result = compile_alchemy(source, replace(ENV, has_data=lambda symbol: symbol != JUSUNG))
    [warning] = result.diagnostics
    assert (warning.code, "주성엔지니어링" in warning.message) == ("W_NO_DATA", True)
    assert set(result.program.symbols) == {HYNIX, HANMI, TECHWING}
    reject(source, "E_GRAPH", env=replace(ENV, has_data=lambda symbol: symbol == HYNIX))  # 남는 종목이 없다


@pytest.mark.parametrize("also_known_as", [
    'target = stock("주성엔지니어링")',  # 이름으로 적은 종목은 언제나 쓸 수 있다
    'others = theme("유리기판").members',  # 다른 관계로는 2025년부터 알려져 있다
], ids=["by-name", "by-an-older-relation"])
def test_a_set_never_holds_a_stock_before_its_own_relation_was_known(also_known_as):
    """주성엔지니어링이 공급사로 알려진 날은 12월 10일이다. 같은 종목을 다른 길로 알고 있어도 공급사 묶음에는 그날부터 든다."""
    source = code("signal all = count(targets) >= 3",
                  "if leader.close > 0KRW { buy(top(targets, 3, by=volume), 1shares) }", "stop_loss(targets, 2%)",
                  top=(LEADER, also_known_as, SUPPLIERS))
    program = accept(source)
    bought = {}
    for day in (date(2026, 12, 9), date(2026, 12, 10)):
        active = [s for s in program.trade_symbols if program.since.get(s, day) <= day]  # 엔진이 날마다 정하는 값
        step = [bar(0, 200_000, symbol=HYNIX, day=day), *(bar(0, PRICES[s], symbol=s, day=day) for s in KNOWN_SINCE)]
        run = replay(source, [step], active=active)
        bought[day.day] = {symbol for _, symbol in run.bought()}, run.fired("all")
    assert bought == {9: ({HANMI, TECHWING}, []), 10: ({HANMI, TECHWING, JUSUNG}, [1])}


def test_ranking_counts_the_bars_before_the_if_passed():
    """[데모 9장] 지표는 조건을 평가하든 말든 갱신한다. 3봉 평균은 한미반도체 633주, 주성 167주, 테크윙 133주다."""
    source = code("if leader.close > leader.open { buy(top(targets, 1, by=sma(volume, 3)), 1shares) }",
                  "stop_loss(targets, 2%)", top=(LEADER, SUPPLIERS))
    volumes = {HANMI: (900, 900, 900, 100), JUSUNG: (100, 100, 100, 300), TECHWING: (100, 100, 100, 200)}
    steps = [[bar(minute, **(UP if minute == 3 else DOWN), symbol=HYNIX),
              *(bar(minute, 100, volume=by_minute[minute], symbol=s) for s, by_minute in volumes.items())]
             for minute in range(4)]
    assert replay(source, steps).bought() == [(4, HANMI)]


# ---- [데모 9장] 여러 종목의 봉 이력 ----


def test_each_stock_counts_only_its_own_bars():
    """한미반도체는 셋째 분에 체결이 없다. 그 분에는 바로 앞 봉의 값을 읽고, 이력에는 봉을 더하지 않는다."""
    source = code("signal above = leader.close > target.close", draw("target.close[2]", "둘 앞"),
                  draw("sma(target.close, 3)", "평균"), top=(LEADER, TARGET))
    run = replay(source, [
        [bar(0, 150, symbol=HYNIX), bar(0, 100, symbol=HANMI)],
        [bar(1, 250, symbol=HYNIX), bar(1, 200, symbol=HANMI)],
        [bar(2, 250, symbol=HYNIX)],
        [bar(3, 250, symbol=HYNIX), bar(3, 300, symbol=HANMI)],
    ])
    assert run.fired("above") == [1, 2, 3]  # 셋째 분은 250 > 200
    assert (run.drawn(run.plot("둘 앞"))[3], run.drawn(run.plot("평균"))[3]) == (100, 200)


def test_stock_without_a_new_bar_neither_crosses_nor_trades():
    """한미반도체는 둘째 분에 110원을 넘고, 셋째 분에는 체결이 없다."""
    source = code("line = target.close * 0 + 110KRW",
                  "if crosses_above(target.close, line) { buy(leader, 1shares) }",
                  "if leader.close > leader.open { buy(target, 1shares) }",
                  "stop_loss(leader, 2%)", "stop_loss(target, 2%)", top=(LEADER, TARGET))
    closes = {0: 100, 1: 120, 3: 130}
    steps = [[bar(minute, **UP, symbol=HYNIX)] for minute in range(4)]
    for minute, close in closes.items():
        steps[minute].append(bar(minute, close, symbol=HANMI))
    assert replay(source, steps).bought() == [(1, HANMI), (2, HYNIX), (2, HANMI), (4, HANMI)]


# ---- [데모 4장] 값 사전 ----


def test_day_fields_accumulate_and_start_over_each_day():
    """앞의 두 봉은 [v0 4장]의 예다. 고가 72,000원과 71,500원, 거래량 80주와 20주."""
    bars = [bar(0, 71_900, 70_000, 72_000, 69_900, volume=80, value=5_720_000),
            bar(1, 71_000, 71_400, 71_500, 70_900, volume=20, value=1_420_000),
            bar(0, 70_600, 70_500, 70_700, 70_400, volume=10, value=706_000, day=NEXT_DAY)]
    expected = {
        "high": [72_000, 71_500, 70_700], "day_high": [72_000, 72_000, 70_700], "day_low": [69_900, 69_900, 70_400],
        "day_open": [70_000, 70_000, 70_500], "volume": [80, 20, 10], "day_volume": [80, 100, 10],
        "day_traded_value": [5_720_000, 7_140_000, 706_000], "vwap": [71_500, 71_400, 70_600],
    }
    assert {name: values(name, bars) for name in expected} == expected


def test_day_fields_are_missing_until_the_first_trade_of_the_day():
    """[v0 4장] 다음 날 첫 분에 한미반도체는 체결이 없다. 이때 어제의 누적을 오늘 것처럼 읽으면 안 된다."""
    source = code("if target.day_volume > 0shares { buy(leader, 1shares) }", "stop_loss(leader, 2%)",
                  top=(LEADER, TARGET))
    both = [[bar(minute, 100, symbol=symbol, day=day) for symbol in (HYNIX, HANMI)]
            for minute, day in ((0, DAY), (0, NEXT_DAY), (1, NEXT_DAY))]
    assert replay(source, [both[0], both[1][:1], both[2]]).bought() == [(1, HYNIX), (3, HYNIX)]


def test_price_limits_come_from_the_previous_close():
    """기준가의 30% 를 호가 단위 미만에서 버린 폭이다. 9,990원이면 2,997원이 아니라 2,990원이다(KRX 규정)."""
    for prev, expected in ((70_000, [49_000, 91_000]), (9_990, [7_000, 12_980]), (None, [None, None])):
        ctx = FakeContext(prev={SAMSUNG: prev} if prev else {})
        limits = [values(name, candles(9_990), ctx=ctx)[0] for name in ("lower_limit_price", "upper_limit_price")]
        assert limits == expected


# ---- [데모 5장] 함수. 정의는 [v0 7장]의 지표 초기화 규칙에 있다 ----


def rounded(value: Fraction | int) -> Fraction:
    """소수 6자리로. Fraction 의 round 도 정확히 절반이면 짝수다."""
    return Fraction(round(value * MICRO), MICRO)


def slow_ema(series: list[int], n: int) -> list[Fraction | None]:
    """처음 n개의 평균에서 시작하고, 새 값의 가중치는 2/(n+1). 봉마다 반올림한 값을 이어 쓴다([데모 9장])."""
    out: list[Fraction | None] = [None] * (n - 1) + [rounded(Fraction(sum(series[:n]), n))]
    for value in series[n:]:
        out.append(rounded(out[-1] + (value - out[-1]) * Fraction(2, n + 1)))
    return out


def slow_rsi(series: list[int], n: int) -> list[Fraction | None]:
    """처음 n개 변화의 평균에서 시작하고, (직전 평균 × (n−1) + 이번 값) ÷ n 으로 이어 간다. 평균도 봉마다 반올림한다."""
    changes = [Fraction(after - before) for before, after in pairwise(series)]
    up, down = (rounded(sum(max(sign * c, 0) for c in changes[:n]) / n) for sign in (1, -1))
    out: list[Fraction | None] = [None] * n + [100 * up / (up + down)]
    for change in changes[n:]:
        up, down = (rounded((mean * (n - 1) + max(sign * change, 0)) / n) for sign, mean in ((1, up), (-1, down)))
        out.append(100 * up / (up + down))
    return out


def slow_stdev(series: list[int], n: int) -> list[float | None]:
    return [None] * (n - 1) + [statistics.pstdev(series[end - n:end]) for end in range(n, len(series) + 1)]


def test_indicators_match_a_slow_reference():
    """소수 여섯째 자리까지 같다."""
    rng = random.Random(1224)
    closes = [rng.randrange(9_000, 11_000) for _ in range(60)]
    for expr, expected in (("ema(close, 5)", slow_ema(closes, 5)), ("rsi(close, 4)", slow_rsi(closes, 4)),
                           ("stdev(close, 6)", slow_stdev(closes, 6))):
        assert micro(values(expr, candles(*closes))) == micro(expected), expr


def test_indicator_examples():
    assert values("ema(close, 3)", candles(100, 102, 104, 106)) == [None, None, 102, 104]  # [v0 7장] 함수 판정 예제
    assert values("rsi(close, 14)", candles(*[100] * 15)) == [None] * 14 + [50]  # [v0 7장] 함수 판정 예제
    assert values("rsi(close, 3)", candles(1, 2, 4, 5, 9)) == [None, None, None, 100, 100]
    assert values("rsi(close, 3)", candles(9, 8, 5, 4, 1)) == [None, None, None, 0, 0]
    assert values("stdev(close, 8)", candles(2, 4, 4, 4, 5, 5, 7, 9)) == [None] * 7 + [2]  # 모집단. 표본이면 2.138 이다


def test_indicators_over_two_stocks_move_when_either_has_a_new_bar():
    """하이닉스 10, 20, 없음, 30원과 한미반도체 1, 없음, 4, 5원. 차이는 9, 19, 16, 25원이고, 한쪽만 체결된 분도 센다."""
    difference = "leader.close - target.close"
    source = code(*(draw(f"{name}({difference}, 2)", name) for name in ("sma", "ema", "rsi")), top=(LEADER, TARGET))
    run = replay(source, [
        [bar(0, 10, symbol=HYNIX), bar(0, 1, symbol=HANMI)],
        [bar(1, 20, symbol=HYNIX)],
        [bar(2, 4, symbol=HANMI)],  # 하이닉스 차트에 그리는 선이라 이 분에는 그리지 않는다([데모 7장])
        [bar(3, 30, symbol=HYNIX), bar(3, 5, symbol=HANMI)],
    ])
    assert {plot.name: run.drawn(plot) for plot in run.program.plots} == {
        "sma": [None, 14, None, 20.5],  # (16 + 25) ÷ 2
        "ema": [None, 14, None, 21.777778],  # 14 → 15.333333 → 21.777778
        "rsi": [None, None, None, 90.322581],  # 오른 평균 5 → 7, 내린 평균 1.5 → 0.75
    }


def test_crossing_between_two_stocks_compares_the_minutes_when_both_traded():
    """하이닉스는 혼자 체결된 둘째 분에 이미 앞섰지만, 둘 다 체결된 넷째 분에 넘어선 것으로 본다."""
    source = code("signal up = crosses_above(leader.close, target.close)", top=(LEADER, TARGET))
    steps = [[bar(0, 10, symbol=HYNIX), bar(0, 20, symbol=HANMI)], [bar(1, 30, symbol=HYNIX)],
             [bar(2, 25, symbol=HANMI)], [bar(3, 31, symbol=HYNIX), bar(3, 26, symbol=HANMI)]]
    assert replay(source, steps).fired("up") == [4]


def test_ema_starts_over_after_a_missing_value():
    """[v0 7장] 입력 결측 뒤에는 다시 준비한다. 넷째 봉의 기준가를 모르면 다섯째부터 셋을 새로 모은다."""
    prices = (100, 102, 104, None, 110, 112, 114, 120)
    ctx = [FakeContext(reference={SAMSUNG: price} if price else {}) for price in prices]
    ema = values("ema(reference_price, 3)", candles(*[1_000] * 8), ctx=ctx)
    assert ema == [None, None, 102, None, None, None, 112, 116]


def test_small_functions():
    bars = [bar(0, 90, open=100), bar(1, 120, open=100)]
    expected = {"abs(close - open)": [10, 20], "min(open, close)": [90, 100], "max(open, close)": [100, 120]}
    assert {expr: values(expr, bars) for expr in expected} == expected
    assert [values(f"{name}(close, close[1])", bars) for name in ("min", "max")] == [[None, 90], [None, 120]]  # [데모 9장]
    reject(code("x = min(close, volume)"), *TYPE_CODES)
    ticks = {1_999: 1, 2_000: 5, 4_995: 5, 5_000: 10, 19_990: 10, 20_000: 50, 49_950: 50, 50_000: 100, 199_900: 100,
             200_000: 500, 499_500: 500, 500_000: 1_000}  # KRX 호가 단위 표의 경계
    assert values("tick_size(close)", candles(*ticks)) == list(ticks.values())


def test_within_looks_back_over_real_time():
    """봉 수가 아니라 (지금−10분, 지금]의 시간을 센다. 첫 봉에서만 참이던 조건이 몇 번째 봉까지 남는지 본다."""
    def near(later: list[Bar], first: int = 0, every: str = "1m") -> list[int]:
        source = code("signal near = within(close > open, 10m)", every=every)
        return replay(source, [bar(first, **UP), *later]).fired("near")

    assert near([bar(minute, **DOWN) for minute in range(1, 12)]) == list(range(1, 11))
    assert near([bar(9, **DOWN), bar(10, **DOWN)]) == [1, 2]  # 사이에 체결이 없어도 같다
    assert near([bar(5, **DOWN), bar(10, **DOWN)], every="5m") == [1, 2]
    assert near([bar(0, **DOWN, day=NEXT_DAY)], first=385) == [1]


def test_within_does_not_know_while_a_missing_bar_is_in_the_window():
    """기준가를 모르는 첫 봉은 값없음이다. 2분 창에서 그 봉이 빠지면 거짓이고, 참인 봉이 있으면 언제나 참이다."""
    unknown, down, up = FakeContext(), FakeContext(reference={SAMSUNG: 200}), FakeContext(reference={SAMSUNG: 50})
    seen = [truth("within(close > reference_price, 2m)", bars=candles(*[100] * len(ctx)), ctx=ctx)
            for ctx in ([unknown], [unknown, down], [unknown, down, down], [unknown, up])]
    assert seen == [None, None, False, True]


def test_within_forgets_a_stock_that_stopped_trading():
    """하이닉스는 첫 봉에서 오르고 체결이 끊긴다. 마지막 봉의 값은 계속 참이지만 10분 뒤 창 안에는 봉이 없다."""
    source = strategy("buy(target, 1shares)", "within(leader.close > leader.open, 10m)", top=(LEADER, TARGET))
    steps = [[bar(minute, 100, symbol=HANMI)] for minute in range(12)]
    steps[0].append(bar(0, **UP, symbol=HYNIX))
    assert replay(source, steps).bought() == [(number, HANMI) for number in range(1, 11)]


def test_between_time_includes_both_ends():
    """09:04, 09:05, 14:50, 14:51 에 닫힌 봉."""
    expr = 'close > 0KRW and between_time("09:05", "14:50")'
    inside = [truth(expr, bars=[bar(minute, 100)]) for minute in (3, 4, 349, 350)]
    assert inside == [False, True, True, False]


def test_holding_and_position():
    def ctx(quantity: int, pending: bool = False) -> FakeContext:
        avg = 100 * MICRO if quantity else 0
        return FakeContext(positions={SAMSUNG: PositionView(quantity, avg, opened_at=0, pending=pending)})

    holding = [truth("close > 0KRW and holding(stock)", ctx=c) for c in (FakeContext(), ctx(10), ctx(0, pending=True))]
    assert holding == [False, True, True]
    assert mistakes({"position(stock).quantity == 10shares": True, "position(stock).avg_price == 100KRW": True,
                     "position(stock).return_pct == 3%": True}, bars=[bar(0, 103)], ctx=ctx(10)) == {}
    assert mistakes({"position(stock).quantity == 0shares": True, "position(stock).avg_price > 0KRW": None,
                     "position(stock).return_pct > -100%": None}) == {}  # 안 갖고 있으면 값없음


def test_time_held_is_compared_with_a_duration():
    [now] = candles(100)
    held = FakeContext(positions={SAMSUNG: PositionView(10, 100 * MICRO, opened_at=now.t + 60 - 30 * 60)})
    assert mistakes({"position(stock).held >= 30m": True, "position(stock).held > 30m": False}, bars=[now],
                    ctx=held) == {}
    reject(code("signal old = position(stock).held >= 30"), "E_UNIT")


# ---- [데모 6장] 주문과 청산 ----


def test_buy_by_shares_or_by_amount():
    orders = {  # 주문 문장: (수량, 금액, 신호 가격보다 비싸게 살 수 있는 폭)
        "buy(target, 10shares)": (10, None, 5_000),
        "buy(target, 10shares, max_slip=0.3%)": (10, None, 3_000),
        "buy(target, 1000000KRW)": (None, 1_000_000, 5_000),
    }
    for order, expected in orders.items():
        [(_, intent)] = replay(strategy(order), [bar(0, **UP, symbol=HANMI)]).orders()
        assert (intent.quantity, intent.amount, intent.max_slip_micro) == expected, order
        assert (intent.side, intent.symbol, intent.signal_price, intent.fraction_micro) == ("buy", HANMI, 110, None)


def test_sell_all_some_or_a_part():
    orders = {  # 주문 문장: (수량, 보유 수량의 비율, 안 팔리면)
        "sell(target)": (None, MICRO, "alert"),
        "sell(target, 5shares)": (5, None, "alert"),
        "sell(target, 50%)": (None, 500_000, "alert"),
        "sell(target, if_unfilled=reprice)": (None, MICRO, "reprice"),
    }
    for order, expected in orders.items():
        source = strategy(when="target.close < target.open",
                          rest=(f"if target.close > target.open {{ {order} }}", "stop_loss(target, 1.5%)"))
        [(_, intent)] = replay(source, [bar(0, **UP, symbol=HANMI)], HELD).orders()
        assert (intent.quantity, intent.fraction_micro, intent.if_unfilled) == expected, order
        assert (intent.side, intent.symbol, intent.signal_price, intent.amount) == ("sell", HANMI, 110, None)
        assert intent.max_slip_micro == 10_000  # 매도의 기본값은 1% ([엔진] 체결 5)


def test_exit_rules():
    for kind, value, value_micro in (("take_profit", "3%", 30_000), ("stop_loss", "1.5%", 15_000),
                                     ("max_hold", "60m", 60 * MICRO)):
        for option, if_unfilled in (("", "alert"), (", if_unfilled=reprice", "reprice")):
            statement = f"{kind}(target, {value}{option})"
            source = strategy(rest=[statement] if kind == "stop_loss" else [statement, "stop_loss(target, 1.5%)"])
            [rule] = [rule for rule in accept(source).exits if rule.kind == kind]
            assert (rule.symbols, rule.value_micro, rule.if_unfilled) == ({HANMI}, value_micro, if_unfilled), statement
            assert (rule.max_slip_micro, rule.line) == (10_000, 4)  # 종목 선언, on, if 다음 줄


def test_orders_follow_the_code_and_keep_their_rule_id():
    sell = "if target.close > target.open { sell(target) }"
    buy = "if leader.close > leader.open { buy(leader, 1shares) }"
    others = ("if target.close < target.open { buy(target, 1shares) }", "stop_loss(leader, 2%)",
              "stop_loss(target, 2%)")
    steps = [[bar(minute, **UP, symbol=HYNIX), bar(minute, **UP, symbol=HANMI)] for minute in range(2)]
    for body, sides in (((sell, buy), ["sell", "buy"]), ((buy, sell), ["buy", "sell"])):
        run = replay(code(*body, *others, top=(LEADER, TARGET)), steps, HELD)
        first, second = (result.intents for result in run.results)
        assert [intent.side for intent in first] == sides
        assert [intent.rule for intent in first] == [intent.rule for intent in second]
        assert len({intent.rule for intent in first}) == 2


def test_missing_condition_does_not_pass_the_if():
    source = strategy(when="target.close > target.close[1]")
    assert replay(source, [bar(0, 100, symbol=HANMI), bar(1, 110, symbol=HANMI)]).bought() == [(2, HANMI)]


def test_order_statements_outside_the_rules():
    orders = ("buy(target)", "buy(target, 10)", "buy(target, 3%)", "buy(target, 1.5shares)",
              "buy(target, 10shares, max_slip=3)", "buy(target, 10shares, if_filled=alert)")
    exits = ("take_profit(target, 3shares)", "max_hold(target, 3%)", "take_profit(target, 3%, if_unfilled=wait)")
    assert misjudged([
        *(strategy(order) for order in orders),
        *(strategy(rest=("stop_loss(target, 1.5%)", rule)) for rule in exits),
        strategy(rest=("stop_loss(target, 60m)",)),
        strategy(rest=("stop_loss(target, 1.5%)", "sell(target)")),  # if 밖의 매도
        strategy("take_profit(target, 3%)"),  # if 안의 청산 규칙
        strategy(when="target.close"),  # 조건이 아닌 값
    ]) == {}


def test_guards_are_read_and_checked():
    guards = ("guard daily_loss_limit = 30000KRW", "guard daily_buy_limit = 3000000KRW",
              "guard max_order_amount = 1500000KRW")
    assert accept(strategy(top=(TARGET, *guards))).guards == Guards(30_000, 3_000_000, 1_500_000)
    assert accept(strategy()).guards == Guards()
    accept(strategy(top=(TARGET, "guard daily_loss_limit = 100000KRW")))  # 거래 헌법과 같은 금액은 괜찮다
    wrong = ("guard weekly_loss_limit = 30000KRW", "guard daily_loss_limit = 3%")
    assert misjudged(strategy(top=(TARGET, guard)) for guard in wrong) == {}


# ---- [데모 7장] 차트 ----


def test_plot_goes_over_the_bars_only_when_it_is_a_price():
    panes = {"sma(close, 20)": ("price", "price"), "volume": ("own", "quantity"), "traded_value": ("own", "money"),
             "change_from_prev_close_pct": ("own", "ratio"), "rsi(close, 14)": ("own", "number")}
    for expr, expected in panes.items():
        [plot] = accept(code(draw(expr, "지표"))).plots
        assert (plot.pane, plot.unit) == expected, expr
        assert (plot.kind, plot.name, plot.symbols, plot.line) == ("plot", "지표", (SAMSUNG,), 2)


def test_horizontal_line_is_a_constant():
    [line] = accept(code("hline(70000KRW, color=gray)")).plots
    assert (line.kind, line.value, line.pane) == ("hline", 70_000, "price")


def test_highlight_mark_and_signal_are_drawn_only_when_true():
    """첫 봉은 직전 봉이 없어 값없음, 셋째 봉은 거짓이다."""
    source = code("up = close > close[1]", "highlight(up, color=yellow)", 'mark(up, text="돌파", color=red)',
                  "signal rising = up")
    run = replay(source, candles(100, 110, 105, 120))
    drawn = {plot.kind: run.drawn(plot) for plot in run.program.plots}
    assert drawn == dict.fromkeys(("highlight", "mark", "signal"), [None, True, None, True])


def test_alert_fires_when_the_condition_turns_true():
    def rung(condition: str, bars: list[Bar]) -> list[int]:
        run = replay(code(f'alert({condition}, "급등")'), bars)
        [plot] = run.program.plots
        assert {alert for result in run.results for alert in result.alerts} <= {(plot.id, "급등")}
        return [number for number, result in enumerate(run.results, 1) if result.alerts]

    assert rung("close > open", [bar(minute, **m) for minute, m in enumerate((DOWN, UP, UP, DOWN, UP))]) == [2, 5]
    assert rung("close > open", [bar(minute, **m) for minute, m in enumerate((UP, UP, DOWN, UP))]) == [4]
    assert rung("close > close[1]", candles(100, 110, 100, 110)) == [4]  # 첫 봉은 값없음이라 거짓이던 적이 없다


def test_drawings_wait_for_a_bar_of_their_stock_but_signals_do_not():
    """그림은 하이닉스 차트의 것이라 한미반도체만 체결된 둘째 분에는 그리지 않는다. 신호와 알림은 그 분에도 본다."""
    cheaper = "leader.close > target.close"
    source = code(f"highlight({cheaper}, color=red)", f"signal cheaper = {cheaper}", f'alert({cheaper}, "역전")',
                  top=(LEADER, TARGET))
    run = replay(source, [[bar(0, 100, symbol=HYNIX), bar(0, 110, symbol=HANMI)], [bar(1, 90, symbol=HANMI)],
                          [bar(2, 100, symbol=HYNIX)]])
    drawn = {plot.kind: run.drawn(plot) for plot in run.program.plots}
    assert drawn == {"highlight": [None, None, True], "signal": [None, True, True], "alert": [None, True, None]}


def test_drawings_in_an_if_are_drawn_only_when_it_passes():
    source = code("if close > open {", draw("close", "종가"), 'alert(volume > 200shares, "많음")', "}")
    moves = [(UP, 100), (DOWN, 300), (UP, 300), (DOWN, 300), (UP, 300)]
    run = replay(source, [bar(minute, **move, volume=volume) for minute, (move, volume) in enumerate(moves)])
    assert run.drawn(run.plot("종가")) == [110, None, 110, None, 110]
    assert [bool(result.alerts) for result in run.results] == [False, False, True, False, True]


def test_drawing_goes_to_the_first_stock_the_expression_reads():
    source = code("highlight(target.close > leader.close, color=red)",
                  "highlight(leader.close > target.close, color=red)", top=(LEADER, TARGET))
    assert {plot.line: plot.symbols for plot in accept(source).plots} == {4: (HANMI,), 5: (HYNIX,)}
    [result] = replay(source, [[bar(0, 100, symbol=HYNIX), bar(0, 110, symbol=HANMI)]]).results
    assert [(drawing.symbol, drawing.value) for drawing in result.drawings] == [(HANMI, True)]
    clock = code('signal morning = between_time("09:00", "10:00")', "hline(70000KRW)", top=(LEADER, TARGET))
    assert [plot.symbols for plot in accept(clock).plots] == [(HYNIX,), (HYNIX,)]  # 종목을 읽지 않는 식


def test_chart_statements_outside_the_rules():
    wrong = (draw("close > open"), "hline(close, color=gray)", "highlight(close, color=red)",  # 앞의 것은 [v0 7장]에도 있다
             'mark(volume, text="많음", color=red)', 'alert(close, "값")', "highlight(close > open, color=black)")
    assert misjudged(code(statement) for statement in wrong) == {}


# ---- 조건의 꼴과 쓰는 자리. 문서는 어떤 조건을 어디에 쓰지 말라고 하지 않는다 ----

# 한미반도체의 네 봉(시가, 종가, 거래량)과 그때 하이닉스의 종가. 전일 종가는 100원과 200,000원이다.
FOUR_BARS = ((100, 100, 100, 200_000), (100, 110, 300, 210_000), (110, 100, 100, 200_000), (100, 120, 400, 260_000))
CONDITIONS = {  # 조건과, 그 조건이 참인 봉의 번호. @ 자리에는 종목 이름이 오고 where 안에서는 아무것도 오지 않는다
    "@close > @open": [2, 4],
    "not @close > @open": [1, 3],
    "@close > @open and @volume > 300shares": [4],
    "@close < @open or @volume > 300shares": [3, 4],
    "(@close > @open) == (@volume > 300shares)": [1, 3, 4],
    "@close > @close[1]": [2, 4],
    "crosses_above(@close, @open)": [2, 4],
    "crosses_below(@close, @open)": [3],
    "within(@close > @open, 2m)": [2, 3, 4],
    "within(crosses_below(@close, @open), 2m)": [3, 4],
    'between_time("09:02", "09:03")': [2, 3],
    "sma(@volume, 2) < @volume": [2, 4],
    "highest(@close, 2) > @close": [3],
    "lowest(@close, 2) < @close": [2, 4],
    "ema(@close, 2) < @close": [2, 4],
    "rsi(@close, 2) > 50": [4],
    "stdev(@close, 2) > 5KRW": [4],
    "max(@open, @close) == 110KRW": [2, 3],
    "abs(@close - @open) == 10KRW": [2, 3],
    "tick_size(@close) == 1KRW": [1, 2, 3, 4],
    "gap(@close, @open) > 5%": [2, 4],
    "@change_from_prev_close_pct >= 10%": [2, 4],
    "@change_from_prev_close_pct > leader.change_from_prev_close_pct": [2],  # 0%, 5%, 0%, 30% 보다 큰 봉
    "kospi.change_from_prev_close_pct > 0%": [1, 2, 3, 4],
    "@day_volume > 400shares": [3, 4],
    "@vwap < @close": [2, 4],
}
PLACES = {  # ? 자리에 조건을 넣는다
    "signal": ("signal seen = ?",),
    "variable": ("held = ?", "signal seen = held"),
    "highlight": ("highlight(?, color=yellow)",),
    "mark": ('mark(?, text="여기", color=red)',),
    "within": ("signal seen = within(?, 1m)",),  # 1분 창에는 지금 봉만 있으니 조건 그대로다
    "if": ("if ? { buy(target, 1shares) }", "stop_loss(target, 2%)"),
    "sell": ("if ? { sell(target) }",),
    "nested-if": ("if leader.volume > 0shares { if ? { buy(target, 1shares) } }", "stop_loss(target, 2%)"),
    "where-then-top": (
        "picks = targets where ?", "if leader.volume > 0shares { buy(top(picks, 1, by=volume), 1shares) }",
        "stop_loss(targets, 2%)"),
    "where-in-count": ("if count(targets where ?) > 0 { buy(target, 1shares) }", "stop_loss(target, 2%)"),
}


def four_bars(place: str, condition: str) -> tuple[CompileResult, list[StepResult]]:
    condition = condition.replace("@", "" if place.startswith("where") else "target.")
    source = code(*(line.replace("?", condition) for line in PLACES[place]),
                  top=(LEADER, TARGET, SUPPLIERS, "fn gap(a, b) = (a - b) / b"))
    steps = [[bar(minute, leader, symbol=HYNIX), bar(minute, close, open=open, volume=volume, symbol=HANMI)]
             for minute, (open, close, volume, leader) in enumerate(FOUR_BARS)]
    ctx = replace(HELD, prev={HYNIX: 200_000, HANMI: 100}, index={"KOSPI": 1_000})
    return compile_alchemy(source, ENV), replay(source, steps, ctx, trace=True).results


@pytest.mark.parametrize("place", PLACES)
def test_condition_is_true_on_the_same_bars_in_every_place(place):
    """[데모 2장] 신호, if, where, 차트가 받는 조건은 모두 같은 식이다. 그림이나 주문이 나온 봉을 손으로 센 봉과 견준다."""
    seen = {condition: [number for number, result in enumerate(four_bars(place, condition)[1], 1)
                        if result.drawings or result.intents] for condition in CONDITIONS}
    assert {c: (bars, CONDITIONS[c]) for c, bars in seen.items() if bars != CONDITIONS[c]} == {}


def test_every_kind_of_condition_has_a_card_and_a_light():
    """[계약 Card, WatchSpec] 바깥 신호등이 모두 켜진 봉이 조건이 참인 봉이고, 카드는 코드가 아니라 한국어다."""
    for condition, expected in CONDITIONS.items():
        result, steps = four_bars("if", condition)
        cards = [card for card in result.cards if card.section == "when"]
        outer = {card.watch for card in cards if card.watch and card.depth == 0}
        lit = [all(light.state is True for light in step.watches if light.id in outer) for step in steps]
        assert outer and [number for number, on in enumerate(lit, 1) if on] == expected, condition
        for text in (*map(sentence, cards), *(watch.text for watch in result.program.watches)):
            assert re.search("[가-힣]", text) and not re.search(r"[a-z]_[a-z]|[(](을|를|은|는|이|가)[)]", text), text


# ---- [데모 8장] 컴파일러의 검사 ----

ONE_OF_TWO = strategy("buy(top(pair, 1, by=volume), 1shares)", "kospi.change_from_prev_close_pct > 0%",
                      ("stop_loss(pair, 2%)",), (TARGET, 'pair = [target, stock("테크윙")]'))


def guarded(rule: str, amount: int) -> str:
    return strategy("buy(target, 1shares)", top=(TARGET, f"guard {rule} = {amount}KRW"))


CHECKS = {  # 검사마다 (오류 코드, 통과하는 코드, 그 안의 글자, 바꾸면 걸리는 글자)
    "syntax": [("E_SYNTAX", strategy(when="target.close == target.open"), "==", "= ")],
    "stock": [("E_STOCK", strategy(), "한미반도체", "한미반도채"), ("E_GRAPH", SUPPLY, "SK하이닉스", "삼성전자")],
    "type": [("E_UNIT", strategy(), "> target.open", "> target.volume")],
    "future": [("E_HISTORY", strategy(when="target.close > target.close[1]"), "[1]", "[-1]")],
    "order": [
        ("E_ORDER_LIMIT", SUPPLY, "top(picks, 2, by=volume)", "picks"),
        ("E_ORDER_LIMIT", strategy(), "10shares", "0shares"),
        ("E_ORDER_LIMIT", strategy("buy(target, 20shares)"), "20shares", "21shares"),  # 10만 원 × 20주 = 한도 200만 원
        ("E_ORDER_LIMIT", strategy("buy(target, 2000000KRW)"), "2000000KRW", "2000001KRW"),
    ],
    "duplicate": [
        ("E_DUPLICATE_ORDER", strategy(),
         "if target.close > target.open { buy(target, 10shares) }", "buy(target, 10shares)"),
        ("E_DUPLICATE_ORDER",
         strategy(rest=("if target.close < target.open { sell(target) }", "stop_loss(target, 2%)")),
         "sell(target)", "buy(target, 1shares)"),
    ],
    "stop_loss": [("E_STOP_LOSS", strategy(), "stop_loss(target", "take_profit(target"),
                  ("E_STOP_LOSS", ONE_OF_TWO, "stop_loss(pair", "stop_loss(target")],  # 테크윙의 손절이 없다
    "constitution": [
        ("E_CONSTITUTION", guarded("daily_loss_limit", 99_999), "99999", "100001"),
        ("E_CONSTITUTION", guarded("daily_buy_limit", 4_999_999), "4999999", "5000001"),
        ("E_CONSTITUTION", guarded("max_order_amount", 1_999_999), "1999999", "2000001"),
    ],
}


@pytest.mark.parametrize("check", CHECKS)
def test_check_stops_a_mistake_and_passes_its_twin(check):
    for expected, right, good, bad in CHECKS[check]:
        assert right.count(good) == 1
        wrong = right.replace(good, bad)
        for fix in reject(wrong, expected).fixes:  # 고칠 방법을 누르면 그 오류는 없어져야 한다
            left = errors(compile_alchemy(edited(wrong, fix.edits), ENV))
            assert expected not in [error.code for error in left], (fix.label, wrong)
        assert [c.id for c in compile_alchemy(wrong, ENV).checks if c.ok is False] == [check], wrong
        accept(right)
        assert [(c.id, c.ok) for c in compile_alchemy(right, ENV).checks] == [(name, True) for name in CHECKS], right


def test_limits_are_read_from_the_constitution_in_force():
    strict = replace(ENV, limits=Limits(max_order_amount=500_000, daily_loss_limit=20_000))
    right = strategy("buy(target, 5shares)", top=(TARGET, "guard daily_loss_limit = 10000KRW"))
    accept(right, strict)
    reject(right.replace("5shares", "6shares"), "E_ORDER_LIMIT", env=strict)
    reject(right.replace("10000KRW", "30000KRW"), "E_CONSTITUTION", env=strict)


STRICTER = ("guard max_order_amount = 500000KRW",)


@pytest.mark.parametrize("shares, guard, codes", [
    (10, (), set()),
    (21, (), {"W_ORDER_LIMIT"}),  # 한미반도체만 210만 원으로 한도 200만 원을 넘는다
    (67, (), {"E_ORDER_LIMIT"}),  # 테크윙도 201만 원이다
    (10, STRICTER, {"W_ORDER_LIMIT"}),  # 거래 헌법보다 엄격한 guard 가 한도다
    (17, STRICTER, {"E_ORDER_LIMIT"}),
])
def test_order_for_a_set_is_wrong_only_when_every_stock_is_over_the_limit(shares, guard, codes):
    """시험용 가격은 한미반도체 100,000원, 테크윙 30,000원이다."""
    source = strategy(f"buy(top(pair, 1, by=volume), {shares}shares)", "kospi.change_from_prev_close_pct > 0%",
                      ("stop_loss(pair, 2%)",), (TARGET, 'pair = [target, stock("테크윙")]', *guard))
    result = compile_alchemy(source, ENV)
    assert ({d.code for d in result.diagnostics}, result.ok) == (codes, "E_ORDER_LIMIT" not in codes)


def test_mistakes_land_on_the_code_of_the_table():
    """[데모 8장]의 표에서 어느 코드인지 짐작하기 어려운 것들."""
    codes = {
        "E_STOCK": [counting('targets = [stock("테크윙"), stock("089030")]')],
        "E_NAME": [strategy(top=(TARGET, "guard weekly_loss_limit = 30000KRW")),
                   strategy(top=(TARGET, *["guard daily_loss_limit = 30000KRW"] * 2))],
        "E_WINDOW": [code(f"x = sma(close, {size})") for size in ("0", "65536", "2.5")],
        "E_HISTORY": [code("x = close[65536]")],
        "E_ARGUMENT": [
            code("plot(close, color=black)"), code("plot(close, width=2)"),
            strategy(rest=("stop_loss(target, 1.5%, if_unfilled=wait)",)),
            counting(f"targets = [{', '.join(f'stock("{s}")' for s in sorted(ENV.universe.by_symbol)[:31])}]")],
    }
    assert {code_: misjudged(sources, code_) for code_, sources in codes.items()} == dict.fromkeys(codes, {})
    accept(code("x = sma(close, 65535)", "y = close[65535]"))


def test_buying_a_list_of_one_needs_no_limit():
    source = strategy("buy(only, 1shares)", "kospi.change_from_prev_close_pct > 0%", ("stop_loss(only, 2%)",),
                      ('only = [stock("한미반도체")]',))
    assert accept(source).trade_symbols == (HANMI,)


# ---- [데모 8장] 이 언어에 없는 것과 고칠 방법 ----

PLANNED = {  # 기획서 문법으로 쓴 코드와, 고친 뒤에 들어 있어야 하는 글자
    "candle-handler": ("on candle(1m):\n    signal up = close > open\n", "on bar_close(1m) {"),
    "korean-shares": (strategy("buy(target, 10주)"), "buy(target, 10shares)"),
    "korean-won": (strategy(top=(TARGET, "guard daily_loss_limit = 3만원")), "guard daily_loss_limit = 30000KRW"),
    "crosses-between-values": (code("signal up = close crosses_above highest(high, 20)"),
                               "crosses_above(close, highest(high[1], 20))"),
    "old-change-name": (strategy(when="target.change_from_prev_close >= 3%"),
                        "target.change_from_prev_close_pct >= 3%"),
}


@pytest.mark.parametrize("written", PLANNED)
def test_planning_document_syntax_is_repaired_by_its_quick_fix(written):
    source, expected = PLANNED[written]
    assert errors(compile_alchemy(source, ENV))[0].code == "E_UNSUPPORTED"
    assert expected in repaired(source)


def test_things_not_supported_yet_are_explained():
    """아직 지원하지 않는 까닭과 대신 쓸 수 있는 것을 알려 준다."""
    for source in ("on tick {\n    signal up = close > open\n}\n", code("signal near = within(stock.vi.ended, 10m)"),
                   code('signal why = leader.reason == "AI 반도체 수요"', top=(LEADER,))):
        error = errors(compile_alchemy(source, ENV))[0]
        assert error.code == "E_UNSUPPORTED" and error.message and error.hint, source


def test_condition_that_can_never_be_true_gets_a_warning():
    """지금 봉의 고가가 들어 있어 종가가 넘을 수 없다. 틀린 코드는 아니므로 컴파일은 된다."""
    def warnings(source: str) -> list[Diagnostic]:
        accept(source)
        return [d for d in compile_alchemy(source, ENV).diagnostics if d.code == "W_NEVER_TRUE"]

    for condition in ("close > highest(high, 20)", "crosses_above(close, highest(high, 20))"):
        source = code(f"signal up = {condition}")
        [warning] = warnings(source)
        fixed = edited(source, warning.fixes[0].edits)
        assert "highest(high[1], 20)" in fixed and not warnings(fixed)
    for possible in ("close >= highest(high, 20)", "close < highest(high, 20)"):  # 고가로 끝난 봉은 >= 가 참이다
        assert not warnings(code(f"signal up = {possible}"))


# ---- [계약 Card, Chip] 조건 카드 ----


def sentence(card: Card) -> str:
    return "".join(part if isinstance(part, str) else part.text for part in card.parts)


def chips(result: CompileResult) -> list[Chip]:
    return [part for card in result.cards for part in card.parts if isinstance(part, Chip)]


def test_cards_tell_the_code_in_korean_sentences():
    for source, sections in ((FOLLOW, {"stocks", "guard", "when", "buy", "sell", "chart"}),
                             (SUPPLY, {"stocks", "when", "buy", "sell"}),
                             (code("signal up = close > open"), {"signal"})):
        cards = compile_alchemy(source, ENV).cards
        assert sections <= {card.section for card in cards}
        assert len({card.id for card in cards}) == len(cards)
        for card in cards:
            assert re.search("[가-힣]", sentence(card)), card
            assert not re.search("[a-z]_[a-z]", sentence(card)), sentence(card)  # crosses_above 같은 이름을 그대로 보이지 않는다


def test_chips_point_at_the_text_they_change():
    """이모지가 앞에 있어도 편집기의 자리(UTF-16)와 맞아야 한다."""
    source = "// 😀 따라 사기\n" + FOLLOW
    found = chips(compile_alchemy(source, ENV))
    assert [cut(source, chip.span.start, chip.span.end) for chip in found] == [chip.source for chip in found]
    shown = {(chip.source, chip.text, chip.kind) for chip in found}
    assert {('"SK하이닉스"', "SK하이닉스", "stock"), ("3%", "3%", "ratio"), ("10shares", "10주", "shares")} <= shown
    assert {"10m", "20", "0.5%", "1.5%", "30000KRW", '"한미반도체"'} <= {chip.source for chip in found}


def test_changing_a_chip_changes_the_strategy():
    source = FOLLOW
    for old, new in (("10shares", "5shares"), ("1.5%", "2%"), ("30000KRW", "50000KRW"), ('"한미반도체"', '"테크윙"')):
        chip = next(chip for chip in chips(compile_alchemy(source, ENV)) if chip.source == old)
        source = source[:chip.span.start] + new + source[chip.span.end:]  # 한글은 UTF-16 한 칸이라 파이썬 자리와 같다
    program = accept(source)
    assert (program.trade_symbols, program.guards.daily_loss_limit) == ((TECHWING,), 50_000)
    assert [rule.value_micro for rule in program.exits if rule.kind == "stop_loss"] == [20_000]
    assert "buy(target, 5shares" in source


def test_removing_a_card_leaves_readable_code():
    """조건 하나를 지우면 나머지 조건으로 돌아야 한다. 종목처럼 다른 줄이 쓰는 카드를 지워도 문법은 맞아야 한다."""
    without = []
    for source in (FOLLOW, SUPPLY):
        for card in compile_alchemy(source, ENV).cards:
            left = edited(source, card.remove)
            assert all(c.ok for c in compile_alchemy(left, ENV).checks if c.id == "syntax"), (sentence(card), left)
            if card.section == "when":
                accept(left)
                without.append(left)
    assert any("kospi" not in left and "within" in left and "crosses_above(target" in left for left in without)


def test_cards_are_kept_while_the_code_is_broken():
    """문법 오류가 있어도 읽을 수 있는 데까지는 채운다."""
    result = compile_alchemy(FOLLOW.replace("take_profit(target, 3%)", "take_profit(target, )"), ENV)
    assert result.program is None
    assert any("SK하이닉스" in sentence(card) for card in result.cards)


# ---- [계약 WatchSpec, WatchValue] 신호등 ----


def test_buy_happens_exactly_when_every_light_is_on():
    """신호등은 매수 조건을 and 로 쪼갠 가장 작은 조건이다. 다른 조건 안에 든 것(depth 1)은 빼고 본다."""
    result = compile_alchemy(FOLLOW, ENV)
    lights = {watch.id for watch in result.program.watches}
    assert lights and {card.watch for card in result.cards if card.watch} == lights
    outer = [card.watch for card in result.cards if card.watch and card.depth == 0]
    for step in replay(FOLLOW, follow_day(3), CALM, trace=True).results:
        states = {light.id: light.state for light in step.watches}
        assert set(states) == lights
        assert all(states[light] is True for light in outer) == bool(step.intents)


def test_lights_are_unknown_until_there_is_enough_history():
    [first] = replay(FOLLOW, follow_day(3)[:1], CALM, trace=True).results
    assert None in [light.state for light in first.watches]  # 20봉 고점은 아직 거짓이 아니라 값없음이다
    [untraced] = replay(FOLLOW, follow_day(3)[:1], CALM).results
    assert untraced.watches == []  # trace 를 켤 때만 준다


def test_lights_name_the_stock_they_watch():
    """시장을 보는 조건에는 종목이 없다. where 안의 조건은 종목마다 따로 켜진다."""
    program = accept(strategy(when="target.close > target.open and kospi.change_from_prev_close_pct > 0%"))
    assert {watch.symbol for watch in program.watches} == {HANMI, None}
    assert all(re.search("[가-힣]", watch.text) and watch.line == 3 for watch in program.watches)
    run = replay(SUPPLY, supply_day({HANMI: 1_000, JUSUNG: 2_000, TECHWING: 300}), CALM, trace=True)
    each = {watch.id for watch in run.program.watches if watch.per_member}
    seen = [{s: state for s, (state, _) in light.members.items()}
            for light in run.results[-1].watches if light.id in each]
    assert {HANMI: True, JUSUNG: True, TECHWING: False} in seen  # 거래량이 평소의 3배를 넘은 종목
    assert {HANMI: True, JUSUNG: True, TECHWING: True} in seen  # 20봉 고점을 넘은 종목


# ---- [데모 9장] 실행 오류와 진단의 모양 ----


def test_run_error_restores_every_kind_of_state():
    """지표와 이력은 오류가 난 봉이 없었던 것과 같아야 한다. 그 봉만 거래량이 1,000주이고 시가와 종가가 같다."""
    lines = ("ema(close, 2)", "rsi(close, 2)", "stdev(close, 2)", "lowest(low, 2)", "sma(volume, 2)", "close[1]")
    source = code(*(draw(expr, expr) for expr in lines), "highlight(within(volume > 500shares, 5m), color=yellow)",
                  'alert(close > open, "오름")', "signal risky = (high - low) / (close - open) > 200%")
    good = [bar(minute, 110 + minute, open=100) for minute in (0, 1, 2, 4, 5, 6)]
    run = replay(source, [*good[:3], bar(3, 500, volume=1_000), *good[3:]])
    broken = run.results[3]
    assert broken.error and not broken.drawings and not broken.alerts
    assert run.results[4:] == replay(source, good).results[3:]


def test_a_failed_bar_still_counts_for_the_totals_of_the_day():
    """둘째 봉은 0 으로 나눠 버린다. 그래도 셋째 봉의 누적에는 그 봉의 고가 130원과 300주가 들어 있다."""
    names = ("day_high", "day_volume", "vwap", "close[1]")
    source = code("x = 1KRW / (close - 120KRW)", *(draw(name, name) for name in names))
    run = replay(source, [bar(0, 100), bar(1, 120, high=130, volume=300), bar(2, 110)])
    assert run.results[1].error and not run.results[1].drawings
    third = [run.drawn(run.plot(name))[2] for name in names]
    assert third == [130, 500, 114, 100]  # (100×100 + 120×300 + 110×100) ÷ 500, 바로 앞 봉은 첫 봉이다


def test_a_named_expression_is_calculated_whether_or_not_it_is_read():
    """시가와 종가가 같아 계산하면 0 으로 나누는 봉. 식에 바로 쓰면 and 가 건너뛰지만, 이름을 붙이면 건너뛸 수 없다."""
    flat, risky = [bar(0, 100, high=110, low=90)], "(high - low) / (close - open) > 200%"
    assert not replay(code(f"signal up = close > open and {risky}"), flat).results[0].error
    for signal in ("close > open and wide", "close > open"):
        assert replay(code(f"wide = {risky}", f"signal up = {signal}"), flat).results[0].error


def line_and_column(source: str, offset: int) -> tuple[int, int]:
    before = cut(source, 0, offset)
    return before.count("\n") + 1, len(before) - before.rfind("\n")


def assert_span(source: str, span: Span) -> None:
    assert 0 <= span.start <= span.end <= utf16(source), span
    assert (span.line, span.col) == line_and_column(source, span.start), span
    ends = [line_and_column(source, span.end)]
    if cut(source, 0, span.end).endswith("\n"):  # 줄바꿈에서 끝나면 그 줄의 끝이라고 적어도 된다
        line, column = line_and_column(source, span.end - 1)
        ends.append((line, column + 1))
    assert (span.end_line, span.end_col) in ends, span


def half_written(example: str) -> Iterator[str]:
    """한 글자씩 치는 중인 코드, 낱말 하나가 빠진 코드, 낱말 하나가 겹친 코드."""
    yield from (example[:length] for length in range(len(example)))
    for word in re.finditer(r'"[^"\n]*"|//.*|\w+%?|\S', example):
        yield example[:word.start()] + example[word.end():]
        yield example[:word.end()] + " " + example[word.start():]


def test_half_written_code_always_gets_a_well_formed_answer():
    """편집기는 한 글자 칠 때마다 컴파일한다. 어떤 코드든 예외 없이 한국어 진단이 나와야 한다."""
    documented = set(re.findall("[EW]_[A-Z_]+", DOC))
    for source in (source for example in (FOLLOW, SUPPLY) for source in half_written(example)):
        result = compile_alchemy(source, ENV)
        assert (result.program is None) == bool(errors(result)), source
        assert [check.id for check in result.checks] == list(CHECKS)
        for found in result.diagnostics:
            assert re.search("[가-힣]", found.message) and found.code in documented, found
            for span in (found.span, *(span for _, span in found.related)):
                assert_span(source, span)
            for fix in found.fixes:
                assert fix.label and all(0 <= edit.start <= edit.end <= utf16(source) for edit in fix.edits), fix
        for card in result.cards:
            assert_span(source, card.span)
