"""앞의 물음에 짧게 답한 말: 보기를 고른 말인지, 보기 자리에 넣을 값인지, 새로 부탁하는 말인지.

화면은 바로 앞의 답에 있던 물음을 그대로 돌려준다. 서버는 앞의 대화를 기억하지 않으므로 여기서도 그 물음만 넘긴다.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_ai_edits import MINE, TWO
from test_ai_rules import ENV, RULES, UP, ask, buys, code, meaning, picks, rule, sells, usual

from app.ai.rules import Reply
from app.alchemy import compile
from app.api import ai as api
from app.contracts import CompileEnv, Limits

HYNIX, CHART = "SK하이닉스", "삼성전자"  # 물어본 종목과, 그때 차트에 떠 있는 종목
BUY = "하이닉스 사 줘"  # 언제 살까요?
RISE = "하이닉스 2% 오르면 5주 사 줘"  # 언제 팔까요? 얼마나 비싸질 때까지 살까요? 팔리지 않으면요?
READY = "하이닉스 2% 오르면 5주 사고 3% 떨어지면 팔아 줘"  # 언제 팔지는 정해서 뒤의 두 가지만 묻는다
DROP = "하이닉스가 급락하면 사 줘"  # 얼마나 살지와 얼마나 떨어지면 급락인지도 묻는다
SURGE = "하이닉스 거래량이 급증하면 사 줘"
THEN = "하이닉스가 3% 오르면"  # 그때 무엇을 할까요?
TWO_PLACES = "3%를 5%로 바꿔 줘"  # MINE 에는 3%가 두 곳에 있다
ROSE = f"{HYNIX}.{UP} >= 2%"
GROSS = f"{HYNIX}.{UP} >= 3%"


def talk(*said: str, start: str = "", env: CompileEnv = ENV) -> tuple[Reply, str]:
    """차례로 말한다. (마지막 답, 그때의 코드)"""
    source, history, asked = start, (), []
    for message in said:
        reply = RULES.reply(message, source, env, history, asked)
        source = source if reply.source is None else reply.source
        history, asked = (*history, message), reply.questions
    return reply, source


# ---- 보기를 고른 말 ------------------------------------------------------------------

WHEN = {
    "전날보다 3% 오르면": GROSS,
    "거래량이 평소의 3배를 넘으면": usual(HYNIX, 3, ">"),
    "20봉 평균을 넘어서면": f"crosses_above({HYNIX}.close, sma({HYNIX}.close, 20))",
}


@pytest.mark.parametrize("said, label", [
    ("첫 번째로 해 주세요", "전날보다 3% 오르면"), ("1번", "전날보다 3% 오르면"),
    ("두 번째 걸로", "거래량이 평소의 3배를 넘으면"), ("2번으로 해 줘", "거래량이 평소의 3배를 넘으면"),
    ("거래량이 평소의 3배를 넘으면", "거래량이 평소의 3배를 넘으면"),
    ("세 번째", "20봉 평균을 넘어서면"), ("마지막 거", "20봉 평균을 넘어서면"),
])
def test_an_option_is_picked_by_its_place_or_its_words(said, label):
    """어느 보기로 알아들었는지 답에 적어야, 하나 어긋나게 세었을 때 바로 알아챈다."""
    reply, source = talk(BUY, said)
    assert reply.text.startswith(f"“{label}”을 고른 것으로 읽었어요. ")
    assert meaning(source) == meaning(buys(HYNIX, "10shares", WHEN[label]))


@pytest.mark.parametrize("said, label, pair", [
    ("0.5%까지만", "0.5%까지", ("5shares", "5shares, max_slip=0.5%")),
    ("두 번째 걸로", "1%까지", ("5shares", "5shares, max_slip=1%")),
    ("알려만 줘", "알려만 주기", ("3%)", "3%, if_unfilled=alert)")),  # 둘째 물음의 보기도 이름으로는 고를 수 있다
    ("가격을 고쳐 다시 내 줘", "가격을 고쳐 다시 내기", ("3%)", "3%, if_unfilled=reprice)")),
])
def test_a_chosen_default_is_written_into_the_code(said, label, pair):
    """말하지 않아도 0.5%까지 사고 알려만 주지만, 고른 것은 코드에 적혀 있어야 나중에 다시 묻지 않는다."""
    reply, source = talk(READY, said)
    assert source == talk(READY)[1].replace(*pair)
    assert reply.text.startswith(f"“{label}”를 고른 것으로 읽었어요. ")


@pytest.mark.parametrize("first, said, pair", [
    ("지금 바로 20주 사 줘", "응", ("10shares", "20shares")),
    ("지금 바로 20주 사 줘", "네", ("10shares", "20shares")),
    ("지금 바로 20주 사 줘", "좋아요", ("10shares", "20shares")),
    ("지금 바로 20주 사 줘", "아니", ("", "")),
    ("하이닉스 말고 테크윙이 오르면 사 줘", "응", ('"하이닉스 따라 사기"', '"테크윙 따라 사기"')),  # 이름도 바꿀까요?
    ("하이닉스 말고 테크윙이 오르면 사 줘", "아니요", ("", "")),
])
def test_yes_picks_the_only_option(first, said, pair):
    """보기가 하나뿐이면 그렇게 할지를 물은 것이다. 싫다고 하면 그대로 둔다."""
    assert talk(first, said, start=MINE)[1] == talk(first, start=MINE)[1].replace(*pair)


LEADER = (f"leader.{UP} >= 3%", f"leader.{UP} >= 5%")
PROFIT = ("take_profit(target, 3%", "take_profit(target, 5%")
KIA_ROSE, KIA_STOP = (f"kia.{UP} >= 1%", f"kia.{UP} >= 2%"), ("stop_loss(kia, 1%)", "stop_loss(kia, 2%)")
HYUNDAI_ROSE = (f"hyundai.{UP} >= 1%", f"hyundai.{UP} >= 2%")


@pytest.mark.parametrize("start, first, said, pairs", [
    (MINE, TWO_PLACES, "둘 다", [LEADER, PROFIT]),
    (MINE, TWO_PLACES, "둘 다 바꿔 줘", [LEADER, PROFIT]),
    (MINE, TWO_PLACES, "하이닉스 조건", [LEADER]),
    (MINE, TWO_PLACES, "익절만", [PROFIT]),  # 보기에는 "산 가격보다 3% 오르면 모두 매도"라고 적혀 있다
    (MINE, TWO_PLACES, "두 번째 걸로", [PROFIT]),
    (MINE, "20을 30으로 바꿔 줘", "최고가", [("target.high[1], 20", "target.high[1], 30")]),
    (MINE, "20을 30으로 바꿔 줘", "거래량", [("leader.volume[1], 20", "leader.volume[1], 30")]),
    (MINE, "10을 20으로 바꿔 줘", "주식 수", [("10shares", "20shares")]),  # 기다리는 시간도 10분이다
    (MINE, "거래량 기준을 두 배 올려 줘", "마지막 거", [("20) * 3", "20) * 6")]),  # 5배인지 6배인지 물었다
    (TWO, "1%를 2%로 바꿔 줘", "모두", [KIA_ROSE, HYUNDAI_ROSE, KIA_STOP]),
    (TWO, "1%를 2%로 바꿔 줘", "기아", [KIA_ROSE, KIA_STOP]),  # 기아의 것은 두 곳이다
    (TWO, "1%를 2%로 바꿔 줘", "현대차", [HYUNDAI_ROSE]),
    (TWO, "1%를 2%로 바꿔 줘", "손절", [KIA_STOP]),
])
def test_a_place_is_named_by_its_stock_or_its_kind(start, first, said, pairs):
    """고른 곳만 바뀌고 나머지는 글자 하나까지 그대로여야 한다."""
    want = start
    for old, new in pairs:
        assert old in want
        want = want.replace(old, new)
    asked, before = talk(first, start=start)
    assert asked.source is None and before == start
    reply, source = talk(first, said, start=start)
    assert source == want and "읽었어요. " in reply.text


@pytest.mark.parametrize("said, pair", [
    ("모두 맞을 때", (f"kospi.{UP} > 0%\n", f"kospi.{UP} > 0%\n            and kosdaq.{UP} >= 1%\n")),
    ("따로", ("    if entry and", f"    entry2 = kosdaq.{UP} >= 1%\n    if (entry or entry2) and")),
])
def test_one_more_condition_joins_the_others_or_stands_apart(said, pair):
    """ "코스닥이 1% 오르면 10주 사 줘"를 지금 조건에 더하면 덜 사고, 따로 두면 더 산다. 바꿔 읽으면 안 된다."""
    _, source = talk("코스닥이 1% 오르면 10주 사 줘", said, start=MINE)
    assert meaning(source) == meaning(MINE.replace(*pair))


@pytest.mark.parametrize("first, said, pair", [
    ("조건 하나 빼 줘", "코스피", (f"\n            and kospi.{UP} > 0%", "")),
    ("손절 바꿔 줘", "2%", ("stop_loss(target, 1.5%", "stop_loss(target, 2%")),
    ("손절 좀 넓혀 줘", "3프로", ("stop_loss(target, 1.5%", "stop_loss(target, 3%")),
    ("익절 좀 올려 줘", "1%만큼", ("take_profit(target, 3%", "take_profit(target, 4%")),  # 새 값이 아니라 그만큼 올린다
    ("하이닉스 말고 딴 걸로", "삼전으로", ('stock("SK하이닉스")', 'stock("삼성전자")')),
    ("수량 좀 줄이자", "세 주", ("10shares", "3shares")),
    ("더 사 줘", "20주로", ("10shares", "20shares")),
])
def test_a_missing_word_completes_what_was_said_before(first, said, pair):
    """무엇을 얼마로 바꿀지 빠진 말에는 낼 보기가 없다. 무엇이 빠졌는지 되묻고, 그 뒤의 짧은 말로 채운다."""
    asked, before = talk(first, start=MINE)
    assert asked.unsupported and not asked.questions and before == MINE
    reply, source = talk(first, said, start=MINE)
    assert source == MINE.replace(*pair)
    alone = said in ("세 주", "20주로")  # 주식 수가 있는 곳은 하나뿐이라서 홀로도 뜻이 통한다
    assert reply.text.startswith("바로 앞의 말과 이어서 “") != alone


# ---- 보기 자리에 넣을 값이나 조건 ---------------------------------------------------------

ANSWERED = [
    # 언제 살까요? 종목을 말하지 않아도 차트에 떠 있는 삼성전자가 아니라 물어본 SK하이닉스를 산다
    (BUY, ["5% 오르면 3주 사 줘"], buys(HYNIX, "3shares", f"{HYNIX}.{UP} >= 5%")),
    (BUY, ["5프로 오르면"], buys(HYNIX, "10shares", f"{HYNIX}.{UP} >= 5%")),  # 양은 보기에 적힌 10주 그대로다
    (BUY, ["2프로 오르면 5주"], buys(HYNIX, "5shares", ROSE)),
    (BUY, ["거래량이 5배 넘으면"], buys(HYNIX, "10shares", usual(HYNIX, 5, ">"))),
    (BUY, ["4만원까지 떨어지면"], buys(HYNIX, "10shares", f"{HYNIX}.close <= 40000KRW")),
    (BUY, ["9시 반에"], buys(HYNIX, "10shares", 'between_time("09:30", "09:30")')),
    (BUY, ["3% 오르거나 거래량이 5배 넘으면"], buys(HYNIX, "10shares", f"{GROSS} or {usual(HYNIX, 5, '>')}")),
    (BUY, ["5% 오르면 3주 사고 2% 떨어지면 팔아 줘"],
     buys(HYNIX, "3shares", f"{HYNIX}.{UP} >= 5%", f"stop_loss({HYNIX}, 2%)")),
    # 조건으로 다른 것을 보더라도 사는 종목은 그대로다
    (BUY, ["코스피가 1% 오르면"], buys(HYNIX, "10shares", f"kospi.{UP} >= 1%")),
    (BUY, ["삼성전자가 2% 오르면"], buys(HYNIX, "10shares", f"{CHART}.{UP} >= 2%")),
    (BUY, ["코스피가 오르고 하이닉스가 2% 오르면"], buys(HYNIX, "10shares", f"kospi.{UP} > 0% and {ROSE}")),
    ("하이닉스 50만원어치 사 줘", ["2% 오르면"], buys(HYNIX, "500000KRW", ROSE)),  # 앞에서 말한 양은 남는다
    ("하이닉스 5주 사 줘", ["2% 오르면 7주 사 줘"], buys(HYNIX, "7shares", ROSE)),
    ("10주 사 줘", ["5% 오르면"], buys(CHART, "10shares", f"{CHART}.{UP} >= 5%")),  # 종목을 부른 적이 없을 때만 차트의 것이다
    # 언제 팔까요?
    (RISE, ["3프로 떨어지면"], buys(HYNIX, "5shares", ROSE, f"stop_loss({HYNIX}, 3%)")),
    (RISE, ["익절 5% 손절 3%"],
     buys(HYNIX, "5shares", ROSE, f"take_profit({HYNIX}, 5%)", f"stop_loss({HYNIX}, 3%)")),
    (RISE, ["4% 오르거나 3% 떨어지면"],
     buys(HYNIX, "5shares", ROSE, f"take_profit({HYNIX}, 4%)", f"stop_loss({HYNIX}, 3%)")),
    (RISE, ["산 지 30분 지나면"], buys(HYNIX, "5shares", ROSE, f"max_hold({HYNIX}, 30m)")),
    (RISE, ["당일 청산"], buys(HYNIX, "5shares", ROSE, sells(HYNIX, 'between_time("15:10", "15:19")'))),
    (RISE, ["코스피가 1% 떨어지면"], buys(HYNIX, "5shares", ROSE, sells(HYNIX, f"kospi.{UP} <= -1%"))),
    # 익절만 말하면 손절을 묻는다. 2%는 급락을 묻는 뒤의 물음에도 있는 보기지만 맨 앞의 물음에 답한 것이다
    (DROP, ["5% 오르면", "2%"],
     buys(HYNIX, "1shares", f"{HYNIX}.{UP} <= -3%", f"take_profit({HYNIX}, 5%)", f"stop_loss({HYNIX}, 2%)")),
    # 파는 규칙이 없을 때 한 말도 잊지 않고, 파는 규칙이 생기면 함께 넣는다
    (RISE, ["다시 내기", "3% 떨어지면"], buys(HYNIX, "5shares", ROSE, f"stop_loss({HYNIX}, 3%, if_unfilled=reprice)")),
    (READY, ["0.3%까지"], buys(HYNIX, "5shares, max_slip=0.3%", ROSE, f"stop_loss({HYNIX}, 3%)")),
    # 말하지 않아서 대신 정해 둔 값. 급락은 3%, 급증은 3배, 양은 1주로 적혀 있다
    (DROP, ["4%"], buys(HYNIX, "1shares", f"{HYNIX}.{UP} <= -4%")),
    (DROP, ["10주"], buys(HYNIX, "10shares", f"{HYNIX}.{UP} <= -3%")),
    (DROP, ["30만원어치", "2%"], buys(HYNIX, "300000KRW", f"{HYNIX}.{UP} <= -2%")),
    (DROP, ["4%, 7주"], buys(HYNIX, "7shares", f"{HYNIX}.{UP} <= -4%")),
    (SURGE, ["5배, 20주"], buys(HYNIX, "20shares", usual(HYNIX, 5, ">"))),
    (SURGE, ["일곱 주", "두 배"], buys(HYNIX, "7shares", usual(HYNIX, 2, ">"))),
    ("HBM 테마에서 3% 오른 종목 10주씩 사 줘", ["4종목"], picks('theme("HBM").members', f"{UP} >= 3%", 4, "10shares")),
    # 그때 무엇을 할까요?
    (THEN, ["7주 사 줘"], buys(HYNIX, "7shares", GROSS)),
    (THEN, ["한미반도체 5주 사 줘"], buys("한미반도체", "5shares", GROSS)),
    (THEN, ["10주 사고 2% 떨어지면 팔아 줘"], buys(HYNIX, "10shares", GROSS, f"stop_loss({HYNIX}, 2%)")),
    (THEN, ["알려 줘"], code(f'alert({GROSS}, "…")')),
    (THEN, ["빨간색으로 칠해 줘"], code(f"highlight({GROSS}, color=red)")),
    ("알림 보내 줘", ["4만원 밑으로 떨어지면"], code('alert(crosses_below(close, 40000KRW), "…")')),
    # 어떤 종목인가요? 보기에 없는 종목을 말해도 된다
    (f"{THEN} 한미반도채 5주 사 줘", ["응"], buys("한미반도체", "5shares", GROSS)),
    (f"{THEN} 한미반도채 5주 사 줘", ["테크윙"], buys("테크윙", "5shares", GROSS)),
    ("현대 2프로 오르면 5주 사줘", ["현차"], buys("현대차", "5shares", f"현대차.{UP} >= 2%")),
]


@pytest.mark.parametrize("first, answers, want", ANSWERED)
def test_a_short_answer_takes_the_place_of_an_option(first, answers, want):
    """답에서 말하지 않은 종목, 사는 양, 할 일은 앞의 물음에서 온다. 답에서 말한 것은 보기보다 먼저다."""
    reply, source = talk(first, *answers)
    assert meaning(source) == meaning(want)
    assert reply.source is not None and not reply.unsupported


@pytest.mark.parametrize("first, said, added", [
    (BUY, "2프로 오르면 5주", HYNIX), (BUY, "5% 오르면 3주 사 줘", HYNIX),
    (RISE, "3프로 떨어지면", "팔아 줘"), (THEN, "7주 사 줘", THEN),
])
def test_the_whole_sentence_is_shown(first, said, added):
    """짧은 말을 어떻게 채워 읽었는지 보여야 잘못 채웠을 때 고쳐 말한다. 보여 준 문장을 그대로 말해도 같은 코드가 된다."""
    reply, source = talk(first, said)
    [shown] = re.findall(r"^앞의 물음에 이어서 “(.+?)”(?:로|으로) 읽었어요\.", reply.text)
    assert said in shown and added in shown
    assert talk(first, shown)[1] == source


# ---- 종목이 여럿인 전략: 물어본 종목의 일 -----------------------------------------------------

OURS = [rule(CHART, "10shares", f"{CHART}.{UP} >= 3%"), f"stop_loss({CHART}, 1.5%)"]
KIA, HYUNDAI = rule("기아", "5shares", f"기아.{UP} >= 2%"), rule("현대차", "3shares", f"현대차.{UP} >= 3%")


def together(*parts: str) -> str:
    return code("\n".join(parts))


@pytest.mark.parametrize("first, new", [
    ("기아가 2% 오르면 5주 사고 현대차가 3% 오르면 3주 사 줘", [KIA, HYUNDAI]),
    ("코스피가 1% 떨어지면 알려 주고 기아가 2% 오르면 5주 사 줘", [KIA, f'alert(kospi.{UP} <= -1%, "…")']),
])
@pytest.mark.parametrize("said, kept", [
    ("더해 줘", OURS), ("지금 전략에 더해 줘", OURS), ("첫 번째", OURS), ("새 전략으로 해 줘", []), ("두 번째 걸로", []),
])
def test_two_wishes_are_added_or_written_afresh_together(first, new, said, kept):
    """한 문장에서 둘을 부탁했으면 둘 다 더하거나 둘 다 새로 쓴다. 하나를 쓰면서 다른 하나를 지우면 안 된다."""
    _, source = talk(first, said, start=together(*OURS))
    assert meaning(source) == meaning(together(*kept, *new))


@pytest.mark.parametrize("said, exits", [
    ("2% 떨어지면 팔아 줘", ["stop_loss(기아, 2%)"]),
    ("4% 오르거나 2% 떨어지면", ["take_profit(기아, 4%)", "stop_loss(기아, 2%)"]),
])
def test_selling_is_set_only_for_the_stock_that_was_asked_about(said, exits):
    """삼성전자의 손절 1.5%는 이미 정해 두었다. 새로 더한 기아에 대한 답이 그것까지 바꾸면 안 된다."""
    asked, _ = talk("기아가 2% 오르면 5주 사 줘", "더해 줘", start=together(*OURS))
    assert asked.questions[0]["text"].startswith("기아는 언제 팔까요?")
    _, source = talk("기아가 2% 오르면 5주 사 줘", "더해 줘", said, start=together(*OURS))
    assert meaning(source) == meaning(together(*OURS, KIA, *exits))


@pytest.mark.parametrize("answers, size, when, exits", [
    (["1프로 떨어지면"], "10shares", f"kakao.{UP} <= -1%", ""),
    (["2% 오르면 5주 사 줘", "3% 떨어지면 팔아 줘"], "5shares", f"kakao.{UP} >= 2%", "stop_loss(kakao, 3%)\n"),
])
def test_one_more_stock_gets_its_own_time(answers, size, when, exits):
    """기아와 현대차를 사는 전략에서 "카카오도 사 줘"라고 했다. 뒤의 답은 모두 카카오의 일이다."""
    _, source = talk("카카오도 사 줘", *answers, start=TWO)
    more = f"if {when} and not holding(kakao) {{\nbuy(kakao, {size})\n}}\n{exits}"
    want = TWO.replace("\non bar", 'kakao = stock("카카오")\n\non bar').replace("stop_loss(kia", f"{more}stop_loss(kia")
    assert meaning(source) == meaning(want)


# ---- 물음의 답이 아닌 말 ----------------------------------------------------------------


@pytest.mark.parametrize("start, first, said, want", [
    ("", BUY, "카카오가 3% 떨어지면 5주 사 줘", buys("카카오", "5shares", f"카카오.{UP} <= -3%")),
    ("", THEN, "카카오가 2% 떨어지면 5주 사 줘", buys("카카오", "5shares", f"카카오.{UP} <= -2%")),
    ("", RISE, "코스피가 오를 때만 사 줘", buys(HYNIX, "5shares", f"{ROSE} and kospi.{UP} > 0%")),
    ("", RISE, "3%로 바꿔 줘", buys(HYNIX, "5shares", GROSS)),
    ("", RISE, "하이닉스 말고 한미반도체로 바꿔 줘", buys("한미반도체", "5shares", f"한미반도체.{UP} >= 2%")),
    ("", RISE, "거래량이 급증한 구간을 노란색으로 칠해 줘",
     buys(HYNIX, "5shares", ROSE, f"highlight({usual(HYNIX, 3, '>')}, color=yellow)")),
    (MINE, TWO_PLACES, "손절을 2%로 바꿔 줘", MINE.replace("stop_loss(target, 1.5%", "stop_loss(target, 2%")),
    (together(*OURS), "기아가 2% 오르면 5주 사 줘", "손절을 2%로 바꿔 줘", together(OURS[0], f"stop_loss({CHART}, 2%)")),
])
def test_a_new_request_is_not_forced_into_the_question(start, first, said, want):
    """묻는 말에 답하지 않고 다른 부탁을 할 수도 있다. 그 말은 물음이 없었을 때와 똑같이 읽는다."""
    reply, source = talk(first, said, start=start)
    assert meaning(source) == meaning(want) and not reply.unsupported
    assert "고른 것으로" not in reply.text and "앞의 물음에 이어서" not in reply.text


REFUSED = "옮기지 못했어요|바꾸지 않았어요|쓰지 않았어요|정해 주면"  # 못 했다고 하거나, 무엇을 정해 달라고 다시 묻는다


@pytest.mark.parametrize("start, first, said, told", [
    ("", BUY, "글쎄", REFUSED),
    ("", BUY, "네 번째", REFUSED),  # 보기는 셋이다
    ("", BUY, "응", REFUSED),  # 셋 가운데 무엇이 좋다는 것인지 알 수 없다
    ("", BUY, "둘 다", REFUSED),  # 고칠 곳을 물은 것이 아니면 여럿을 함께 고르지 못한다
    ("", BUY, "추천 종목 알려 줘", "추천하지 않"),
    ("", RISE, "손절은 알아서 해 줘", "추천하지 않"),
    ("", RISE, "이제 어떤 전략인지 설명해 줘", "SK하이닉스가 전날보다 2% 이상 오름"),
    (MINE, TWO_PLACES, "응", REFUSED),
    (MINE, TWO_PLACES, "카카오", REFUSED),
])
def test_what_fits_no_option_changes_nothing_and_says_so(start, first, said, told):
    """알 수 없는 답이라고 아무 보기나 골라 주거나 말없이 넘어가면 안 된다."""
    reply, _ = talk(first, said, start=start)
    assert reply.source is None and re.search(told, reply.text) and "읽었어요" not in reply.text


@pytest.mark.parametrize("first, said, lost, want", [
    (BUY, "3% 오르고 뉴스가 나오면", "뉴스", None),  # 3%만으로 초안을 쓰더라도 뉴스는 빠졌다고 말해야 한다
    (RISE, "3% 떨어지거나 외국인이 팔면", "외국인", buys(HYNIX, "5shares", ROSE)),
    (DROP, "4%, 외국인이 살 때만", "외국인", buys(HYNIX, "1shares", f"{HYNIX}.{UP} <= -3%")),
    (RISE, "5% 오르면 팔고 뉴스가 나오면 알려 줘", "뉴스", buys(HYNIX, "5shares", ROSE, f"take_profit({HYNIX}, 5%)")),
])
def test_the_part_that_was_not_understood_is_told(first, said, lost, want):
    """반만 알아듣고 나머지를 말없이 빼면 말한 것보다 자주 사고파는 전략이 된다."""
    reply, source = talk(first, said)
    assert any(lost in line for line in reply.unsupported)
    assert want is None or meaning(source) == meaning(want)


# ---- 남은 물음 -----------------------------------------------------------------------


@pytest.mark.parametrize("steps, want", [
    ([(DROP, ["sell", "amount", "jump", "max_slip", "if_unfilled"]),
      ("2% 떨어지면", ["amount", "jump", "max_slip", "if_unfilled"]), ("10주", ["jump", "max_slip", "if_unfilled"]),
      ("4%", ["max_slip", "if_unfilled"]), ("1%까지", ["if_unfilled"]), ("알려만 줘", [])],
     buys(HYNIX, "10shares, max_slip=1%", f"{HYNIX}.{UP} <= -4%", f"stop_loss({HYNIX}, 2%, if_unfilled=alert)")),
    # "두 번째"는 그때 맨 앞에 남은 물음의 두 번째다
    ([(RISE, ["sell", "max_slip", "if_unfilled"]), ("1%까지", ["sell", "if_unfilled"]),
      ("두 번째", ["if_unfilled"]), ("두 번째", [])],
     buys(HYNIX, "5shares, max_slip=1%", ROSE, f"take_profit({HYNIX}, 5%, if_unfilled=reprice)",
          f"stop_loss({HYNIX}, 2%, if_unfilled=reprice)")),
])
def test_the_other_questions_wait_for_their_answers(steps, want):
    """여러 가지를 한꺼번에 물었는데 하나만 답하면, 답하지 않은 것은 다음 답에도 그대로 있어야 한다."""
    said = [message for message, _ in steps]
    for n, (_, left) in enumerate(steps, 1):
        assert [q["id"] for q in talk(*said[:n])[0].questions] == left
    assert meaning(talk(*said)[1]) == meaning(want)


# ---- 물음에 붙는 보기 -------------------------------------------------------------------


@pytest.mark.parametrize("price, limit, sizes", [
    (50_000, 2_000_000, ["10주", "50만원어치", "100만원어치"]),
    (300_000, 2_000_000, ["5주", "50만원어치", "100만원어치"]),  # 10주는 300만 원이라 주문 한 건 한도를 넘는다
    (900_000, 2_000_000, ["2주", "100만원어치"]),  # 50만 원으로는 한 주도 살 수 없다
    (1_226_000, 2_000_000, []),  # 2주는 한도를 넘고 100만 원으로는 한 주도 살 수 없다
    (30_000, 500_000, ["10주", "50만원어치"]),  # 거래 헌법의 한도를 낮춰 두면 그 안에서만 권한다
])
def test_the_sizes_offered_fit_the_price_and_the_limit(price, limit, sizes):
    env = replace(ENV, price_of=lambda symbol: price, limits=Limits(max_order_amount=limit))
    offered = {q["id"]: [o["label"] for o in q["options"]] for q in talk(DROP, env=env)[0].questions}
    assert offered.get("amount", []) == sizes
    first = sizes[0] if sizes else "1주"
    [when], [then] = talk(BUY, env=env)[0].questions, talk(THEN, env=env)[0].questions
    assert all(option["message"].endswith(f" SK하이닉스를 {first} 사 줘") for option in when["options"])
    assert then["options"][0] == {"label": f"{first} 사기", "message": f"{THEN} {first} 사 줘"}


FIRST = [  # (지금 코드, 첫마디, 묻는 것)
    ("", BUY, {"when"}),
    ("", "하이닉스 2% 오르면 1주 사 줘", {"sell", "max_slip", "if_unfilled"}),
    ("", DROP, {"sell", "amount", "jump", "max_slip", "if_unfilled"}),
    ("", SURGE, {"sell", "amount", "surge", "max_slip", "if_unfilled"}),
    ("", "하이닉스 공급사 중에 거래량이 3배 넘은 종목 사 줘", {"sell", "amount", "count", "max_slip", "if_unfilled"}),
    ("", THEN, {"then"}),
    ("", f"{THEN} 한미반도채 5주 사 줘", {"stock"}),
    ("", "알림 보내 줘", {"alert"}),
    (MINE, TWO_PLACES, {"which"}),
    (MINE, "거래량 기준을 두 배 올려 줘", {"how"}),
    (MINE, "코스닥이 1% 오르면 10주 사 줘", {"rewrite"}),
    (MINE, "카카오도 사 줘", {"also"}),
    (MINE, "지금 바로 20주 사 줘", {"now"}),
    (MINE, "하이닉스 말고 테크윙이 오르면 사 줘", {"title"}),
]
WRITES = {  # 고르면 코드에 이런 글이 늘어야 한다
    "전날보다 3% 오르면": [f"{UP} >= 3%"], "거래량이 평소의 3배를 넘으면": [r"> sma\(.*volume\[1], 20\) \* 3"],
    "20봉 평균을 넘어서면": [r"crosses_above\(\w+\.close, sma\(\w+\.close, 20\)\)"],
    "3% 오르거나 1.5% 떨어지면": [r"take_profit\(\w+, 3%", r"stop_loss\(\w+, 1\.5%"],
    "5% 오르거나 2% 떨어지면": [r"take_profit\(\w+, 5%", r"stop_loss\(\w+, 2%"], "1.5% 떨어지면": [r"stop_loss\(\w+, 1\.5%"],
    "10주": ["10shares"], "50만원어치": ["500000KRW"], "100만원어치": ["1000000KRW"], "20주로 바꾸기": ["20shares"],
    "10주 사기": ["buy.+10shares"], "1주 사기": ["buy.+1shares"], "알리기": [r"alert\("], "차트에 칠하기": [r"highlight\("],
    "2%": ["<= -2%"], "5%": ["<= -5%"], "7%": ["<= -7%"], "2배": [r"\* 2"], "5배": [r"\* 5"],
    "1종목": [r"top\(picks, 1,"], "3종목": [r"top\(picks, 3,"], "5배로 바꾸기": [r"\* 5"], "6배로 바꾸기": [r"\* 6"],
    "0.5%까지": [r"max_slip=0\.5%"], "1%까지": ["max_slip=1%"],
    "알려만 주기": ["if_unfilled=alert"], "가격을 고쳐 다시 내기": ["if_unfilled=reprice"],
    "한미반도체": [r'stock\("한미반도체"\)', "5shares"], "테크윙 따라 사기": ['strategy "테크윙 따라 사기"'],
    "SK하이닉스가 전날보다 3% 이상 오름": [f"leader.{UP} >= 5%"],
    "한미반도체를 산 가격보다 3% 오르면 모두 매도": [r"take_profit\(target, 5%"],
    "지금 조건까지 모두 맞을 때 사기": [f"and kosdaq.{UP} >= 1%"], "지금 조건과 따로 이때도 사기": [f"= kosdaq.{UP} >= 1%", " or "],
    "새 전략으로 다시 쓰기": [f"kosdaq.{UP} >= 1%"],
}
DEAR = replace(ENV, price_of=lambda symbol: 1_226_000 if symbol == "000660" else 50_000)  # SK하이닉스만 비싸다


@pytest.mark.parametrize("env", [ENV, DEAR])
@pytest.mark.parametrize("start, said, asks", FIRST)
def test_every_option_does_what_it_says(start, said, asks, env):
    """스스로 낸 보기를 알아듣지 못하거나, 골라 보니 한도에 걸려 살 수 없으면 안 된다."""
    first, before = talk(said, start=start, env=env)
    assert asks - {"amount"} <= {q["id"] for q in first.questions} <= asks  # 살 수 있는 양이 1주뿐이면 묻지 않는다
    for question in first.questions:
        for option in question["options"]:
            chosen = [option]
            if question["id"] == "if_unfilled":  # 파는 규칙이 있어야 적을 곳이 있다. 언제 팔지까지 고르고 본다
                chosen.append(first.questions[0]["options"][0])
            reply, source = talk(said, *(o["message"] for o in chosen), start=start, env=env)
            assert reply.source is not None and not reply.unsupported, (option, reply)
            assert {d.code for d in compile(source, env).diagnostics} <= {"E_STOP_LOSS"}, (option, reply)
            for written in WRITES[option["label"]]:
                assert len(re.findall(written, source)) > len(re.findall(written, before)), (option, source)
            named, same = talk(said, *(o["label"] for o in chosen), start=start, env=env)  # 누르지 않고 글자를 그대로 쓴 때
            assert meaning(same) == meaning(source) and f"“{chosen[-1]['label']}”" in named.text


# ---- 화면에서 돌아온 물음 ------------------------------------------------------------------


def test_the_questions_come_back_as_they_were_sent():
    """화면은 답에 있던 물음을 고치지 않고 돌려준다. 모양이 하나라도 어긋나면 짧은 답이 모두 422 로 막힌다."""
    svc = SimpleNamespace(ai=SimpleNamespace(strategy=lambda *given: given))  # 받은 것을 그대로 돌려준다
    for start, said, _ in FIRST:
        first, source = talk(said, start=start)
        sent = {"message": "두 번째 걸로", "source": source, "symbol": "005930", "asked": first.questions,
                "history": [{"role": "user", "text": said}, {"role": "assistant", "text": first.text}]}
        given = api.strategy(api.StrategyIn.model_validate_json(json.dumps(sent)), svc)
        assert given == ("두 번째 걸로", source, "005930", [("user", said), ("assistant", first.text)], first.questions)


def test_an_option_made_from_a_long_message_can_be_sent():
    """화면에는 2,000자까지 쓸 수 있고, 보기의 문장은 그 말에 몇 마디를 더한 것이다. 고르는 순간 너무 길다고 막히면 안 된다."""
    said = f"기아가 2% 오르면 5주 사고 '{'가' * 1_970}'라고 알려 줘"
    [question] = talk(said, start=MINE)[0].questions
    longest = max((option["message"] for option in question["options"]), key=len)
    assert question["id"] == "rewrite" and len(longest) > 2_000 and api.StrategyIn(message=longest).message == longest


def test_a_question_without_options_is_passed_over():
    """Claude 가 쓴 물음에는 보기가 없을 수도 있다. 그 때문에 멈추거나, "두 번째"가 고를 것이 없다고 하면 안 된다."""
    bare = {"id": "claude-1", "text": "어떤 종목을 보고 있나요?", "options": []}
    asked = [bare, *talk(BUY)[0].questions]
    for said in ("두 번째", "5% 오르면 3주 사 줘"):
        assert ask(said, "", (BUY,), asked).source == talk(BUY, said)[1]
    assert ask(RISE, asked=[bare]).source == talk(RISE)[1]
