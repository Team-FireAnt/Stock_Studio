"""팀의 v0 명세를 문서만 읽고 확인한다. 기대값은 문서에 적힌 숫자이거나 손으로 계산한 것이다.

주석의 문서 이름
- [v0 N장] origin/Alchemy 의 alchemy/spec/language.md. `>` 상자는 아직 정하지 않은 추천이라 시험하지 않는다.
- [README] origin/Alchemy 의 README.md
- [데모 N장] docs/alchemy.md, [계약] app/contracts.py
"""
import random
import unicodedata
from dataclasses import replace
from fractions import Fraction

import pytest

from app.contracts import MICRO, Bar
from spec_env import (
    ENV, HYNIX, JUSUNG, NEXT_DAY, SAMSUNG, SYNTAX_CODES, TYPE_CODES, FakeContext, accept, bar, candles, code,
    compile_alchemy, cut, draw, errors, micro, misjudged, mistakes, place, reject, replay, truth, values,
)

# ---- [v0 6장] 컴파일러·VM 공통 판정 예제 ----


def test_shared_case_division_binds_before_subtraction():
    bars = [bar(0, 105, high=110, low=100)]
    assert values("high - low / 2", bars) == [60]
    assert values("(high - low) / 2", bars) == [5]


SHARED_CASES = [  # (본문, 오류 코드, 밑줄이 닿아야 하는 곳)
    (["signal breakout = close = high"], "E_SYNTAX", "close = high"),
    (["signal up = close > volume"], "E_UNIT", "close > volume"),
    (["average = sma(close, 20m)"], "E_UNIT", "sma(close, 20m)"),
    (["close = 1"], "E_NAME", "close = 1"),
    (["signal up = close > closing_price"], "E_NAME", "closing_price"),
    (["average = close", "average = open"], "E_NAME", "average = open"),
    (["average = sma(close, 0)"], "E_WINDOW", "sma(close, 0)"),
    (["future = close[-1]"], "E_HISTORY", "close[-1]"),
    (["moving = close[volume]"], "E_HISTORY", "close[volume]"),
    (["signal up = 10shares"], "E_TYPE", "10shares"),
    (["signal up = close > 0.0000001KRW"], "E_LITERAL", "0.0000001KRW"),
    (["signal up = close > 3krw"], "E_LITERAL", "3krw"),
    (["signal up = stock.ticker == 005930"], "E_LITERAL", "005930"),
]


@pytest.mark.parametrize("body, expected, where", SHARED_CASES, ids=[body[-1] for body, _, _ in SHARED_CASES])
def test_shared_case_is_rejected_at_the_faulty_expression(body, expected, where):
    source = code(*body)
    span = reject(source, expected).span
    start, end = place(source, where)
    assert span.start < end and span.end > start, cut(source, span.start, span.end)


def test_shared_case_literal_takes_the_unit_of_its_context():
    """30000KRW 는 가격과도 총액과도 비교할 수 있다. 변수에 담아도 같다(2026-12-24에 바뀐 판정)."""
    assert truth("close > 30000KRW", bars=candles(30_001)) is True
    assert truth("30000KRW < close and traded_value >= 30000KRW", bars=candles(30_001)) is True
    assert truth("close > threshold and traded_value >= threshold", "threshold = 30000KRW", bars=candles(30_001)) is True


def test_shared_case_bracket_error_shows_both_places():
    """[v0 2장] 잘못 닫은 위치와 시작 위치를 함께 표시한다."""
    source = code("average = sma(close[1), 20)")
    error = reject(source, "E_DELIMITER")
    assert error.span.start == place(source, "), 20")[0]
    assert place(source, "[")[0] in [span.start for _, span in error.related]
    assert "]" in error.message + error.hint

    source = code("previous = close[1")  # 다음 줄의 } 가 [ 를 닫으려 한다
    error = reject(source, "E_DELIMITER")
    assert place(source, "[")[0] in [span.start for _, span in error.related]
    assert "]" in error.message + error.hint


FIVE_BARS = candles(100, 102, 101, 103, 102)


def test_readme_program_signals_only_on_the_fourth_bar():
    """[README 한 프로그램으로 보는 Alchemy] 다섯 봉의 표."""
    source = code("prior_avg_close = sma(close[1], 3)", "signal above_avg_close = close > prior_avg_close")
    assert replay(source, FIVE_BARS).fired("above_avg_close") == [4]
    assert values("close[1]", FIVE_BARS) == [None, 100, 102, 101, 103]
    assert values("sma(close[1], 3)", FIVE_BARS) == [None, None, None, 101, 102]
    each_bar = [truth("close > sma(close[1], 3)", bars=FIVE_BARS[:n]) for n in range(1, 6)]
    assert each_bar == [None, None, None, True, False]  # 앞의 셋은 거짓이 아니라 "준비 중"이고, 끝은 102 > 102 다


def test_breakout_example_at_its_boundaries():
    """[v0 첫 예제] 직전 20봉의 고가를 넘고, 거래량이 평균의 2배 이상이고, 거래대금이 1억 원 이상."""
    source = code(
        "prior_high = highest(high[1], 20)",
        "prior_avg_volume = sma(volume[1], 20)",
        "active_trading = prior_avg_volume > 0shares and volume >= prior_avg_volume * 2",
        "signal breakout = close > prior_high and active_trading and traded_value >= 100000000KRW",
    )
    quiet = candles(*[10_000] * 20, high=10_050, volume=5_000)
    enough = bar(20, 10_100, volume=10_000, value=100_000_000)  # 거래량 정확히 2배, 거래대금 정확히 1억 원
    assert replay(source, [*quiet, enough]).fired("breakout") == [21]
    assert replay(source, [*quiet[1:], enough]).fired("breakout") == []  # 앞선 봉이 19개뿐이면 신호가 없다
    for short in (dict(volume=9_999), dict(value=99_999_999), dict(close=10_050)):  # 고점과 같으면 넘은 것이 아니다
        assert replay(source, [*quiet, replace(enough, **short)]).fired("breakout") == [], short


def test_other_document_examples_compile():
    accept(code(  # [README 지표 함수와 사용자가 붙이는 이름]
        "prior_20_bar_high = highest(high[1], 20)",
        "prior_avg_volume = sma(volume[1], 20)",
        "heavy_volume = prior_avg_volume > 0shares and volume >= prior_avg_volume * 2",
        "signal high_volume_breakout = close > prior_20_bar_high and heavy_volume",
    ))
    accept(code(  # [v0 4장] 당일 고가
        "prior_avg_volume = sma(volume[1], 20)",
        "at_day_high = close == day_high",
        "signal day_high_on_volume = at_day_high and prior_avg_volume > 0shares and volume >= prior_avg_volume * 2",
    ))
    accept(code(  # [v0 7장] v0.1 함수 표의 예시
        "ma = sma(close, 20)",
        "signal breakdown = close < lowest(low[1], 10)",
        "signal golden_cross = crosses_above(sma(close, 5), ma)",
        "signal lost_support = crosses_below(close, ma)",
    ))


# ---- [v0 1장] 어휘와 토큰 ----


MALFORMED_LITERALS = [
    ".5", "1.", "1e3", "1_000", "005930", "1,000",  # 숫자
    "3 %", "3krw", "10mfoo", "10 shares", "10.5shares", "1.5m",  # 단위. 수량과 분의 소수는 [v0 3장]
]


def test_malformed_literals_are_rejected_on_their_line():
    lines = {literal: reject(code("fine = close", f"wrong = {literal}")).span.line for literal in MALFORMED_LITERALS}
    assert lines == dict.fromkeys(MALFORMED_LITERALS, 3)


def test_literal_forms_the_token_table_allows():
    assert mistakes({
        "close * 0.5 == 50KRW": True,
        "close + close * -3% == 97KRW": True,
        "close * 1.5% == 1.5KRW": True,
        "volume==20shares": True,
        "close>=100KRW // 종가": True,  # 공백 없이 붙이고 줄 끝에 주석
        "true and close > 0KRW": True,
        "false or close > 0KRW": True,
    }) == {}
    accept(code("wait = 10m"))


def test_strings_keep_leading_zeros_and_allow_two_escapes():
    assert mistakes({
        'stock.ticker == "005930"': True,
        'stock.ticker == "5930"': False,
        r'stock.ticker != "\"\\"': True,
        'stock.ticker != "// 문자열 안에서는 주석이 아니다"': True,
    }) == {}
    for wrong in (r'"\n"', '"005930', "'005930'"):
        reject(code(f"signal same = stock.ticker == {wrong}"), *SYNTAX_CODES)


def test_names_are_case_sensitive_and_keywords_match_whole_words_only():
    accept(code("Close = close", "signal_price = Close", "order = close", "android = close", "nothing = close",
                "_1 = close"))
    reject(code("first = Open"), "E_NAME")
    reject(code("1st = close"), *SYNTAX_CODES)
    reject(code("😀 = close"), *SYNTAX_CODES)


def test_two_unicode_spellings_of_a_korean_name_are_one_name():
    """이름은 NFC 로 정규화한다. 맥에서 옮겨 온 글자는 자모가 풀려 있을 수 있다."""
    whole, apart = "평균", unicodedata.normalize("NFD", "평균")
    assert whole != apart
    source = code(f"{apart} = sma(close, 2)", f"signal 돌파 = close > {whole}")
    assert replay(source, candles(100, 110)).fired("돌파") == [2]
    reject(code(f"{apart} = close", f"{whole} = open"), "E_NAME")


def test_reserved_and_builtin_names_cannot_be_redefined():
    builtin = """open high low close volume traded_value bar_open_time bar_close_time prev_day_close reference_price
                 change_from_prev_close_pct stock market sma highest lowest crosses_above crosses_below bar_close"""
    assert misjudged(code(f"{name} = close") for name in "on signal and or not true false".split()) == {}
    assert misjudged((code(f"{name} = 1") for name in builtin.split()), "E_NAME") == {}
    reject(code("signal close = close > open"), "E_NAME")


# 데모에서 새로 뜻이 생긴 단어. v0 에는 없던 것이라 v0 프로그램은 이름으로 쓸 수 있다.
NEW_WORDS = """strategy guard fn if where top count ema rsi stdev abs min max tick_size within between_time holding
    position buy sell take_profit stop_loss max_hold plot hline highlight mark alert theme kospi kosdaq vwap
    upper_limit_price lower_limit_price by name color text max_slip if_unfilled reprice red yellow""".split()


@pytest.mark.parametrize("lines", [
    ("{word} = close > open", "signal up = {word} and volume > 0shares"),
    ("signal {word} = close > open",),
], ids=["variable", "signal"])
def test_v0_programs_may_use_the_new_words_as_names(lines):
    """[데모 머리말] v0 프로그램은 똑같이 컴파일되고 똑같은 봉에서 신호를 낸다."""
    bars = [bar(0, 110, open=100), bar(1, 100, open=110), bar(2, 120, open=100)]
    broken = {}
    for word in NEW_WORDS:
        source = code(*(line.format(word=word) for line in lines))
        result = compile_alchemy(source, ENV)
        name = "up" if len(lines) == 2 else word
        outcome = replay(source, bars).fired(name) if result.ok else errors(result)[0].message
        if outcome != [1, 3]:
            broken[word] = outcome
    assert broken == {}


def test_v0_program_mixing_new_words_still_means_the_same():
    """[데모 머리말]. where 로 시작하는 대입문은 앞줄에 이어 붙이면 안 된다. 그러면 v0 프로그램이 깨진다."""
    source = code("count = 2", "top = highest(high[1], count)", "if = close > top", "where = volume > 10shares",
                  "signal guard = if and where")
    run = replay(source, candles(100, 110, 120, 115, 130))
    assert run.fired("guard") == [3, 5]  # 넷째 봉은 직전 두 봉의 고가 120 아래다


# ---- [v0 2장] 괄호와 문장 ----


def test_shapes_the_bracket_table_allows():
    for source in (
        code("middle = (high + low) / 2", "average = sma(close[1], 20)", "same = close[0]",
             "earlier = sma(close, 5)[1]"),
        code("average = sma(\n        close,\n\n        20\n    )", "middle = (high\n        + low) / 2"),
        "on bar_close(1m) { signal up = close > open }",  # 닫는 } 바로 앞의 마지막 문장
        "on bar_close(1m) { }",
        "\n// 앞의 빈 줄과 주석\n\n" + code("", "a = close // 설명", "", "b = a") + "\n// 끝\n\n",
    ):
        accept(source)


def test_shapes_the_bracket_table_forbids():
    assert misjudged([
        code("x = ()"),
        code("x = 2(close)"),
        code("x = sma(close, 20,)"),
        "signal up = close > open\n" + code("x = close"),  # 본문 밖의 문장
        code("on bar_close(1m) {", "}"),
        code("x = close") + code("y = close"),
        code("{", "x = close", "}"),
        code("x = close y = open"),
        code("x = close; y = open"),
        code("x = close +", "close"),  # 괄호 없이 다음 줄에 이어 쓴 식
        code("x = (close + open"),
        "on bar_close(1m) {\n    x = close\n",  # 닫지 않은 본문
        "",
    ], *SYNTAX_CODES) == {}


def test_handler_period_is_a_positive_whole_number_of_minutes():
    assert accept(code("x = close", every="1m")).interval == 1
    assert accept(code("x = close", every="5m")).interval == 5
    for period in ("0m", "1.5m", "5", "10shares", ""):
        reject(code("x = close", every=period))


def test_parser_recovers_and_reports_the_next_line_too():
    """[README 구현 순서 1] 잘못된 대괄호의 위치와 다음 줄의 오류를 함께 보고한다."""
    result = compile_alchemy(code("average = sma(close[1), 3)", "signal up = close = open", "fine = close"), ENV)
    assert {d.span.line for d in errors(result)} == {2, 3}


# ---- 위치: [v0 1장]의 [start, end) 를 [계약 Span]처럼 UTF-16 으로 센 것 ----


def test_positions_are_utf16_offsets():
    """이모지는 UTF-16 두 칸, 한글은 한 칸이다. UTF-8 바이트나 파이썬 글자 수로 세면 어긋난다."""
    source = "// 😀 급등 찾기\n" + code("평균 = sma(close, 3)", 'signal 돌파 = stock.ticker != "😀" and close > 평군')
    span = reject(source, "E_NAME").span
    assert (span.start, span.end) == place(source, "평군")
    assert (span.line, span.end_line) == (4, 4)


def test_line_and_column_count_from_one():
    source = code("평균 = sma(close, 3)", "signal 돌파 = close > 평군")
    span = reject(source, "E_NAME").span
    column = len("    signal 돌파 = close > ") + 1
    assert (span.line, span.col, span.end_line, span.end_col) == (3, column, 3, column + 2)


def test_crlf_is_one_line_break():
    source = code("average = sma(close[1], 3)", "signal up = close > average").replace("\n", "\r\n")
    assert replay(source, FIVE_BARS).fired("up") == [4]
    source = source.replace("> average", "> averag")
    span = reject(source, "E_NAME").span
    assert cut(source, span.start, span.end) == "averag"
    assert (span.line, span.col) == (3, len("    signal up = close > ") + 1)


def test_wrong_window_unit_underlines_the_argument():
    """[README 진단과 디버거] sma(close[1], 3m) 에서 3m 아래에 밑줄을 긋는다."""
    source = code("prior_avg_close = sma(close[1], 3m)")
    span = reject(source, "E_UNIT").span
    assert cut(source, span.start, span.end) == "3m"


# ---- [v0 3장] 연산 순서와 타입 ----


def test_operator_order():
    """시가 90, 고가 110, 저가 80, 종가 100원인 봉에서 우선순위 표의 줄마다 확인한다."""
    assert mistakes({
        "close * (12 / 3 * 2) == close * 8": True,
        "close * (10 - 3 - 2) == close * 5": True,
        "close * (2 + 3 * 4) == close * 14": True,
        "close * ((2 + 3) * 4) == close * 20": True,
        "close * (5 / 2) == close * 2.5": True,
        "-close[0] + high == 10KRW": True,  # -(close[0]) + high. 뒤의 덧셈까지 묶으면 -210 이다
        "high - low > open - low": True,
        "low < close and close < high": True,
        "not close > open": False,  # not (close > open)
        "not close > open and close < open": False,  # (not a) and b. not (a and b) 면 참이다
        "close > open or close > open and close < open": True,  # a or (b and c). (a or b) and c 면 거짓이다
    }) == {}
    reject(code("signal between = low < close < high"), *SYNTAX_CODES, *TYPE_CODES)


def test_history_applies_to_the_result_on_its_left():
    bars = candles(100, 103, 106, 121)
    assert values("sma(close, 3)[1]", bars) == [None, None, None, 103]
    assert values("(close - open)[2]", [bar(0, 105, open=100), *bars[1:]]) == [None, None, 5, 0]
    assert values("change[1]", bars, "change = close - close[1]") == [None, None, 3, 3]


def test_comparisons_at_equality():
    assert mistakes({
        "close >= 100KRW": True, "close <= 100KRW": True, "close == 100KRW": True,
        "close > 100KRW": False, "close < 100KRW": False, "close != 100KRW": False,
    }) == {}


def test_units_the_arithmetic_table_allows():
    """시가 90, 고가 110, 저가 80, 종가 100원, 20주, 거래대금 1,950원인 봉."""
    assert mistakes({
        "high - low == 30KRW": True,
        "volume - 5shares == 15shares": True,
        "(high + low) / 2 == 95KRW": True,
        "volume * 2 == 40shares and 2 * volume == 40shares": True,
        "close * 10shares > 999KRW and close * 10shares < 1001KRW": True,  # 가격 × 수량 = 금액
        "10shares * close == close * 10shares": True,
        "close * volume > traded_value": True,  # 2,000원 > 1,950원. 봉 거래대금은 종가 × 거래량이 아니다
        "traded_value / volume == 97.5KRW": True,  # 금액 ÷ 수량 = 가격
        "close + close * 3% == 103KRW and 3% * close == 3KRW": True,
        "volume * 50% == 10shares and traded_value * 10% == 195KRW": True,
        "high / low == 137.5%": True,  # 같은 단위끼리 나누면 비율
        "volume / 10shares == 200%": True,
        "(high / low) * 2 == 275%": True,
    }) == {}


UNITS_THAT_DO_NOT_MIX = [
    # 산술 표에 없는 조합
    "close + volume", "close + 10shares", "close + 3%", "close - 100", "close + traded_value", "close * close",
    "traded_value * volume", "volume / close", "100 / close", "bar_close_time - bar_open_time",
    # 비교는 같은 단위끼리만
    "close > 70000", "close > 10shares", "volume > 100", "close > traded_value", "bar_close_time > 1000",
    "change_from_prev_close_pct >= 3", "volume / volume >= 2", "stock.ticker == 5930", "(close > open) == 1",
    # 문자열과 논리값은 같은지만 비교한다
    'stock.ticker > "005930"', "(close > open) < (high > low)",
    # 논리 연산은 논리 타입만, 단항 음수는 숫자 계열만 받는다
    "close and close > open", "close > open or volume", "not close",
    "-(close > open)", "-bar_close_time", "-stock.ticker",
]


def test_units_that_do_not_mix_are_type_errors():
    assert misjudged((code(f"x = {expression}") for expression in UNITS_THAT_DO_NOT_MIX), "E_UNIT", "E_TYPE") == {}


def test_equality_of_bools_and_order_of_times():
    bars = [bar(0, 110, open=100), bar(1, 111, open=100), bar(5, 112, open=100)]
    assert mistakes({
        "(close > open) == (high > low)": True,
        "(close > open) != (close > close[1])": False,
        "bar_open_time < bar_close_time": True,
        "bar_close_time[2] == bar_open_time[1]": True,  # 구간은 시작 포함, 종료 제외라서 이어진 봉은 경계를 나눈다
        "bar_close_time[1] < bar_open_time": True,  # 체결이 없던 3분에는 봉이 없다
    }, bars=bars) == {}


def test_fixed_point_rounds_half_to_even():
    """소수 6자리. 1, 3, 5, 7원을 2,000,000 으로 나누면 끝자리가 0.5, 1.5, 2.5, 3.5 로 정확히 절반이다."""
    bars = candles(1, 3, 5, 7)
    assert micro(values("close / 2000000", bars)) == [0, 2, 2, 4]
    assert micro(values("-close / 2000000", bars)) == [0, -2, -2, -4]
    assert micro(values("close / 1000 * 0.05%", bars)) == [0, 2, 2, 4]  # 곱셈도 같다: 0.001 × 0.0005
    assert micro(values("close * 2 / 3", bars)) == [666_667, 2_000_000, 3_333_333, 4_666_667]
    assert micro(values("-close * 2 / 3", bars)) == [-666_667, -2_000_000, -3_333_333, -4_666_667]


def test_ratio_is_rounded_before_it_is_compared():
    """34,333 / 33,333 의 등락률은 3.00000300...% 지만 소수 6자리로는 정확히 3% 다."""
    source_bars, ctx = candles(34_333), FakeContext(prev={SAMSUNG: 33_333})
    assert truth("change_from_prev_close_pct == 3%", bars=source_bars, ctx=ctx) is True
    assert truth("change_from_prev_close_pct > 3%", bars=source_bars, ctx=ctx) is False


def test_literal_precision_and_range():
    """저장값은 i64, 소수 6자리다. 가장 큰 값은 9,223,372,036,854.775807."""
    accept(code("a = 0.000001KRW", "b = 0.0001%", "c = 9223372036854.775807KRW"))
    beyond = ("0.0000001", "0.00001%", "9223372036854.775808KRW", "9223372036855KRW")  # 0.00001% 는 0.0000001 이다
    assert misjudged((code(f"x = {literal}") for literal in beyond), "E_LITERAL") == {}


def test_zero_divisor_known_before_running_is_a_compile_error():
    assert misjudged(code(f"x = close / {divisor}") for divisor in ("0", "0KRW", "(2 - 2)")) == {}


# ---- [v0 4장] 변수, 함수와 결측값 ----


def test_scope_rules():
    assert misjudged([
        code("b = a", "a = close"),
        code("a = a + close"),
        code("signal up = close > open", "signal up = close < open"),
        code("up = close > open", "signal up = up"),  # 신호와 변수도 한 스코프다
        code("x = avg(close, 3)"),
    ], "E_NAME") == {}


def test_signal_cannot_be_read_back():
    """출력을 식에서 재사용하려면 조건을 먼저 일반 변수로 선언한다."""
    reject(code("signal up = close > open", "signal both = up and close > 0KRW"), *TYPE_CODES)


def test_integer_constants_work_as_windows_and_offsets():
    bars = candles(100, 103, 106, 121)
    assert values("sma(close, bars)", bars, "bars = 3") == [None, None, 103, 110]
    assert values("sma(close, n)", bars, "m = 2 * 3", "n = m - 3") == [None, None, 103, 110]
    assert values("close[bars]", bars, "bars = 3") == [None, None, None, 100]
    assert values("close[2 + -1]", bars) == [None, 100, 103, 106]


def test_windows_below_one_and_offsets_below_zero():
    assert misjudged((code(f"x = sma(close, {window})") for window in ("-1", "2 - 2")), "E_WINDOW") == {}
    reject(code("n = 1 - 2", "x = close[n]"), "E_HISTORY")


def test_windows_and_offsets_must_be_integer_constants():
    """나눗셈은 정수 상수식에 들지 않는다."""
    wrong = ("sma(close, 4 / 2)", "sma(close, 2.0)", "sma(close, volume)", "sma(close, 3shares)", "close[1.0]",
             "close[1m]", "3[1]")
    assert misjudged(code(f"x = {expression}") for expression in wrong) == {}


def test_function_signatures():
    wrong = ("sma(close)", "sma(close, 3, 4)", "sma(close > open, 3)", "highest()", "crosses_above(close)",
             "crosses_above(close, volume)", "crosses_below(close > open, open)", "sma > close", "close(3)")
    assert misjudged((code(f"x = {expression}") for expression in wrong), *TYPE_CODES) == {}


def test_missing_value_logic():
    """거짓과 결측의 and 는 거짓, 참과 결측의 or 는 참이고, 확정할 수 없으면 결측이다([README 시계열 실행 규약 4])."""
    assert mistakes({
        "no and unknown": False, "unknown and no": False, "yes or unknown": True, "unknown or yes": True,
        "yes and unknown": None, "unknown and yes": None, "no or unknown": None, "unknown or no": None,
        "not unknown": None, "unknown and unknown": None, "unknown == unknown": None, "unknown == yes": None,
        "close + close[5] > 0KRW": None, "close == close[5]": None, "sma(close, 3) > 0KRW": None,
    }, "yes = close > 0KRW", "no = close < 0KRW", "unknown = close[5] > 0KRW", bars=candles(100, 100)) == {}


def test_missing_value_inside_a_window_makes_the_result_missing():
    """[v0 7장] 창 안에 결측이 있으면 결과도 값없음. 기준가를 모르는 셋째 봉이 창에서 나갈 때까지다."""
    ctx = [FakeContext(reference={SAMSUNG: price} if price else {}) for price in (100, 110, None, 130, 140, 150)]
    bars = candles(*[1_000] * 6)
    assert values("sma(reference_price, 2)", bars, ctx=ctx) == [None, 105, None, None, 135, 145]
    assert values("highest(reference_price, 2)", bars, ctx=ctx) == [None, 110, None, None, 140, 150]


def test_right_side_is_not_evaluated_when_the_left_side_decides():
    """시가와 종가가 같아 오른쪽을 계산하면 0 으로 나누는 봉."""
    flat = [bar(0, 100, open=100, high=110, low=90)]
    assert truth("close > open and (high - low) / (close - open) > 200%", bars=flat) is False
    assert truth("close == open or (high - low) / (close - open) > 200%", bars=flat) is True
    assert replay(code("signal s = (high - low) / (close - open) > 200% and close > open"), flat).results[0].error


def test_indicator_counts_bars_whose_condition_was_skipped():
    """[README 시계열 실행 규약 3] 왼쪽이 거짓이던 봉도 평균에 들어간다."""
    bars = [bar(0, 100), bar(1, 200), bar(2, 300), bar(3, 400, volume=200)]
    source = code("signal and_side = volume > 100shares and sma(close, 3) == 300KRW",
                  "signal or_side = not (volume <= 100shares or sma(close, 3) != 300KRW)")
    run = replay(source, bars)
    assert (run.fired("and_side"), run.fired("or_side")) == ([4], [4])


def test_a_variable_read_twice_is_updated_once():
    """[README 컴파일러] 여러 곳에서 같은 이름을 읽어도 지표는 한 번만 갱신한다."""
    source = code("average = sma(close, 2)", draw("average", "한 번"), draw("average * 2", "두 번"),
                  draw("average[1]", "직전"))
    run = replay(source, candles(100, 110, 130, 170))
    assert run.drawn(run.plot("한 번")) == [None, 105, 120, 150]
    assert run.drawn(run.plot("두 번")) == [None, 210, 240, 300]
    assert run.drawn(run.plot("직전")) == [None, None, 105, 120]


# ---- [v0 7장] 이동창과 교차 ----


def recent(series: list, n: int) -> list[list | None]:
    """봉마다 최근 n개를 새로 모은다. 모자라거나 값없음이 섞이면 None."""
    windows = [series[max(0, end - n):end] for end in range(1, len(series) + 1)]
    return [None if len(w) < n or None in w else w for w in windows]


def mean_micro(window: list | None) -> int | None:
    return None if window is None else round(Fraction(sum(window) * MICRO, len(window)))  # Fraction 의 round 는 절반이면 짝수다


def test_windows_match_a_slow_reference():
    """[README 정확도 측정] 최근 N개를 매번 처음부터 계산하는 방법과 비교한다."""
    rng = random.Random(1224)
    bars = [bar(i, rng.randrange(9_000, 11_000), high=rng.randrange(11_000, 12_000), low=rng.randrange(8_000, 9_000),
                volume=rng.randrange(1, 500)) for i in range(60)]
    close, high, low, volume = ([getattr(b, name) for b in bars] for name in ("close", "high", "low", "volume"))
    assert micro(values("sma(close, 7)", bars)) == [mean_micro(w) for w in recent(close, 7)]
    assert micro(values("sma(volume[2], 6)", bars)) == [mean_micro(w) for w in recent([None, None, *volume[:-2]], 6)]
    assert values("highest(high, 5)", bars) == [w and max(w) for w in recent(high, 5)]
    assert values("lowest(low[1], 4)", bars) == [w and min(w) for w in recent([None, *low[:-1]], 4)]
    twice = recent([None if w is None else min(w) for w in recent(low, 3)], 4)  # 지표의 지표
    assert values("highest(lowest(low, 3), 4)", bars) == [w and max(w) for w in twice]


def test_average_volume_may_have_a_fraction_of_a_share():
    """[v0 3장] 평균 거래량에는 소수 주가 생길 수 있다."""
    bars = [bar(0, 100, volume=3), bar(1, 100, volume=4)]
    assert truth("sma(volume, 2) * 2 == 7shares and sma(volume, 2) == 3.5 * 1shares", bars=bars) is True


def test_crossing_needs_a_previous_pair_and_happens_once():
    """직전에는 a <= b 였고 지금 a > b. 100원 선에 닿기만 하면 넘은 것이 아니고, 닿았다가 다시 오르면 새로 넘은 것이다."""
    source = code("line = close * 0 + 100KRW", "up = crosses_above(close, line)", "down = crosses_below(close, line)",
                  "signal above = up", "signal below = down", "signal known = up or not up")
    run = replay(source, candles(100, 101, 102, 100, 101, 99, 98, 100, 101))
    assert run.fired("above") == [2, 5, 9]
    assert run.fired("below") == [6]
    assert run.fired("known") == [2, 3, 4, 5, 6, 7, 8, 9]  # 첫 봉은 직전 값이 없어 거짓도 아니다


def test_crossing_an_average_waits_until_both_averages_exist():
    """3봉 평균은 100, 103.33, 110, 106.67 이다. 셋째 봉에는 직전 평균이 없다."""
    source = code("average = sma(close, 3)", "signal up = crosses_above(close, average)",
                  "signal down = crosses_below(close, average)")
    run = replay(source, candles(100, 100, 100, 110, 120, 90))
    assert (run.fired("up"), run.fired("down")) == ([4], [6])


# ---- [v0 4·5장] 시세 필드 ----


def test_volume_and_traded_value_example():
    """[v0 5장] 100원에 2주, 110원에 1주가 체결된 봉."""
    assert mistakes({
        "volume == 3shares and traded_value == 310KRW": True,
        "traded_value / volume == 103.333333KRW": True,
        "close * volume == traded_value": False,
    }, bars=[bar(0, 110, open=100, high=110, low=100, volume=3, value=310)]) == {}


def test_three_price_bases_example():
    """[v0 5장] 전일 종가 10,000원, 직전 봉 10,300원, 지금 10,500원이면 5% 와 약 1.94% 다."""
    ctx = FakeContext(prev={SAMSUNG: 10_000}, reference={SAMSUNG: 9_000})  # 권리락으로 기준가가 다른 날
    assert mistakes({
        "change_from_prev_close_pct == 5%": True,
        "(close - prev_day_close) / prev_day_close == change_from_prev_close_pct": True,
        "(close - close[1]) / close[1] == 1.9417%": True,  # 200 / 10,300 = 0.0194174...
        "prev_day_close == 10000KRW and reference_price == 9000KRW": True,
    }, bars=candles(10_300, 10_500), ctx=ctx) == {}


def test_unknown_previous_close_is_missing_not_zero():
    """전일 종가가 없거나 0 이하면 값없음."""
    assert mistakes({
        "prev_day_close > 0KRW": None, "reference_price > 0KRW": None, "change_from_prev_close_pct > -100%": None,
    }) == {}
    assert truth("change_from_prev_close_pct > -100%", ctx=FakeContext(prev={SAMSUNG: 0})) is None


def test_stock_and_market_names():
    for symbol, market in ((HYNIX, "KOSPI"), (JUSUNG, "KOSDAQ")):
        names = f'stock.ticker == "{symbol}" and stock.exchange == "KRX" and market.name == "{market}"'
        assert truth(names, bars=[bar(0, 100, symbol=symbol)], env=replace(ENV, symbol=symbol)) is True


def test_history_continues_over_nights_without_filling_gaps():
    """[v0 5장] 휴일 뒤 첫 봉의 close[1] 은 직전 확정 봉이고, sma 는 빈 시간이 아니라 관측을 센다."""
    bars = [bar(388, 100), bar(390, 110), bar(0, 150, day=NEXT_DAY), bar(7, 160, day=NEXT_DAY)]
    assert values("close[1]", bars) == [None, 100, 110, 150]
    assert values("sma(close, 3)", bars) == [None, None, 120, 140]


# ---- [README 시계열 실행 규약] 확정과 오류 ----


@pytest.mark.parametrize("risky, broken", [
    ("(high - low) / (close - open) > 200%", dict(close=500, open=500)),  # 데이터로 정해진 0 분모
    ("close * 9000000000000 > 0KRW", dict(close=2)),  # 18조는 저장할 수 있는 가장 큰 값 9.2조를 넘는다
], ids=["zero-division", "overflow"])
def test_run_error_discards_the_bar_and_the_state_it_changed(risky, broken):
    source = code(draw("sma(close, 2)", "평균"), draw("close[1]", "직전"),
                  "signal new_high = close > highest(high[1], 2)", f"signal risky = {risky}")
    good = [bar(i, 1, open=2) for i in (0, 1, 2, 4, 5)]
    run = replay(source, [*good[:3], bar(3, **broken), *good[3:]])
    assert [bool(r.error) for r in run.results] == [False, False, False, True, False, False]
    assert (run.results[3].drawings, run.results[3].alerts, run.results[3].intents) == ([], [], [])
    assert run.results[4:] == replay(source, good).results[3:]  # 그 봉이 아예 없었던 것과 같다


def test_same_bars_give_the_same_results():
    source = code("average = sma(close, 5)", "signal up = crosses_above(close, average)", draw("average"))
    rng = random.Random(7)
    bars: list[Bar] = [bar(i, rng.randrange(900, 1_100)) for i in range(80)]
    first, second = replay(source, bars), replay(source, bars)
    assert first.results == second.results and first.fired("up")
    assert [r.t for r in first.results] == [b.t + 60 for b in bars]  # 결과의 시각은 봉이 닫힌 시각


def test_program_says_what_it_needs():
    """[계약 Program] 종목을 선언하지 않은 프로그램은 차트에 띄운 종목 하나만 읽고, 사고팔지 않는다."""
    program = accept(code("signal up = close > sma(close[1], 3)"))
    assert (program.symbols, program.trade_symbols) == ((SAMSUNG,), ())
    assert (program.uses_index, dict(program.since)) == (False, {})
    assert program.warmup_bars >= 4  # 넷째 봉부터 값이 있다
    assert accept(code("signal up = close > highest(high[1], 20)")).warmup_bars >= 21
