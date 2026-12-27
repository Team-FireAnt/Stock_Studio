"""오르고 내리는 쪽과 견주는 값이 말한 그대로인지. 틀려도 코드는 멀쩡해 보이고 켜지기까지 해서, 산 뒤에야 알게 되는 것들이다."""
from __future__ import annotations

from dataclasses import replace

import pytest
from test_ai_pointing import talk
from test_ai_rules import ENV, RULES, UP, ask, buys, meaning, sells

FIVE = "삼성전자 5주 사 줘"
NAME = "삼성전자"
STOP = "stop_loss(삼성전자, 2%)"
OPENED = f"({NAME}.close - {NAME}.day_open) / {NAME}.day_open"


@pytest.mark.parametrize("ends", [
    "떨어져 버리면", "떨어지게 되면", "떨어지는 중이면", "떨어진다 싶으면", "떨어지기만 하면", "떨어졌다면", "떨어지면은", "떨어질 때마다", "떨어지는 순간", "떨어지자마자",
    "떨어진 상태에서", "떨어져서", "떨어지면", "떨어졌으면", "떨어져 있으면", "떨어져있으면", "떨어져 있을 때", "떨어지고 있으면", "내려 있으면", "내려가 있으면", "빠져 있으면", "밀려 있으면",
    "하락해 있으면", "떨어진 상태면", "떨어진 상태일 때", "떨어진 채로 있으면",
])
def test_a_fall_that_lasts_is_still_a_fall(ends):
    """ "떨어져 있으면"의 "떨어져"를 버리면 "2% 넘게"만 남아서, 오른 때에 산다."""
    reply = ask(f"전날보다 2% 넘게 {ends} {FIVE}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} < -2%")) and not reply.unsupported


@pytest.mark.parametrize("ends", ["올라 있으면", "올라가 있으면", "상승해 있을 때", "오른 상태면", "올라 버리면", "오르게 되면", "오르는 중이면", "올랐다면"])
def test_a_rise_that_lasts_is_still_a_rise(ends):
    reply = ask(f"전날보다 2% 넘게 {ends} {FIVE}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} > 2%")) and not reply.unsupported


# 어간, "-아", "-ㄴ", "-았", "-ㄹ". 어간 끝의 "으"는 "-면" 앞에서만 쓴다
FALLS = ["떨어지 떨어져 떨어진 떨어졌 떨어질", "내리 내려 내린 내렸 내릴", "내려가 내려가 내려간 내려갔 내려갈", "빠지 빠져 빠진 빠졌 빠질", "밀리 밀려 밀린 밀렸 밀릴",
         "하락하 하락해 하락한 하락했 하락할", "급락하 급락해 급락한 급락했 급락할", "무너지 무너져 무너진 무너졌 무너질", "꺾이 꺾여 꺾인 꺾였 꺾일", "주저앉으 주저앉아 주저앉은 주저앉았 주저앉을"]
RISES = ["오르 올라 오른 올랐 오를", "올라가 올라가 올라간 올라갔 올라갈", "상승하 상승해 상승한 상승했 상승할", "뛰 뛰어 뛴 뛰었 뛸", "치솟으 치솟아 치솟은 치솟았 치솟을"]


@pytest.mark.parametrize("verb", [*FALLS, *RISES], ids=lambda verb: verb.split()[0])
def test_no_ending_loses_the_side(verb):
    """말끝을 못 읽었다고 동사까지 버리면 "2% 넘게"만 남아서, 떨어질 때 사라는 말이 오를 때 사는 전략이 된다."""
    stem, a, n, past, l = verb.split()
    short, when = stem.removesuffix("으"), f"target.{UP} {'< -2%' if verb in FALLS else '> 2%'}"
    for ends in (f"{stem}면", f"{past}으면", f"{past}다면", f"{past}을 때", f"{a} 있으면", f"{a} 버리면", f"{a}서", f"{n} 상태면", f"{n} 상태일 때", f"{l} 때", f"{l} 경우",
                 f"{short}는 순간", f"{short}는 중이면", f"{short}게 되면", f"{short}자마자", f"{short}고 있으면", f"{short}기 시작하면", f"{short}거든"):
        reply = ask(f"전날보다 2% 넘게 {ends} {FIVE}")
        assert when in reply.source and not reply.unsupported, ends


@pytest.mark.parametrize("said", ["삼성전자가 2% 넘게 고꾸라지면 5주 사 줘", "SK하이닉스가 전날보다 2% 이상 고꾸라져 있을 때 삼성전자 5주 사 줘", "2% 고꾸라지면 삼성전자 5주 사 줘"])
def test_an_unknown_verb_is_not_guessed(said):
    reply = ask(said)
    assert reply.source is None and "고꾸라" in reply.unsupported[0]


@pytest.mark.parametrize("said, when", [
    ("전날보다 2% 넘게 떨어져 있지 않으면", f"{NAME}.{UP} >= -2%"),
    ("전날보다 2% 넘게 떨어진 상태가 아니면", f"{NAME}.{UP} >= -2%"),
    ("전날보다 3% 넘게 오른 때가 아니면", f"{NAME}.{UP} <= 3%"),
    ("20분 전보다 1% 넘게 떨어져 있으면", f"({NAME}.close - {NAME}.close[20]) / {NAME}.close[20] < -1%"),
    # 지나가는 순간이 아니라 그런 상태다
    ("RSI가 30 아래로 떨어져 있으면", f"rsi({NAME}.close, 14) < 30"),
    ("RSI가 30 아래로 떨어지면", f"crosses_below(rsi({NAME}.close, 14), 30)"),
    ("20봉 평균 위로 올라가 있을 때", f"{NAME}.close > sma({NAME}.close, 20)"),
    ("시가 아래로 내려가 있으면", f"{NAME}.close < {NAME}.day_open"),
])
def test_a_state_is_not_a_moment(said, when):
    assert meaning(ask(f"{said} {FIVE}").source) == meaning(buys(NAME, "5shares", when))


def test_before_it_happens_is_not_a_condition():
    """ "떨어지기 전에"를 "떨어지면"으로 읽으면, 피하려던 때에 산다."""
    for said in ("2% 떨어지기 전에 삼성전자 5주 사 줘", "3% 오르기 전까지는 삼성전자 사지 마"):
        reply = ask(said)
        assert reply.source is None and "미리 알 수 없어서" in reply.unsupported[0]


def test_not_this_but_that_is_asked():
    """ "떨어지는 게 아니라 오르면"에서 앞의 것까지 조건으로 읽으면, 아니라고 한 때에도 산다."""
    for said in ("떨어지는 게 아니라 3% 오르면 삼성전자 5주 사 줘", "2% 떨어지는 것이 아니라 3% 오르면 삼성전자 5주 사 줘"):
        reply = ask(said)
        assert reply.source is None and "무엇이 아닌지는 빼고" in reply.unsupported[0]


@pytest.mark.parametrize("ends", ["떨어지는 중이 아니면", "떨어지는 중만 아니면", "떨어지는 게 아니면", "떨어지는 것이 아니면", "떨어지는 건 아니면", "떨어지는 상황이 아니면", "떨어지고 있지 않으면"])
def test_not_falling_is_not_falling(ends):
    """ "2% 떨어지는 중이 아니면"의 "아니면"을 놓치면, 피하려던 바로 그때에만 산다."""
    reply = ask(f"전날보다 2% 넘게 {ends} {FIVE}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= -2%")) and not reply.unsupported


HIGH, AVERAGE = f"{NAME}.day_high[1]", f"sma({NAME}.close, 20)"


@pytest.mark.parametrize("said, when", [
    # 높은 값은 위로 깨고, 낮은 값과 평균은 아래로 깬다. 다시 오르거나 내린다고 말했으면 그 말이 정한다
    ("오늘 고가를 깨면", f"crosses_above({NAME}.close, {HIGH})"), ("오늘 고가를 깨고 올라가면", f"crosses_above({NAME}.close, {HIGH})"),
    ("오늘 고가를 깨고 뛰면", f"crosses_above({NAME}.close, {HIGH})"), ("오늘 고가를 깨고 내려가면", f"crosses_below({NAME}.close, {HIGH})"),
    ("최근 60봉 최고가를 깨면", f"crosses_above({NAME}.close, highest({NAME}.high[1], 60))"), ("오늘 저가를 깨면", f"crosses_below({NAME}.close, {NAME}.day_low[1])"),
    ("20봉 평균을 깨면", f"crosses_below({NAME}.close, {AVERAGE})"), ("20봉 평균을 깨고 상승하면", f"crosses_above({NAME}.close, {AVERAGE})"),
    ("6만원을 깨고 올라가면", f"crosses_above({NAME}.close, 60000KRW)"), ("6만원을 깨면", f"crosses_below({NAME}.close, 60000KRW)"),
])
def test_which_way_a_level_breaks(said, when):
    reply = ask(f"{said} {FIVE}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", when)) and not reply.unsupported


def test_a_high_that_breaks_after_buying_is_a_fall():
    """들고 있는 주식을 파는 "직전 고점이 깨지면"은 그 아래로 내려온 때다."""
    said = ask(f"3% 오르면 {NAME} 5주 사고 직전 고점이 깨지면 손절해 줘").source
    assert "crosses_below(target.close, highest(target.high[1], 20))" in said and "crosses_above" not in said


@pytest.mark.parametrize("average", ["20봉 평균이", "이동평균선이", "5분선이", "20봉 이평선이"])
@pytest.mark.parametrize("ends", ["꺾이면", "내려가면", "올라가면", "오르고 있으면"])
def test_an_average_that_turns_is_not_a_price_that_crosses(average, ends):
    """평균이 오르내리는 것을 보는 조건은 없다. 가격이 평균을 지나는 때로 바꿔 넣으면 다른 때에 팔린다."""
    reply = ask(f"3% 오르면 {FIVE[:-4]}사고 {average} {ends} 팔아 줘")
    assert "sell(" not in (reply.source or "") and any("평균이 오르거나 내리는지" in line for line in reply.unsupported)


@pytest.mark.parametrize("said, when", [("5% 이하 3% 이상 오르면", (3, 5)), ("3% 이상 5% 이하로 오르면", (3, 5)), ("5% 이하 3% 이상으로 오르면", (3, 5))])
def test_the_two_ends_can_come_in_any_order(said, when):
    reply = ask(f"{said} {FIVE}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= {when[0]}% and {NAME}.{UP} <= {when[1]}%")) and not reply.unsupported


@pytest.mark.parametrize("wait", ["30분 안에", "30분 지나도", "30분 동안", "30분 뒤에도", "산 지 30분 안에"])
@pytest.mark.parametrize("missed, left", [("1% 안 오르면", "< 1%"), ("2% 못 넘으면", "<= 2%"), ("2% 못 오르면", "< 2%")])
@pytest.mark.parametrize("way", ["손절", "손절해 줘", "팔아 줘"])
def test_a_time_limit_sells_only_what_did_not_rise(wait, missed, left, way):
    """ "30분 안에 1% 안 오르면 손절"의 1%를 손절로 읽으면 이익이 난 것까지 판다."""
    reply = ask(f"3% 오르면 {NAME} 5주 사고 {wait} {missed} {way}")
    held = f"position({NAME}).held >= 30m and position({NAME}).return_pct {left}"
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", sells(NAME, held))) and not reply.unsupported


def test_a_take_profit_after_a_time_limit_stays_a_take_profit():
    reply = ask(f"3% 오르면 {NAME} 5주 사고 30분 안에 1% 안 오르면 손절, 3% 익절")
    assert "take_profit(target, 3%)" in reply.source and "stop_loss" not in reply.source and "return_pct < 1%" in reply.source


def test_a_stop_without_its_time_is_asked():
    """ "2% 못 넘으면 손절"은 언제까지인지 모르면 산 순간부터 맞는다."""
    reply = ask(f"3% 오르면 {NAME} 5주 사고 2% 못 넘으면 손절")
    assert "sell(" not in reply.source and "stop_loss" not in reply.source and "언제까지 기다릴지" in reply.unsupported[0]


@pytest.mark.parametrize("said", ["3% 오르면 10주 사고 2% 넘으면 손절 10주", "3% 오르면 10주 사고 2% 넘으면 손절"])
def test_the_size_after_a_stop_is_not_its_percent(said):
    assert meaning(ask(f"{NAME} {said}").source) == meaning(buys(NAME, "10shares", f"{NAME}.{UP} >= 3%", STOP))


def test_a_guard_and_a_stop_keep_their_side():
    guarded = ask("SK하이닉스가 1% 넘게 떨어져 있으면 사지 마", buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP))
    assert guarded.source.count(f"leader.{UP} >= -1%") == 1 and 'leader = stock("SK하이닉스")' in guarded.source
    for said in ("산 가격보다 2% 넘게 떨어져 있으면 손절해 줘", "2% 이상 하락해 있으면 손절", "2% 넘게 떨어져 있을 때 팔아 줘"):
        assert meaning(ask(f"전날보다 1% 떨어지면 {NAME} 5주 사고 {said}").source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} <= -1%", STOP))


@pytest.mark.parametrize("said", ["-2% 넘으면 손절해 줘", "마이너스 2% 넘으면 팔아 줘", "수익률이 -2%를 넘으면 팔아 줘", "-2% 넘어가면 손절", "-2% 이상이면 손절해 줘", "-2% 되면 손절"])
def test_past_a_loss_means_a_bigger_loss(said):
    """-2%보다 높을 때로 읽으면 덜 잃었을 때 팔아서, 사자마자 판다."""
    assert meaning(ask(f"3% 오르면 {NAME} 5주 사고 {said}").source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP))


@pytest.mark.parametrize("said", [
    "2% 넘으면 손절해 줘", "2% 이상이면 손절해 줘", "2% 되면 손절", "2% 넘어가면 손절", "2%면 손절", "2% 초과하면 손절", "2%까지 가면 손절해 줘", "산 가격보다 2% 넘으면 손절",
    "삼성전자가 2% 넘으면 손절해 줘", "2% 넘게 손해면 손절", "손실 2%면 팔아 줘",
])
def test_a_stop_without_a_side_is_a_loss(said):
    """"2% 넘으면 손절"을 2% 올랐을 때로 읽으면, 잃을 때는 그대로 두고 벌 때 판다."""
    reply = ask(f"3% 오르면 {NAME} 5주 사고 {said}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP)) and not reply.unsupported


@pytest.mark.parametrize("said", ["5% 넘으면 익절하고 2% 넘으면 손절해 줘", "5% 넘으면 익절 2% 넘으면 손절", "5% 되면 익절, 2% 되면 손절", "5% 오르거나 2% 떨어지면 손절해 줘"])
def test_a_profit_and_a_stop_keep_their_sides(said):
    both = f"take_profit({NAME}, 5%)\n{STOP}"
    reply = ask(f"3% 오르면 {NAME} 5주 사고 {said}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", both)) and not reply.unsupported


@pytest.mark.parametrize("said", ["2% 오르면 손절해 줘", "2% 떨어지면 익절해 줘", "수익률이 2% 넘으면 손절해 줘"])
def test_a_side_that_does_not_fit_is_asked_again(said):
    reply = ask(f"3% 오르면 {NAME} 5주 사고 {said}")
    assert "어느 쪽인지" in reply.unsupported[0] and "take_profit" not in reply.source and "stop_loss" not in reply.source


def test_a_stop_on_another_stock_is_about_that_stock():
    source = ask(f"3% 오르면 {NAME} 5주 사고 SK하이닉스가 2% 넘으면 손절해 줘").source
    assert meaning(source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", sells(NAME, f"SK하이닉스.{UP} > 2%")))


@pytest.mark.parametrize("said, when", [
    ("전날보다 마이너스 2% 넘으면", f"{NAME}.{UP} < -2%"),
    ("등락률이 -1%를 회복하면", f"{NAME}.{UP} > -1%"),
    ("등락률이 -3% 이상이면", f"{NAME}.{UP} >= -3%"),
    ("SK하이닉스가 마이너스 1% 넘으면", f"SK하이닉스.{UP} < -1%"),
])
def test_past_a_negative_rate(said, when):
    assert meaning(ask(f"{said} {FIVE}").source) == meaning(buys(NAME, "5shares", when))


@pytest.mark.parametrize("said, when", [
    ("전날보다 1%에서 2% 사이로 떨어지면", f"{NAME}.{UP} <= -1% and {NAME}.{UP} >= -2%"),
    ("시가보다 1% 이상 2% 이하로 떨어지면", f"{OPENED} <= -1% and {OPENED} >= -2%"),
    ("전날보다 1% 이상 2% 이하로 오르면", f"{NAME}.{UP} >= 1% and {NAME}.{UP} <= 2%"),
    ("등락률이 -3%에서 -1% 사이면", f"{NAME}.{UP} >= -3% and {NAME}.{UP} <= -1%"),
    ("등락률이 -1%에서 -3% 사이면", f"{NAME}.{UP} >= -3% and {NAME}.{UP} <= -1%"),
    ("전날보다 -1%에서 -3% 사이로 떨어지면", f"{NAME}.{UP} >= -3% and {NAME}.{UP} <= -1%"),
    ("전날보다 -1% 넘게 -3% 이하로 떨어지면", f"{NAME}.{UP} >= -3% and {NAME}.{UP} < -1%"),
    ("전날보다 3%에서 1% 사이로 떨어지면", f"{NAME}.{UP} <= -1% and {NAME}.{UP} >= -3%"),
    ("17만 원에서 16만 원 사이면", f"{NAME}.close >= 160000KRW and {NAME}.close <= 170000KRW"),
])
def test_both_ends_of_a_range(said, when):
    """내린 폭의 범위에서 아래쪽 끝이 빠지면, 폭락한 때에도 산다."""
    assert meaning(ask(f"{said} {FIVE}").source) == meaning(buys(NAME, "5shares", when))


def test_a_range_for_selling_is_measured_from_the_buying_price():
    source = ask(f"3% 오르면 {NAME} 5주 사고 1% 이상 2% 이하로 떨어지면 팔아 줘").source
    back = f"position({NAME}).return_pct"
    assert meaning(source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", sells(NAME, f"{back} <= -1% and {back} >= -2%")))


@pytest.mark.parametrize("said, when", [
    ("시가 밑으로 갔다가 다시 시가 위로 오면", f"crosses_above({NAME}.close, {NAME}.day_open)"),
    ("5봉 평균이 20봉 평균 아래에 있다가 위로 올라오면", f"crosses_above(sma({NAME}.close, 5), sma({NAME}.close, 20))"),
    ("RSI가 30 아래로 갔다가 다시 30 위로 올라오면", f"crosses_above(rsi({NAME}.close, 14), 30)"),
    ("시가 밑으로 갔다가 종가가 다시 시가 위로 오면", f"crosses_above({NAME}.close, {NAME}.day_open)"),
    ("종가가 시가 위로 갔다가 다시 시가 아래로 내려오면", f"crosses_below({NAME}.close, {NAME}.day_open)"),
    ("시가를 깼다가 다시 회복하면", f"crosses_above({NAME}.close, {NAME}.day_open)"),
])
def test_coming_back_to_the_same_place(said, when):
    assert meaning(ask(f"{said} {FIVE}").source) == meaning(buys(NAME, "5shares", when))


LOW, HIGH = f"{NAME}.day_low[1]", f"{NAME}.day_high[1]"


@pytest.mark.parametrize("said, when", [
    ("오늘 저점 찍고 2% 반등하면", f"({NAME}.close - {LOW}) / {LOW} >= 2%"),
    ("오늘 저가 찍고 저가에서 2% 오르면", f"({NAME}.close - {LOW}) / {LOW} >= 2%"),
    ("오늘 고점 찍고 2% 빠지면", f"({NAME}.close - {HIGH}) / {HIGH} <= -2%"),
    ("시가 찍고 1% 오르면", f"{OPENED} >= 1%"),
])
def test_turning_at_the_lowest_or_the_highest(said, when):
    reply = ask(f"{said} {FIVE}")
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", when)) and not reply.unsupported


@pytest.mark.parametrize("said", [
    "시가보다 1% 떨어졌다가 다시 시가 넘으면", "전날보다 1% 떨어졌다가 전날 종가 넘으면", "RSI가 30 밑으로 갔다가 50 넘으면", "20봉 평균 밑으로 갔다가 60봉 평균 넘으면",
    "오늘 고점 찍고 저점 깨면", "20봉 평균 밑으로 갔다가 전날 종가 위로 오면", "3% 떨어졌다가 1% 오르면",
    "상한가 찍고 1% 떨어지면", "20봉 평균 찍고 1% 오르면",  # 찍지 않았어도 그만큼 떨어져 있는 때가 많아서, 폭만 재면 아무 때나 산다
])
def test_coming_back_somewhere_else_is_refused(said):
    reply = ask(f"{said} {FIVE}")
    assert reply.source is None and "아직 없어요" in reply.unsupported[0]


@pytest.mark.parametrize("said", ["30분 안에 1% 안 오르면", "30분 동안 1% 안 오르면", "30분 지나도 1% 안 오르면", "30분 뒤에도 1% 안 오르면"])
def test_a_wait_is_counted_from_the_purchase(said):
    """30분 전의 가격과 견주면 9시 40분 뒤에는 사자마자 판다."""
    reply = ask(f"3% 오르면 {NAME} 5주 사고 {said} 팔아 줘")
    waited = f"position({NAME}).held >= 30m and position({NAME}).return_pct < 1%"
    assert meaning(reply.source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", sells(NAME, waited))) and not reply.unsupported


@pytest.mark.parametrize("said, whose", [("SK하이닉스가 10분 동안 1% 안 오르면", "SK하이닉스"), ("10분 전보다 1% 안 오르면", NAME), ("최근 10분 동안 1% 안 오르면", NAME)])
def test_a_wait_is_not_every_period(said, whose):
    """다른 종목이 움직인 시간과, 지금부터 거꾸로 센 시간은 산 때와 상관이 없다."""
    ago = f"({whose}.close - {whose}.close[10]) / {whose}.close[10] < 1%"
    source = ask(f"3% 오르면 {NAME} 5주 사고 {said} 팔아 줘").source
    assert meaning(source) == meaning(buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", sells(NAME, ago)))


@pytest.mark.parametrize("said, hours", [("오전에만", ("09:00", "12:00")), ("9시 반부터 10시 반까지", ("09:30", "10:30"))])
def test_the_hours_stay_when_only_the_condition_is_said_again(said, hours):
    """조건만 못 알아들었으면 시간대는 물음에 남는다. 잊어버리면 하루 내내 산다."""
    _, source = talk("", f"{said} 뉴스가 나오면 삼성전자 5주 사고 손절 2%", "2% 떨어지면")
    assert f'between_time("{hours[0]}", "{hours[1]}")' in source and f"{UP} <= -2%" in source


def test_a_rule_said_again_with_another_size_leaves_nothing_out():
    first = "SK하이닉스가 5분 동안 1% 넘게 오르면 10주 사고 손절 1%"
    answer, source = talk("", first, "SK하이닉스가 5분 동안 1% 넘게 오르면 1주 사 줘")
    assert "buy(target, 1shares)" in source and not answer.unsupported


def test_a_time_alone_is_not_a_reason_to_buy():
    """조건을 못 알아듣고 시각만 남기면, 그 시각부터 언제나 사는 전략이 된다."""
    reply = ask("9시 30분부터 분위기가 좋으면 삼성전자 5주 사 줘. 손절 2%")
    assert reply.source is None and [q["id"] for q in reply.questions] == ["when"] and "좋으면" in reply.unsupported[0]


@pytest.mark.parametrize("said", ["하닉 조건 1.5프로로 낮춰주세요", "SK하이닉스 조건을 1.5%로 바꿔 줘", "하이닉스는 1.5%로"])
def test_a_stock_only_watched_has_no_stop_loss(said):
    """바로 앞에서 손절을 말했어도, 사지 않는 종목의 값은 조건의 값이다."""
    _, source = talk("", "하이닉스가 2% 넘게 오르면 한미반도체 10주 사 줘. 3% 익절, 1.5% 손절", said)
    assert source.count("pct > 1.5%") == 1 and source.count("stop_loss(target, 1.5%)") == 1


@pytest.mark.parametrize("said", ["지금 이 전략 언제 사는 거야?", "언제 사요?", "이 전략은 언제 사고 언제 팔아?", "언제 사는 건가요", "얼마에 사나요?"])
def test_asking_when_it_buys_explains_the_code(said):
    source = buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP)
    reply = ask(said, source)
    assert reply.source is None and reply.text.startswith("지금 코드는 이런 전략이에요.") and "3% 이상 오름" in reply.text


@pytest.mark.parametrize("said", ["언제 사는 게 좋아?", "언제 살까?", "언제 사야 돼?"])
def test_asking_when_to_buy_is_asking_for_advice(said):
    assert "지금 코드는" not in ask(said, buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP)).text


DEAR = replace(ENV, price_of=lambda symbol: 1_178_000)


@pytest.mark.parametrize("said", ["그럼 1주로 해 줘", "1주", "1주만 사 줘"])
def test_a_smaller_size_follows_a_refused_one(said):
    first = "SK하이닉스가 3% 오르면 SK하이닉스 10주 사 줘"
    refused = RULES.reply(first, "", DEAR)
    assert refused.source is None and "1주까지 살 수 있어요" in refused.unsupported[0]
    reply = RULES.reply(said, "", DEAR, [first], refused.questions)
    assert "buy(target, 1shares)" in reply.source and "“SK하이닉스가 3% 오르면 SK하이닉스 1주 사 줘”" in reply.text


def test_money_for_less_than_one_share_is_refused():
    """1주도 살 수 없는 금액으로 언제 살지 묻지 않는다. 골라도 한 번도 사지 못한다."""
    reply = RULES.reply("SK하이닉스 100만 원어치 사 줘", "", DEAR)
    assert reply.source is None and not reply.questions and "1주도 살 수 없어요" in reply.unsupported[0]


def test_a_condition_on_an_index_we_do_not_have_is_told():
    reply = RULES.reply("코스피가 떨어지면 사지 마", buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP), replace(ENV, has_index=False))
    assert "지수가 없어서" in reply.text


def test_the_example_can_be_bought():
    """보기로 드는 문장이 한도에 막히면 안 된다. 12월 24일의 가격으로 본다."""
    prices = {"000660": 1_178_000, "042700": 165_100}
    told = ask("손절 2%").text
    example = told[told.index("'") + 1 : told.rindex("'")]
    assert RULES.reply(example, "", replace(ENV, price_of=prices.get)).source


def test_the_polite_ending_of_a_size():
    reply = ask("수량은 3주요. 손절은 1프로요", buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP))
    assert "3shares" in reply.source and f"stop_loss({NAME}, 1%)" in reply.source and not reply.unsupported


@pytest.mark.parametrize("said", ["매매는 안해도 돼 그냥 알림만 줘", "매매는 하지 마. 알림만 줘", "매매는 하지 말고 알림만 줘"])
def test_only_an_alert_is_wanted(said):
    reply = ask(said, buys(NAME, "5shares", f"{NAME}.{UP} >= 3%", STOP))
    assert "buy(" not in reply.source and "alert(" in reply.source and not reply.unsupported
