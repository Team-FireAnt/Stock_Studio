"""공시와 기사를 종류와 때로 골라 보여 주는지."""
from __future__ import annotations

import pytest
from test_ai_ask import after_the_close  # noqa: F401  불러오기만 해도 시계를 장이 끝난 뒤로 맞춘다
from test_ai_ask import FILINGS, HANMI, HYNIX, KAKAO, NEWS_TITLE, fake_services, told

from app.ai.service import AiService
from app.market.store import Has


@pytest.mark.parametrize("question, lines", [
    ("공급계약 공시 있어?", ["저장된 공시 가운데 공급계약 공시는 2건이에요.", "12월 11일: 단일판매ㆍ공급계약체결", "11월 30일: 단일판매ㆍ공급계약체결"]),
    ("이번달 공시 몇 개야?", ["저장된 공시 가운데 12월 1일부터 12월 22일까지 나온 공시는 2건이에요.", "12월 21일: 현금ㆍ현물배당결정",
                     "12월 11일: 단일판매ㆍ공급계약체결"]),
    ("최근 1주 공시", ["저장된 공시 가운데 12월 16일부터 12월 22일까지 나온 공시는 1건이에요.", "12월 21일: 현금ㆍ현물배당결정"]),
    ("11월에 나온 공시", ["저장된 공시 가운데 11월 1일부터 11월 30일까지 나온 공시는 1건이에요. 공시는 11월 30일부터 저장되어 있어요.",
                   "11월 30일: 단일판매ㆍ공급계약체결"]),
    ("공시가 몇 건이야?", ["저장된 공시는 3건이에요.", "12월 21일: 현금ㆍ현물배당결정", "12월 11일: 단일판매ㆍ공급계약체결",
                   "11월 30일: 단일판매ㆍ공급계약체결"]),
])
def test_filings_of_a_kind_or_a_month_are_counted(question, lines):
    assert told(HANMI, question) == {"물어본 공시": lines}


def test_only_as_many_as_asked_for_are_shown():
    *lines, more = told(HANMI, "공시 2개만 보여 줘")["최근 공시"]
    assert len(lines) == 2 and more.startswith("저장된 공시 3건 가운데 최근 2건만 적었어요.")


def test_the_kind_of_the_filing_is_used_for_its_time_too():
    assert told(HANMI, "공급계약 공시 몇 시에 나왔어?") == {
        "공시가 나온 때": ["공시가 나온 시각은 저장되어 있지 않아요. 아래는 그날의 공시예요.", "12월 11일 공시: 단일판매ㆍ공급계약체결"]}


def test_a_filing_is_shown_with_the_price_after_it(monkeypatch):
    assert told(HYNIX, "공시 몇 시에 나왔어?")["공시가 나온 때"] == [
        "공시가 나온 시각은 저장되어 있지 않아요. 아래는 그날의 공시예요.", "12월 18일 공시: 단일판매ㆍ공급계약체결"]
    monkeypatch.setitem(FILINGS, HYNIX, [("2026-12-22", "단일판매ㆍ공급계약체결")])
    for question in ("공시 나오고 얼마나 올랐어?", "공시 몇 시에 나왔어?"):
        assert told(HYNIX, question)["공시가 나온 때"] == [
            "12월 22일 공급계약 체결 공시가 나왔어요.", "12월 22일 오후 2시 29분 505,000원에서 종가 510,000원으로 1.0% 올랐어요."]


@pytest.mark.parametrize("question, head", [
    ("유상증자 했어?", "저장된 공시 가운데 유상증자 공시는 없어요. 공시는 11월 30일부터 저장되어 있어요. 아래는 최근 공시예요."),
    ("대표가 지분 샀대?", "저장된 공시 가운데 지분 공시는 없어요. 공시는 11월 30일부터 저장되어 있어요. 아래는 최근 공시예요."),
    ("임상 공시 있어?", "저장된 공시 가운데 제목에 ‘임상’이 있는 공시는 없어요. 공시는 11월 30일부터 저장되어 있어요. 아래는 최근 공시예요."),
    ("오늘 나온 공시 있어?", "저장된 공시 가운데 12월 22일에 나온 공시는 없어요. 아래는 최근 공시예요."),
])
def test_other_filings_are_not_shown_as_the_ones_asked_for(question, head):
    assert told(HANMI, question)["물어본 공시"][0] == head


def test_only_the_word_before_the_filings_is_their_kind():
    blocks = told(HANMI, "실적이랑 공시 알려 줘")
    assert list(blocks) == ["물어본 자료가 없어요", "최근 공시"] and list(told(HANMI, "공시랑 실적 알려 줘")) == list(blocks)


def test_news_of_a_day_is_counted_too():
    [today] = told(HYNIX, "오늘 뉴스 있어?").values()
    assert today[0] == "저장된 기사 가운데 12월 22일에 나온 기사는 1건이에요." and NEWS_TITLE in today[1]
    [before] = told(HYNIX, "어제 뉴스 있어?").values()
    assert before[0] == "저장된 기사 가운데 12월 21일에 나온 기사는 없어요. 아래는 최근 기사예요."
    then = told(HYNIX, "18일에 왜 올랐어? 그날 뉴스 있어?")["제목에 이 종목이 나온 기사"]
    assert then[0] == "저장된 기사 가운데 12월 18일에 나온 기사는 없어요. 아래는 최근 기사예요."


NO_FILINGS, NO_NEWS = "지금 읽는 파일에는 공시가 없어요.", "지금 읽는 파일에는 뉴스가 없어요."


@pytest.mark.parametrize("question, blocks", [
    ("최근 공시", {"최근 공시": [NO_FILINGS]}),
    ("유상증자 공시 있어?", {"물어본 공시": [NO_FILINGS]}),
    ("공시 몇 시에 나왔어?", {"공시가 나온 때": [NO_FILINGS]}),
    ("공시 나온 날 주가가 어땠어?", {"공시가 나온 날": [NO_FILINGS]}),
    ("뉴스 있어?", {"제목에 이 종목이 나온 기사": [NO_NEWS]}),
])
def test_a_file_without_papers_is_not_taken_for_days_without_them(question, blocks):
    svc = fake_services()
    svc.store.has = Has(trades=False, book=False, index=False, news=False, filings=False)
    assert told(KAKAO, question, AiService(svc)) == blocks
    [note] = told(HYNIX, "많이 오른 날들은 왜 올랐어?", AiService(svc))["물음과 다른 점"]
    assert note == "그날들에 무슨 일이 있었는지는 알 수 없어요. 지금 읽는 파일에는 공시와 뉴스가 없어요."


def test_a_tab_without_the_answer_is_not_recommended():
    svc = fake_services()
    asked = ("호가 알려 줘", "큰 체결 있었어?")
    for question in asked:
        assert "차트·주문 탭을 봐 주세요." in told(HANMI, question, AiService(svc))["물어본 자료가 없어요"][0]
    svc.store.has = Has(book=False, trades=False)
    for question in asked:
        assert "탭" not in told(HANMI, question, AiService(svc))["물어본 자료가 없어요"][0]
