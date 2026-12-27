"""정규장이 열리기 전과 끝난 뒤를 묻는 말, 그때 하는 물음, 하루 가운데 두 때를 견주는 말."""
from __future__ import annotations

from datetime import time

import pytest
import test_ai_ask
from test_ai_ask import after_the_close  # noqa: F401  불러오기만 해도 시계를 장이 끝난 뒤로 맞춘다
from test_ai_ask import HANMI, HYNIX, TODAY, Market, fake_services, told

from app.ai.service import AiService
from app.market import rules
from app.market.store import Has

ASKED, FACTS, NOTE, HOURS = "물어본 값", "확인된 사실", "물음과 다른 점", "장이 열리는 날과 시간"
BEFORE_OPEN = ("12월 22일 정규장이 열리기 전 마지막으로 체결된 가격은 8시 49분의 504,500원으로, 전날 종가보다 4,500원(0.9%) 높아요. "
               "{} 510,000원은 그보다 5,500원(1.1%) 높아요.")
AFTER_CLOSE = ("정규장이 끝난 뒤 마지막으로 체결된 가격은 12월 22일 오후 3시 55분의 511,000원이에요. "
               "정규장 종가 510,000원보다 1,000원(0.2%) 높아요.")
EARLY_PEAKS = "12월 22일 정규장이 열리기 전에 가장 높은 값은 8시의 506,000원, 가장 낮은 값은 8시의 502,000원이에요."


def clock(monkeypatch, *at: int) -> None:
    monkeypatch.setattr(rules, "now", lambda: rules.at(TODAY, time(*at)))


# ---- 정규장 앞뒤의 값을 묻는 말 ------------------------------------------------------


@pytest.mark.parametrize("question", [
    "프리마켓에서 얼마였어?", "프리마켓 때랑 지금이랑 얼마나 차이나?", "프리마켓에서 얼마나 올랐어?", "장 시작 전에는 얼마였어?", "장 열리기 전에 얼마였어?",
    "장전에 얼마였어?", "9시 이전 가격은?", "9시 전에 얼마였어?", "프리장 종가는 얼마였어?", "프리마켓 종가보다 올랐어?", "장전보다 올랐어?",
    "장전부터 지금까지 얼마나 올랐어?", "프리마켓보다 몇 원 올랐어?"])
def test_the_price_before_the_open_is_told_beside_the_price_now(monkeypatch, question):
    assert told(HYNIX, question) == {ASKED: [BEFORE_OPEN.format("종가")]}
    clock(monkeypatch, 11, 0)
    assert told(HYNIX, question) == {ASKED: [BEFORE_OPEN.format("지금 가격")]}


@pytest.mark.parametrize("question, line", [
    ("프리마켓 거래량은?", "12월 22일 거래량은 정규장이 열리기 전에 12,000주예요."), ("장전 거래량 얼마나 됨?", "12월 22일 거래량은 정규장이 열리기 전에 12,000주예요."),
    ("장 시작 전 거래대금은?", "12월 22일 거래대금은 정규장이 열리기 전에 60억 원이에요."), ("정규장 전 거래량은?", "12월 22일 거래량은 정규장이 열리기 전에 12,000주예요."),
    # 정규장과 견주어 달라고 했으면 정규장의 것도 나란히 적는다
    *((said, "12월 22일 거래량은 정규장이 열리기 전에 12,000주, 열려 있는 동안 1,234,567주예요.")
      for said in ("프리마켓이랑 정규장 거래량 비교", "장 시작 전보다 거래량 늘었어?", "프리마켓 거래량이 정규장보다 많아?", "장전이랑 정규장 거래량 비교")),
    ("정규장이랑 시간외 거래대금 비교", "12월 22일 거래대금은 정규장이 열리기 전에 60억 원, 열려 있는 동안 6,123억 원, 끝난 뒤에 20억 원이에요."),
    *((said, "12월 22일 거래량은 정규장이 끝난 뒤에 4,000주예요.") for said in ("장 끝나고 거래량은?", "장 마감 후 거래량은?", "애프터마켓 거래량은?", "장후 거래량은?")),
    ("마감 후 거래대금은?", "12월 22일 거래대금은 정규장이 끝난 뒤에 20억 원이에요."),
    ("시간외 거래량은?", "12월 22일 거래량은 정규장이 열리기 전에 12,000주, 끝난 뒤에 4,000주예요."),
    *((said, EARLY_PEAKS) for said in ("프리마켓 최고가는?", "프리장에서 제일 비쌌을 때가 얼마야?", "장 시작 전 최저가는?")),
    *((said, "12월 22일 정규장이 끝난 뒤에 가장 높은 값은 오후 3시 40분의 513,000원, 가장 낮은 값은 오후 3시 40분의 509,000원이에요.")
      for said in ("시간외 최고가는?", "장 끝나고 제일 비싸게 거래된 가격은?")),
    # 정규장이 끝난 뒤의 가격은 그날의 종가와 견준다
    *((said, AFTER_CLOSE) for said in ("시간외에서 얼마나 움직였어?", "장 끝나고 올랐어?", "오늘 종가 대비 지금 시간외는 어때?", "종가보다 지금 비싸?")),
])
def test_what_happened_outside_the_regular_session(question, line):
    assert told(HYNIX, question) == {ASKED: [line]}


@pytest.mark.parametrize("question", ["장전이랑 장후 거래량", "시간외랑 프리마켓 거래량 알려 줘", "프리마켓이랑 애프터마켓 거래량은?"])
def test_both_ends_of_the_day_are_told(question):
    """둘을 물었는데 하나만 답하면, 다른 하나는 없는 줄 안다."""
    assert told(HYNIX, question) == {ASKED: ["12월 22일 거래량은 정규장이 열리기 전에 12,000주예요.", "12월 22일 거래량은 정규장이 끝난 뒤에 4,000주예요."]}


def test_the_price_now_is_the_last_one_after_the_close():
    """정규장이 끝난 뒤에 "지금"을 물었으면 그 뒤에 체결된 가격도 말한다."""
    assert told(HYNIX, "지금 얼마야?")[FACTS] == ["12월 22일 SK하이닉스는 510,000원이에요. 전날보다 2.0% 올랐어요.", AFTER_CLOSE]
    assert AFTER_CLOSE not in told(HYNIX, "오늘 얼마나 올랐어?")[FACTS]


def test_what_is_after_the_close_is_not_told_before_it(monkeypatch):
    clock(monkeypatch, 11, 0)
    for question in ("장 끝나고 거래량은?", "마감 후 거래대금은?"):
        assert told(HYNIX, question) == {ASKED: ["12월 22일 정규장이 끝난 뒤에 거래된 기록은 아직 없어요."]}
    assert told(HYNIX, "시간외 최고가는?") == {ASKED: [EARLY_PEAKS]}  # 오늘 정규장 밖의 거래는 아직 그것뿐이다
    beside = "12월 22일 거래량은 정규장이 열리기 전에 12,000주, 열린 뒤 지금까지 1,234,567주예요."
    assert told(HYNIX, "프리마켓이랑 정규장 거래량 비교") == {ASKED: [beside]}


# ---- 저장된 첫날의 정규장이 열리기 전 --------------------------------------------------


@pytest.fixture
def early(monkeypatch) -> AiService:
    """8시 30분. 오늘의 것은 정규장이 열리기 전의 체결뿐이고, 화면에 보이는 가격은 전날 종가다."""
    of_market, last = Market.quote, {"price": 504_000, "change_pct": 0.8, "t": rules.at(TODAY, time(8, 0))}
    unopened = {"open": None, "price": 500_000, "change_pct": None, "volume": 0}
    monkeypatch.setattr(Market, "quote", lambda self, *args: {**of_market(self, *args), **unopened})
    monkeypatch.setattr(Market, "volume_ratio", lambda self, *args: None)
    monkeypatch.setattr(Market, "_daily", lambda self, symbol: [])
    monkeypatch.setattr(Market, "_detail", lambda self, symbol: {"value_rank": None, "off_hours": last})
    clock(monkeypatch, 8, 30)
    return AiService(fake_services())


def test_a_purchase_before_the_first_open(early):
    """전날 종가에 산 것은 장이 열리기 전의 가격으로 세고, 더 앞의 날은 모른다고 한다."""
    assert told(HYNIX, "어제 10주 샀으면 지금 얼마야?", early)[ASKED] == [
        "12월 21일 종가로 산 10주는 5,000,000원에서 12월 22일 8시 5,040,000원이 되었어요. 40,000원(0.8%) 늘었어요. 수수료와 세금은 넣지 않았어요."]
    assert told(HYNIX, "그저께 10주 샀으면 지금 얼마야?", early)["물음과 다른 점"] == [
        "저장된 시세는 12월 22일부터라서 그저께는 알 수 없어요. 아래는 12월 22일의 사실이에요."]


def test_help_offers_only_what_can_be_answered_before_the_open(early):
    services = fake_services()
    services.store.has = Has(trades=False, book=False, index=False, news=False, filings=False)
    [helped] = told(HYNIX, "음 그거 있잖아", AiService(services))["이렇게 물어봐 주세요"]
    assert "언제 거래가 제일 많았어?" not in helped and "고가와 저가는" not in helped


def test_spans_among_many_times():
    """이어 말한 둘은 그 사이이고, 그런 때가 여럿이면 하나씩 답한다."""
    assert [line.split(" 거래량은")[0] for line in told(HYNIX, "10시부터 11시, 1시부터 2시 거래량은?")[ASKED]] == [
        "12월 22일 10시부터 11시까지", "12월 22일 오후 1시부터 오후 2시까지"]


def test_the_change_of_the_day_is_not_told_of_the_hours_outside():
    """하루에는 올랐다고 해서, 정규장 밖에서 떨어지지 않았다고 말하지 않는다."""
    for question in ("프리마켓에서 왜 떨어졌어?", "시간외에 왜 떨어졌어?"):
        assert "떨어지지 않고" not in " ".join(told(HYNIX, question).get("물음과 다른 점", []))


def test_a_time_is_not_the_eve():
    assert len(told(HYNIX, "10시보다 몇 원 올랐어?")[ASKED]) == 1


def test_after_the_close_the_auction_is_the_closing_one():
    [line] = told(HYNIX, "동시호가 결과 어떻게 됐어?")[ASKED]
    assert "오후 3시 20분" in line


@pytest.mark.parametrize("question, line", [
    ("오늘 거래량은?", "12월 22일 거래량은 정규장이 열리기 전에 10,000주예요."), ("거래대금 얼마야?", "12월 22일 거래대금은 정규장이 열리기 전에 50억 원이에요."),
    ("프리마켓이랑 정규장 거래량 비교", "12월 22일 거래량은 정규장이 열리기 전에 10,000주예요."),
    *((said, EARLY_PEAKS) for said in ("오늘 고가 얼마야?", "제일 쌀 때가 언제였어?", "프리장에서 제일 비쌌을 때가 얼마야?", "바닥이 언제였어?", "천장이 얼마야?")),
    ("50만원에 10주 샀는데 지금 얼마 벌었어?",
     "12월 22일 8시 504,000원은 500,000원보다 한 주에 4,000원(0.8%) 높아요. 10주면 40,000원이에요. 수수료와 세금은 넣지 않았어요."),
    ("10주 사면 얼마야?", "12월 22일 8시 504,000원으로 세면 10주는 5,040,000원이에요. 수수료와 세금은 넣지 않았어요."),
    ("3% 오르면 얼마야?", "12월 22일 8시 504,000원보다 3% 높은 값은 519,120원이에요."),
])
def test_before_the_first_open_the_early_trades_are_used(early, question, line):
    blocks = told(HYNIX, question, early)
    assert list(blocks) == [ASKED, FACTS] and blocks[ASKED] == [line]


@pytest.mark.parametrize("question", ["어제 거래량은?", "10시까지 거래량은?", "장 끝나고 거래량은?", "정규장 거래량은?", "거래량 제일 많았던 날은?", "거래대금 몇 위야?"])
def test_the_early_trades_do_not_stand_in_for_other_times(early, question):
    assert "10,000주" not in str(told(HYNIX, question, early)) and "50억" not in str(told(HYNIX, question, early))


def test_before_the_first_open_nothing_is_compared_with_days_that_are_not_there(early):
    assert told(HYNIX, "평소보다 거래가 많은 편이야?", early)[NOTE] == ["끝난 거래일의 시세가 아직 저장되어 있지 않아서 평소와 견주지는 못해요."]
    nothing = ["저장된 첫 거래일의 정규장이 아직 열리지 않아서 함께 움직인 기록이 없어요."]
    assert told(HYNIX, "같이 움직이는 종목 알려 줘", early) == {"같이 움직인 기록": nothing}
    assert told(HYNIX, "한미반도체랑 무슨 관계야?", early)["과거 동반 등락 기록"] == nothing


@pytest.mark.usefixtures("early")
def test_in_the_first_minute_it_is_not_said_that_nothing_was_traded(monkeypatch):
    """1분봉만 있으면 9시가 지났어도 첫 봉이 끝나기 전에는 정규장의 시세가 없다. 거래되지 않은 것과는 다르다."""
    clock(monkeypatch, 9, 0, 28)
    services = fake_services()
    services.store.has = Has(trades=False)
    assert told(HYNIX, "지금 얼마야?", AiService(services))[FACTS][0] == (
        "SK하이닉스는 12월 22일 정규장의 시세가 아직 없어요. 첫 1분봉이 끝나는 9시 1분부터 알 수 있어요. 전날 종가는 500,000원이에요.")


# ---- 시가와 종가를 정하는 동시호가 -----------------------------------------------------


@pytest.mark.parametrize("question", ["동시호가 시간이야 지금?", "지금 동시호가야?", "동시호가야?"])
def test_whether_the_auction_is_on(monkeypatch, question):
    for at, says in (((11, 0), "지금은 정규장이 열려 있어요."), ((15, 25), "지금은 종가를 정하는 동시호가 시간이에요."), ((16, 0), "정규장이 끝났어요.")):
        clock(monkeypatch, *at)
        blocks = told(HYNIX, question)
        assert list(blocks) == [HOURS] and says in blocks[HOURS][0]


def test_before_the_closing_auction_its_result_is_the_opening_price(monkeypatch):
    clock(monkeypatch, 11, 0)
    for question in ("동시호가 결과 알려 줘", "시가 동시호가 결과는?"):
        blocks = told(HYNIX, question)
        assert list(blocks) == [FACTS] and blocks[FACTS][-1].startswith("이날 시가는 501,000원")


# ---- 하루 가운데의 때를 견주는 말 ------------------------------------------------------


@pytest.mark.parametrize("question, line", [
    *((said, "12월 22일 시가 501,000원에서 지금 510,000원으로 1.8% 올랐어요.")
      for said in ("아침보다 올랐어?", "아침에 비해 얼마나 올랐어?", "오늘 아침보다 지금 더 비싸?", "아침 대비 몇 프로 올랐어?")),
    *((said, "12월 22일 10시 505,000원에서 지금 510,000원으로 1.0% 올랐어요.") for said in ("아까 10시보다 올랐어?", "10시보다 얼마나 올랐어?")),
    # 전날과 견주어 달라고 했으면 그것도 적는다. 시가보다 내렸어도 전날보다는 올랐을 수 있다
    *((said, "12월 22일 시가 501,000원에서 지금 510,000원으로 1.8% 올랐어요. 지금 가격은 전날 종가보다 10,000원(2.0%) 높아요.")
      for said in ("오전에 전날 대비 얼마나 올랐어?", "오전에 어제보다 올랐어?")),
    ("아침에 어제보다 올랐어?", "12월 22일 시가 501,000원에서 10시 505,000원으로 0.8% 올랐어요. 10시 가격은 전날 종가보다 5,000원(1.0%) 높아요."),
    ("9시 거래량은?", "12월 22일 9시부터 10시까지 거래량은 600,000주예요."),
    ("9시까지 거래량은?", "12월 22일 정규장은 9시에 열려서, 그때까지의 거래량은 없어요."),
])
def test_a_time_beside_now(monkeypatch, question, line):
    clock(monkeypatch, 11, 0)
    assert told(HYNIX, question)[ASKED] == [line]


@pytest.mark.parametrize("question", ["10시보다 거래량 많아?", "첫 한 시간보다 지금 거래량 많아?", "10시 대비 지금 거래량"])
def test_the_volume_until_then_is_told_beside_the_volume_until_now(monkeypatch, question):
    clock(monkeypatch, 11, 0)
    found = told(HYNIX, question)
    assert found[ASKED] == ["12월 22일 9시부터 10시까지 거래량은 600,000주예요."] and "1,234,567주" in str(found[FACTS])


def test_a_time_before_the_open_is_not_taken_for_the_opening_price(monkeypatch):
    clock(monkeypatch, 11, 0)
    for question in ("8시 30분보다 올랐어?", "8시 30분보다 지금 비싸?"):
        found = told(HYNIX, question)
        assert found[NOTE][0].startswith("정규장은 9시부터 오후 3시 30분까지라서 8시 30분에 얼마였는지는 답하지 못해요.") and ASKED not in found
    assert told(HYNIX, "8시부터 지금까지 얼마나 올랐어?") == {
        NOTE: ["정규장이 열린 9시부터 봤어요."], ASKED: ["12월 22일 시가 501,000원에서 지금 510,000원으로 1.8% 올랐어요."]}


def test_three_or_more_times_are_each_answered(monkeypatch):
    opened, ten = "12월 22일 시가는 501,000원이에요. 전날 종가보다 1,000원(0.2%) 높아요.", "12월 22일 10시에는 505,000원이었어요. 전날보다 1.0% 올랐어요."
    noon = "12월 22일 12시에는 505,000원이었어요. 전날보다 1.0% 올랐어요."
    for question in ("9시, 10시, 12시에 각각 얼마였어?", "9시, 10시, 12시 중에 언제가 제일 비쌌어?"):
        assert told(HYNIX, question) == {ASKED: [opened, ten, noon]}
    assert told(HYNIX, "9시부터 10시, 10시부터 12시 얼마나 움직였어?") == {
        ASKED: ["12월 22일 시가 501,000원에서 10시 505,000원으로 0.8% 올랐어요.", "12월 22일 10시 505,000원, 12시 505,000원으로 같아요."]}
    assert told(HYNIX, "8시, 9시, 10시 가격") == {
        NOTE: ["정규장은 9시부터 오후 3시 30분까지라서 8시에 얼마였는지는 답하지 못해요."], ASKED: [opened, ten]}
    clock(monkeypatch, 11, 0)
    assert told(HYNIX, "9시, 10시, 2시 가격") == {NOTE: ["오후 2시는 아직 오지 않았어요."], ASKED: [opened, ten]}
    assert told(HYNIX, "1시, 2시, 3시 가격")[NOTE] == ["오후 1시, 오후 2시, 오후 3시는 아직 오지 않았어요. 아래는 12월 22일 하루의 사실이에요."]


# ---- 그날의 값을 묻는 말 -----------------------------------------------------------


@pytest.mark.parametrize("question, line", [
    *((said, "12월 22일 거래대금을 거래량으로 나눈 평균 가격은 495,963원이에요. 종가 510,000원은 그보다 14,037원(2.8%) 높아요.")
      for said in ("평균 얼마에 거래됐어?", "평균가가 얼마야?", "오늘 평균 체결가는?", "평균 거래 가격은?", "평균 거래가격이 얼마야?", "평균보다 비싸?",
                   "평균보다 몇 원 비싸?")),
    *((said, "12월 22일 고가 512,000원은 저가 499,500원보다 12,500원(2.5%) 높아요.")
      for said in ("오늘 얼마나 출렁였어?", "얼마나 왔다갔다했어?", "오늘 얼마나 오르락내리락했어?", "저가에서 고가까지 얼마나 올랐어?")),
    ("전일 종가랑 시가 차이는?", "12월 22일 시가 501,000원은 전날 종가 500,000원보다 1,000원(0.2%) 높아요."),
    ("몇 시에 바닥 찍었어?", "12월 22일 고가 512,000원은 10시에, 저가 499,500원은 9시에 처음 나왔어요."),
    ("어제보다 몇 원 올랐어?", "12월 22일 510,000원은 전날 종가 500,000원보다 10,000원(2.0%) 높아요."),
    # 어디에서부터인지 말했으면 전날이 아니라 그 값과 견준다
    *((said, "12월 22일 510,000원은 저가 499,500원보다 10,500원(2.1%) 높아요.") for said in ("저가에서 몇 원 올랐어?", "저가에서 지금까지 얼마나 올랐어?")),
    *((said, "12월 22일 510,000원은 고가 512,000원보다 2,000원(0.4%) 낮아요.") for said in ("고가보다 몇 원 떨어졌어?", "고가에서 몇 프로 빠졌어?")),
    ("평균 매입가 50만원이면 얼마 벌었어?", "12월 22일 510,000원은 500,000원보다 한 주에 10,000원(2.0%) 높아요. 수수료와 세금은 넣지 않았어요."),
])
def test_values_of_the_day_in_other_words(question, line):
    assert told(HYNIX, question) == {ASKED: [line]}


@pytest.mark.parametrize("question", ["목표주가 평균 얼마야?", "증권사 목표가 평균 얼마?", "배당금 평균 얼마야?", "한 달 평균 얼마였어?", "올해 평균 가격은?", "하루에 평균 몇 원 움직여?"])
def test_the_average_price_of_the_day_does_not_stand_in_for_other_averages(question):
    assert "거래량으로 나눈" not in str(told(HYNIX, question))


def test_whether_it_has_bottomed_out_is_not_a_fact():
    assert "예측이나 추천은 하지 않아요" in told(HYNIX, "바닥 찍었어?") and "예측이나 추천은 하지 않아요" not in told(HYNIX, "오늘 몇 시에 바닥 찍었어?")


def test_how_far_it_moved_is_told_by_the_high_and_the_low():
    """ "5% 넘게 올랐어?"의 답은 종가가 아니라 고가에 있을 수 있다."""
    high, low = "12월 22일 고가 512,000원은 전날 종가 500,000원보다 12,000원(2.4%) 높아요.", "12월 22일 저가 499,500원은 전날 종가 500,000원보다 500원(0.1%) 낮아요."
    assert told(HYNIX, "오늘 5프로 이상 움직였어?")[ASKED] == [high, low]
    assert told(HYNIX, "오늘 5% 넘게 올랐어?")[ASKED] == [high] and told(HYNIX, "오늘 5% 넘게 떨어졌어?")[ASKED] == [low]


@pytest.mark.parametrize("question", ["개장하자마자 얼마였어?", "개장가 얼마야?", "오픈가격은?", "오픈 때 얼마였어?"])
def test_the_opening_price_in_other_words(question):
    blocks = told(HYNIX, question)
    assert list(blocks) == [FACTS] and blocks[FACTS][-1].startswith("이날 시가는 501,000원")


def test_the_last_trading_day_is_not_a_question_about_the_calendar():
    for question in ("마지막 거래일에 왜 올랐어?", "마지막 거래일에 얼마였어?"):
        assert HOURS not in told(HYNIX, question)
    assert list(told(HYNIX, "올해 마지막 거래일은 언제야?")) == [HOURS]


def test_yesterday_beside_the_price_now_is_not_a_day_that_is_missing(monkeypatch):
    """저장된 첫날이라도 전날 종가는 안다. "어제보다"는 그것과 견준 것이라서 어제를 모른다고 하지 않는다."""
    monkeypatch.setattr(test_ai_ask, "DAYS", test_ai_ask.DAYS[:1])
    for question in ("어제보다 비싸게 거래되고 있어?", "어제보다 올랐어?"):
        assert list(told(HANMI, question, AiService(fake_services()))) == [FACTS]
