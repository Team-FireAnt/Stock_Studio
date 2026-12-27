"""두 회사의 사이, 납품 관계와 테마, 같이 움직인 기록."""
from __future__ import annotations

import pytest
from test_ai_ask import after_the_close  # noqa: F401  불러오기만 해도 시계를 장이 끝난 뒤로 맞춘다
from test_ai_ask import BOOK, HANMI, HYNIX, KAKAO, SAMSUNG, Graph, fake_services, member, supply, told

from app.ai.service import AiService
from app.graph.relations import RelationBook, ThemeDef

# ---- 두 회사의 사이 ----------------------------------------------------------------


@pytest.mark.parametrize("question, pct", [
    ("SK하이닉스 5% 오르면 한미반도체는 어땠어?", "5%"), ("하이닉스가 2.5프로 이상 올랐을 때 한미반도체도 같이 올랐어?", "2.5%"),
    ("한미반도체랑 같이 오르는 거야?", "3%"), ("하이닉스가 50% 오르면 한미반도체는?", "3%"),
])
def test_the_rise_in_the_question_is_the_one_that_is_counted(question, pct):
    ours, theirs = told(HYNIX, question)["과거 동반 등락 기록"]
    touched = f"장중에 한 번이라도 전날보다 {pct} 이상"  # 종가가 아니라 하루 가운데 닿은 날을 센다
    assert f"SK하이닉스가 {touched} 오른 날은 4번" in ours and f"한미반도체가 {touched}" in theirs


def test_two_pairs_put_only_their_records_side_by_side():
    title = "SK하이닉스와 {}: 과거 동반 등락 기록"
    for question in ("한미반도체랑 삼성전자 중에 뭐가 더 하이닉스랑 같이 움직여?", "한미반도체랑 삼성전자 중에 하이닉스를 더 따라가는 건 뭐야?"):
        assert list(told(HYNIX, question)) == [title.format("한미반도체"), title.format("삼성전자")]


def test_two_companies_get_their_relation_and_their_record():
    blocks = told(HYNIX, "한미반도체랑 연관이 있어서 같이 오르는 거야?")
    relation, record = blocks["지식 그래프에서 찾은 관계"], blocks["과거 동반 등락 기록"]
    assert relation == ["한미반도체가 SK하이닉스에 TC 본더를 납품해요. 출처: 공급계약 공시, 2024년 3월 5일.",
                        "두 회사 모두 HBM 테마에 들어 있어요. 한미반도체: HBM 장비를 만들어요."]
    assert record == ["저장된 22일 가운데 SK하이닉스가 장중에 한 번이라도 전날보다 3% 이상 오른 날은 4번이에요. 그 뒤 30분 안에 한미반도체가 1% 더 오른 날은 "
                      "3번이에요. 걸린 시간의 가운데 값은 6분 40초예요. 종가까지 저장된 3번 가운데 2번은 시장도 오른 날이에요.",
                      "저장된 22일 동안 한미반도체가 장중에 한 번이라도 전날보다 3% 이상 오른 날이 없어서 셀 수 없어요."]


@pytest.mark.parametrize("question, leader", [
    ("한미반도체가 오르면 SK하이닉스도 올라?", "한미반도체"), ("SK하이닉스가 오르면 한미반도체도 올라?", "SK하이닉스"),
    ("한미반도체 따라 움직여?", "한미반도체"), ("한미반도체는 SK하이닉스 오를 때 같이 올라?", "SK하이닉스"),
])
def test_the_direction_that_was_asked_for_comes_first(question, leader):
    title, *_ = blocks = told(HYNIX, question)
    assert title == "과거 동반 등락 기록" and f" {leader}가 장중에" in blocks[title][0]


def test_a_stock_named_as_the_reason_is_counted_as_the_one_ahead():
    blocks = told(HYNIX, "한미반도체 때문에 올랐어?")
    assert " 한미반도체가 장중에" in blocks["과거 동반 등락 기록"][0]  # 원인이라고 말하지 않고, 그 차례로 센 기록만 보여 준다


def test_a_question_about_a_shared_theme_or_company_gets_no_record_of_moves():
    assert list(told(HYNIX, "한미반도체랑 같은 업종이야?")) == ["지식 그래프에서 찾은 관계"]
    gap, relation = told(HYNIX, "한미반도체랑 같은 회사야?")
    assert gap == "물어본 자료가 없어요" and relation == "지식 그래프에서 찾은 관계"
    assert list(told(HYNIX, "한미반도체랑 같은 회사에 납품해?")) == ["두 회사 모두와 납품 관계가 있는 회사"]


def test_days_that_could_not_be_watched_are_counted_too():
    svc = fake_services()
    svc.graph = Graph(left_out=1)
    ai = AiService(svc)
    ours, theirs = told(HYNIX, "한미반도체랑 무슨 관계야?", ai)["과거 동반 등락 기록"]
    left_out = "장 마감이 가까워 끝까지 지켜볼 수 없던 사건 1번은 세지 않았어요."
    assert "3% 이상 오르고 끝까지 지켜볼 수 있던 날은 4번이에요. " + left_out in ours
    assert theirs.endswith("3% 이상 오르고 끝까지 지켜볼 수 있던 날이 없어서 셀 수 없어요. " + left_out)
    assert "끝까지 지켜볼 수 없던 날은 세지 않았어요." in told(HYNIX, "같이 움직이는 종목 알려 줘", ai)["같이 움직인 기록"][0]


def test_two_other_stocks_are_answered_about_those_two():
    blocks = told(HYNIX, "삼성전자랑 카카오는 무슨 관계야?")
    assert list(blocks) == ["삼성전자와 카카오: 지식 그래프에서 찾은 관계", "삼성전자와 카카오: 과거 동반 등락 기록"]
    assert "삼성전자가 카카오에 서버 메모리를 납품해요." in blocks["삼성전자와 카카오: 지식 그래프에서 찾은 관계"][0]
    ours = told(HYNIX, "이 회사랑 삼성전자, 카카오는 무슨 관계야?")  # 지금 보는 종목과 저마다의 사이
    assert list(ours) == [f"SK하이닉스와 {other}: {what}" for other in ("삼성전자", "카카오")
                          for what in ("지식 그래프에서 찾은 관계", "과거 동반 등락 기록")]


def test_suppliers_in_common_are_told_with_what_theysupply():
    title, head = "두 회사 모두와 납품 관계가 있는 회사", "SK하이닉스와 삼성전자 모두와 납품 관계가 있는 회사는 저장된 자료에"
    assert told(HYNIX, "삼성전자랑 겹치는 공급사 어디야?") == {title: [f"{head} 없어요."]}
    services = fake_services()
    services.book = RelationBook([supply(HANMI, buyer, "TC 본더") for buyer in (HYNIX, SAMSUNG)], BOOK.themes)
    assert told(HYNIX, "삼성전자랑 겹치는 공급사 어디야?", AiService(services)) == {
        title: [f"{head} 1곳이에요.", "한미반도체: SK하이닉스에 TC 본더, 삼성전자에 TC 본더"]}


# ---- 관계와 테마 -----------------------------------------------------------------


@pytest.mark.parametrize("symbol, question, head", [
    *((HYNIX, said, "SK하이닉스에 납품하는 회사는 저장된 자료에 1곳이에요.")
      for said in ("공급사 알려 줘", "어디에 납품받아?", "어느 회사에서 장비 사와?", "부품 대주는 회사가 어디야?")),
    (HANMI, "한미반도체가 장비 대주는 회사가 어디야?", "한미반도체가 납품하는 회사는 저장된 자료에 1곳이에요."),
    (HYNIX, "엮인 부품주 알려 줘", "SK하이닉스에 납품하는 회사는 저장된 자료에 1곳이에요."),
    (HANMI, "누구한테 팔아?", "한미반도체가 납품하는 회사는 저장된 자료에 1곳이에요."),
    (HANMI, "어디에 납품해?", "한미반도체가 납품하는 회사는 저장된 자료에 1곳이에요."),
    (HANMI, "이 회사 장비 쓰는 데 어디야?", "한미반도체가 납품하는 회사는 저장된 자료에 1곳이에요."),
    (HYNIX, "고객사 알려 줘", "SK하이닉스가 납품하는 회사는 저장된 자료에 없어요. 아래는 SK하이닉스에 납품하는 회사예요."),
])
def test_suppliers_and_customers_are_told_apart(symbol, question, head):
    lines = told(symbol, question)["지식 그래프에서 찾은 관계"]
    assert lines[0] == head and lines[1].startswith("한미반도체가 SK하이닉스에 TC 본더를 납품해요.")


def test_a_company_that_is_left_out_is_not_listed():
    for question, tail in (("SK하이닉스 말고 고객사 또 있어?", " SK하이닉스 말고는 없어요."), ("삼성전자 말고 고객사 또 있어?", "")):
        head, *rest = told(HANMI, question)["지식 그래프에서 찾은 관계"]
        assert head == f"한미반도체가 납품하는 회사는 저장된 자료에 1곳이에요.{tail}" and len(rest) == (0 if tail else 1)


@pytest.mark.parametrize("question, says", [
    ("TC 본더는 누가 대?", "그 가운데 품목에 ‘TC 본더’가 적힌 곳은 1곳이에요."),
    *((said, "그 가운데 품목에 ‘TC본더’가 적힌 곳은 1곳이에요.") for said in ("누가 TC본더 납품해?", "TC본더 누가 만들어?")),
    ("레이저 장비는 어디 거 써?", "그 가운데 품목에 ‘레이저’가 적힌 곳은 없어요."), ("노광 장비는 누가 대?", "그 가운데 품목에 ‘노광’이 적힌 곳은 없어요."),
    ("부품은 누가 대?", "저장된 자료에 1곳이에요."), ("반도체 장비 공급사 알려 줘", "저장된 자료에 1곳이에요."),
])
def test_the_thing_that_is_supplied_is_looked_up(question, says):
    head, supply = told(HYNIX, question)["지식 그래프에서 찾은 관계"]
    assert head.endswith(says) and supply.startswith("한미반도체가 SK하이닉스에 TC 본더를 납품해요.")


@pytest.mark.parametrize("question, first", [
    ("삼성전자에도 납품해?", "한미반도체와 삼성전자를 바로 잇는 납품 관계는 저장된 자료에 없어요."),
    ("SK하이닉스에 뭐 납품해?", "한미반도체가 SK하이닉스에 TC 본더를 납품해요. 출처: 공급계약 공시, 2024년 3월 5일."),
])
def test_only_the_supply_is_told_when_only_that_was_asked(question, first):
    title, *more = blocks = told(HANMI, question)
    assert title == "지식 그래프에서 찾은 관계" and blocks[title][0] == first and not more


@pytest.mark.parametrize("question, says", [
    ("SK하이닉스 비중 몇 프로야?", "납품하는 금액이나 비중은"), ("SK하이닉스 독점이야?", "‘독점’은"), ("SK하이닉스랑 같은 그룹이야?", "계열사와 지분은"),
    ("삼성에도 납품해?", "‘삼성’이라는 종목은 찾지 못했어요."), ("언제부터 납품했어?", "납품을 시작한 날은"),
])
def test_what_the_relation_does_not_tell_is_said_first(question, says):
    gap, relation = told(HANMI, question).values()
    assert gap[0].startswith(says) and any(line.startswith("한미반도체가 SK하이닉스에") for line in relation)


def test_where_it_stands_in_its_theme():
    standing = "HBM 테마: 시세가 있는 2종목 가운데 등락률이 가장 {}. 모두 올랐어요. 평균은 3.0% 올랐어요."
    for question in ("HBM에서 몇 등이야?", "테마에서 꼴찌야?", "혼자 올랐어?"):
        assert told(HYNIX, question) == {"12월 22일 테마 안의 차례": [standing.format("낮아요")]}
        assert told(HANMI, question) == {"12월 22일 테마 안의 차례": [standing.format("높아요")]}
    services = fake_services()
    services.book = RelationBook([], [*BOOK.themes, ThemeDef("서버", "", (), (member(SAMSUNG, "서버 메모리를 만들어요"),))])
    apart, inside = told(HYNIX, "서버 테마에서 몇 등이야?", AiService(services))["12월 22일 테마 안의 차례"]
    assert apart == "SK하이닉스는 저장된 서버 테마에 들어 있지 않아요. 아래는 들어 있는 테마에서 본 거예요."
    assert inside == standing.format("낮아요")
    value = "HBM 테마: 시세가 있는 2종목 가운데 거래대금이 가장 커요. 6,123억 원이에요."
    assert told(HYNIX, "HBM에서 거래대금 몇 위야?") == {"12월 22일 테마 안의 차례": [value]}
    assert list(told(HYNIX, "HBM에서 시총 몇 위야?")) == ["12월 22일 테마 안의 차례"]  # 시장 전체의 순위를 물은 것이 아니다
    assert "테마에 들어 있지 않아서" in told(KAKAO, "혼자 떨어졌어?")["물음과 다른 점"][0]


def test_belonging_to_a_theme_is_answered_with_yes_or_no():
    for said in ("HBM 관련주야?", "HBM주 맞아?"):
        assert told(HYNIX, said) == {"들어 있는 테마": ["SK하이닉스는 HBM 테마에 들어 있어요. HBM을 만들어요."]}
    assert told(KAKAO, "HBM 관련주야?") == {"들어 있는 테마": ["카카오는 저장된 HBM 테마에 들어 있지 않아요."]}
    assert told(KAKAO, "건설주야?") == {"물어본 자료가 없어요": ["‘건설’ 테마는 저장된 자료에 없어요. 저장된 테마는 HBM이에요."]}


def test_members_are_ordered_by_what_was_asked():
    head, first, _ = told(HYNIX, "HBM 중에 거래대금 제일 큰 데는?")["HBM 테마에 든 종목"]
    assert head.endswith("거래대금이 큰 것부터 적었어요.") and first == "SK하이닉스: HBM을 만들어요. 6,123억 원."
    for said in ("HBM 중에 거래대금 1등", "HBM 중에 거래대금 1위 어디야?"):  # 이 종목이 몇 번째인지 물은 것이 아니다
        assert told(HYNIX, said)["HBM 테마에 든 종목"][:2] == [head, first]
    assert list(told(HYNIX, "HBM 중에 1등이야?")) == ["12월 22일 테마 안의 차례"]


def test_who_makes_what_a_theme_is_about_is_answered_with_its_members():
    assert list(told(HYNIX, "HBM 누가 만들어?")) == ["HBM 테마에 든 종목"]


def test_which_stock_leads_is_not_told():
    gap, facts = told(HYNIX, "HBM 대장주가 뭐야?").values()  # 종목을 늘어놓으면 그 차례로 보인다
    assert gap[0].startswith("어느 종목이 대장주나 수혜주인지는") and facts[0].startswith("12월 22일 SK하이닉스는")


def test_members_of_a_theme_stand_beside_the_record():
    members = ["저장된 표에 2종목이 있어요. 12월 22일에는 시세가 있는 2종목이 모두 올랐고, 평균은 3.0% 올랐어요. 많이 오른 것부터 적었어요.",
               "한미반도체: HBM 장비를 만들어요. 4.0% 올랐어요.", "SK하이닉스: HBM을 만들어요. 2.0% 올랐어요."]
    blocks = told(HYNIX, "관련주 알려 줘")
    assert list(blocks) == ["HBM 테마에 든 종목", "같이 움직인 기록"] and blocks["HBM 테마에 든 종목"] == members
    assert told(KAKAO, "HBM 관련주 알려 줘") == {"HBM 테마에 든 종목": members}  # 카카오의 기록은 그 답이 아니다
    assert told(KAKAO, "HBM 테마에서 제일 덜 오른 거 알려 줘")["HBM 테마에 든 종목"] == [
        "저장된 표에 2종목이 있어요. 12월 22일에는 시세가 있는 2종목 가운데 내린 종목은 없고, 평균은 3.0% 올랐어요. 적게 오른 것부터 적었어요.",
        *members[:0:-1]]
    for said in ("HBM 관련 회사", "HB 관련주", "HB주"):  # "반도체 관련주", "반도체주"처럼 이름의 앞부분만 말해도 찾는다
        assert told(KAKAO, f"{said} 알려 줘") == {"HBM 테마에 든 종목": members}
    assert told(KAKAO, "관련주 뭐 있어?")["들어 있는 테마"] == ["카카오는 저장된 테마에 들어 있지 않아요."]
    assert told(HYNIX, "전기차 관련주 알려 줘")["물어본 자료가 없어요"] == ["‘전기차’ 테마는 저장된 자료에 없어요. 저장된 테마는 HBM이에요."]


def test_who_rose_after_a_rise_is_a_question_about_the_record():
    assert list(told(HYNIX, "5% 올랐을 때 같이 오른 관련주")) == ["같이 움직인 기록"]


@pytest.mark.parametrize("events, thin", [(4, True), (5, False)])
def test_a_thin_record_is_called_thin(events, thin):
    svc = fake_services()
    svc.graph = Graph(events=events)
    head, best, *_ = told(HYNIX, "같이 움직이는 종목 알려 줘", AiService(svc))["같이 움직인 기록"]
    assert ("기록이 적어요" in head) is thin and best == f"한미반도체: {events}번 가운데 3번"
