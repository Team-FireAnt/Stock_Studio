"""사는 조건과 손절, 익절만 짧게 적은 메모를 바르게 옮기는지: "매수: 3% 상승 / 손절 2% / 익절 5%".

한 줄로 이어 읽으면 뒤의 숫자가 앞의 조건에 붙어서, 3%에 사라는 말이 5%에 사는 전략이 되고도 다 옮겼다고 답한다.
그래서 적는 방법을 섞어 만든 메모를 손으로 쓴 코드와 견준다.
"""
from __future__ import annotations

import random

import pytest
from test_ai_rules import UP, ask, buys, meaning, usual

from app.ai.labels import as_sentences

NAME, MINE = "삼성전자", "한미반도체"
STOP, TAKE = "stop_loss({0}, 2%)", "take_profit({0}, 5%)"
ROSE = f"{{0}}.{UP} >= 3%"
ENTRIES = {
    "3% 상승": ROSE, "3% 오르면": ROSE, "3% 상승 시": ROSE, "전날보다 3% 상승": ROSE, "3% 이상 상승": ROSE, "3% 하락": f"{{0}}.{UP} <= -3%",
    "거래량 3배 이상": usual("{0}", 3), "RSI 30 이하": "rsi({0}.close, 14) <= 30", "20봉 평균 돌파": "crosses_above({0}.close, sma({0}.close, 20))",
    "10분 동안 1% 상승": "({0}.close - {0}.close[10]) / {0}.close[10] >= 1%",
}
STOPS = ["2%", "-2%", "2% 하락", "2% 하락 시", "2% 떨어지면", "2% 내리면", "2% 이하", "2% 넘으면"]
TAKES = ["5%", "+5%", "5% 상승", "5% 상승 시", "5% 오르면", "5% 수익", "5% 이상", "5% 넘으면"]
MARKS = [" / ", ", ", "\n", "/", "\n- ", ". ", " | ", "; "]


def rule(when: str, *more: str, name: str = NAME, size: str = "1shares") -> str:
    return buys(name, size, when.format(name), *(line.format(name) for line in more))


def memo(pick: random.Random) -> tuple[str, str]:
    """메모 하나와 그 뜻. 이름표와 쌍점, 나누는 표시, 차례, 종목과 수량을 적는 곳을 섞는다."""
    entry, when = pick.choice(list(ENTRIES.items()))
    name, size, colon = NAME, "1shares", pick.choice([": ", " ", "은 "])
    head = pick.choice(["매수", "진입", "매수 조건", "진입 조건", f"{MINE} 매수"])
    if colon == "은 ":
        head, colon = pick.choice([("매수", "는 "), ("진입", "은 ")])
    named = pick.choice([": ", " "])
    parts = [f"{head}{colon}{entry}", f"손절{named}{pick.choice(STOPS)}", f"익절{named}{pick.choice(TAKES)}"]
    if pick.random() < .3:  # 손절과 익절을 뒤에 적는다
        parts[1:] = [f"{pick.choice(['2%', '2% 하락 시', '2% 떨어지면', '2% 넘으면'])} 손절", f"{pick.choice(['5%', '5% 상승 시', '5% 오르면', '5% 넘으면'])} 익절"]
    if pick.random() < .5:
        parts[1:] = parts[:0:-1]
    if head.startswith(MINE):
        name = MINE
    elif pick.random() < .3:
        name = MINE
        parts.insert(0, f"종목: {MINE}")
    if pick.random() < .3:
        size = "10shares"
        parts.insert(pick.randrange(1, len(parts) + 1), "수량: 10주")
    mark = pick.choice(MARKS)
    return ("- " if mark == "\n- " else "") + mark.join(parts), rule(when, STOP, TAKE, name=name, size=size)


@pytest.mark.parametrize("seed", range(12))
def test_any_way_of_writing_a_memo_means_the_same(seed):
    pick = random.Random(seed)
    for _ in range(25):
        said, want = memo(pick)
        reply = ask(said)
        assert reply.source and meaning(reply.source) == meaning(want) and not reply.unsupported, said


@pytest.mark.parametrize("said", [
    "3% 오르면 매수 / 2% 떨어지면 손절 / 5% 오르면 익절", "3% 상승 시 매수, 2% 하락 시 손절, 5% 상승 시 익절", "3% 오르면 매수/손절 2%/익절 5%",
    "매수: 3% 상승 / 매도: 손절 2% 익절 5%", "매수: 3% 상승 / 매도: 손절 2% 또는 익절 5%", "매수: 3% 상승 / 매도: 익절 5%와 손절 2%", "매수: 3% 상승 / 매도: 5% 상승 또는 2% 하락",
    "매수 조건\n- 3% 상승\n매도 조건\n- 손절 2%\n- 익절 5%", "매수: 3% 상승. 손절: 2%. 익절: 5%.", "매수: 3% 상승\r\n손절: 2%\r\n익절: 5%", "손절 2%, 익절 5%, 진입은 3% 상승",
    "매수 3% 상승 손절 2% 익절 5%", "매수: 3% 상승 / 손절 2% / 익절 5% 해 줘",
])
def test_other_memos_with_the_same_rule(said):
    reply = ask(said)
    assert meaning(reply.source) == meaning(rule(ROSE, STOP, TAKE)) and not reply.unsupported


@pytest.mark.parametrize("added, line", [
    ("하루 손실 한도 3만원", "daily_loss_limit = 30000KRW"), ("슬리피지 1%", "max_slip=1%"), ("봉: 5분", "on bar_close(5m)"), ("시간: 10시~14시", 'between_time("10:00", "14:00")'),
    ("오후에는 사지 마", 'not between_time("12:00", "15:20")'), ("30분 지나면 매도", "max_hold(target, 30m)"), ("알림: 켜기", "alert(entry"), ("거래량 3배면 알려 줘", "alert(target.volume >="),
])
def test_a_memo_with_one_more_line(added, line):
    """덧붙인 줄은 그 줄대로 읽고, 사는 조건과 손절, 익절은 그대로다."""
    reply = ask(f"매수: 3% 상승 / 손절 2% / 익절 5% / {added}")
    entry = reply.source[reply.source.index("entry = ") :].split("\n\n")[0]
    assert line in reply.source and not reply.unsupported
    assert f"target.{UP} >= 3%" in entry and entry.count("%") == 1
    assert "stop_loss(target, 2%)" in reply.source and "take_profit(target, 5%)" in reply.source


@pytest.mark.parametrize("added", ["색: 빨강", "한 번만", "메모 테스트용"])
def test_a_line_that_is_not_known_is_told_and_the_rest_stays(added):
    reply = ask(f"매수: 3% 상승 / 손절 2% / 익절 5% / {added}")
    assert meaning(reply.source) == meaning(rule(ROSE, STOP, TAKE)) and len(reply.unsupported) == 1


@pytest.mark.parametrize("said, more", [
    ("매수: 3% 상승 / 손절 2%", (STOP,)), ("매수: 3% 상승 / 손절 2% / 익절 없음", (STOP,)), ("매수: 3% 상승 / 손절: X / 익절 5%", (TAKE,)), ("3% 상승 시 매수 / 5% 상승 시 익절", (TAKE,)),
])
def test_a_memo_with_only_one_of_the_two(said, more):
    reply = ask(said)
    assert meaning(reply.source) == meaning(rule(ROSE, *more)) and not reply.unsupported


@pytest.mark.parametrize("said", ["매수: 3% 상승 / 손절 5% 상승 / 익절 2% 하락", "매수: 3% 상승 / 손절 +2% / 익절 -5%"])
def test_a_stop_on_the_wrong_side_is_asked(said):
    """ "손절 5% 상승"은 손절과 익절을 바꾸어 적은 것인지, 오르내림을 잘못 적은 것인지 알 수 없다."""
    reply = ask(said)
    assert f"entry = target.{UP} >= 3%\n" in reply.source and sum("어느 쪽인지" in line for line in reply.unsupported) == 2


def test_a_new_memo_replaces_the_rules_of_the_strategy():
    before = ask("한미반도체 1% 오르면 10주 사고 5% 떨어지면 손절해 줘").source
    after = ask("진입: 3% 상승 / 손절 2% / 익절 5%", before)
    assert meaning(after.source) == meaning(rule(ROSE, STOP, TAKE, name=MINE, size="10shares")) and not after.unsupported


@pytest.mark.parametrize("plain", [
    "한미반도체가 3% 오르면 10주 사고 손절 2%, 익절 5%로 해 줘", "3% 오르면 매수하고 2% 떨어지면 손절해 줘", "손절 2%, 익절 5%로 바꿔 줘", "2% 손절을 3%로 바꿔 줘", "분할 매수: 3% 상승",
])
def test_an_ordinary_sentence_is_not_a_memo(plain):
    assert as_sentences(plain) == plain or ":" in plain
