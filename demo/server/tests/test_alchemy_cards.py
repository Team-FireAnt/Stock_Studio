"""조건 카드와 신호등: 문장이 자연스러운지, 숫자를 고치고 카드를 지운 코드가 돌아가는지, 지금 상태를 어떻게 적는지."""
from __future__ import annotations

import pytest
from test_alchemy import BOOK, EXAMPLES, GUIDE, HANMI, HYNIX, SAMSUNG, Market, bar, env, on, program_of
from test_alchemy_errors import cut
from test_alchemy_vm import THREE

from app.alchemy import VM, chart_only, compile
from app.alchemy.korean import josa
from app.alchemy.share import without_rules
from app.alchemy.source import apply_edits
from app.contracts import Card, PositionView, TextEdit, WatchValue

TWO = 'leader = stock("SK하이닉스")\ntarget = stock("한미반도체")\ntargets = leader.suppliers\nhbm = theme("HBM").members\n'
FOLLOW, SUPPLIERS = EXAMPLES["1-follow-leader"], EXAMPLES["2-suppliers"]


def said(card: Card) -> str:
    return "".join(p if isinstance(p, str) else p.text for p in card.parts)


def lights(source: str) -> list[str]:
    return [w.text for w in program_of(source).watches]


# ---- 문장 --------------------------------------------------------------------


@pytest.mark.parametrize("word, subject, object_, topic, way", [
    ("한미반도체", "한미반도체가", "한미반도체를", "한미반도체는", "한미반도체로"),
    ("LG화학", "LG화학이", "LG화학을", "LG화학은", "LG화학으로"),
    ("NAVER", "NAVER가", "NAVER를", "NAVER는", "NAVER로"),  # 네이버
    ("HMM", "HMM이", "HMM을", "HMM은", "HMM으로"),  # 에이치엠엠
    ("KT&G", "KT&G가", "KT&G를", "KT&G는", "KT&G로"),
    ("SK오션플랜트(주)", "SK오션플랜트(주)가", "SK오션플랜트(주)를", "SK오션플랜트(주)는", "SK오션플랜트(주)로"),  # 괄호는 읽지 않는다
    ("3", "3이", "3을", "3은", "3으로"),
    ("7", "7이", "7을", "7은", "7로"),  # ㄹ 받침 뒤에는 "로"
    ("1.5%", "1.5%가", "1.5%를", "1.5%는", "1.5%로"),
    ("volume", "volume이", "volume을", "volume은", "volume으로"),
    ("close", "close가", "close를", "close는", "close로"),
])
def test_particles_follow_the_sound(word, subject, object_, topic, way):
    assert [josa(word, pair) for pair in ("이/가", "을/를", "은/는", "으로/로")] == [subject, object_, topic, way]


@pytest.mark.parametrize("condition, sentences", [
    ("leader.change_from_prev_close_pct >= 3%", ["SK하이닉스가 전날보다 3% 이상 오름"]),
    ("leader.volume > sma(leader.volume[1], 20) * 3", ["SK하이닉스 거래량이 최근 20봉 평균의 3배 초과"]),
    ("crosses_above(target.close, highest(target.high[1], 20))", ["한미반도체가 직전 20봉 최고가를 넘어섬"]),
    ("crosses_below(target.close, sma(target.close, 20))", ["한미반도체가 20봉 평균가 아래로 내려감"]),
    ("kospi.change_from_prev_close_pct > 0%", ["코스피가 전날보다 오름"]),
    ("kospi.change_from_prev_close_pct < 0%", ["코스피가 전날보다 내림"]),
    ("kospi.change_from_prev_close_pct >= 0%", ["코스피가 전날보다 내리지 않음"]),
    ("not (kospi.change_from_prev_close_pct > 0%)", ["코스피가 전날보다 오르지 않음"]),
    ("0% > (target.close - target.open) / target.open", ["한미반도체 종가가 시가보다 낮음"]),
    ("within(kospi.change_from_prev_close_pct > 0% or target.close > target.open, 10m)",
     ["코스피가 전날보다 오르거나 한미반도체 종가가 시가보다 높음", "위 조건이 10분 안에 있었음"]),
    ("not holding(target)", ["한미반도체를 갖고 있지 않음"]),
    ("position(target).held >= 30m", ["한미반도체를 산 지 30분 이상 지남"]),
    ('between_time("09:05", "14:50")', ["시각이 09:05부터 14:50 사이"]),
    ("target.close > target.open and target.volume > 1000shares", ["한미반도체 종가가 시가보다 높음", "한미반도체 거래량이 1,000주보다 많음"]),
    ("target.close > target.open or target.volume > 1000shares", ["한미반도체 종가가 시가보다 높거나 거래량이 1,000주보다 많음"]),
    ("not (target.close > target.open)", ["한미반도체 종가가 시가보다 높지 않음"]),
    ("70000KRW < target.close", ["한미반도체 종가가 70,000원보다 높음"]),
    ("(target.close - target.day_open) / target.day_open <= -2%", ["한미반도체 종가가 오늘 시가보다 2% 이상 낮음"]),
    # 가격과 거래량을 견준 비율은 높낮이와 많고 적음으로 읽는다. 오르고 내리는 것은 전날과 견줄 때뿐이다
    ("(target.close - target.day_open) / target.day_open > 1%", ["한미반도체 종가가 오늘 시가보다 1% 넘게 높음"]),
    ("(target.volume - target.volume[1]) / target.volume[1] > 50%", ["한미반도체 거래량이 직전 봉 거래량보다 50% 넘게 많음"]),
    ("target.traded_value >= 1000000000KRW", ["한미반도체 거래대금이 10억원 이상"]),
    ("target.close - target.low > target.high - target.close", ["한미반도체 종가에서 저가를 뺀 값이 고가에서 종가를 뺀 값보다 큼"]),
    ("rsi(target.close, 14) < 30", ["한미반도체 14봉 RSI가 30보다 낮음"]),
    ("within(leader.change_from_prev_close_pct >= 3%, 10m)", ["SK하이닉스가 전날보다 3% 이상 오름", "위 조건이 10분 안에 있었음"]),
    ("count(targets where close > open) >= 3", ["SK하이닉스 공급사 종가가 시가보다 높음", "조건에 맞는 종목이 3종목 이상"]),
    ("count(hbm where change_from_prev_close_pct >= 3%) > 5", ["HBM 테마 종목이 전날보다 3% 이상 오름", "조건에 맞는 종목이 5종목보다 많음"]),
    ("sma(leader.close - leader.open, 5) > 0KRW", ["(SK하이닉스 종가 - 시가)의 5봉 평균이 0원보다 높음"]),  # 딱 맞는 표현이 없는 식
])
def test_conditions_read_like_korean(condition, sentences):
    assert lights(TWO + on(f"signal up = {condition}")) == sentences


@pytest.mark.parametrize("condition, sentence", [
    ("kospi.change_from_prev_close_pct > 0%", "코스피 전날 대비 등락률이 [0%]보다 높음"),
    ("not (kospi.change_from_prev_close_pct >= 0%)", "코스피 전날 대비 등락률이 [0%] 미만"),
    # "[0%] 넘게 내림"이라고 쓰면 0 을 3 으로 고쳤을 때 문장은 3% 내림인데 코드는 < 3% 가 된다
    ("kospi.change_from_prev_close_pct < 0%", "코스피 전날 대비 등락률이 [0%]보다 낮음"),
    ("(target.close - target.open) / target.open <= 0%", "한미반도체 종가의 시가 대비 등락률이 [0%] 이하"),
    # 빼기를 "내림"으로 풀어 쓴 문장에서는 빼기 뒤의 숫자만 고친다
    ("kospi.change_from_prev_close_pct < -3%", "코스피가 전날보다 [3%] 넘게 내림"),
    ("kospi.change_from_prev_close_pct > -3%", "코스피가 전날보다 [3%] 이상 내리지 않음"),
    ("kospi.change_from_prev_close_pct == -3%", "코스피 전날 대비 등락률이 [-3%]와 같음"),
    ("position(target).return_pct > -1.5%", "한미반도체 수익률이 [-1.5%]보다 높음"),
    ("target.close - target.open <= -1000KRW", "한미반도체 종가에서 시가를 뺀 값이 [-1000KRW] 이하"),
    ("target.close - target.open <= 0KRW - 1000KRW", "한미반도체 종가에서 시가를 뺀 값이 -1,000원 이하"),  # 계산한 값
])
def test_the_value_to_change_is_always_on_the_card(condition, sentence):
    """[ ] 안은 카드에서 고칠 수 있는 코드 글자다."""
    source = TWO + on(f"if {condition} {{ buy(target, 1shares, max_slip=0%) }}", "stop_loss(target, 2%)")
    cards = {c.section: "".join(p if isinstance(p, str) else f"[{cut(source, p.span.start, p.span.end)}]"
                                for p in c.parts)
             for c in compile(source, env()).cards}
    assert cards["when"] == sentence
    assert cards["buy"] == "한미반도체 [1shares] 매수, 신호 가격보다 [0%] 넘게 비싸면 사지 않음"


def test_the_first_example_as_cards():
    result = compile(FOLLOW, env(prices={HYNIX: 580_000, HANMI: 168_500}))
    assert [("  " * c.depth + said(c), c.section, c.watch) for c in result.cards] == [
        ("살펴보는 종목: SK하이닉스", "stocks", None),
        ("사고파는 종목: 한미반도체", "stocks", None),
        ("  SK하이닉스가 전날보다 1% 이상 오름", "when", "w1"),
        ("  SK하이닉스 거래량이 최근 20봉 평균의 2배 초과", "when", "w2"),
        ("위 조건이 10분 안에 있었음", "when", "w3"),
        ("한미반도체가 직전 20봉 최고가를 넘어섬", "when", "w4"),
        ("한미반도체를 갖고 있지 않음", "when", "w5"),
        ("한미반도체 10주 매수, 신호 가격보다 0.5% 넘게 비싸면 사지 않음", "buy", None),
        ("한미반도체를 산 가격보다 3% 오르면 모두 매도", "sell", None),
        ("한미반도체를 산 가격보다 1.5% 내리면 모두 매도", "sell", None),
        ("SK하이닉스가 전날보다 1% 이상 오르고 거래량이 최근 20봉 평균의 2배 초과인 구간을 노란색으로 칠함, 이름은 “SK하이닉스 상승”", "chart", None),
        ("한미반도체 직전 20봉 최고가를 보라색 선으로 그림, 이름은 “최근 최고가”", "chart", None),
    ]
    assert [(w.id, w.text) for w in result.program.watches] == [(c.watch, said(c)) for c in result.cards if c.watch]


def test_buying_and_selling_a_set():
    texts = [said(c) for c in compile(SUPPLIERS, env()).cards]
    assert f"사고파는 종목: SK하이닉스 공급사 {len(BOOK.suppliers(HYNIX))}개" in texts
    assert "조건에 맞는 종목을 거래량이 많은 순서로 2종목까지 500,000원어치씩 매수, 신호 가격보다 0.5% 넘게 비싸면 사지 않음" in texts
    assert "SK하이닉스 공급사를 산 가격보다 1.5% 내리면 모두 매도, 안 팔리면 가격을 고쳐 다시 주문함" in texts
    assert "SK하이닉스 공급사를 산 지 30분이 지나면 모두 매도" in texts
    assert "하루 손실이 50,000원을 넘으면 새로 사지 않음" in texts


def test_one_bar_is_read_as_one_time():
    """글에서는 시각을 한 번만 말하고, 카드에는 둘 다 남겨서 눌러서 넓힐 수 있게 한다."""
    source = TWO + on('if between_time("10:00", "10:00") { buy(target, 1shares) }', "stop_loss(target, 2%)")
    [card] = [c for c in compile(source, env()).cards if c.section == "when"]
    assert card.text == "시각이 10:00" and said(card) == "시각이 10:00부터 10:00 사이"


def test_a_partial_sell_says_what_is_left_to_the_exit_rules():
    source = TWO + on("if rsi(target.close, 14) > 70 { sell(target, 50%) }", "stop_loss(target, 2%)")
    texts = [said(c) for c in compile(source, env()).cards]
    assert "위 조건이 맞으면 한미반도체 보유 수량의 50% 매도" in texts


def test_two_buys_with_different_conditions_get_headings():
    source = THREE + on("if a.close > a.open { buy(b, 1shares) }", "if a.close < a.open { buy(c, 1shares) }",
                        "stop_loss(all, 2%)")
    cards = compile(source, env()).cards
    assert [(c.depth, said(c)) for c in cards if c.section == "when"] == [
        (0, "한미반도체를 사는 조건"), (1, "SK하이닉스 종가가 시가보다 높음"), (0, "삼성전자를 사는 조건"), (1, "SK하이닉스 종가가 시가보다 낮음")]


def test_names_of_drawings_can_be_seen_and_changed_on_the_card():
    source = on('highlight(close > open, color=yellow, name="오른 봉")', 'hline(70000KRW, name="저항선", color=red)',
                'plot(vwap, name="평균 가격", color=orange)', "highlight(close < open, color=blue)")
    cards = compile(source, env()).cards[1:]
    assert [said(c) for c in cards] == [
        "종가가 시가보다 높은 구간을 노란색으로 칠함, 이름은 “오른 봉”", "70,000원에 빨간색 가로선을 그림, 이름은 “저항선”",
        "오늘 평균 체결가를 주황색 선으로 그림, 이름은 “평균 가격”", "종가가 시가보다 낮은 구간을 파란색으로 칠함"]
    for card, plot, name in zip(cards, program_of(source).plots, ("오른 봉", "저항선", "평균 가격")):
        [chip] = [p for p in card.parts if not isinstance(p, str) and p.kind == "text"]
        assert (chip.text, chip.source, plot.name) == (name, f'"{name}"', name)
        edited = apply_edits(source, [TextEdit(chip.span.start, chip.span.end, '"새 이름"')])
        assert edited == source.replace(name, "새 이름") and "새 이름" in [p.name for p in program_of(edited).plots]


# ---- 카드로 코드 고치기 ------------------------------------------------------------


@pytest.mark.parametrize("source", [*EXAMPLES.values(), *GUIDE])
def test_chips_and_removals_edit_the_code_they_show(source):
    setting = env(prices={HYNIX: 580_000, HANMI: 168_500})
    result = compile(source, setting)
    for card in result.cards:
        for chip in (p for p in card.parts if not isinstance(p, str)):
            assert cut(source, chip.span.start, chip.span.end) == chip.source
            new = {"ratio": "0.4%", "shares": "2shares", "krw": "49000KRW", "bars": "7", "minutes": "4m", "number": "1",
                   "color": "pink"}.get(chip.kind)
            if new:
                edited = compile(apply_edits(source, [TextEdit(chip.span.start, chip.span.end, new)]), setting)
                assert edited.ok and len(edited.cards) == len(result.cards), (chip, edited.diagnostics)
        if card.remove:
            smaller = compile(apply_edits(source, card.remove), setting)
            assert smaller.ok and len(smaller.cards) < len(result.cards), (said(card), smaller.diagnostics)


def test_removing_one_condition_keeps_the_rest_as_written():
    cards = {said(c): c for c in compile(FOLLOW, env()).cards}
    first = apply_edits(FOLLOW, cards["SK하이닉스가 전날보다 1% 이상 오름"].remove)
    assert "    trigger = leader.volume > sma(leader.volume[1], 20) * 2\n" in first
    second = apply_edits(FOLLOW, cards["SK하이닉스 거래량이 최근 20봉 평균의 2배 초과"].remove)
    assert "    trigger = leader.change_from_prev_close_pct >= 1%\n\n" in second
    last = apply_edits(FOLLOW, cards["한미반도체를 갖고 있지 않음"].remove)
    assert "    if entry {\n" in last
    assert cards["한미반도체를 산 가격보다 1.5% 내리면 모두 매도"].remove == ()  # 손절을 지우면 살 수 없는 전략이 된다


def test_chart_only_keeps_the_drawings_and_drops_the_rules():
    setting = env()
    source, removed = chart_only(FOLLOW, setting)
    assert removed == ["한미반도체 10주 매수, 신호 가격보다 0.5% 넘게 비싸면 사지 않음", "한미반도체를 산 가격보다 3% 오르면 모두 매도",
                       "한미반도체를 산 가격보다 1.5% 내리면 모두 매도"]
    before, after = program_of(FOLLOW, setting), program_of(source, setting)
    assert not after.trade_symbols and not after.exits
    assert [(p.kind, p.name, p.color, p.symbols) for p in after.plots] == [(p.kind, p.name, p.color, p.symbols)
                                                                           for p in before.plots]
    assert "그 뒤 10분 안에" not in source and "entry" not in source  # 사는 데만 쓰던 조건과 그 주석도 없다
    assert source.startswith('strategy "') and "//" not in source  # 어느 주석에 규칙이 적혀 있을지 모르므로 모두 뺀다
    assert chart_only(EXAMPLES["4-golden-cross"], setting) == (EXAMPLES["4-golden-cross"], [])
    assert chart_only("on bar_close(1m) {", setting) == ("on bar_close(1m) {", [])  # 틀린 코드는 그대로 둔다


def test_drawings_of_my_own_trades_go_with_the_rules():
    """산 가격의 선과 "갖고 있는 구간"은 매매가 없으면 그려지지 않고, 코드에는 언제 파는지가 남는다."""
    source = """on bar_close(1m) {
    entry = stock.close > sma(stock.close, 20)
    gain = position(stock).return_pct
    highlight(entry, color=yellow)
    highlight(holding(stock), color=blue)
    plot(gain, name="수익률")
    signal 익절 = gain >= 3%
    if entry and not holding(stock) {
        buy(stock, 1shares)
        mark(entry, text="매수")
    }
    stop_loss(stock, 1.5%)
}
"""
    shared, removed = chart_only(source, env())
    assert shared == """on bar_close(1m) {
    entry = stock.close > sma(stock.close, 20)
    highlight(entry, color=yellow)
}
"""
    assert len(removed) == 6 and "파란색으로 칠함" in removed[0] and "수익률" in removed[1]
    unsold = source.replace("        buy(stock, 1shares)\n", "").replace("    stop_loss(stock, 1.5%)\n", "")
    assert chart_only(unsold, env()) == (shared, [*removed[:3], removed[4]])  # 매매 규칙이 없던 차트에서도 뺀다


def test_a_chart_without_rules_loses_only_the_drawings_of_my_own_trades():
    """그 그림만 쓰던 이름과 종목, 그 그림에 붙은 주석이 함께 빠진다. 나머지 주석은 맨 위의 것까지 그대로다."""
    source = """// 두 종목 함께 보기
strategy "반도체" // 이름

leader = stock("SK하이닉스")  // 앞 종목
target = stock("한미반도체")  // 산 종목

on bar_close(1m) {
    // 앞 종목이 뛴 구간
    surge = leader.close > sma(leader.close, 20)
    highlight(surge, name="뛴 구간") // 노란색

    // 15만 원에 샀다
    cost = position(target).avg_price
    plot(cost, name="산 가격")
    if surge and holding(target) {
        mark(surge, text="팔까") // 고민
    }

    alert(surge, "뛰었어요") // 알림
}
// 끝
"""
    shared, removed = chart_only(source, env())
    assert removed == ["한미반도체 평균 매입가를 주황색 선으로 그림, 이름은 “산 가격”",
                       "SK하이닉스 종가가 20봉 평균보다 높은 봉에 빨간색으로 “팔까” 표시"]
    assert shared == """// 두 종목 함께 보기
strategy "반도체" // 이름

leader = stock("SK하이닉스")  // 앞 종목

on bar_close(1m) {
    // 앞 종목이 뛴 구간
    surge = leader.close > sma(leader.close, 20)
    highlight(surge, name="뛴 구간") // 노란색

    alert(surge, "뛰었어요") // 알림
}
// 끝
"""
    assert chart_only(shared, env()) == (shared, [])
    windows, _ = chart_only(source.replace("\n", "\r\n"), env())
    assert windows == shared.replace("\n", "\r\n")
    nothing, _ = chart_only(on("highlight(holding(stock))"), env())
    assert compile(nothing, env()).ok and not program_of(nothing).plots  # 그런 그림뿐이면 남는 그림이 없다


@pytest.mark.parametrize("source", [
    EXAMPLES["3-volume-chart"], EXAMPLES["4-golden-cross"],
    '\r\n\t// holding(stock)\r\non bar_close(1m) {\r\n\thighlight(close > open, name="position(stock)") \r\n\r\n\r\n}',
], ids=["volume", "cross", "untidy"])
def test_a_chart_with_nothing_to_leave_out_is_shared_as_it_is(source):
    """빈 줄과 줄바꿈, 글자나 주석에 적힌 낱말까지 한 글자도 바뀌지 않는다."""
    assert compile(source, env()).ok and chart_only(source, env()) == (source, [])


def test_shared_charts_keep_no_comments_at_all():
    """주석은 어디에 있든 뺀 규칙을 말로 적은 것일 수 있다. 글자 안의 // 는 주석이 아니다."""
    source = """// 3% 오르면 산다
strategy "눌림" // 10주씩
hynix = stock("SK하이닉스")  // 손절 1.5%

// 10주만 산다

on bar_close(1m) {
    // 익절은 3%
    average = sma(hynix.close, 20) // 이 위에서만 산다
    plot(average, name="20봉 // 평균 \\"선\\"")

    // 2% 내리면 손절

    signal up = hynix.close > average   // 사는 신호
        // 거래량도 본다
        and hynix.volume > 100shares
    if hynix.close > average { buy(hynix, 1shares) } // 산다
    stop_loss(hynix, 1.5%)
    // 끝
}
// 그 밖의 메모
"""
    shared, removed = chart_only(source, env())
    assert len(removed) == 2
    assert shared == """strategy "눌림"
hynix = stock("SK하이닉스")

on bar_close(1m) {
    average = sma(hynix.close, 20)
    plot(average, name="20봉 // 평균 \\"선\\"")

    signal up = hynix.close > average
        and hynix.volume > 100shares
}
"""
    before, after = ([(p.id, p.kind, p.name, p.symbols) for p in program_of(s).plots] for s in (source, shared))
    assert before == after
    windows, _ = chart_only(source.replace("\n", "\r\n"), env())
    assert windows == shared.replace("\n", "\r\n")
    only_drawn = source.replace("    if hynix.close > average { buy(hynix, 1shares) } // 산다\n    stop_loss(hynix, 1.5%)\n", "")
    assert chart_only(only_drawn, env()) == (only_drawn, [])  # 매매 규칙이 없던 소스는 주석까지 그대로다
    mine, same = without_rules(source, env())  # 변환기가 쓴다. 남에게 보일 것이 아니라서 남은 문장의 주석은 둔다
    assert same == removed and "// 이 위에서만 산다" in mine and "// 3% 오르면 산다" not in mine


# ---- 신호등 ------------------------------------------------------------------


def watch_all(source: str, steps: list[list], market: Market | None = None) -> list[list[WatchValue]]:
    program = program_of(source)
    vm, traded = VM(program), frozenset(program.trade_symbols)
    return [vm.step(bars[0].t + 60, {b.symbol: b for b in bars}, market or Market(), traded, trace=True).watches
            for bars in steps]


def test_lights_say_why_in_a_few_words():
    source = TWO + on("trigger = leader.change_from_prev_close_pct >= 3%",
                      "surge = leader.volume > sma(leader.volume[1], 2) * 3",
                      "high_before = highest(target.high[1], 2)",
                      "breakout = crosses_above(target.close, high_before)",
                      "if within(trigger and surge, 10m) and breakout and not holding(target) {",
                      "    buy(target, 1shares)", "}", "stop_loss(target, 1.5%)")
    prices = [(100_000, 100, 168_000), (100_000, 100, 168_500), (103_500, 360, 168_400), (102_999, 100, 168_400),
              (102_000, 100, 168_900)]
    steps = [[bar(HYNIX, m, a, volume=v), bar(HANMI, m, b)] for m, (a, v, b) in enumerate(prices)]
    seen = watch_all(source, steps, Market(prev={HYNIX: 100_000, HANMI: 160_000}))
    assert [w.id for w in seen[0]] == ["w1", "w2", "w3", "w4", "w5"]
    assert [(w.state, w.value) for w in seen[0]] == [(False, "지금 0%"), (None, "봉 1/3개 모임"), (False, "아직 없었음"),
                                                     (None, "봉 1/4개 모임"), (True, "이 전략이 가진 것 0주")]
    assert [(w.state, w.value) for w in seen[2]][:3] == [(True, "지금 3.5%"), (True, "평소의 3.6배"), (True, "방금")]
    assert [(w.state, w.value) for w in seen[3]] == [
        (False, "지금 2.999%"), (False, "평소의 0.4배"), (True, "1분 지남"), (False, "최고가 168,500원, 지금 168,400원"), (True, "이 전략이 가진 것 0주")]
    assert [(w.state, w.value) for w in seen[4]][2:4] == [(True, "2분 지남"), (True, "최고가 168,400원, 지금 168,900원")]


def test_a_light_tells_when_it_last_happened():
    seen = watch_all(on("signal recent = within(close > open, 10m)"),
                     [[bar(SAMSUNG, 0, 110, open=100)], [bar(SAMSUNG, 9, 100)], [bar(SAMSUNG, 10, 100)],
                      [bar(SAMSUNG, 60, 100)], [bar(SAMSUNG, 125, 100)], [bar(SAMSUNG, 24 * 60, 100)]])
    assert [lights[-1].value for lights in seen] == [
        "방금", "9분 지남", "마지막이 10분 전", "마지막이 1시간 전", "마지막이 2시간 5분 전", "오늘은 아직 없었음"]


def test_light_for_a_set_counts_its_members():
    source = THREE + on("up = all where close > open", "if a.close > 0KRW { buy(top(up, 1, by=volume), 1shares) }",
                        "stop_loss(all, 2%)")
    steps = [[bar(HYNIX, 0, 110, open=100), bar(HANMI, 0, 100, open=110)]]
    light = watch_all(source, steps)[0][1]
    assert (light.state, light.value) == (True, "3종목 중 1종목")
    assert light.members == {HYNIX: (True, "시가 100원, 지금 110원"), HANMI: (False, "시가 110원, 지금 100원"),
                             SAMSUNG: (False, "이번 봉에 체결 없음")}


@pytest.mark.parametrize("condition, state, value", [
    ("close >= 70000KRW", True, "지금 71,000원"),
    ("traded_value > 100000000KRW", False, "지금 71만원"),
    ("change_from_prev_close_pct > 0%", None, "값 없음"),  # 전 거래일 종가를 모른다
    ("kospi.change_from_prev_close_pct > 0%", True, "지금 0.42%"),
    ('between_time("09:05", "14:50")', False, "지금 09:01"),
    ("holding(stock)", True, "이 전략이 가진 것 10주"),
    ("position(stock).return_pct <= -1%", False, "지금 1.43%"),
    ("close > open or volume > 1000shares", False, "2개 가운데 0개 맞음"),
    ('market.name == "KOSPI"', True, "지금 코스피"),
    ("true", True, "맞음"),
])
def test_what_a_light_says(condition, state, value):
    market = Market(index={"KOSPI": 4_200}, positions={SAMSUNG: PositionView(10, 70_000 * 1_000_000, opened_at=0)})
    light = watch_all(on(f"signal up = {condition}"), [[bar(SAMSUNG, 0, 71_000)]], market)[0][-1]
    assert (light.state, light.value) == (state, value)


def test_a_light_that_cannot_be_calculated_does_not_stop_the_bar():
    source = on("signal up = close > 1000KRW and 100KRW / (close - 101KRW) > 1%")
    lights_, = watch_all(source, [[bar(SAMSUNG, 0, 101)]])
    assert [(w.state, w.value) for w in lights_] == [(False, "지금 101원"), (None, "계산할 수 없음")]


def test_a_light_whose_set_cannot_be_calculated_does_not_stop_the_bar():
    """if 를 건너뛰면 그 안의 묶음은 신호등을 켤 때 처음 계산한다. 거기서 틀려도 봉의 결과는 그대로 나와야 한다."""
    chosen = "(all where volume / (volume - volume) > 0%) where volume > 0shares"
    source = THREE + on("plot(a.close)", f"if a.close > 1000KRW {{ buy(top({chosen}, 1, by=volume), 1shares) }}",
                        "stop_loss(all, 2%)")
    program, bars = program_of(source), {HYNIX: bar(HYNIX, 0, 100)}
    quiet, traced = (VM(program).step(bars[HYNIX].t + 60, bars, Market(), frozenset(program.trade_symbols), trace)
                     for trace in (False, True))
    assert (traced.drawings, traced.error) == (quiet.drawings, "") and quiet.drawings
    light = traced.watches[-1]
    assert (light.state, light.value, light.members) == (None, "계산할 수 없음", {})


def test_a_light_keeps_its_state_when_only_its_words_cannot_be_calculated():
    source = on("signal up = volume > 5shares or 100KRW / (close - 101KRW) > 1%")
    (light, *_), = watch_all(source, [[bar(SAMSUNG, 0, 101)]])
    assert (light.state, light.value) == (True, "계산할 수 없음")  # 왼쪽만으로 참이지만 몇 개나 맞는지는 셀 수 없다


def test_a_light_says_that_an_order_is_out():
    """산 것은 아직 없고 주문만 나가 있어도 holding 은 참이다. 그때 0주라고 적으면 켜진 등과 맞지 않는다."""
    market = Market(positions={SAMSUNG: PositionView(0, 0, 0, pending=True)})
    light = watch_all(on("signal up = holding(stock)"), [[bar(SAMSUNG, 0, 71_000)]], market)[0][-1]
    assert (light.state, light.value) == (True, "주문 중")


@pytest.mark.parametrize("wrong", ["targets = []", "targets = [70000]", 'targets = stock("NAVER").suppliers'])
def test_the_example_of_a_list_names_stocks_that_have_prices(wrong):
    """예로 든 코드를 그대로 붙여 넣어도 돌아야 한다. 시세 파일에는 이 두 종목만 있다."""
    source = f"{wrong}\non bar_close(1m) {{\n    plot(top(targets, 1, by=volume).close)\n}}\n"
    hints = [d.hint for d in compile(source, env()).diagnostics if d.hint and "[stock(" in d.hint]
    assert hints and all('[stock("SK하이닉스"), stock("한미반도체")]' in h for h in hints)
