"""언어의 오류: 어떤 코드가 어느 글자에 붙는지, 고칠 방법을 누르면 정말 고쳐지는지."""
from __future__ import annotations

import random
import re
from types import SimpleNamespace

import pytest
from test_alchemy import EXAMPLES, HANMI, HYNIX, env, mangled, on

from app.alchemy import compile
from app.alchemy.conflicts import closing_minutes
from app.alchemy.source import apply_edits
from app.contracts import CompileEnv, CompileResult
from app.engine.trader import Trader
from app.market.matrix import MINUTES

TWO = 'leader = stock("SK하이닉스")\ntarget = stock("한미반도체")\ntargets = leader.suppliers\n'
UP = "leader.close > leader.open"
PRICES = {HYNIX: 580_000, HANMI: 168_500}
FOLLOW = EXAMPLES["1-follow-leader"]


def cut(source: str, start: int, end: int) -> str:
    """편집기가 이 자리에서 보는 글자. 편집기는 UTF-16 으로 센다."""
    return source.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le")


def found(source: str, setting: CompileEnv | None = None) -> list[tuple[str, str]]:
    """(오류나 경고의 코드, 밑줄 친 글자)."""
    return [(d.code, cut(source, d.span.start, d.span.end))
            for d in compile(source, setting or env(prices=PRICES)).diagnostics]


def fixed(source: str, setting: CompileEnv | None = None) -> tuple[str, CompileResult]:
    """고칠 방법이 있는 첫 오류부터 차례로 고칠 방법을 눌러 본다."""
    for _ in range(12):
        result = compile(source, setting or env(prices=PRICES))
        fixes = [d.fixes[0] for d in result.diagnostics if d.fixes]
        if not fixes:
            break
        source = apply_edits(source, fixes[0].edits)
    return source, result


# ---- v0 명세 6장의 판단 표 -------------------------------------------------------


@pytest.mark.parametrize("line, code, where", [
    ("x = close[1", "E_DELIMITER", "1"),
    ("x = (close[1)]", "E_DELIMITER", ")"),
    ("signal up = close = high", "E_SYNTAX", "="),
    ("signal up = close > volume", "E_UNIT", "close > volume"),
    ("signal up = close + volume > 1KRW", "E_UNIT", "close + volume"),
    ("signal up = close > 70000", "E_UNIT", "close > 70000"),
    ("x = sma(close, 20m)", "E_UNIT", "20m"),
    ("signal up = close - 1", "E_UNIT", "close - 1"),
    ("close = 1", "E_NAME", "close"),
    ("signal up = closing_price > 1KRW", "E_NAME", "closing_price"),
    ("x = sma(close, 0)", "E_WINDOW", "0"),
    ("x = sma(close, 65536)", "E_WINDOW", "65536"),
    ("x = sma(close, volume)", "E_WINDOW", "volume"),
    ("x = close[-1]", "E_HISTORY", "close[-1]"),
    ("x = close[volume]", "E_HISTORY", "volume"),
    ("signal up = 10shares", "E_TYPE", "10shares"),
    ("signal up = not volume", "E_TYPE", "volume"),
    ("signal up = close > open > low", "E_SYNTAX", ">"),
    ("x = 0.0000001KRW", "E_LITERAL", "0.0000001KRW"),
    ("x = 3krw", "E_LITERAL", "3krw"),
    ("signal up = stock.ticker == 005930", "E_LITERAL", "005930"),
    ("x = 9223372036855KRW", "E_LITERAL", "9223372036855KRW"),
    ("x = close / (3 - 3)", "E_ARGUMENT", "(3 - 3)"),
    ("x = sma(close)", "E_ARGUMENT", "sma(close)"),
    ("x = highest(close, 5, 6)", "E_ARGUMENT", "6"),
])
def test_v0_mistakes_get_the_code_of_the_team_spec(line, code, where):
    assert found(on(line)) == [(code, where)]


def test_a_money_literal_keeps_both_meanings_when_it_gets_a_name():
    """v0 명세 6장: 변수에 담은 원화는 가격과 총액 어느 쪽과도 비교할 수 있다. 가격과 총액끼리는 여전히 안 된다."""
    assert found(on("threshold = 30000KRW", "signal up = close > threshold and traded_value > threshold * 2")) == []
    assert found(on("signal up = close > traded_value")) == [("E_UNIT", "close > traded_value")]
    assert found(on("worth = close * 10shares", "signal up = close > worth")) == [("E_UNIT", "close > worth")]
    assert found(on("threshold = 30000KRW", "signal up = volume > threshold")) == [("E_UNIT", "volume > threshold")]


# ---- 데모 문법 ----------------------------------------------------------------


@pytest.mark.parametrize("line, code, where", [
    ("buy(target, 10shares)", "E_DUPLICATE_ORDER", "buy(target, 10shares)"),
    (f"if {UP} {{ buy(targets, 10shares) }}", "E_ORDER_LIMIT", "targets"),
    (f"if {UP} {{ buy(target, 0shares) }}", "E_ORDER_LIMIT", "0shares"),
    (f"if {UP} {{ buy(target, 100shares) }}", "E_ORDER_LIMIT", "100shares"),  # 168,500원 × 100주는 한 건 한도 200만원을 넘는다
    (f"if {UP} {{ buy(target, 3000000KRW) }}", "E_ORDER_LIMIT", "3000000KRW"),
    (f"if {UP} {{ buy(target, 100000KRW) }}", "W_ORDER_LIMIT", "100000KRW"),  # 1주도 살 수 없다
    ("x = close > 1KRW", "E_NAME", "close"),  # 어느 종목인지 모른다
    ("x = targets.close", "E_TYPE", "targets.close"),
    ("x = count(targets where close)", "E_TYPE", "close"),
    ("x = leader.price", "E_NAME", "price"),
    ("x = leader.reason", "E_UNSUPPORTED", "leader.reason"),
    ("x = target.vi.active", "E_UNSUPPORTED", "target.vi"),
    ('x = between_time("9:05", "14:50")', "E_ARGUMENT", '"9:05"'),
    ('x = between_time("14:50", "09:05")', "E_ARGUMENT", 'between_time("14:50", "09:05")'),
    ("x = within(leader.close > leader.open, 10)", "E_UNIT", "10"),
    ("plot(leader.close > leader.open)", "E_TYPE", "leader.close > leader.open"),
    ("hline(leader.close)", "E_ARGUMENT", "leader.close"),
    ("plot(leader.close, color=black)", "E_ARGUMENT", "color=black"),
    ("x = leader.close > highest(leader.high, 20)", "W_NEVER_TRUE", "leader.close > highest(leader.high, 20)"),
])
def test_mistakes_in_the_demo_syntax(line, code, where):
    guard = "" if "buy(targets" in line else "stop_loss(target, 1.5%)"
    assert (code, where) in found(TWO + on(line, guard or "stop_loss(targets, 1.5%)"))


@pytest.mark.parametrize("top, code, where", [
    ('x = stock("한미반도")', "E_STOCK", '"한미반도"'),
    ('x = theme("HBN").members', "E_GRAPH", '"HBN"'),
    ('x = stock("NAVER").suppliers', "E_GRAPH", 'stock("NAVER").suppliers'),
    ('x = [stock("한미반도체"), stock("042700")]', "E_STOCK", 'stock("042700")'),
    ("guard daily_loss_limit = 300000KRW", "E_CONSTITUTION", "300000KRW"),
    ("guard daily_loss = 30000KRW", "E_NAME", "daily_loss"),
    ("x = close", "E_SYNTAX", "x = close"),
    ("fn again(a) = again(a)", "E_NAME", "again(a)"),
])
def test_mistakes_above_the_handler(top, code, where):
    assert (code, where) in found(top + "\n" + on("y = 1"))


def test_unknown_stock_offers_the_closest_names():
    diagnostic = compile('x = stock("한미반도")\n' + on("y = 1"), env()).diagnostics[0]
    assert diagnostic.message == '"한미반도"라는 종목을 찾을 수 없어요.'
    assert diagnostic.hint.startswith("비슷한 이름: 한미반도체")
    assert fixed('x = stock("한미반도")\n' + on("y = 1"))[0].startswith('x = stock("한미반도체")')


@pytest.mark.parametrize("before, after", [
    ("x = 3만원", "x = 30000KRW"),
    ("x = 1억원", "x = 100000000KRW"),
    ("x = 1,000", "x = 1000"),
    ("signal up = close crosses_above highest(high, 20)", "signal up = crosses_above(close, highest(high[1], 20))"),
    ("signal up = close > highest(high, 20)", "signal up = close > highest(high[1], 20)"),
    ("signal up = close = open", "signal up = close == open"),
    ("signal up = low < close < high", "signal up = low < close and close < high"),
    ("x = change_from_prev_close", "x = change_from_prev_close_pct"),
    ("signal up = change_from_prev_close_pct >= 0.03", "signal up = change_from_prev_close_pct >= 3%"),
    ("x = clsoe", "x = close"),
    ("x = close(1)", "x = close[1]"),
    ('x = "abc', 'x = "abc"'),
    ("x = position.return_pct", "x = position(stock).return_pct"),
    ("x = 5; y = 3", "x = 5\n    y = 3"),
    ("x = 5;  // 다섯", "x = 5  // 다섯"),
    # 다른 언어에서 온 버릇
    ("signal up = close > open AND volume > 1_000shares", "signal up = close > open and volume > 1000shares"),
    ("signal up = NOT (close > open)", "signal up = not (close > open)"),
    ("x = close x 3", "x = close * 3"),
    ("x = close * +3", "x = close * 3"),
    ("x = moving_average(close, 5)", "x = sma(close, 5)"),
    ("signal up = 종가 > 시가", "signal up = close > open"),
    ("x = sam(close, 5)", "x = sma(close, 5)"),
    # 빠지거나 순서가 바뀐 값
    ("x = sma(close 20)", "x = sma(close, 20)"),
    ("plot(close color=red)", "plot(close, color=red)"),
    ("x = sma(20)", "x = sma(close, 20)"),
    ("x = sma(20, close)", "x = sma(close, 20)"),
    ("signal up = within(10m, close > open)", "signal up = within(close > open, 10m)"),
    ('alert("급등", close > open)', 'alert(close > open, "급등")'),
    ("signal up = between_time(0905, 1450)", 'signal up = between_time("09:05", "14:50")'),
    ('signal up = between_time("14:50", "09:05")', 'signal up = between_time("09:05", "14:50")'),
    # 단위와 뜻
    ("signal up = change_from_prev_close_pct >= 3", "signal up = change_from_prev_close_pct >= 3%"),
    ("signal up = (close - open) / open >= 3", "signal up = (close - open) / open >= 3%"),
    ("signal up = volume / volume[1] >= 3", "signal up = volume / volume[1] >= 300%"),
    ("signal up = rsi(close, 14) < 30%", "signal up = rsi(close, 14) < 30"),
    ("signal up = close > open * 3%", "signal up = close > open * 103%"),
    ("signal up = open * 3% > close", "signal up = open * 97% > close"),
    ("signal up = kospi > 0%", "signal up = kospi.change_from_prev_close_pct > 0%"),
    ('signal up = market == "KOSPI"', 'signal up = market.name == "KOSPI"'),
    ("plot(close > open)", "highlight(close > open)"),
])
def test_quick_fixes_write_the_right_code(before, after):
    source, result = fixed(on(before))
    assert source == on(after) and result.ok


@pytest.mark.parametrize("before, after", [
    # { } 와 else
    (f"if {UP} {{\n    B\n}} else {{\n    S\n}}", f"if {UP} {{\n    B\n}}\nif not ({UP}) {{\n    S\n}}"),
    ("if not holding(target) {\n    B\n}\nelse {\n    S\n}",
     "if not holding(target) {\n    B\n}\nif holding(target) {\n    S\n}"),
    (f"if {UP} {{\n    B\n}} else if holding(target) {{\n    S\n}} else {{\n    plot(target.close)\n}}",
     f"if {UP} {{\n    B\n}}\nif not ({UP}) and holding(target) {{\n    S\n}}\n"
     f"if not ({UP}) and not holding(target) {{\n    plot(target.close)\n}}"),
    (f"if {UP}\n    B", f"if {UP} {{\n    B\n}}"),
    (f"if {UP} then B  // 산다", f"if {UP} {{ B }}  // 산다"),
    (f"if {UP}:\n    if not holding(target):\n        B",
     f"if {UP} {{\n    if not holding(target) {{\n        B\n    }}\n}}"),
    (f"if {UP} {{\n    B", f"if {UP} {{\n    B\n}}"),  # 닫는 괄호는 파일 끝이 아니라 들여쓰기가 끝나는 자리에 넣는다
    (f"if {UP} {{\n    if not holding(target) {{\n        B\n}}",
     f"if {UP} {{\n    if not holding(target) {{\n        B\n    }}\n}}"),
    # 주문
    (f"if {UP} {{ buy target 1shares }}", f"if {UP} {{ B }}"),
    (f"if {UP} {{ buy(1shares) }}", f"if {UP} {{ B }}"),
    (f"if {UP} {{ buy(1shares, target) }}", f"if {UP} {{ B }}"),
    (f'if {UP} {{ buy("한미반도체", 1shares) }}', f'if {UP} {{ buy(stock("한미반도체"), 1shares) }}'),
    ("if target.return_pct > 3% { sell() }", "if position(target).return_pct > 3% { S }"),
    ("if target > 70000KRW { B }", "if target.close > 70000KRW { B }"),
])
def test_a_beginner_only_has_to_press_the_fixes(before, after):
    """전략에서 흔한 실수. 고칠 방법만 차례로 누르면 뜻한 코드가 된다."""
    def strategy(text: str) -> str:
        lines = re.sub(r"\bS\b", "sell(target)", re.sub(r"\bB\b", "buy(target, 1shares)", text)).split("\n")
        return 'leader = stock("SK하이닉스")\ntarget = stock("한미반도체")\n' + on(*lines, "stop_loss(target, 2%)")

    source, result = fixed(strategy(before))
    assert source == strategy(after)
    assert result.ok


def test_an_exit_inside_an_if_moves_out_of_it():
    """청산은 조건과 상관없이 늘 지켜야 해서 if 안에 쓸 수 없다."""
    buying = (f"if {UP} {{", "    buy(target, 1shares)")
    source, result = fixed(TWO + on(*buying, "    take_profit(target, 3%)", "    stop_loss(target, -2%)", "}"))
    assert source == TWO + on(*buying, "}", "take_profit(target, 3%)", "stop_loss(target, 2%)")
    assert result.ok


@pytest.mark.parametrize("before, after", [
    # 콜론으로 쓴 on 과 if
    (f"on bar_close(1m):\n    if {UP}:\n        B\n        E\n", on(f"if {UP} {{", "    B", "}", "E")),
    # 중괄호를 빠뜨린 if 바로 뒤에서 on 블록이 끝난다
    (on(f"if {UP} {{ B }}", "if holding(target)", "    E"), on(f"if {UP} {{ B }}", "if holding(target) {", "}", "E")),
    # 닫지 않은 if. 청산은 이미 밖에 있다
    (on(f"if {UP} {{", "    B", "E"), on(f"if {UP} {{", "    B", "}", "E")),
], ids=["colon", "no brace", "not closed"])
def test_braces_are_repaired_before_an_exit_is_moved(before, after):
    """{ } 가 틀린 코드에서는 if 가 어디에서 끝나는지 짐작한 것이라, 청산이 if 안에 있다고 나무라지 않는다."""
    def strategy(text: str) -> str:
        return TWO + text.replace("B", "buy(target, 1shares)").replace("E", "stop_loss(target, 2%)")

    assert "E_SYNTAX" not in [code for code, where in found(strategy(before)) if where == "stop_loss(target, 2%)"]
    source, result = fixed(strategy(before))
    assert source == strategy(after) and result.ok


def test_pressing_fixes_always_comes_to_an_end():
    """망가진 코드에서 고칠 방법을 계속 눌러도 앞의 코드로 되돌아오거나 끝없이 이어지지 않는다."""
    rng, setting = random.Random(3), env(prices=PRICES)
    sources = [TWO + on("x = leader.1%"), TWO + on("x = 1shares0.25%"),  # 점과 0 을 번갈아 넣다가 끝나지 않던 코드
               *(mangled(FOLLOW, rng) for _ in range(150))]
    for source in sources:
        seen = {source}
        while fixes := [d.fixes[0] for d in compile(source, setting).diagnostics if d.is_error and d.fixes]:
            source = apply_edits(source, fixes[0].edits)
            assert source not in seen, fixes[0].label
            seen.add(source)
            assert len(seen) < 60, source


@pytest.mark.parametrize("before, after", [
    ("strategy RSI 전략  // 이름\n", 'strategy "RSI 전략"  // 이름\n'),
    ("x = stock(한미반도체)\n", 'x = stock("한미반도체")\n'),
    ("x = theme(HBM).members\n", 'x = theme("HBM").members\n'),
    ('x = theme("반도체").members\n', 'x = theme("반도체 장비").members\n'),
    ('x = stock("한미반도체")\ny = [x, stock("NAVER")\n', 'x = stock("한미반도체")\ny = [x, stock("NAVER")]\n'),
])
def test_quick_fixes_above_the_handler(before, after):
    source, result = fixed(before + on("y1 = 1"))
    assert source == after + on("y1 = 1") and result.ok


@pytest.mark.parametrize("condition", [
    "close - open > open * 3%",  # 두 가격의 차이는 시가의 3% 와 견줄 만하다
    "stdev(close, 20) > close * 2%",
    "tick_size(close) < close * 1%",
    "close > highest(high, 1000) * 50%",
    "close > open * 103%",
])
def test_a_small_part_of_a_price_is_not_always_a_mistake(condition):
    assert found(on(f"signal up = {condition}")) == []


CHANGE = "change_from_prev_close_pct"


def never(source: str) -> list[tuple[str, str]]:
    """참이 될 수 없다는 경고의 (밑줄 친 글자, 말)."""
    result = compile(source, env(prices=PRICES))
    assert result.program, result.diagnostics
    return [(cut(source, d.span.start, d.span.end), d.message) for d in result.diagnostics if d.code == "W_NEVER_TRUE"]


@pytest.mark.parametrize("body, where, first, second", [
    ([f"signal up = {CHANGE} > 5% and {CHANGE} < 3%"], f"{CHANGE} < 3%", "전날보다 5% 넘게 오름", "전날보다 3% 이상 오르지 않음"),
    ([f"signal up = {CHANGE} >= 3% and 3% > {CHANGE}"], f"3% > {CHANGE}", "전날보다 3% 이상 오름", "전날보다 3% 이상 오르지 않음"),
    (["signal up = close > 100KRW and volume > 5shares and close == 90KRW"], "close == 90KRW", "종가가 100원보다 높음", "종가가 90원과 같음"),
    (["signal up = close > 100KRW and not (close > 90KRW)"], "not (close > 90KRW)", "종가가 100원보다 높음", "종가가 90원보다 높지 않음"),
    (["average = sma(close, 5)", "cheap = average < 90KRW", "entry = close > 1KRW and average > 100KRW",
      "if entry {", "    if cheap { mark(cheap) }", "}"], "average < 90KRW", "평균가가 100원보다 높음", "평균가가 90원보다 낮음"),
    (["highlight(within(rsi(close, 14) > 70 and rsi(close, 14) < 30, 10m))"], "rsi(close, 14) < 30", "70보다", "30보다"),
    (["signal up = close > 1KRW or (volume == 1shares and volume == 2shares)"], "volume == 2shares", "1주와", "2주와"),
    (['signal up = between_time("09:00", "09:30") and between_time("14:00", "15:00")'], 'between_time("14:00", "15:00")',
     "09:00부터 09:30", "14:00부터 15:00"),
])
def test_conditions_that_cannot_hold_together_are_pointed_out(body, where, first, second):
    [(marked, message)] = never(on(*body))
    assert marked == where and message.startswith("이 조건은 참이 될 수 없어요.")
    assert message.index(first) < message.index(second)


def test_conditions_on_the_same_group_cannot_contradict_each_other():
    body = f"if count((targets where {CHANGE} > 5%) where {CHANGE} < 3%) > 0 {{ mark(leader.close > 0KRW) }}"
    [(marked, message)] = never(TWO + on(body))
    assert marked == f"{CHANGE} < 3%" and message.count("공급사") == 2


@pytest.mark.parametrize("condition", [
    f"{CHANGE} >= 3% and {CHANGE} <= 3%",
    f"{CHANGE} > 3% and {CHANGE} < 5% and {CHANGE} != 4%",
    f"{CHANGE} > 5% or {CHANGE} < 3%",
    f"{CHANGE} > 5% and {CHANGE}[1] < 3%",
    "close > 100KRW and open < 90KRW",
    "sma(close, 5) > 100KRW and sma(close, 20) < 90KRW",
    f"within({CHANGE} > 5%, 10m) and {CHANGE} < 3%",
    f"not ({CHANGE} > 5% and volume > 1shares) and {CHANGE} > 6%",
    'between_time("09:01", "09:01")', 'between_time("15:20", "15:30")', 'between_time("15:31", "15:40")',
    'between_time("09:00", "10:00") and between_time("10:00", "11:00")',
    'not between_time("09:00", "10:00") and between_time("09:30", "09:40")',  # 이것까지 찾지는 않는다
])
def test_conditions_that_can_hold_together_are_left_alone(condition):
    assert never(on(f"signal up = {condition}")) == []


def test_groups_and_branches_are_not_mixed_up():
    """서로 다른 묶음이나 나란한 if 의 조건은 함께 맞지 않아도 된다."""
    source = TWO + on(f"if count(targets where {CHANGE} > 5%) > 0 and count([leader] where {CHANGE} < 3%) > 0 {{",
                      "    mark(leader.close > 0KRW)", "}", "if leader.close > 100KRW { plot(leader.close) }",
                      "if leader.close < 90KRW { plot(leader.open) }")
    assert never(source) == []


@pytest.mark.parametrize("every, window, near", [
    ("1m", ("09:00", "09:00"), "09:01에"), ("1m", ("15:21", "15:30"), "15:20과 15:31에"),
    ("1m", ("16:00", "18:00"), "15:31에"), ("5m", ("10:03", "10:04"), "10:00과 10:05에"),
    ("60m", ("10:01", "10:59"), "10:00과 11:00에"),
])
def test_a_window_in_which_no_bar_closes_is_pointed_out(every, window, near):
    source = on('signal up = close > 1KRW and between_time("{}", "{}")'.format(*window), every=every)
    [(marked, message)] = never(source)
    assert marked == 'between_time("{}", "{}")'.format(*window) and "닫히는 봉이 없어요" in message
    [hint] = [d.hint for d in compile(source, env()).diagnostics]
    assert near in hint


def test_the_compiler_knows_when_the_engine_closes_its_bars():
    """엔진은 체결이 있는 09:00~15:20 과 종가 단일가(15:30)만 봉으로 만든다."""
    for interval in (1, 3, 5, 7, 10, 15, 30, 60, 77, 390):
        trader = SimpleNamespace(program=SimpleNamespace(interval=interval))
        buckets = [bucket for minutes in range(1, MINUTES + 1) if (bucket := Trader.bucket(trader, minutes))]
        traded = [end for start, end in buckets if start < 380 or start == MINUTES - 1]
        assert closing_minutes(interval) == [9 * 60 + end for end in traded], interval


@pytest.mark.parametrize("source, message, hint", [
    ("x = close[1]", "종목을 정해 쓰는 코드에서는 close가 어느 종목의 것인지 알 수 없어요.", "leader.close처럼 종목을 붙여 쓰세요."),
    ("x = target.clsoe", "종목에는 'clsoe'라는 값이 없어요.", "'close'를 쓰려던 것인지 보세요."),
    ("x = target.change_", "종목에는 'change_'라는 값이 없어요.", "'change_from_prev_close_pct'를 쓰려던 것인지 보세요."),
    ("x = target.day_", "종목에는 'day_'라는 값이 없어요.", "'day_low'를 쓰려던 것인지 보세요."),
    ("x = kospi.close", "지수에는 'close'라는 값이 없어요.", "쓸 수 있는 값: change_from_prev_close_pct"),
    ("x = targets.close", "묶음에는 종목이 여럿이라 close를 하나로 읽을 수 없어요.", "종목마다 비교하려면 targets where close …처럼 쓰세요."),
    ("x = target.close > target.volume", "가격과 수량은 비교할 수 없어요.", "같은 단위끼리 쓰세요."),
    ("x = macd(target.close)", "macd 함수는 아직 없어요.", "MACD 선은 ema(close, 12) - ema(close, 26)으로 구할 수 있어요."),
    ("plot(target.close, color=#ff0000)", "색은 번호가 아니라 이름으로 써요.",
     "쓸 수 있는 색: red, blue, green, orange, yellow, purple, pink, teal, gray"),
    (f"if {UP} {{ buy(target, 0shares) }}", "0주는 주문할 수 없어요.", "0보다 큰 양을 쓰세요."),
    (f"if {UP} {{ buy(targets, 1shares) }}", "몇 종목까지 살지 정하지 않아서 22종목을 한꺼번에 살 수도 있어요.",
     "top(targets, 2, by=volume)처럼 가장 많이 살 종목 수를 정하세요."),
])
def test_messages_tell_what_is_wrong_and_what_to_write(source, message, hint):
    [mistake] = compile(TWO + on(source, "stop_loss(targets, 2%)"), env(prices=PRICES)).diagnostics
    assert (mistake.message, mistake.hint) == (message, hint)


@pytest.mark.parametrize("rate, message", [
    ("0%", "stop_loss의 비율은 0보다 커야 해요."),
    ("100%", "stop_loss의 비율은 100%보다 작아야 해요."),
    ("150%", "stop_loss의 비율은 100%보다 작아야 해요."),
])
def test_a_stop_loss_that_can_never_sell_is_refused(rate, message):
    """가격은 0원까지 떨어지지 않아서, 100% 손절은 손절이 없는 것과 같다."""
    [mistake] = compile(TWO + on("", f"stop_loss(target, {rate})"), env(prices=PRICES)).diagnostics
    assert (mistake.code, mistake.message) == ("E_ARGUMENT", message)


def test_a_stop_loss_just_below_100_percent_is_allowed():
    assert found(TWO + on("", "stop_loss(target, 99.9999%)")) == []


@pytest.mark.parametrize("line, labels", [
    ("stop_loss(target, 0.03)", ["3%로 바꾸기", "0.03%로 바꾸기"]),
    ("take_profit(target, 0.015)", ["1.5%로 바꾸기", "0.015%로 바꾸기"]),
    ("take_profit(target, 3)", ["3%로 바꾸기"]),
    (f"if {UP} {{ buy(target, 1shares, max_slip=0.005) }}", ["0.5%로 바꾸기", "0.005%로 바꾸기"]),
])
def test_a_number_below_one_probably_means_a_part_of_one(line, labels):
    """0.03 이라고 적은 사람은 3% 를 뜻했을 때가 많다."""
    [mistake] = compile(TWO + on(line, "stop_loss(target, 1.5%)" if "stop" not in line else ""), env(prices=PRICES)).diagnostics
    assert [f.label for f in mistake.fixes] == labels


@pytest.mark.parametrize("top, line, label, after", [
    ("", f"if {UP} {{ buy(target, 100shares) }}", "11주로 바꾸기", "11shares"),
    ("", f"if {UP} {{ buy(target, 0shares) }}", "1주로 바꾸기", "1shares"),
    ("", f"if {UP} {{ buy(target, 3000000KRW) }}", "200만원으로 바꾸기", "2000000KRW"),
    ("guard daily_loss_limit = 300000KRW\n", "", "10만원으로 바꾸기", "100000KRW"),
])
def test_quick_fixes_on_cards_speak_korean_units(top, line, label, after):
    """카드만 보는 사람도 누르는 버튼이다. 코드에는 언어의 단위로 들어간다."""
    source = TWO + top + on(line, "stop_loss(target, 1.5%)")
    [mistake] = compile(source, env(prices=PRICES)).diagnostics
    [fix] = mistake.fixes
    assert (fix.label, fix.edits[0].text) == (label, after)
    assert compile(apply_edits(source, fix.edits), env(prices=PRICES)).diagnostics == ()


def test_orders_are_repaired_step_by_step():
    """조건 없이 사고, 묶음을 통째로 사고, 손절이 없고, 수량을 한글로 쓴 코드."""
    source, result = fixed(TWO + on("up = leader.close > leader.open", "buy(targets, 10주)"))
    assert result.ok
    assert source == TWO + on("up = leader.close > leader.open", "if up {",
                              "    buy(top(targets, 2, by=volume), 10shares)", "}",
                              "stop_loss(targets, 1.5%)")


def test_a_misspelled_exit_is_not_a_missing_exit():
    """stoploss 를 stop_loss 로 고치면 끝난다. 손절이 없다고 한 줄을 더 넣게 하지 않는다."""
    wrong = TWO + on(f"if {UP} {{ by(target, 1shares) }}", "stoploss(target, 2%)")
    assert found(wrong) == [("E_NAME", "by"), ("E_NAME", "stoploss")]
    source, result = fixed(wrong)
    assert source == TWO + on(f"if {UP} {{ buy(target, 1shares) }}", "stop_loss(target, 2%)") and result.ok


def test_the_planning_document_example_becomes_a_program():
    """기획서의 예시 문법. 처음 보는 사람이 그대로 붙여 넣어도 고칠 방법만 눌러서 돌아가는 코드가 된다."""
    source, result = fixed('''strategy "하이닉스 공급사 따라 사기"
leader  = stock("SK하이닉스")
targets = leader.suppliers                          // 지식 그래프: 볼 종목
on candle(1m):
  trigger = leader.change_from_prev_close >= 3%     // 실시간 시세
  picks   = targets where volume > sma(volume, 20) * 3
                    and close crosses_above highest(high, 20)
  if within(trigger, 10m):
    buy(top(picks, 2, by=volume), 10주)             // 거래량 순으로 최대 2종목
  take_profit(targets, 3%)                          // 매도는 가격으로만 판단
  stop_loss(targets, 1.5%)
''')
    assert result.ok and "on bar_close(1m) {" in source and "// 거래량 순으로 최대 2종목" in source
    assert "crosses_above(close, highest(high[1], 20))" in source
    profit = result.program.exits[0]
    assert profit.value_micro == 30_000 and profit.symbols == set(result.program.trade_symbols)


# ---- 여러 오류와 검사 결과 ---------------------------------------------------------


def test_several_mistakes_are_reported_together_in_source_order():
    source = on("a = close + volume", "b = (close", "c = nothing", "signal d = a > 1KRW")
    assert found(source) == [("E_UNIT", "close + volume"), ("E_DELIMITER", "close"),
                             ("E_NAME", "nothing")]  # a 를 읽은 d 는 나무라지 않는다


# ---- 쓰는 도중의 코드 -----------------------------------------------------------

@pytest.mark.parametrize("whole, half, codes", [
    ('leader = stock("SK하이닉스")', "leader = stock(", ["E_DELIMITER"]),
    ("on bar_close(1m) {", "on", ["E_SYNTAX"]),
    ("on bar_close(1m) {", "on bar_close(", ["E_SYNTAX", "E_DELIMITER"]),
    ("on bar_close(1m) {", "on bar_close(1m)", ["E_SYNTAX"]),
    ("and crosses_above(target.close, highest(target.high[1], 20))", "and crosses_above(", ["E_DELIMITER"]),
    ("if entry and not holding(target) {", "if", ["E_SYNTAX"]),
    ("if entry and not holding(target) {", "if entry", ["E_SYNTAX"]),
    ("take_profit(target, 3%)", "take_profit(target", ["E_DELIMITER"]),
])
def test_a_half_written_line_does_not_spoil_the_other_lines(whole, half, codes):
    before, after = FOLLOW.split(whole)
    diagnostics = compile(before + half + after, env(prices=PRICES)).diagnostics
    assert [d.code for d in diagnostics] == codes
    assert {d.span.line for d in diagnostics} == {before.count("\n") + 1}


@pytest.mark.parametrize("header", ["on bar_close(1m) {", "if entry and not holding(target) {"])
def test_a_forgotten_brace_is_put_back(header):
    source, result = fixed(FOLLOW.replace(header, header.removesuffix(" {")))
    assert source == FOLLOW and result.ok


def test_the_brace_left_behind_by_a_deleted_if_is_the_one_to_delete():
    source = FOLLOW.replace("    if entry and not holding(target) {\n", "")
    buy = next(i for i, line in enumerate(source.splitlines(), 1) if "buy(" in line)
    diagnostics = compile(source, env(prices=PRICES)).diagnostics
    assert [(d.code, d.span.line) for d in diagnostics] == [("E_DUPLICATE_ORDER", buy), ("E_DELIMITER", buy + 1)]


def test_positions_count_utf16_units():
    source = '// 🚀🚀 하이닉스\nx = stock("한미반도") // 😀\n' + on("y = 값 + 1")
    diagnostics = compile(source, env()).diagnostics
    assert [cut(source, d.span.start, d.span.end) for d in diagnostics] == ['"한미반도"', "값"]
    assert (diagnostics[0].span.line, diagnostics[0].span.col, diagnostics[0].span.end_col) == (2, 11, 17)
    assert '// 😀\n' in fixed(source)[0]


def checks(source: str) -> dict[str, bool | None]:
    return {c.id: c.ok for c in compile(source, env(prices=PRICES)).checks}


def test_checks_follow_the_order_and_names_of_the_document():
    stocks = 'leader = stock("SK하이닉스")\ntarget = stock("한미반도체")\n'
    result = compile(stocks + on(f"if {UP} {{ buy(target, 10shares) }}", "stop_loss(target, 1.5%)"), env(prices=PRICES))
    assert [(c.label, c.ok, c.detail) for c in result.checks] == [
        ("문법", True, ""),
        ("종목 코드", True, "SK하이닉스, 한미반도체"),
        ("타입", True, ""),
        ("미래 데이터 참조", True, ""),
        ("주문 수량 제한", True, "한 번에 168.5만원까지 사요. 한도는 200만원이에요."),
        ("중복 주문 방지", True, ""),
        ("손절 조건", True, "산 가격보다 1.5% 내리면 팔아요."),
        ("거래 헌법 한도", True, "거래 헌법을 그대로 지켜요."),
    ]


def test_checks_that_cannot_be_judged_are_left_open():
    """앞 단계가 틀려서 판단할 수 없는 검사는 통과도 실패도 아니다."""
    broken = checks(on("x = (close"))
    assert broken == dict.fromkeys(broken, None) | {"syntax": False}
    wrong_stock = checks('t = stock("없는회사")\n' + on("if t.close > t.open { buy(t, 1shares) }", "stop_loss(t, 1%)"))
    assert [wrong_stock[c] for c in ("syntax", "stock", "type", "stop_loss")] == [True, False, None, None]
    no_stop = checks(TWO + on(f"if {UP} {{ buy(target, 1shares) }}"))
    assert no_stop == dict.fromkeys(no_stop, True) | {"stop_loss": False}


# ---- 언제 살지 정하지 않은 매수 --------------------------------------------------------

GROUP = "targets = leader.suppliers\n"


@pytest.mark.parametrize("body, where", [
    ("if not holding(target) { buy(target, 1shares) }", "not holding(target)"),
    ("if true { buy(target, 1shares) }", "true"),
    ("if not holding(target) { if not holding(leader) { buy(target, 1shares) } }", "not holding(leader)"),
    ("free = not holding(target)\nif free { buy(target, 1shares) }", "free"),
])
def test_a_buy_without_a_moment_is_pointed_out(body, where):
    source = TWO + on(body, "stop_loss(target, 2%)")
    result = compile(source, env(prices=PRICES))
    assert result.ok and [d.code for d in result.diagnostics] == ["W_NO_ENTRY"]
    span = result.diagnostics[0].span
    assert cut(source, span.start, span.end) == where or where == "free"


@pytest.mark.parametrize("body", [
    "if close > 100KRW and not holding(target) { buy(target, 1shares) }",
    'if not holding(target) { if between_time("10:00", "11:00") { buy(target, 1shares) } }',
    "if holding(leader) { buy(target, 1shares) }",
    "if not holding(target) { alert(true) }",
])
def test_a_buy_with_a_moment_is_fine(body):
    result = compile(TWO + on(body, "stop_loss(target, 2%)"), env(prices=PRICES))
    assert "W_NO_ENTRY" not in [d.code for d in result.diagnostics]
