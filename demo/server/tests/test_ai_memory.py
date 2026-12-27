"""사는 규칙이 생기기 전에 한 말을 기억하는지: "삼성전자 10주 사 줘. 손절 2%" 다음의 "5% 오르면".

서버는 앞의 대화를 저장하지 않는다. 화면이 함께 보낸 앞의 말들을 다시 읽어서 찾으므로, 여기서도 말한 글만 넘긴다.
"""
from __future__ import annotations

import pytest
from test_ai_replies import GROSS, talk
from test_ai_rules import UP, buys, meaning

KAKAO = "카카오가 3% 오르면 5주 사 줘"
CHEAP = f"카카오.{UP} >= 3%"


def kakao(*rest: str, size: str = "5shares") -> str:
    return buys("카카오", size, CHEAP, *rest)


STOP = "stop_loss(카카오, 2%)"


@pytest.mark.parametrize("before, rest", [
    (["손절 2%"], [STOP]),
    (["2% 떨어지면 팔아 줘"], [STOP]),
    (["익절 5%, 손절 2%"], ["take_profit(카카오, 5%)", STOP]),
    (["손절 2%", "산 지 30분 지나면 팔아 줘"], [STOP, "max_hold(카카오, 30m)"]),
    (["손절 3%", "아니 손절은 2%로"], [STOP]),  # 나중에 한 말이 이긴다
    (["5% 오르거나 3% 떨어지면 팔아 줘", "손절은 2%로"], ["take_profit(카카오, 5%)", STOP]),  # 바꿔 말한 것만 바뀐다
    (["손절 2%", "팔리지 않으면 알려 줘"], ["stop_loss(카카오, 2%, if_unfilled=alert)"]),
    (["카카오 손절 2%"], [STOP]),
    (["손절 2%", "전략이 뭐야?"], [STOP]),  # 사이에 다른 말을 했어도
])
def test_a_rule_said_before_buying_joins_the_first_buying_rule(before, rest):
    reply, source = talk(*before, KAKAO)
    assert meaning(source) == meaning(kakao(*rest))
    assert "앞에서 말한 것도 함께 넣었어요." in reply.text and not reply.unsupported


def test_the_answer_says_that_it_waits():
    """아직 붙일 곳이 없는 말을 "못 넣음"이라고 하면 다시 말해야 하는 줄 안다."""
    reply, source = talk("손절 2%")
    assert not source and not reply.unsupported
    assert "‘손절 2%’는 언제 무엇을 살지 말해 주면 함께 넣을게요." in reply.text


@pytest.mark.parametrize("answer, met", [("5% 오르면", f"카카오.{UP} >= 5%"), ("전날보다 3% 오르면", CHEAP), ("5% 오르면 사 줘", f"카카오.{UP} >= 5%")])
def test_what_was_said_with_an_order_survives_the_question(answer, met):
    """ "카카오 5주 사 줘. 손절 2%"에는 언제 살지 되묻는다. 답하고 나면 수량도 손절도 남아 있어야 한다."""
    asked, _ = talk("카카오 5주 사 줘. 손절 2%. 5분봉으로")
    assert [q["id"] for q in asked.questions] == ["when"] and not asked.unsupported
    _, source = talk("카카오 5주 사 줘. 손절 2%. 5분봉으로", answer)
    assert meaning(source) == meaning(buys("카카오", "5shares", met, STOP).replace("bar_close(1m)", "bar_close(5m)"))


def test_a_question_stays_open_while_other_things_are_said():
    waiting, _ = talk("카카오 5주 사 줘", "손절은 2%")
    assert [q["id"] for q in waiting.questions] == ["when"] and "언제 살지 정하면 함께 넣을게요." in waiting.text
    _, source = talk("카카오 5주 사 줘", "손절은 2%", "수량은 7주로", "3% 오르면")
    assert meaning(source) == meaning(kakao(STOP, size="7shares"))


def test_a_stop_loss_follows_the_stock_that_replaced_the_first_one():
    _, source = talk("하이닉스 1주 사 줘. 손절 2%", "아니 카카오 5주 사 줘", "3% 오르면")
    assert meaning(source) == meaning(kakao(STOP))


@pytest.mark.parametrize("before", [
    ["하이닉스 손절 2%"],  # 하이닉스만의 손절이다
    ["손절 2%", "손절은 필요 없어"],
    ["하이닉스가 3% 오르면 1주 사고 손절 2%"],  # 이미 쓴 다른 전략의 이야기다. 그 코드는 지웠다
])
def test_what_belongs_elsewhere_is_not_added(before):
    *_, last = before
    source = talk(*before)[1]
    assert source == "" or "SK하이닉스" in source
    from test_ai_rules import ENV, RULES
    reply = RULES.reply(KAKAO, "", ENV, tuple(before), [])
    assert meaning(reply.source) == meaning(kakao()) and "앞에서 말한" not in reply.text


def test_a_second_stock_gets_what_was_said_with_it():
    first = buys("SK하이닉스", "1shares", GROSS, "stop_loss(SK하이닉스, 3%)")
    asked, _ = talk("카카오도 5주 사 줘. 손절은 2%로", start=first)
    assert not asked.unsupported and [q["id"] for q in asked.questions] == ["also"]
    _, source = talk("카카오도 5주 사 줘. 손절은 2%로", "3% 오르면", start=first)
    assert "stop_loss(target2, 2%)" in source and "stop_loss(target, 3%)" in source or source.count("stop_loss(") == 2
    assert "2%)" in source and "3%)" in source


@pytest.mark.parametrize("before", ["오전에만 사 줘", "오전에만 뉴스 나오면 사 줘"])
@pytest.mark.parametrize("answer, hours", [("카카오가 3% 오르면 5주 사 줘", ("09:00", "12:00")), ("오후에 카카오가 3% 오르면 5주 사 줘", ("12:00", "15:20")),
                                           ("10시부터 카카오가 3% 오르면 5주 사 줘", ("10:00", "15:20"))])
def test_the_hours_said_last_are_kept(before, answer, hours):
    """앞에서 말한 시간은 새 규칙에도 남고, 시간을 다시 말했으면 그 시간만 남는다. 옮기지 못한 조건은 그때 말했으니 다시 말하지 않는다."""
    reply, source = talk(before, answer)
    when = f'between_time("{hours[0]}", "{hours[1]}")'
    assert meaning(source) == meaning(buys("카카오", "5shares", " and ".join([when, CHEAP] if "카카오가 3%" != answer[:6] else [CHEAP, when])))
    assert not reply.unsupported


def test_the_chosen_ranking_survives_the_question():
    """ "가장 많이 오른 하나"를 잃으면 보기를 고른 뒤 두 종목을 산다."""
    said = "2차전지 종목 중에 제일 많이 오른 놈 하나 골라서 50만원 매수. 손절 2%"
    for answer in ("거래량이 3배 넘으면", "거래량이 3배 넘으면 사 줘"):
        _, source = talk(said, answer)
        assert "buy(top(picks, 1, by=change_from_prev_close_pct), 500000KRW)" in source and "stop_loss(targets, 2%)" in source


def test_the_condition_stock_is_not_bought_instead_of_the_asked_one():
    """ "카카오는 언제 살까요?"에 "하이닉스가 3% 오르면 사 줘"라고 답하면 카카오를 산다."""
    _, source = talk("카카오 5주 사 줘", "하이닉스가 3% 오르면 사 줘")
    assert meaning(source) == meaning(buys("카카오", "5shares", GROSS))


def test_a_sale_by_the_clock_asks_about_buying_again():
    """3시에 모두 판 뒤에도 조건이 맞으면 샀다가 바로 판다. 그래도 되는지 묻는다."""
    reply, source = talk("카카오가 3% 오르면 5주 사고 3시에 다 팔아 줘. 손절 2%")
    late = next(q for q in reply.questions if q["id"] == "late")
    assert late["options"][0]["label"] == "15:00 전까지만 사기"
    after, source = talk("카카오가 3% 오르면 5주 사고 3시에 다 팔아 줘. 손절 2%", "15:00 전까지만 사기")
    assert 'between_time("09:00", "14:59")' in source and not any(q["id"] == "late" for q in after.questions)
    limited, _ = talk("카카오가 3% 오르면 2시 반까지만 5주 사고 3시에 다 팔아 줘. 손절 2%")
    assert not any(q["id"] == "late" for q in limited.questions)
