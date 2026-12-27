"""종목 질문: 저장된 사실만 말하고, 예측하지 않고, 원인이라고 하지 않는지. AI 의 입구(service)와 API 의 두 경로도 함께 본다."""
from __future__ import annotations

import re
import time as clock
from datetime import date, time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_ai_rules import ENV, STOCKS

from app.ai.ask_words import VENUES
from app.ai.service import AiService, changed_lines
from app.api import ai as api
from app.graph.relations import RelationBook, Supply, ThemeDef, ThemeMember
from app.graph.service import TOO_LATE
from app.market import rules
from app.market.store import Has
from app.strategies import declared_name

HYNIX, HANMI, SAMSUNG, KAKAO, LONELY = "000660", "042700", "005930", "035720", "005380"
TODAY, BEFORE = date(2026, 12, 22), date(2026, 12, 21)
NEWS_TITLE, NEWS_LINK = "SK하이닉스 신제품 공개에 시장 들썩", "https://n.example/1"
DART = "https://dart.example/"


def supply(supplier: str, customer: str, item: str, verified: bool = True) -> Supply:
    return Supply(supplier, customer, item, "공급계약 공시", DART + supplier, date(2024, 3, 5), TODAY, verified)


def member(symbol: str, why: str) -> ThemeMember:
    return ThemeMember(symbol, why, "사업보고서", DART + "theme", BEFORE, TODAY, True)


BOOK = RelationBook(
    [supply(HANMI, HYNIX, "TC 본더"), supply(SAMSUNG, KAKAO, "서버 메모리", verified=False)],
    [ThemeDef("HBM", "", (), (member(HYNIX, "HBM을 만들어요"), member(HANMI, "HBM 장비를 만들어요")))])


MOVES = {HYNIX: 2.0, HANMI: 4.0, SAMSUNG: 2.0, KAKAO: -1.0}  # 보이는 날의 등락률
VALUES = {HYNIX: 612_300_000_000, SAMSUNG: 1_052_400_000_000}
# 날짜, 등락률, 시가, 고가, 저가, 종가
DAYS = [(TODAY, 2.0, 501_000, 512_000, 499_500, 510_000), (BEFORE, 6.0, 472_000, 503_000, 471_000, 500_000),
        (date(2026, 12, 18), 2.4, 461_000, 473_000, 460_000, 471_500),
        (date(2026, 12, 17), -3.0, 474_000, 475_000, 459_000, 460_500),
        (date(2026, 12, 16), 0.5, 472_000, 476_000, 470_000, 474_500)]
# 보이는 날의 봉: 시각, 시가, 고가, 저가, 종가, 거래량. 10시에 가장 비쌌고 9시에 가장 많이 사고팔았다
BARS = [(time(9, 0), 501_000, 505_000, 499_500, 503_000, 600_000),
        (time(10, 0), 503_000, 512_000, 502_000, 509_000, 300_000),
        (time(15, 20), 509_000, 511_000, 508_000, 510_000, 334_567)]
# 정규장 밖의 1분봉: 시각, 시가, 고가, 저가, 종가, 거래량, 거래대금. 끝난 뒤의 마지막은 _detail 의 off_hours 와 같다
OUTSIDE = [(time(8, 0), 503_000, 506_000, 502_000, 504_000, 10_000, 5_000_000_000),
           (time(8, 49), 504_000, 505_000, 503_500, 504_500, 2_000, 1_000_000_000),
           (time(15, 40), 510_000, 513_000, 509_000, 512_000, 3_000, 1_500_000_000),
           (time(15, 55), 512_000, 512_000, 510_500, 511_000, 1_000, 500_000_000)]
PARTS = ("company", "financials", "dividends")  # 종목 정보 탭의 자료
FILINGS = {HYNIX: [("2026-12-18", "단일판매ㆍ공급계약체결")],
           HANMI: [("2026-12-21", "현금ㆍ현물배당결정"), ("2026-12-11", "단일판매ㆍ공급계약체결"), ("2026-11-30", "단일판매ㆍ공급계약체결")]}


class Market:
    """시세 서비스 대신 쓴다. 현대차는 시세가 없는 종목이고, 종목 정보는 삼성전자의 것만 있다."""

    day = TODAY

    def __init__(self):
        self.pages = SimpleNamespace(
            daily=self._daily, prev_close=self._prev_close, disclosures=self._disclosures, news=self._news, candles=self._candles,
            detail=self._detail, profile=lambda symbol: dict.fromkeys(PARTS, ["있음"] if symbol == SAMSUNG else []))

    def has_data(self, symbol):
        return symbol != LONELY

    def quote(self, symbol, at=None):
        """at 이 있으면 그 시각까지의 시세."""
        price, change = (510_000, MOVES.get(symbol)) if at is None else (505_000, 1.0)
        prices = {"price": price, "prev_close": 500_000, "change_pct": change,
                  "open": 501_000, "high": 512_000, "low": 499_500}
        traded = sum(row[-1] for clock, *row in BARS if at is None or rules.at(TODAY, clock) < at)
        return {"market": "KOSPI", "volume": traded, "value": VALUES.get(symbol, 40_000_000_000), "strength": 103.2,
                "market_cap": 371_280_000_000_000} | (prices if self.has_data(symbol) else dict.fromkeys(prices))

    def volume_ratio(self, symbol, at=None):
        return 2.53

    def index_pct(self, at=None):
        return {"KOSPI": -0.4, "KOSDAQ": None}

    def theme(self, theme):
        known = [(m.symbol, MOVES[m.symbol]) for m in theme.members]
        members = [{"symbol": s, "name": STOCKS.name(s), "change_pct": pct} for s, pct in known]
        members.sort(key=lambda m: -m["change_pct"])
        moves = [m["change_pct"] for m in members]
        average = sum(moves) / len(moves)
        return {"change_pct": average, "up": sum(m > 0 for m in moves), "total": len(moves), "members": members}

    def reasons(self, symbol, at=None):
        """화면의 '왜 움직였나'와 같은 모양. 기사도 섞여 있다."""
        if at is not None:
            return [{"kind": "테마 동반", "source": "theme", "text": "HBM 테마 2종목 중 2종목이 함께 1% 이상 올랐어요", "link": ""}]
        opened, later = rules.at(TODAY, time(9, 0)), rules.at(TODAY, time(14, 29))
        return [{"kind": "회사 이슈", "source": "news", "text": NEWS_TITLE, "link": NEWS_LINK, "t": opened},
                {"kind": "회사 이슈", "source": "disclosure", "text": "공급계약 체결 공시가 나왔어요", "link": DART + "1", "t": later}]

    def _detail(self, symbol):
        return {"value_rank": 3, "off_hours": {"price": 511_000, "change_pct": 2.2, "t": rules.at(TODAY, time(15, 55))}}

    def _candles(self, symbol, tf, count, before, all_hours=False):
        """정규장의 것은 하루치를 다 주고, 정규장 밖의 것은 지금까지 끝난 것만 준다."""
        bars = [(rules.at(TODAY, clock), *row, 0) for clock, *row in BARS]
        outside = [(rules.at(TODAY, clock), *row) for clock, *row in OUTSIDE] if all_hours else []
        ended = [bar for bar in outside if bar[0] + 60 <= rules.now()]
        return {"bars": sorted(bars + ended) if self.has_data(symbol) else []}

    def _prev_close(self, symbol, day):
        """저장된 첫날의 전날 종가까지 안다."""
        closes = [row[-1] for _, *row in DAYS[1:]] + [472_000]
        return dict(zip((day for day, *_ in DAYS), closes)).get(day)

    def _daily(self, symbol):
        """보이는 날의 줄은 지금까지의 값이다."""
        keys, now = ("change_pct", "open", "high", "low", "close"), self.quote(symbol)
        traded, before = {key: now[key] for key in ("volume", "value")}, {"volume": 1_000_000, "value": 480_000_000_000}
        rows = [{"day": day.isoformat()} | dict(zip(keys, row)) | before for day, *row in DAYS]
        return [rows[0] | traded, *rows[1:]]

    def _disclosures(self, symbol):
        return [{"day": day, "title": title, "link": DART + "1"} for day, title in FILINGS.get(symbol, ())]

    def _news(self, symbol):
        rows = [{"t": rules.at(TODAY, rules.REGULAR_OPEN), "title": NEWS_TITLE,
                 "source": "press.example", "link": NEWS_LINK}]
        return rows if symbol == HYNIX else []


class Graph:
    """SK하이닉스가 크게 오른 4번(events) 가운데 3번은 한미반도체가 이어서 올랐다. 반대쪽은 그런 날이 없다.

    left_out 은 장 마감이 가까워서 세지 않은 날 수다.
    """

    def __init__(self, left_out: int = 0, events: int = 4):
        self._left_out = f"{TOO_LATE} 사건 {left_out}번은 세지 않았어요." if left_out else ""
        self._events = events

    def history(self, leader, follower, leader_pct=3.0):
        followed = 3 if (leader, follower) == (HYNIX, HANMI) else 0
        events = self._events if leader == HYNIX else 0
        return {"rule": {"leader_pct": leader_pct, "follow_pct": 1.0, "within_min": 30}, "events": events,
                "followed": followed, "days": 22,
                "left_out": self._left_out,
                "median_delay_s": 400, "rows": [{"market_pct": pct} for pct in (1.0, -0.2, None, 0.3)[:events]]}

    def histories(self, leader, followers, rule=None):
        return [self.history(leader, f, *([rule.leader_pct] if rule else [])) for f in followers]


def fake_services() -> SimpleNamespace:
    settings = SimpleNamespace(anthropic_api_key="", anthropic_model="")
    return SimpleNamespace(settings=settings, universe=STOCKS, book=BOOK, market=Market(), graph=Graph(),
                           strategies=SimpleNamespace(all=lambda: []), compile_env=lambda symbol=None: ENV,
                           store=SimpleNamespace(has=Has()))


AI = AiService(fake_services())


@pytest.fixture(autouse=True)
def after_the_close(monkeypatch):
    """물음에 적힌 "어제"나 "이번 달"은 시계에 달렸다. 보이는 날의 장이 끝난 뒤로 맞춘다."""
    monkeypatch.setattr(rules, "now", lambda: rules.at(TODAY, time(16, 0)))


def told(symbol: str, question: str, ai: AiService = AI) -> dict[str, list[str]]:
    """묶음의 제목 → 줄들."""
    blocks = ai.ask(symbol, question)["blocks"]
    said = {block["title"]: [line["text"] for line in block["lines"]] for block in blocks}
    assert len(said) == len(blocks) <= 4  # 화면은 제목으로 묶음을 구별한다. 묶음이 많으면 물은 것이 묻힌다
    assert re.search(VENUES, question) or not re.search("KRX|NXT", str(said))  # 시세는 두 거래소의 것을 합친 것이다
    return said


# ---- 어느 종목을 물었는지 ------------------------------------------------------------


@pytest.mark.parametrize("question, titles", [
    ("한미반도체 공시 보여줘", ["한미반도체: 최근 공시"]),
    ("한미반도체 관련 공급계약 공시 있어?", ["한미반도체: 물어본 공시"]),
    ("한미반도체 공급계약 언제 했어?", ["한미반도체: 물어본 공시"]),
    ("한미반도체랑 공급계약 했어?", ["지식 그래프에서 찾은 관계"]),  # 사고파는 사이만 물었다
    ("한미반도체 관련주 알려 줘", ["HBM 테마에 든 종목", "한미반도체: 같이 움직인 기록"]),
    ("한미반도체 관련주", ["HBM 테마에 든 종목", "한미반도체: 같이 움직인 기록"]),  # 이름과 찾는 것만 적은 것이다
    ("한미반도체 고객사", ["한미반도체: 지식 그래프에서 찾은 관계"]), ("한미반도체 고객사야?", ["지식 그래프에서 찾은 관계"]),
    ("삼성전자는 왜 올랐어?", ["삼성전자: 확인된 사실", "삼성전자: 제목에 이 종목이 나온 기사"]),
    ("삼성전자 많이 올랐어?", ["삼성전자: 확인된 사실"]),
    ("삼성전자 배당 얼마야?", ["물어본 자료가 없어요", "삼성전자: 확인된 사실"]),
    ("SK하이닉스랑 삼성전자 주가 알려 줘", ["확인된 사실", "삼성전자: 확인된 사실"]),
    ("한미반도체 뉴스 있어?", ["한미반도체: 제목에 이 종목이 나온 기사"]),
    ("한미반도체 사도 돼?", ["예측이나 추천은 하지 않아요", "한미반도체: 확인된 사실"]),
    ("한미반도체가 오르면 왜 같이 올라?", ["지식 그래프에서 찾은 관계", "과거 동반 등락 기록"]),
    ("한미반도체 때문에 올랐어?", ["지식 그래프에서 찾은 관계", "과거 동반 등락 기록"]),
    ("한미반도체도 같이 올랐어?", ["12월 22일 등락률", "지식 그래프에서 찾은 관계", "과거 동반 등락 기록"]),
    ("SK하이닉스 왜 올랐어?", ["확인된 사실", "제목에 이 종목이 나온 기사"]),
    ("왜 삼성전자보다 덜 올랐어?", ["12월 22일 등락률", "확인된 사실", "삼성전자: 확인된 사실", "제목에 이 종목들이 나온 기사"]),
    ("삼전얼마야", ["삼성전자: 확인된 사실"]),  # 줄여 부르는 이름을 띄어 쓰지 않고 적은 것이다
])
def test_a_question_about_another_stock_is_answered_about_that_stock(question, titles):
    assert list(told(HYNIX, question)) == titles


def test_the_facts_of_another_stock_are_its_own():
    assert told(KAKAO, "SK하이닉스 공시 보여 줘") == {"SK하이닉스: 최근 공시": ["12월 18일: 단일판매ㆍ공급계약체결"]}
    assert "삼성전자는 510,000원이에요" in told(HYNIX, "삼성전자는 왜 올랐어?")["삼성전자: 확인된 사실"][0]
    [gap] = told(HYNIX, "삼성전자 배당 얼마야?")["물어본 자료가 없어요"]
    assert "삼성전자의 종목 정보 탭" in gap  # 지금 보는 종목의 탭이 아니다


# ---- 답하는 말 -------------------------------------------------------------------


@pytest.mark.parametrize("piece", ["1", "1,", "1만 ", "공시", "왜", "오늘", "작년 ", "가", "날 본전 ", "거래 제일 ", "현대모비스 ", "정보"])
def test_a_long_question_does_not_hold_the_server(piece):
    """정규식이 도는 동안에는 다른 요청도 기다린다. 물음은 500자까지 받는다. 기계가 바빠도 그대로인 CPU 시간으로 잰다."""
    began = clock.process_time()
    AI.ask(HYNIX, (piece * 500)[:500])
    assert clock.process_time() - began < 1.5


def test_the_note_says_a_record_is_not_a_cause():
    reply = AI.ask(HYNIX, "한미반도체랑 같이 오르는 거야?")
    assert "과거 기록" in reply["note"] and "원인이라는 뜻은 아니에요" in reply["note"] and reply["provider"] == "rules"
    text = " ".join(line["text"] for block in reply["blocks"] for line in block["lines"])
    assert not any(word in text for word in ("때문", "영향", "덕분"))


def test_why_it_moved_is_answered_with_facts_and_links():
    blocks = {b["title"]: b["lines"] for b in AI.ask(HYNIX, "오늘 왜 올랐어?")["blocks"]}
    facts = [line["text"] for line in blocks["확인된 사실"]]
    assert facts == ["12월 22일 SK하이닉스는 510,000원이에요. 전날보다 2.0% 올랐어요.", "거래량은 1,234,567주로, 그 앞 4거래일 평균의 2.5배예요.",
                     "같은 날 코스피 지수는 수집한 종목으로 계산하면 0.4% 내렸어요.", "공급계약 체결 공시가 나왔어요."]
    assert blocks["확인된 사실"][-1]["link"] == DART + "1"
    [news] = blocks["제목에 이 종목이 나온 기사"]
    assert NEWS_TITLE in news["text"] and news["link"] == NEWS_LINK


@pytest.mark.parametrize("question", ["내일 오를까?", "지금 사도 돼?", "추천해 줘", "목표가 얼마야?", "앞으로 전망이 어때?",
                                      "목표 금액은 얼마야?", "10만원 넣으면 얼마 벌어?", "월요일에 상승할 확률은?", "다음 주에 오를까?",
                                      "물렸는데 손절해야 하나", "계속 들고 있어야 해?", "10년 들고 있으면 어때?", "반등할까?", "지금 팔면 손해야?",
                                      "내년에는 어떨까?", "얼마까지 오를까?", "어디까지 갈까?", "과열이야?", "거품이야?", "이 종목 위험해?",
                                      "60만원 언제 가?", "지금 사면 바로 오르나요?", "살말?", "바닥 찍은 거 맞아?", "본전 올까?"])
def test_predictions_are_refused_and_facts_are_offered(question):
    blocks = told(HYNIX, question)
    assert list(blocks) == ["예측이나 추천은 하지 않아요", "확인된 사실"] and len(blocks["예측이나 추천은 하지 않아요"]) == 1


@pytest.mark.parametrize("question", [
    "무슨 회사야?", "이 회사도 올랐어?", "공급사도 올랐어?",  # "회사야"의 "사야"는 사도 되는지 묻는 말이 아니다
    "왜 오르나요?", "한미반도체 오르면 같이 오르나요?", "월요일에 보통 오르나요?", "고점 찍고 얼마나 빠졌어?",
])
def test_what_already_happened_is_not_a_prediction(question):
    assert "예측이나 추천은 하지 않아요" not in told(HYNIX, question)


@pytest.mark.parametrize("symbol, question, title, has", [
    (HYNIX, "공급사 알려 줘", "지식 그래프에서 찾은 관계", "TC 본더"),
    (SAMSUNG, "납품하는 곳 있어?", "지식 그래프에서 찾은 관계", "아직 확인하지 못한 관계예요"),
    (HYNIX, "같이 움직이는 종목 알려 줘", "같이 움직인 기록", "한미반도체: 4번 가운데 3번"),
    (HYNIX, "무슨 테마야?", "들어 있는 테마", "2종목 가운데 2종목이 올랐어요"),
    (HYNIX, "최근 공시", "최근 공시", "12월 18일: 단일판매ㆍ공급계약체결"),
    (KAKAO, "최근 공시", "최근 공시", "저장된 자료에 없어요"),
    (HYNIX, "과거에 비슷했던 날 있어?", "등락률이 비슷했던 날", "12월 18일: 2.4% 올랐어요. 다음 거래일에는 6.0% 올랐어요. 그날 공시"),
    (LONELY, "오늘 어때?", "확인된 사실", "시세는 모으지 않고 있어요"),
    (LONELY, "52주 최고가는?", "확인된 사실", "시세는 모으지 않고 있어요"),
    (LONELY, "같이 움직이는 종목 알려 줘", "같이 움직인 기록", "시세는 모으지 않아서"),
    (HYNIX, "음 그냥", "이렇게 물어봐 주세요", "공급사 알려 줘"),
])
def test_each_kind_of_question(symbol, question, title, has):
    assert has in " ".join(told(symbol, question)[title])


# ---- API ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.include_router(api.router, prefix="/api")
    app.state.svc = SimpleNamespace(universe=STOCKS, ai=AI)
    return TestClient(app)


def test_strategy_route(client):
    body = {"message": "SK하이닉스가 3% 오르면 한미반도체를 10주 사 줘", "source": "", "symbol": HYNIX, "history": []}
    first = client.post("/api/ai/strategy", json=body).json()
    assert set(first) == {"reply", "source", "changed", "questions", "unsupported", "provider", "compile"}
    assert first["provider"] == "rules" and not first["compile"]["ok"]
    assert first["questions"][0]["options"][0].keys() == {"label", "message"}
    more = {"message": "2% 떨어지면 팔아 줘", "source": first["source"], "symbol": HYNIX,
            "history": [{"role": "user", "text": body["message"]}, {"role": "assistant", "text": first["reply"]}]}
    second = client.post("/api/ai/strategy", json=more).json()
    lines = second["source"].splitlines()
    assert second["compile"]["ok"] and [lines[n - 1].strip() for n in second["changed"]] == ["stop_loss(target, 2%)"]


def test_a_second_strategy_from_the_same_words_gets_its_own_name():
    said, saved = "SK하이닉스가 3% 오르면 한미반도체 10주 사고 2% 떨어지면 팔아 줘", []
    svc = fake_services()
    svc.strategies.all = lambda: saved
    ai = AiService(svc)

    def made(message: str = said, source: str = "") -> dict:
        return ai.strategy(message, source)

    first = declared_name(made()["source"])
    saved += [{"name": first}, {"name": f"{first} 2"}, {"name": "다른 전략"}]
    third = made()
    assert first and declared_name(third["source"]) == third["compile"]["name"] == f"{first} 3"
    more = made("익절은 5%로 해 줘", third["source"].replace(f"{first} 3", first))
    assert declared_name(more["source"]) == first  # 이미 지은 이름은 고칠 때마다 바뀌지 않는다


def test_ask_route(client):
    reply = client.post("/api/ai/ask", json={"symbol": HYNIX, "question": "공급사 알려 줘"}).json()
    assert set(reply) == {"blocks", "provider", "note"}
    _, line = reply["blocks"][0]["lines"]
    assert line["link"] == DART + HANMI and line["symbol"] == HANMI


@pytest.mark.parametrize("path, body, status, has", [
    ("strategy", {"message": "  "}, 422, "무엇을 하고 싶은지"),
    ("ask", {"symbol": HYNIX, "question": " "}, 422, "무엇이 궁금한지"),
    ("ask", {"symbol": "999999", "question": "왜 올랐어?"}, 404, "999999 종목이 없어요"),
])
def test_wrong_requests_are_explained(client, path, body, status, has):
    reply = client.post(f"/api/ai/{path}", json=body)
    assert reply.status_code == status and has in reply.json()["detail"]


def test_changed_lines_are_the_new_ones():
    assert changed_lines("a\nb\nc\n", "a\nB\n\nc\nd\n") == [2, 5]
    assert changed_lines("a\nb\n", "a\n") == []
