"""앞에서 한 말을 가리키는 말: "방금 그거 4%로", "아냐 다시 3%로", "기아도 똑같이", "방금 그거 빼 줘".

변환기가 받는 것은 사용자가 한 말과 바로 앞의 물음뿐이라서, 앞의 답이 코드를 바꾸었는지는 모른다. 가리킬 곳이 뚜렷할 때만 고치고 아니면 묻는다.
"""
from __future__ import annotations

import pytest
from test_ai_edits import DRAWN, MINE, TWO, edited, pressed
from test_ai_rules import UP, Reply, ask, meaning


def talk(source: str, *says: str) -> tuple[Reply, str]:
    """화면처럼 앞에서 한 말과 앞의 답이 물은 것을 함께 보낸다. (마지막 답, 그때까지 고친 코드)"""
    history: list[str] = []
    asked: list[dict] = []
    for said in says:
        reply = ask(said, source, tuple(history), asked)
        source, asked = reply.source or source, reply.questions
        history.append(said)
    return reply, source


PROFIT, KOSPI = "take_profit(target, 3%", f"kospi.{UP} > 0%"
HELD = edited(MINE, [("1.5%, if_unfilled=alert)",
                      "1.5%, if_unfilled=alert)\n    max_hold(target, 60m, if_unfilled=alert)")])


@pytest.mark.parametrize("source, says, pairs", [
    (MINE, ["익절을 5%로", "방금 그거 4%로"], [(PROFIT, "take_profit(target, 4%")]),
    (MINE, ["익절을 5%로", "방금 그거 4%로", "그거 3.5%로"], [(PROFIT, "take_profit(target, 3.5%")]),
    (MINE, ["거래량 기준은 4배로", "방금 그거 6배로"], [("20) * 3", "20) * 6")]),
    (MINE, ["10분을 5분으로 바꿔 줘", "방금 그거 7분으로"], [("trigger, 10m", "trigger, 7m")]),
    (MINE, ["10주 말고 5주", "그거 7주로"], [("10shares", "7shares")]),
    (HELD, ["시간 지나면 파는 규칙 빼 줘", "다시 넣어 줘 근데 90분으로"], [("60m", "90m")]),
    # 한 종목의 규칙을 바꾸었으면 다음 말도 그 종목의 것이다
    (TWO, ["현대차 손절만 1.5프로로", "아냐 3%로"], [("stop_loss(hyundai, 2%)", "stop_loss(hyundai, 3%)")]),
    (TWO, ["현대차 손절만 1.5프로로", "아냐 다시 2%로"], []),
    # 방금 더한 조건의 숫자. 코드에 -1%라고 적은 것도 "1% 떨어지면"이라고 말했다
    (MINE, ["한미반도체가 7% 넘게 오르면 사지 마", "방금 그 조건 5%로 바꿔 줘"],
     [(KOSPI, f"{KOSPI}\n            and target.{UP} <= 5%")]),
    (MINE, ["코스닥이 1% 넘게 떨어지면 사지 마", "방금 그거 0.5프로로"],
     [(KOSPI, f"{KOSPI}\n            and kosdaq.{UP} >= -0.5%")]),
])
def test_a_bare_value_goes_where_the_last_sentence_put_one(source, says, pairs):
    reply, made = talk(source, *says)
    assert made == edited(source, pairs) and reply.source and not reply.unsupported


def test_a_value_chosen_with_a_button_can_be_pointed_at():
    """화면은 누른 단추의 문장을 사용자가 한 말로 보낸다."""
    [question] = ask("3%를 5%로 바꿔 줘", MINE).questions
    places = [(f"{UP} >= 3%", f"{UP} >= 4%"), (PROFIT, "take_profit(target, 4%")]
    for option, place in zip(question["options"], places, strict=True):
        assert talk(MINE, "3%를 5%로 바꿔 줘", option["message"], "방금 그거 4%로")[1] == edited(MINE, [place])


def test_a_rule_just_written_can_be_corrected():
    first = "SK하이닉스가 3% 오르면 한미반도체를 10주 사 줘"
    written = ask(first).source
    assert talk("", first, "아냐 20주로")[1] == edited(written, [("10shares", "20shares")])
    assert talk("", first, "아냐 5%로")[1] == edited(written, [(f"{UP} >= 3%", f"{UP} >= 5%")])


@pytest.mark.parametrize("between", [
    "거래량 기준은 4배로",  # 단위가 다른 값을 바꾼 말
    "지금 전략 설명해 줘",  # 아무것도 바꾸지 않은 말
    "외국인이 살 때만 사 줘",  # 코드로 옮길 수 없어 거절한 말
])
def test_only_the_sentence_right_before_is_meant(between):
    """두 번 앞에서 말한 익절을 말없이 바꾸면, 방금 말한 것이 바뀐 줄로 안다."""
    _, before = talk(MINE, "익절을 5%로", between)
    reply = ask("방금 그거 6%로", before, ("익절을 5%로", between))
    assert reply.source is None
    for made in pressed(reply, before):  # 어느 단추를 눌러도 그 한 줄만 바뀐다
        assert sum(old != new for old, new in zip(before.splitlines(), made.splitlines(), strict=True)) == 1


def test_a_named_place_wins_over_the_last_sentence():
    stop = ("stop_loss(target, 1.5%", "stop_loss(target, 2%")
    _, made = talk(MINE, "하이닉스 3% 말고 4% 올랐을 때로 바꿔 줘", "익절은 놔두고 손절만 2프로로", "하이닉스는 다시 3%로")
    assert made == edited(MINE, [stop])
    _, made = talk(MINE, "손절을 1%로", "익절을 5%로", "아까 그 손절은 2%로 해 줘")
    assert made == edited(MINE, [stop, (PROFIT, "take_profit(target, 5%")])
    _, made = talk(TWO, "기아는 10주로 바꿔 줘", "현대차는 7주로")
    assert made == edited(TWO, [("5shares", "10shares"), ("3shares", "7shares")])


# ---- 되돌리기 ------------------------------------------------------------------------

ADDED = "코스닥이 1% 오를 때만 사 줘"


@pytest.mark.parametrize("said", ["방금 그거 빼 줘", "아까 넣은 거 빼 줘", "방금 추가한 조건은 빼 줘", "다시 원래대로 해 줘", "되돌려 줘",
                                  "취소", "취소해 줘"])
def test_taking_back_is_left_to_the_button(said):
    """바뀐 답마다 되돌리는 단추가 있다. 말로 되돌리려다가 다른 줄을 지우는 것보다 그 단추를 알려 주는 편이 낫다."""
    reply, made = talk(MINE, ADDED, said)
    assert reply.source is None and "‘되돌리기’" in reply.text and not reply.unsupported
    assert made == edited(MINE, [(KOSPI, f"{KOSPI}\n            and kosdaq.{UP} >= 1%")])


@pytest.mark.parametrize("said", ["코스닥 조건은 다시 빼 줘", "아까 넣은 코스닥 조건은 빼 줘"])
def test_what_was_added_goes_when_it_is_named(said):
    assert talk(MINE, ADDED, said)[1] == MINE


# ---- 다른 종목도 똑같이 -----------------------------------------------------------------

BOTH_STOPS = [("stop_loss(kia, 1%)", "stop_loss(kia, 1.5%)"), ("stop_loss(hyundai, 2%)", "stop_loss(hyundai, 1.5%)")]


@pytest.mark.parametrize("first, said, pairs", [
    ("현대차 손절만 1.5프로로", "기아도 똑같이", BOTH_STOPS),
    ("현대차 손절만 1.5프로로", "기아도 그렇게 해 줘", BOTH_STOPS),
    ("기아는 10주로 바꿔 줘", "현대차도 마찬가지로", [("5shares", "10shares"), ("3shares", "10shares")]),
    ("기아 익절은 빼 줘", "현대차도 똑같이",
     [("    take_profit(kia, 3%)\n", ""), ("    take_profit(hyundai, 4%)\n", "")]),
    ("현대차는 코스피가 1% 오를 때만 사 줘", "기아도 똑같이",
     [("if rise and", f"if rise and kospi.{UP} >= 1% and"), ("if up and", f"if up and kospi.{UP} >= 1% and")]),
])
def test_the_other_stock_gets_the_same(first, said, pairs):
    """무엇을 했는지 알 수 있게, 앞의 말을 이 종목으로 바꾼 문장을 답에서 되풀이한다."""
    reply, made = talk(TWO, first, said)
    assert meaning(made) == meaning(edited(TWO, pairs)) and reply.text.startswith("바로 앞의 말과 같이")


def test_the_same_needs_a_sentence_and_a_stock_that_fit():
    for says in (["기아도 똑같이"], ["지금 전략 설명해 줘", "기아도 똑같이"]):
        reply, made = talk(TWO, *says)
        assert made == TWO and reply.unsupported
    reply, made = talk(TWO, "현대차 손절만 1.5프로로", "삼성전자도 똑같이")
    assert reply.source is None and "삼성전자를 사지 않아요" in reply.unsupported[0]


def test_the_same_deed_for_another_line():
    """"노란 배경도"에는 무엇을 하라는 말이 없다. 바로 앞에서 부탁한 일을 한 번 더 한다."""
    drawn = '    plot(vwap, name="평균 가격", color=orange)\n'
    _, made = talk(edited(DRAWN, [("yellow)\n", f"yellow)\n{drawn}")]), "주황선 지워 줘", "노란 배경도")
    assert "plot(" not in made and "highlight(" not in made
    busy = "\n              and leader.volume > sma(leader.volume[1], 20) * 3"
    _, made = talk(MINE, "코스피 조건 빼 줘", "거래량 조건도")
    assert made == edited(MINE, [(f"\n            and {KOSPI}", ""), (busy, "")])
