"""종목과 묶음의 이름. 잘못 적은 이름은 비슷한 이름을 보이며 되묻고, 없는 묶음은 있는 테마를 알려 준다.

모르는 이름을 차트의 종목이나 코드에 이미 있는 종목으로 바꾸어 읽으면, 사용자가 말하지 않은 종목을 사고판다.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from app.ai.names import Names
from app.market.universe import ALIASES, Stock, Universe
from test_ai_edits import MINE, TWO
from test_ai_rules import BOOK, ENV, NAMES, RULES, STOCKS, UP, ask, buys, code, meaning, picks, usual


def asked(reply) -> dict | None:
    """어떤 종목인지, 또는 어떤 테마인지 되물은 것."""
    return next((question for question in reply.questions if question["id"] == "stock"), None)


def _follow(name: str) -> str:
    return buys("한미반도체", "10shares", f"{name}.{UP} >= 3% and {usual(name, 3, '>')}", "stop_loss(한미반도체, 2%)")


def _bought(name: str) -> str:
    return buys(name, "10shares", f"SK하이닉스.{UP} >= 3%", f"stop_loss({name}, 2%)")


# (이름 자리를 비운 말, 잘못 적은 이름, 바라던 이름, 고른 이름으로 되어야 하는 코드)
MISSPELT = [
    ("{}가 3% 오르고 거래량이 3배 터지면 한미반도체 10주 사 줘 손절 2%", "하이닉수", "SK하이닉스", _follow),
    ("{} 3% 오르면 10주 사 줘 손절 2%", "삼성전지", "삼성전자",
     lambda name: buys(name, "10shares", f"{name}.{UP} >= 3%", f"stop_loss({name}, 2%)")),
    # 살 종목이 모르는 이름이다. 때를 정하는 SK하이닉스를 대신 사면 안 된다
    ("SK하이닉스가 3% 오르면 {}를 10주 사 줘 손절 2%", "한미반도채", "한미반도체", _bought),
    ("{}를 SK하이닉스가 3% 오르면 10주 사 줘 손절 2%", "한미반도채", "한미반도체", _bought),
    ("{} 거래량이 3배 터지면 노란색으로 칠해 줘", "하이닉수", "SK하이닉스",
     lambda name: code(f"highlight({usual(name, 3, '>')}, color=yellow)")),
    ("카카오랑 {}이 3% 오르면 알려 줘", "셀트리옹", "셀트리온",
     lambda name: code(f'alert(카카오.{UP} >= 3% or {name}.{UP} >= 3%, "…")')),
]


@pytest.mark.parametrize("blank, wrong, right, want", MISSPELT, ids=[row[0].format(row[1]) for row in MISSPELT])
def test_a_misspelt_stock_is_asked_back_and_every_button_gives_its_strategy(blank, wrong, right, want):
    said = blank.format(wrong)
    reply = ask(said)
    assert reply.source is None and any(wrong in left for left in reply.unsupported)
    [question] = reply.questions  # 종목을 모르는데 차트의 종목을 언제 살지 묻지는 않는다
    assert question["id"] == "stock" and wrong in question["text"]
    assert question["options"][0]["label"] == right and len(question["options"]) <= 3
    for option in question["options"]:
        pressed = ask(option["message"], "", (said,), reply.questions)
        assert meaning(pressed.source) == meaning(want(option["label"])) and not pressed.unsupported


@pytest.mark.parametrize("answer, name", [
    ("삼성전자", "삼성전자"), ("삼전", "삼성전자"), ("두 번째 걸로", "삼성전기"), ("삼성SDI", "삼성SDI")])
def test_the_name_can_be_typed_instead_of_pressing_a_button(answer, name):
    said = "삼성전지 3% 오르면 10주 사 줘 손절 2%"
    reply = ask(answer, "", (said,), ask(said).questions)
    assert meaning(reply.source) == meaning(buys(name, "10shares", f"{name}.{UP} >= 3%", f"stop_loss({name}, 2%)"))


def test_the_next_condition_goes_with_the_unknown_name():
    """뒤의 거래량까지 하이닉수의 이야기다. 그것만 남겨 차트 종목의 거래량으로 알리면 엉뚱한 알림이 된다."""
    reply = ask("하이닉수가 3% 오르고 거래량이 3배 터지면 알려 줘")
    assert reply.source is None
    assert "‘거래량이 3배 터지면’: 앞에서 말한 ‘하이닉수’의 조건인 것 같아서 넣지 않았어요." in reply.unsupported


# (시작 코드, 모르는 이름으로 한 말, 그 이름, 비슷한 이름을 보이며 되물어야 하는지)
OF_ANOTHER = [
    (MINE, "삼성전지도 5주 사 줘", "삼성전지", True),
    (MINE, "삼성전지가 2% 오르면 5주 사는 규칙도 추가해 줘", "삼성전지", True),
    (MINE, "하이닉수가 1% 오를 때만 사 줘", "하이닉수", True),
    (MINE, "하이닉수가 1% 떨어지면 사지 마", "하이닉수", True),
    (MINE, "삼성전지는 빼 줘", "삼성전지", False),
    (TWO, "현대챠가 2% 오를 때 사는 걸로 바꿔 줘", "현대챠", False),
    (TWO, "현대챠 1%를 2%로 바꿔 줘", "현대챠", False),
    (TWO, "현대챠가 4% 오르면 팔아 줘", "현대챠", False),
    (TWO, "현대챠는 빼 줘", "현대챠", False),
]


@pytest.mark.parametrize("start, said, name, asks", OF_ANOTHER, ids=[said for _, said, *_ in OF_ANOTHER])
def test_an_unknown_name_never_changes_the_rule_of_another_stock(start, said, name, asks):
    reply = ask(said, start)
    assert reply.source is None and any(name in left for left in reply.unsupported)
    assert asked(reply) or not asks


def test_the_right_name_changes_only_its_own_number():
    """SK하이닉스의 3%와 한미반도체 익절의 3%가 함께 있다. 고른 종목의 것만 바뀐다."""
    said = "하이닉수 3%를 5%로 바꿔 줘"
    reply = ask(said, MINE)
    assert reply.source is None
    pressed = ask(asked(reply)["options"][0]["message"], MINE, (said,), reply.questions)
    assert pressed.source == MINE.replace(f"leader.{UP} >= 3%", f"leader.{UP} >= 5%")


# ---- 묶음 -------------------------------------------------------------------------


@pytest.mark.parametrize("said, name", [
    ("급등주 중에 3% 오른 거 5주 사 줘", "급등주"),
    ("화장품 관련주가 3% 오르면 5주 사 줘 손절 2%", "화장품 관련주"),
    ("게임 테마에서 3% 오른 종목 10만 원씩 사 줘", "게임 테마"),
    ("은행주 5주 사 줘", "은행주"),
])
def test_an_unknown_group_is_refused_with_the_themes_there_are(said, name):
    reply = ask(said)
    assert reply.source is None and not reply.questions  # 차트의 종목을 언제 살지 물으면, 답하는 순간 묶음 대신 그 종목을 산다
    [told] = [left for left in reply.unsupported if "그런 테마는 없어요" in left]
    assert name in told and all(theme in told for theme in BOOK.theme_names())


def test_a_group_with_half_a_name_is_offered_the_themes_that_have_it():
    said = "반도체주가 3% 오르면 5주씩 사 줘 손절 2%"
    reply = ask(said)
    options = asked(reply)["options"]
    assert reply.source is None and {o["label"] for o in options} == {"반도체 장비 테마", "반도체 소재·부품 테마"}
    for option in options:
        want = picks(f'theme("{option["label"].removesuffix(" 테마")}").members', f"{UP} >= 3%", 2, "5shares",
                     "stop_loss(targets, 2%)")
        assert meaning(ask(option["message"], "", (said,), reply.questions).source) == meaning(want)


# ---- 이름을 말하지 않았거나, 우리에게 없는 것 --------------------------------------------


@pytest.mark.parametrize("symbol, name", [("005930", "삼성전자"), ("000270", "기아")])
def test_without_a_name_the_stock_in_the_chart_is_used_and_told(symbol, name):
    reply = RULES.reply("3% 오르면 10주 사 줘 손절 2%", "", replace(ENV, symbol=symbol))
    assert meaning(reply.source) == meaning(buys(name, "10shares", f"{name}.{UP} >= 3%", f"stop_loss({name}, 2%)"))
    assert "종목을 말하지 않아서 차트에 열려 있는 종목으로 적었어요." in reply.text
    assert "종목을 말하지 않아서" not in ask("삼성전자 3% 오르면 10주 사 줘 손절 2%").text


@pytest.mark.parametrize("start, said, why", [
    ("", "나스닥이 1% 오르면 삼성전자 10주 사 줘 손절 2%", "국내 주식 시세만 모으고 있어서"),
    ("", "비트코인이 3% 떨어지면 알려 줘", "국내 주식 시세만 모으고 있어서"),
    (MINE, "미국 증시가 떨어지면 사지 마", "국내 주식 시세만 모으고 있어서"),
    ("", "외국인이 순매수하면 삼성전자 10주 사 줘 손절 2%", "투자자별 매매 동향은 모으지 않아서"),
    ("", "기관이 많이 사면 알려 줘", "투자자별 매매 동향은 모으지 않아서"),
    (MINE, "외국인이 팔면 사지 마", "투자자별 매매 동향은 모으지 않아서"),
    ("", "애플이 3% 오르면 10주 사 줘 손절 2%", "애플"),
    ("", "이더리움 3% 오르면 알려 줘", "이더리움"),
])
def test_what_is_not_collected_is_refused_and_not_replaced(start, said, why):
    reply = ask(said, start)
    assert reply.source is None and any(why in left for left in reply.unsupported), reply.unsupported


# ---- 이름 찾기 -----------------------------------------------------------------------


def test_every_usual_short_name_leads_to_a_stock_that_exists():
    assert not set(ALIASES.values()) - STOCKS.by_name.keys()
    found = {short: NAMES.at(f"{short}가 오르면", 0) for short in ALIASES}
    assert {short: hit and NAMES.name(hit.key) for short, hit in found.items()} == ALIASES
    assert meaning(ask("하닉이 3% 오르면 삼전 10주 사고 현차가 1% 오르면 엔솔 2주 사 줘").source) == meaning(ask(
        "SK하이닉스가 3% 오르면 삼성전자 10주 사고 현대차가 1% 오르면 LG에너지솔루션 2주 사 줘").source)


@pytest.mark.parametrize("said, name", [
    # 띄어쓰기, 대소문자, 한글로 적은 알파벳, 종목코드
    ("sk 하이닉스가", "SK하이닉스"), ("에스케이 텔레콤이", "SK텔레콤"), ("엘지이노텍이", "LG이노텍"), ("naver가", "NAVER"), ("000660이", "SK하이닉스"),
    # 더 긴 이름이 있으면 그 회사다. 짧은 이름으로 끊으면 다른 회사가 된다
    ("한미약품이", "한미약품"), ("한미가", "한미반도체"), ("카카오페이가", "카카오페이"), ("현대차증권이", "현대차증권"), ("셀트리온제약이", "셀트리온제약"),
    ("삼성전자우가", "삼성전자우"), ("SK텔레콤이", "SK텔레콤"), ("KT&G가", "KT&G"), ("모비스가", "현대모비스"),
    # 회사 이름과 같지만 다른 뜻으로 쓰는 말과, 이름의 앞부분만 같은 말
    ("대상이", None), ("태양이", None), ("SKCNC가", None), ("기아나는", None), ("123456이", None),
])
def test_a_name_is_found_as_people_write_it(said, name):
    found = NAMES.at(said, 0)
    assert (found and NAMES.name(found.key)) == name


def test_similar_names_begin_alike_first_and_then_go_by_size():
    """잘못 적은 이름의 보기. 누르면 그 종목을 사고팔므로, 닮지 않은 이름까지 늘어놓지 않는다."""
    listed = [("가나다전자", 5, "0"), ("가나다화학", 9, "0"), ("가나다건설", 7, "0"), ("가나다물산", 1, "0"),
              ("가나다우", 99, "5"), ("사아가나다", 99, "0"), ("마바사", 99, "0")]  # (이름, 시가총액, 코드의 끝자리). 5는 우선주다
    stocks = [Stock(f"0000{at}{last}", name, "KOSPI", "ST", cap, 1_000, 1_000, False, False)
              for at, (name, cap, last) in enumerate(listed)]
    names = Names(Universe(stocks, date(2026, 12, 23)), BOOK)
    assert names.similar("가나다") == ["가나다화학", "가나다건설", "가나다전자"]
    assert names.similar("가나다물신") == ["가나다물산"]
    assert names.similar("마바") == ["마바사"] and names.similar("바사") == [] and names.similar("가") == []
