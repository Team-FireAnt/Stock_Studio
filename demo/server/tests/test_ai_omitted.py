"""말했는데 코드에도 답에도 없는 것을 찾아내는지. 문장을 잘못 읽었을 때를 흉내 내려고 코드를 손으로 쓴다."""
from __future__ import annotations

import pytest
from test_ai_rules import ENV, NAMES, RULES, UP, ask, buys, code

from app.ai.code import Code
from app.ai.omitted import omitted
from app.ai.reader import read
from app.ai.work import Work

PLAIN = buys("삼성전자", "10shares", f"삼성전자.{UP} >= 3%", "stop_loss(삼성전자, 2%)")


def missing(said: str, after: str, before: str = "", told: str = "") -> list[str]:
    """said 라고 말했는데 before 가 after 로 바뀌었을 때, 빠졌다고 알릴 말들."""
    return [unread.said for unread in omitted(said, NAMES, Code(before, ENV.universe), Work.on(after, ENV), told)]


@pytest.mark.parametrize("said, left", [
    ("삼성전자 3% 오르면 10주 사고 손절 2%", []),
    ("삼성전자 3% 오르면 10주 사고 손절 2% 익절 5%", ["익절 5%"]),
    ("삼성전자 3% 오르면 20주 사고 손절 2%", ["20주"]),
    ("삼성전자나 기아가 3% 오르면 10주 사고 손절 2%", ["기아가"]),
    ("삼성전자 3% 오르고 코스피도 오르면 10주 사고 손절 2%", ["코스피도"]),
    ("삼성전자 3% 오르면 10주 사고 빨간색으로 칠하고 손절 2%", ["빨간색으로"]),
    ("삼성전자 10시에 3% 오르면 10주 사고 손절 2%", ["10시에"]),
    ("삼성전자 3% 오르면 10주 사고 손절 2%, 당일 청산", ["당일 청산"]),
])
def test_what_is_not_in_the_code_is_found(said, left):
    assert missing(said, PLAIN) == left


@pytest.mark.parametrize("said, after", [
    ("20분 평균을 넘으면 알려 줘", code('alert(close > sma(close, 4), "가")', every="5m")),  # 5분봉에서 20분은 4봉이다
    ("5만원 아래면 알려 줘", code('alert(close < 50000KRW, "가")')),
    ("3% 떨어지면 알려 줘", code(f'alert({UP} <= -3%, "가")')),
    ("9시부터 10시까지 알려 줘", code('alert(between_time("09:01", "10:00"), "가")')),  # 시각은 조금 옮겨질 수 있다
    ("삼성전자가 오르면 알려 줘", code(f'alert({UP} > 0%, "가")')),  # 보고 있는 종목
])
def test_what_the_converter_changes_itself_is_not_missing(said, after):
    assert missing(said, after) == []


def test_only_the_changed_lines_count():
    """전부터 있던 10주가 이번에 말한 10주는 아니다. 고친 줄의 옛 값은 말한 것으로 친다."""
    wider = PLAIN.replace("stop_loss(삼성전자, 2%)", "stop_loss(삼성전자, 5%)")
    assert missing("손절을 2%에서 5%로", wider, PLAIN) == []
    assert missing("손절을 5%로 하고 10주 사 줘", wider, PLAIN) == ["10주"]
    assert missing("수량을 두 배로", PLAIN.replace("10shares", "20shares"), PLAIN) == []


def test_what_the_reply_already_told_is_not_repeated():
    assert missing("삼성전자 3% 오르면 10주 사고 손절 2% 익절 5%", PLAIN, told="익절은 5%로 이미 있어요") == []


def test_a_new_name_and_quoted_words_are_not_rules():
    assert missing("이름은 '5% 전략'으로 지어 줘", PLAIN) == []
    assert not ask("삼성전자 3% 오르면 '10주 사 줘 손절 9%'라고 알려 줘").unsupported


def test_a_reply_with_something_missing_is_not_called_ready(monkeypatch):
    """읽는 쪽이 손절 뒤의 익절을 통째로 놓쳤다고 해도, 답이 "이제 켤 수 있어요"로 끝나면 안 된다."""
    said = "삼성전자 3% 오르면 10주 사고 손절 2%"
    assert ask(said).text.endswith("이제 켤 수 있어요.")
    monkeypatch.setattr("app.ai.rules.read", lambda text, *rest: read(said, *rest))
    reply = RULES.reply(f"{said} 익절 5%", "", ENV)
    assert reply.unsupported and "익절 5%" in reply.unsupported[0]
    assert reply.text.endswith("켜기 전에 이 부분을 먼저 확인해 주세요.")
