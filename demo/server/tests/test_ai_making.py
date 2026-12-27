"""새 전략을 부탁하는 말 가운데, 한때 답이 없거나 다른 종목을 건드리던 것들."""
from __future__ import annotations

import pytest
from test_ai_edits import DIP, DRAWN, MINE, TWO
from test_ai_replies import GROSS, talk
from test_ai_rules import UP, ask, buys, code, meaning, picks

KOSPI = f"kospi.{UP} >= 1%"
KIA = f"기아.{UP} >= 1%"
STOP = "stop_loss({}, 2%)"


@pytest.mark.parametrize("said, want", [
    # 답이 아예 없던 말
    ("기아는 5주 코스피가 1% 오르면 사 줘", buys("기아", "5shares", KOSPI)),
    ("3% 오르면 5주 사 줘. SK하이닉스가 3% 떨어지면 팔아 줘",
     buys("삼성전자", "5shares", f"삼성전자.{UP} >= 3%", f"if holding(삼성전자) and SK하이닉스.{UP} <= -3% {{\nsell(삼성전자)\n}}")),
    # 한쪽만 옮기던 말
    ("코스피가 1% 오르면 기아 30만원어치, 현대차 50만원어치 사 줘",
     code(f"if {KOSPI} and not holding(기아) {{\nbuy(기아, 300000KRW)\n}}\nif {KOSPI} and not holding(현대차) {{\nbuy(현대차, 500000KRW)\n}}")),
    ("코스피 또는 코스닥이 1% 오르면 기아 5주 사 줘", buys("기아", "5shares", f"({KOSPI} or kosdaq.{UP} >= 1%)")),
    ("기아 RSI 9가 20 밑으로 내려가면 5주 사 줘", buys("기아", "5shares", "crosses_below(rsi(기아.close, 9), 20)")),
    ("기아가 1% 오르면 5주 사는데 점심시간은 빼 줘", buys("기아", "5shares", f'{KIA} and not between_time("12:00", "13:00")')),
    ("한미반도체 살 건데 SK하이닉스가 3% 오르면 10주 사 줘", buys("한미반도체", "10shares", GROSS)),
    ("매수 대상은 기아야. 1% 오르면 5주 사 줘", buys("기아", "5shares", KIA)),
    ("살 종목은 기아고 1% 오르면 5주 사 줘. 손절 2%", buys("기아", "5shares", KIA, STOP.format("기아"))),
    ("장 시작하고 30분은 지켜보다가 기아가 1% 오르면 5주 사 줘", buys("기아", "5shares", f'between_time("09:30", "15:20") and {KIA}')),
    ("아니 기아가 1% 오르면 5주 사 줘", buys("기아", "5shares", KIA)),
    ("기아가 1% 오르면 5주 사고, 사거나 팔 때 알림도 보내 주시면 좋겠어요", buys("기아", "5shares", KIA)),
    # 최고가와 최저가를 풀어서 한 말
    ("오늘 제일 비쌌던 가격을 넘으면 기아 5주 사 줘", buys("기아", "5shares", "crosses_above(기아.close, 기아.day_high[1])")),
    ("기아가 최근 20분 동안 가장 비쌌던 가격을 넘으면 5주 사 줘", buys("기아", "5shares", "crosses_above(기아.close, highest(기아.high[1], 20))")),
    ("기아가 최근 20분 동안 가장 싼 가격 아래로 내려가면 5주 사 줘", buys("기아", "5shares", "crosses_below(기아.close, lowest(기아.low[1], 20))")),
    # 말을 꺼내는 인사는 종목의 이름이 아니다
    ("죄송한데 기아가 1% 오르면 5주 사 줘", buys("기아", "5shares", KIA)),
    ("실례지만 기아가 1% 오르면 5주 사 줘", buys("기아", "5shares", KIA)),
    ("번거로우시겠지만 기아가 1% 오르면 5주 사 줘", buys("기아", "5shares", KIA)),
    ("저기요, 기아가 1% 오르면 5주 사 줘", buys("기아", "5shares", KIA)),
])
def test_a_request_becomes_the_whole_strategy(said, want):
    assert meaning(ask(said).source) == meaning(want)


@pytest.mark.parametrize("said, want", [
    ("20봉 60봉 이평선 그려 줘", ['plot(sma(close, 20), name="20봉 평균"', 'plot(sma(close, 60), name="60봉 평균"']),
    ("오늘 고가랑 저가 선 그려 줘", ['plot(day_high, name="오늘 고가"', 'plot(day_low, name="오늘 저가"']),
    ("RSI를 그리고 70 넘으면 빨간색으로 표시해 줘", ['plot(rsi(close, 14), name="RSI"', "mark(rsi(close, 14) > 70, color=red)"]),
    ("20봉선 그리고 5만원 넘으면 빨간색으로 표시해 줘", ['plot(sma(close, 20), name="20봉 평균"', "mark(crosses_above(close, 50000KRW), color=red)"]),
    ("현대차랑 삼성전자가 5% 오를 때만 알려 줘", [f"alert((leader.{UP} >= 5% or leader2.{UP} >= 5%)"]),
])
def test_every_line_that_was_asked_for_is_drawn(said, want):
    reply = ask(said)
    assert [line for line in want if line not in reply.source] == [] and not reply.unsupported
    assert reply.source.count("plot(") + reply.source.count("mark(") + reply.source.count("alert(") == len(want)


@pytest.mark.parametrize("said", [
    "SK하이닉스가 3% 오르면 엔비디아 10주 사 줘 손절 2%", "코스피가 1% 오르면 애플 5주 사 줘", "애플이 3% 오르면 10주 사 줘",
    "SK하이닉스가 3% 오르면 KODEX200 10주 사 줘 손절 2%", "현대챠가 3% 오르면 10주 사 줘", "HBM이 3% 오르면 5주 사 줘",
])
def test_an_unknown_stock_is_never_replaced_by_another(said):
    """차트의 종목이나 조건에 나온 종목을 대신 사지 않는다. 언제 살지 물을 때도 그 종목을 권하지 않는다."""
    reply = ask(said)
    assert reply.source is None and reply.unsupported
    assert not any("삼성전자" in question["text"] for question in reply.questions)


@pytest.mark.parametrize("start, said", [
    (MINE, "테슬라가 5% 오르면 20주 사 줘"), (MINE, "테슬라가 5% 오르면 5주 더 사 줘"), (MINE, "분위기가 좋으면 20주 사 줘"),
    (MINE, "삼성전지 손절을 3%로 바꿔 줘"), (TWO, "현대챠 손절 3%"), (TWO, "테슬라 손절을 3%로 바꿔 줘"), (TWO, "현대챠는 10주로 바꿔 줘"),
])
def test_a_rule_for_an_unknown_stock_leaves_the_others_alone(start, said):
    reply = ask(said, start)
    assert reply.source is None and reply.unsupported


def test_only_the_stop_loss_of_the_named_stock_changes():
    reply = ask("기아가 1% 오르면 7주 사 줘 손절 3%", TWO)
    assert reply.source == TWO.replace("5shares", "7shares").replace("stop_loss(kia, 1%)", "stop_loss(kia, 3%)")


@pytest.mark.parametrize("answer, bought", [("삼성전기", "삼성전기"), ("삼전이요", "삼성전자"), ("삼성전자예요", "삼성전자")])
def test_a_name_typed_as_an_answer_is_that_stock(answer, bought):
    """ "삼성전기"의 "기"를 말끝으로 떼면 "삼성전자"와 같아진다."""
    _, source = talk("삼성전지 3% 오르면 10주 사 줘 손절 2%", answer)
    assert meaning(source) == meaning(buys(bought, "10shares", f"{bought}.{UP} >= 3%", STOP.format(bought)))


def test_a_misspelt_target_is_asked_back_in_a_swap():
    reply, source = talk("한미반도체를 테크잉으로 바꿔 줘", "테크윙", start=MINE)
    assert source == MINE.replace('stock("한미반도체")', 'stock("테크윙")')


def test_the_order_and_the_number_survive_the_question():
    _, source = talk("HBM 테마에서 거래량 많은 3종목 10주씩 사 줘", "전날보다 3% 오르면")
    assert meaning(source) == meaning(picks('theme("HBM").members', f"{UP} >= 3%", 3, "10shares"))


@pytest.mark.parametrize("said, order", [("손절을 3%로 하면 어때?", "손절을 3%로 해 줘"), ("손절을 3%로 바꾸는 게 좋을까요?", "손절을 3%로 바꿔 줘")])
def test_asking_what_is_better_changes_nothing(said, order):
    """무엇이 더 나은지는 말하지 않는다. 그대로 하려면 누를 보기를 준다."""
    reply = ask(said, DIP)
    assert reply.source is None and "말해 드릴 수 없어서" in reply.text and not reply.unsupported
    assert [option["message"] for question in reply.questions for option in question["options"]] == [order]
    assert talk(said, "응", start=DIP)[1] == DIP.replace("stop_loss(dip, 2%)", "stop_loss(dip, 3%)")


@pytest.mark.parametrize("said, old, new", [
    ("손절을 두 배로", "stop_loss(dip, 2%)", "stop_loss(dip, 4%)"), ("익절 반으로 줄여 줘", "take_profit(dip, 4%)", "take_profit(dip, 2%)"),
    ("등락률 조건을 두 배로", "<= -3%", "<= -6%"),
])
def test_a_percent_can_be_multiplied(said, old, new):
    reply = ask(said, DIP)
    assert reply.source == DIP.replace(old, new) and not reply.unsupported


@pytest.mark.parametrize("before, said, old, new", [
    ("익절을 5%로", "아니 3%로", "4%", "3%"), ("익절을 5%로", "아니다 다시 3%로", "4%", "3%"), ("익절을 5%로", "아니야 다시 3%로", "4%", "3%"),
])
def test_a_correction_goes_to_what_was_just_changed(before, said, old, new):
    reply, source = talk(before, said, start=DIP)
    assert source == DIP.replace(f"take_profit(dip, {old})", f"take_profit(dip, {new})") and not reply.unsupported


def test_a_color_that_is_no_color_is_asked_again():
    reply = ask("색을 두 배로 바꿔 줘", DRAWN)
    assert reply.source is None and any("무슨 색으로" in line for line in reply.unsupported)


def test_two_changes_in_one_breath_are_both_made():
    """ "그거 2%로 하고"의 그거는 방금 더한 코스닥 조건이다."""
    _, source = talk("코스닥이 1% 오를 때만 사 줘", "그거 2%로 하고 손절은 3%로", start=DIP)
    assert f"kosdaq.{UP} >= 2%" in source and "stop_loss(dip, 3%)" in source and f"dip.{UP} <= -3%" in source
