"""말로 전략 만들기와 종목에 대해 묻기. Claude API는 부르지 않고 대역만 쓴다."""

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest

from app import config
from app.assistant import Assistant, read_guide
from app.assistant.claude import Claude
from app.assistant.rules import Said, convert
from app.clients.alchemy import AlchemyClient, is_ready
from app.services import Services
from shared import clock
from tests.app.conftest import TRADING_DAY, Person
from tests.app.standins import CHIP, SHIP, FakeClaude, GraphServer, MarketServer, claude_message

EMPTY = "on candle(1m) {\n    \n}\n"
TRADE = """\
// 내 전략 {
guard { stop_loss = 3% }  // 손절 on candle(1m) {

on candle(1m) {
    // 사는 조건
    if close > sma(close[1], 3) { buy(10주) }
}
"""

compiler = AlchemyClient()
needs_compiler = pytest.mark.skipif(not is_ready(compiler), reason="컴파일러가 아직 없다")


def say(source: str, *texts: str) -> Any:
    """사람의 말마다 답을 이어 받고 마지막 답을 돌려준다."""
    talk: list[Said] = []
    for text in texts:
        talk.append(Said(True, text))
        change = convert(talk, source)
        talk.append(Said(False, change.reply))
        source = change.source or source
    return change


# --- 정해 둔 말 ---

UNDERSTOOD = [
    ("거래량이 평소의 3배를 넘은 구간을 노란색으로 칠해 줘", 'marker(volume > sma(volume[1], 20) * 3, "거래량 3배", "노랑", "원")'),
    ("거래량이 평소의 2.5 배를 넘으면 빨간색으로 표시해주세요", 'marker(volume > sma(volume[1], 20) * 2.5, "거래량 2.5배", "빨강", "원")'),
    ("거래량이 60봉 평균의 두 배 이상이면 알려 줘", "signal 거래량_2배 = volume >= sma(volume[1], 60) * 2"),
    ("20봉 최고가를 넘으면 알려 줘", "signal 최고가_20봉_돌파 = close > highest(high[1], 20)"),
    ("60분 최고가를 돌파하면 신호를 보내 줘", "signal 최고가_60봉_돌파 = close > highest(high[1], 60)"),
    ("20봉 최저가를 깨면 차트에 표시해 줘", 'marker(close < lowest(low[1], 20), "20봉 최저가 이탈", "파랑", "아래")'),
    ("1.5% 떨어지면 팔아 줘", "guard { stop_loss = 1.5% }"),
    ("손절은 2퍼센트로 해 줘", "guard { stop_loss = 2% }"),
    ("3% 오르면 팔아 줘", "if position.return_pct >= 3% { sell(position.shares) }"),
    ("산 가격보다 7% 오르면 절반만 팔아 줘", "if position.return_pct >= 7% { sell(position.shares / 2) }"),
    ("20봉 최고가를 넘으면 10주 사고 3% 떨어지면 팔아 줘", "if close > highest(high[1], 20) { buy(10주) }"),
    ("종가가 20봉 평균보다 높으면 알려 줘", "signal 평균_20봉_위 = close > sma(close, 20)"),
    ("종가가 20봉 평균을 넘으면 알려 줘", "signal 평균_20봉_위 = crosses_above(close, sma(close, 20))"),
    ("5봉과 20봉 골든크로스가 나면 표시해 줘", 'marker(crosses_above(sma(close, 5), sma(close, 20)), "5봉 평균이 20봉 평균 위", "빨강", "위")'),
    ("RSI가 30 이하로 떨어지면 알려 줘", "signal RSI_30_아래 = rsi(close, 14)[1] > 30 and rsi(close, 14) <= 30"),
    ("8만 5천원을 넘으면 알려 줘", "signal 가격_85000원_위 = close[1] <= 85000원 and close > 85000원"),
    ("8만원이 되면 알려 줘", "signal 가격_80000원_도달 = (close[1] < 80000원 and high >= 80000원) or (close[1] > 80000원 and low <= 80000원)"),
    ("전일보다 3% 오르면 알려 줘", "signal 전일보다_3퍼센트_상승 = change_from_prev_close_pct[1] < 3% and change_from_prev_close_pct >= 3%"),
    ("20봉 최고가를 넘고 거래량이 평소의 2배를 넘으면 알려 줘", "signal 최고가_20봉_돌파_거래량_2배 = close > highest(high[1], 20) and volume > sma(volume[1], 20) * 2"),
    ("20봉 최고가를 넘거나 거래량이 평소의 2배를 넘으면 알려 줘", "signal 최고가_20봉_돌파_거래량_2배 = close > highest(high[1], 20) or volume > sma(volume[1], 20) * 2"),
    ("20봉 평균선을 초록색으로 그려 줘", 'plot(sma(close, 20), "초록")'),
    ("RSI를 그려 줘", 'panel("RSI") {'),
    ("8만원에 선을 그어 줘", 'hline(80000원, "회색")'),
]  # fmt: skip


@pytest.mark.parametrize(("text", "line"), UNDERSTOOD)
def test_words_become_code(text: str, line: str) -> None:
    change = say(EMPTY, text)
    assert change.source is not None, change.reply
    assert line in change.source
    assert change.reply.endswith("요.")


@needs_compiler
async def test_all_of_that_code_passes_the_real_compiler() -> None:
    for text, _ in UNDERSTOOD:
        for source in (EMPTY, "", TRADE):
            changed = say(source, text).source
            if changed is None:  # 이미 들어 있는 것과 같을 때
                continue
            checked = await compiler.check(changed)
            assert checked["ok"], (text, changed, checked["errors"])


def test_the_rest_of_the_code_stays() -> None:
    assert say(TRADE, "1.5% 떨어지면 팔아 줘").source == TRADE.replace("stop_loss = 3%", "stop_loss = 1.5%")
    added = say(TRADE, "3% 오르면 팔아 줘").source
    assert added == TRADE[:-2] + "    if position.return_pct >= 3% { sell(position.shares) }\n}\n"
    assert say(added, "5% 오르면 팔아 줘").source == added.replace("return_pct >= 3%", "return_pct >= 5%")
    marked = say(TRADE, "20봉 최고가를 넘으면 알려 줘", "20봉 최저가를 깨면 표시해 줘").source
    assert marked.startswith(TRADE[:-2])
    assert marked.count("\n") == TRADE.count("\n") + 2


def test_same_words_twice_change_nothing() -> None:
    once = say(EMPTY, "20봉 최고가를 넘으면 알려 줘").source
    again = say(once, "20봉 최고가를 넘으면 알려 줘")
    assert again.source is None
    assert "이미" in again.reply


def test_a_used_name_gets_a_number() -> None:
    source = "on candle(1m) {\n    거래량_3배 = volume > 100주\n}\n"
    assert "signal 거래량_3배_2 = " in say(source, "거래량이 평소의 3배를 넘으면 알려 줘").source


def test_buying_asks_for_what_is_missing() -> None:
    """수량과 손절은 정해 주지 않고 되묻는다. 다음 말에서 답하면 이어서 만든다."""
    asked = say(EMPTY, "20봉 최고가를 넘으면 10주 사 줘")
    assert asked.source is None
    assert "손절" in asked.reply
    answered = say(EMPTY, "20봉 최고가를 넘으면 10주 사 줘", "3%").source
    assert "guard { stop_loss = 3% }" in answered
    assert "{ buy(10주) }" in answered
    both = say(EMPTY, "20봉 최고가를 넘으면 사 줘", "10주", "2.5% 떨어지면 팔아 줘").source
    assert "guard { stop_loss = 2.5% }" in both
    assert "{ buy(10주) }" in both
    # 손절이 이미 있는 코드에는 묻지 않고 더한다
    assert "if close > highest(high[1], 20) { buy(7주) }" in say(TRADE, "20봉 최고가를 넘으면 7주 사 줘").source


def test_an_unrelated_answer_is_a_new_request() -> None:
    change = say(EMPTY, "20봉 최고가를 넘으면 10주 사 줘", "RSI를 그려 줘")
    assert "panel" in change.source
    assert "buy" not in change.source


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("오늘 손실이 3만 원을 넘으면 그만 사 줘", "거래 헌법"),
        ("오늘 손실이 3만 원을 넘으면 그만 사 줘", "30,000원"),
        ("하루에 100만 원까지만 사 줘", "거래 헌법"),
        ("한 번에 100만원 넘게 사지 마", "거래 헌법"),
        ("100만원어치 사 줘", "몇 주"),
        ("내일 오를까?", "말하지 않아요"),
        ("좋은 종목 추천해 줘", "말하지 않아요"),
        ("3% 오르면 알려 줘", "견줄 것"),
        ("20봉 최고가를 넘지 않으면 알려 줘", "고치지 않았어요"),
        ("3% 떨어져도 팔지 마", "고치지 않았어요"),
        ("고가에서 3% 떨어지면 팔아 줘", "고치지 않았어요"),
        ("오후 2시가 넘으면 다 팔아 줘", "시각"),
        ("장이 끝나기 전에 전부 팔아 줘", "시각"),
        ("기준 종목이 3% 오르면 공급사를 10주 사 줘", "예제"),
        ("공시가 나오면 알려 줘", "공시"),
        ("20일 최고가를 넘으면 알려 줘", "봉 수"),
        ("40% 떨어지면 팔아 줘", "30%"),
        ("20봉 최고가를 넘으면 20000주 사 줘", "10,000주"),
        ("20봉 최고가를 넘으면 분홍색으로 표시해 줘", "그 가운데서"),
        ("알려 줘", "언제"),
        ("안녕", "고치지 않았어요"),
    ],
)
def test_says_plainly_what_it_cannot_do(text: str, said: str) -> None:
    change = say(TRADE, text)
    assert change.source is None
    assert said in change.reply


def test_a_chart_strategy_does_not_get_orders() -> None:
    change = say("chart\n" + EMPTY, "3% 오르면 팔아 줘")
    assert change.source is None
    assert "차트 전략" in change.reply


# --- 대화 주소 ---


async def talk_to(person: Person, *texts: str, source: str = EMPTY, code: str | None = CHIP, expect: int = 200) -> Any:
    messages = [{"role": "user" if place % 2 == 0 else "assistant", "text": text} for place, text in enumerate(texts)]
    return await person.post("/api/strategies/chat", {"messages": messages, "source": source, "code": code}, expect)


async def test_chat_without_a_key_uses_rules(me: Person) -> None:
    answer = await talk_to(me, "20봉 최고가를 넘으면 알려 줘")
    assert answer["mode"] == "rules"
    assert "highest(high[1], 20)" in answer["source"]
    assert set(answer) == {"reply", "source", "mode"}
    answer = await talk_to(me, "안녕")
    assert answer["source"] is None


async def test_rules_do_not_build_on_wrong_code(me: Person) -> None:
    answer = await talk_to(me, "20봉 최고가를 넘으면 알려 줘", source="on candle(1m) {\n    틀린 줄\n}\n")
    assert answer["source"] is None
    assert "1번째 줄" in answer["reply"]


async def test_chat_checks_what_it_gets(me: Person, site: Any) -> None:
    await site.visitor().post("/api/strategies/chat", {"messages": [{"role": "user", "text": "안녕"}]}, 401)
    await me.post("/api/strategies/chat", {"messages": []}, 422)
    await me.post("/api/strategies/chat", {"messages": [{"role": "assistant", "text": "안녕하세요"}]}, 422)
    await talk_to(me, " ", expect=422)
    await talk_to(me, "가" * (config.CHAT_TEXT_MAX + 1), expect=422)
    await talk_to(me, "안녕", source="가" * (config.SOURCE_MAX + 1), expect=422)
    await talk_to(me, "안녕", code="없는 코드", expect=422)


async def test_chat_has_a_limit(me: Person, other: Person, services: Services) -> None:
    for _ in range(30):
        await talk_to(me, "안녕")
    assert (await talk_to(me, "안녕", expect=429))["error"]["code"] == "too_many"
    await talk_to(other, "안녕")


# --- AI ---


@pytest.fixture
async def claude(services: Services) -> Any:
    fake = FakeClaude()
    services.assistant = Assistant(services.alchemy, services.market, services.graph, claude=Claude("test key", http_client=fake.client()))
    yield fake
    await services.assistant.close()


async def test_ai_answers_with_checked_code(me: Person, claude: FakeClaude) -> None:
    claude.answers = [{"reply": "20봉 최고가를 넘으면 신호를 내게 했어요.", "source": "on candle(1m) {\n    signal 새 = close > open\n}\n"}]
    answer = await talk_to(me, "", "", "앞의 말", "앞의 답", "돌파하면 알려 줘", source=TRADE)
    assert answer == {"reply": "20봉 최고가를 넘으면 신호를 내게 했어요.", "source": "on candle(1m) {\n    signal 새 = close > open\n}\n", "mode": "ai"}
    asked = claude.asked[0]
    assert asked["model"] == config.AI_MODEL
    assert [message["role"] for message in asked["messages"]] == ["user", "assistant", "user"]  # 빈 말은 보내지 않는다
    last = asked["messages"][-1]["content"]
    assert TRADE in last
    assert "미리내반도체 (990010)" in last
    assert last.endswith("돌파하면 알려 줘")
    assert asked["system"][0]["cache_control"] == {"type": "ephemeral"}


async def test_ai_gets_no_personal_data(me: Person, claude: FakeClaude) -> None:
    claude.answers = [{"reply": "몇 주를 살까요?", "source": None}, {"answer": "모르겠어요.", "used": []}]
    await talk_to(me, "사 줘")
    await me.post("/api/ask", {"code": CHIP, "question": "어때?"})
    sent = json.dumps(claude.asked, ensure_ascii=False)
    assert me.email not in sent
    assert me.email.split("@")[0] not in sent  # 별명이기도 하다


async def test_the_system_prompt_never_changes(me: Person, other: Person, claude: FakeClaude) -> None:
    """때마다 다르면 API가 기억해 둔 것을 쓰지 못해 값이 몇 배로 든다."""
    claude.answers = [{"reply": "네.", "source": None}, {"reply": "네.", "source": None}]
    await talk_to(me, "하나")
    await talk_to(other, "둘", source=TRADE, code=SHIP)
    assert claude.asked[0]["system"] == claude.asked[1]["system"]


async def test_ai_fixes_what_the_check_found(me: Person, claude: FakeClaude) -> None:
    good = "on candle(1m) {\n    signal 새 = close > open\n}\n"
    claude.answers = [{"reply": "만들었어요.", "source": "틀린 코드"}, {"reply": "만들었어요.", "source": good}]
    assert (await talk_to(me, "만들어 줘"))["source"] == good
    first, second = claude.asked
    assert second["messages"][: len(first["messages"])] == first["messages"]  # 앞의 말은 그대로 두고 뒤에 더한다
    assert second["messages"][-2]["content"][0] == {"type": "thinking", "thinking": "", "signature": "signed"}
    assert "1줄 1칸: 틀렸어요" in second["messages"][-1]["content"]


async def test_ai_code_that_never_passes_is_not_given(me: Person, claude: FakeClaude) -> None:
    claude.answers = [{"reply": "만들었어요.", "source": "틀린 코드"} for _ in range(config.AI_CHAT_TRIES)]
    answer = await talk_to(me, "만들어 줘")
    assert answer["source"] is None
    assert answer["mode"] == "ai"
    assert "그대로" in answer["reply"]
    assert len(claude.asked) == config.AI_CHAT_TRIES


async def test_same_code_is_no_change(me: Person, claude: FakeClaude) -> None:
    claude.answers = [{"reply": "이미 그렇게 돼 있어요.", "source": TRADE.rstrip()}]
    assert (await talk_to(me, "손절 3%", source=TRADE))["source"] is None


async def test_leader_names_become_codes(me: Person, claude: FakeClaude) -> None:
    source = 'leader = "{}"\non candle(1m) {{\n}}\n'
    claude.answers = [{"reply": "했어요.", "source": source.format("한바다조선")}]
    assert (await talk_to(me, "한바다조선이 기준이야"))["source"] == source.format(SHIP)
    # 사람이 말하지 않은 코드는 AI가 지어낸 것일 수 있다
    claude.answers = [{"reply": "했어요.", "source": source.format("990130")}, {"reply": "어느 회사인가요?", "source": None}]
    assert (await talk_to(me, "기준을 정해 줘"))["source"] is None
    assert "말한 적이 없는" in claude.asked[-1]["messages"][-1]["content"]
    claude.answers = [{"reply": "했어요.", "source": source.format("없는회사")}, {"reply": "어느 회사인가요?", "source": None}]
    await talk_to(me, "없는회사로 해 줘")
    assert "찾지 못했다" in claude.asked[-1]["messages"][-1]["content"]
    # 본인이 적은 코드는 그대로 쓴다
    claude.answers = [{"reply": "했어요.", "source": source.format(CHIP) + "// 새 줄\n"}]
    assert CHIP in (await talk_to(me, "줄을 더해 줘", source=source.format(CHIP), code=None))["source"]


@pytest.mark.parametrize("failure", [
    httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "no"}}),
    httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "no"}}),
    httpx2.Response(200, json=claude_message("", stop_reason="refusal")),
    httpx2.Response(200, json=claude_message('{"reply": "잘린', stop_reason="max_tokens")),
    httpx2.Response(200, json=claude_message("JSON이 아니다")),
])  # fmt: skip
async def test_rules_answer_when_the_ai_fails(me: Person, claude: FakeClaude, failure: httpx2.Response) -> None:
    claude.answers = [failure]
    answer = await talk_to(me, "20봉 최고가를 넘으면 알려 줘")
    assert answer["mode"] == "rules"
    assert "highest" in answer["source"]
    claude.answers = [failure]
    assert (await talk_to(me, "뭔가 멋진 것을 만들어 줘", expect=503))["error"]["code"] == "ai_unavailable"


async def test_no_guide_means_no_ai(me: Person, services: Services, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """설명서 없이 쓰게 하면 없는 문법을 지어낸다."""
    assert "stop_loss" in read_guide()
    assert read_guide(tmp_path / "ai-guide.md") == ""
    monkeypatch.setattr("app.assistant.read_guide", lambda: "")
    services.assistant = Assistant(services.alchemy, services.market, services.graph, claude=Claude("test key", http_client=FakeClaude().client()))
    assert (await talk_to(me, "20봉 최고가를 넘으면 알려 줘"))["mode"] == "rules"


# --- 묻기 ---


def bar(hour: int, minute: int, high: int, low: int, volume: int) -> list[Any]:
    """그 분에 끝난 1분봉"""
    return [clock.at(TRADING_DAY, hour, minute), low, high, low, high, volume, volume * high, "regular", 70_000]


@pytest.fixture
def busy_day(market_server: MarketServer, graph_server: GraphServer) -> None:
    market_server.stocks[CHIP].price = 71_000
    market_server.stocks[CHIP].volume = 3_000
    market_server.details[CHIP] = {"prev_volume": 6_000, "themes": [{"id": "T1", "name": "반도체"}], "company": {"sector": "전자 부품", "summary": None}}
    market_server.bars[CHIP] = [bar(9, 1, 70_500, 69_800, 1_000), bar(9, 2, 71_500, 70_000, 500), bar(9, 40, 71_500, 70_100, 1_400), bar(9, 41, 71_000, 70_900, 100)]
    market_server.disclosures = [{"t": clock.at(TRADING_DAY, 9, 1, 30), "title": "공급계약 체결", "link": "https://example.com"}]
    market_server.news = []
    graph_server.now[CHIP] = {
        "nodes": [{"code": CHIP, "name": "미리내반도체"}, {"code": SHIP, "name": "한바다조선"}],
        "edges": [{"from": CHIP, "to": SHIP, "kind": "supplies", "label": "제어 장치", "source": "전자공시", "link": None, "since": "2026-05-22"}],
        "contracts": [{"from": CHIP, "to": SHIP, "content": "제어 장치", "link": None, "since": "2026-05-22"}],
        "co_movement": {"started_on": "2026-01-02", "window_days": 120, "threshold": 0.3, "pairs": [
            {"from": CHIP, "to": SHIP, "score": 0.5, "hit_days": ["2026-05-01", "2026-05-04"], "miss_days": ["2026-05-06"]}]},
    }  # fmt: skip


async def ask(person: Person, question: str, expect: int = 200) -> Any:
    return await person.post("/api/ask", {"code": CHIP, "question": question}, expect)


async def test_high_and_low_with_times(me: Person, busy_day: None) -> None:
    answer = await ask(me, "고가와 저가는 언제 나왔어?")
    assert answer["mode"] == "rules"
    assert answer["facts"] == ["오늘 고가 71,500원은 09:01~09:02 사이에 처음 나왔어요.", "오늘 저가 69,800원은 09:00~09:01 사이에 처음 나왔어요."]


async def test_when_trading_was_busiest(me: Person, busy_day: None) -> None:
    facts = " ".join((await ask(me, "언제 거래가 제일 많았어?"))["facts"])
    assert "09:00~09:30에 거래가 가장 많았어요. 1,500주로 오늘 거래량의 50%예요." in facts
    assert "1분은 09:39~09:40이고 1,400주" in facts
    assert "3,000주이고, 앞 거래일 하루 거래량 6,000주의 50%" in facts


async def test_what_happened_today(me: Person, busy_day: None) -> None:
    answer = await ask(me, "오늘 시세와 함께 있던 일을 알려 줘")
    assert "움직였다는 뜻은 아니에요" in answer["answer"]
    assert "미리내반도체의 지금 가격은 71,000원이고, 앞 거래일의 종가 70,000원에서 1,000원(1.43%) 올랐어요." in answer["facts"]
    assert "09:01에 '공급계약 체결' 공시가 나왔고, 그 1분의 마지막 가격은 71,500원이에요." in answer["facts"]


async def test_how_two_companies_are_related(me: Person, busy_day: None) -> None:
    answer = await ask(me, "한바다조선과 어떤 관계야?")
    assert answer["answer"] == "미리내반도체와 한바다조선의 저장된 관계를 찾았어요."
    assert answer["facts"] == [
        "미리내반도체가 한바다조선에 납품해요(제어 장치). 2026년 5월 22일에 처음 알려졌어요. 출처는 전자공시예요.",
        "미리내반도체와 한바다조선 사이에 '제어 장치' 계약이 살아 있어요. 2026년 5월 22일에 처음 알려졌어요.",
        "최근 120거래일에서 미리내반도체가 3% 이상 오른 3일 가운데 2일은 한바다조선도 시장 평균보다 더 올랐어요.",
    ]


@pytest.mark.parametrize(("question", "expected"), [
    ("같이 움직인 종목 있어?", ["최근 120거래일에서 미리내반도체가 3% 이상 오른 3일"]),
    ("공급사가 어디야?", ["미리내반도체에 납품하는 회사는 저장된 것이 없어요."]),
    ("고객사가 어디야?", ["미리내반도체가 한바다조선에 납품해요(제어 장치)."]),
    ("계약 내용을 알려 줘", ["미리내반도체와 한바다조선 사이에 '제어 장치' 계약"]),
    ("어떤 관계가 있어?", ["미리내반도체가 한바다조선에 납품해요", "미리내반도체에 납품하는 회사는", "최근 120거래일"]),
])  # fmt: skip
async def test_answers_the_relation_that_was_asked(me: Person, busy_day: None, question: str, expected: list[str]) -> None:
    facts = (await ask(me, question))["facts"]
    assert len(facts) == len(expected) and all(fact.startswith(start) for fact, start in zip(facts, expected, strict=True)), facts


async def test_shows_some_of_each_when_there_are_many(me: Person, busy_day: None, graph_server: GraphServer) -> None:
    now = graph_server.now[CHIP]
    now["edges"] = [{**now["edges"][0], "from": SHIP, "to": CHIP, "label": f"부품 {number}"} for number in range(12)] + now["edges"]
    answer = await ask(me, "어떤 관계가 있어?")
    assert len(answer["facts"]) == 8 and "8개만" in answer["answer"]
    assert "미리내반도체가 한바다조선에 납품해요" in answer["facts"][6] and "시장 평균" in answer["facts"][7]


async def test_unknown_relations_are_not_none(me: Person, busy_day: None, graph_server: GraphServer) -> None:
    graph_server.now[CHIP] = {**graph_server.now[CHIP], "edges": None, "contracts": None, "co_movement": None}
    assert (await ask(me, "공급사가 어디야?"))["facts"] == ["미리내반도체의 납품 관계는 아직 몰라요."]
    assert (await ask(me, "계약 내용을 알려 줘"))["facts"] == ["미리내반도체의 계약은 아직 몰라요."]


@pytest.mark.parametrize("question", ["내일 오를까?", "지금 살까?", "추천해 줘", "목표 가격이 얼마야?", "앞으로 전망은 어때?"])
async def test_never_predicts(me: Person, busy_day: None, question: str) -> None:
    answer = await ask(me, question)
    assert answer["answer"].startswith("앞으로의 가격이나 사고팔 때는 말하지 않아요.")
    assert answer["facts"]


async def test_never_says_why(me: Person, busy_day: None) -> None:
    assert "왜 움직였는지는 알 수 없어요" in (await ask(me, "왜 올랐어?"))["answer"]


async def test_says_which_day_it_looked_at(me: Person, busy_day: None, now: Any) -> None:
    now.set(TRADING_DAY, 7)  # 장이 열리기 전에는 앞 거래일을 본다
    answer = await ask(me, "오늘 가격이 얼마야?")
    assert "마지막 거래일" in answer["answer"]
    assert "오늘" not in answer["facts"][0]


async def test_answers_with_what_is_left(me: Person, busy_day: None, market_server: MarketServer, graph_server: GraphServer) -> None:
    graph_server.is_down = True
    assert (await ask(me, "고가는 언제 나왔어?"))["facts"]
    assert "잠시 뒤에" in (await ask(me, "어디에 납품해?"))["answer"]
    graph_server.is_down, market_server.is_down = False, True
    assert (await ask(me, "어디에 납품해?"))["facts"]
    graph_server.is_down = True
    await ask(me, "어디에 납품해?", 503)


async def test_ask_checks_what_it_gets(me: Person, site: Any) -> None:
    await site.visitor().post("/api/ask", {"code": CHIP, "question": "가격"}, 401)
    await ask(me, " ", 422)
    await ask(me, "가" * (config.ASK_TEXT_MAX + 1), 422)
    await me.post("/api/ask", {"code": "990099", "question": "가격"}, 404)


async def test_ai_answer_shows_our_own_facts(me: Person, busy_day: None, claude: FakeClaude) -> None:
    claude.answers = [{"answer": "고가는 71,500원이에요.", "used": [2, 2, 99]}]
    answer = await ask(me, "고가 알려 줘")
    assert answer == {"answer": "고가는 71,500원이에요.", "facts": ["오늘 고가 71,500원은 09:01~09:02 사이에 처음 나왔어요."], "mode": "ai"}


@pytest.mark.parametrize("said", ["고가는 72,000원이에요.", "앞으로 오를 것 같아요.", "공시 때문에 올랐어요.", "지금 매수하세요.", ""])
async def test_ai_answer_that_breaks_the_rules_is_not_shown(me: Person, busy_day: None, claude: FakeClaude, said: str) -> None:
    claude.answers = [{"answer": said, "used": [1]}]
    answer = await ask(me, "고가 알려 줘")
    assert answer["mode"] == "rules"
    assert said == "" or said not in answer["answer"]

