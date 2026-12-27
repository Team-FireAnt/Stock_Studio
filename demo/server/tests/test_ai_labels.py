"""이름표를 붙이거나 번호를 매겨 적은 규칙을 문장으로 바꾸는지.

메모와 표는 사람마다 다르게 적지만 뜻은 같다. 그래서 손으로 쓴 코드와 견주고, 옮기지 못한 줄은 빠뜨리지 않고 알리는지 본다.
"""
from __future__ import annotations

import random

import pytest
from test_ai_edits import MINE, TWO
from test_ai_rules import ITS_OWN, UP, ask, buys, code, meaning, picks, sells, usual

from app.ai.labels import as_sentences

SENTENCE = "SK하이닉스가 3% 오르고 거래량이 3배 이상이면 한미반도체를 10주 사 줘. 5% 오르거나 2% 떨어지면 팔아 줘"
RULE = buys("한미반도체", "10shares", f"SK하이닉스.{UP} >= 3% and {usual('SK하이닉스', 3)}",
            "take_profit(한미반도체, 5%)", "stop_loss(한미반도체, 2%)")
ROWS = {"종목": "한미반도체", "조건": "SK하이닉스 3% 상승, 거래량 3배 이상", "수량": "10주", "익절": "5%", "손절": "2%"}


def listed(line: str = "{label}: {value}", between: str = "\n", rows=tuple(ROWS.items())) -> str:
    """이름표와 값을 한 줄씩 적은 글. 이름표 앞뒤의 표시와 줄 사이만 다르게 적는다."""
    return between.join(line.format(label=label, value=value, n=n, circled=chr(ord("①") + n - 1))
                        for n, (label, value) in enumerate(rows, 1))


def test_the_sentence_is_the_rule():
    """아래의 목록은 이 문장과 견준다. 문장부터 잘못 읽으면 목록이 함께 틀려도 모른다."""
    assert meaning(ask(SENTENCE).source) == meaning(RULE)


@pytest.mark.parametrize("told", [
    "종목: 한미반도체\n조건: SK하이닉스 3% 상승, 거래량 3배 이상\n매수: 10주\n손절: 2%\n익절: 5%",
    "- 대상 종목 : 한미반도체\n- 매수 조건 : SK하이닉스 3% 이상 상승, 거래량 3배 이상\n- 수량 : 10주\n- 매도 : 5% 오르거나 2% 떨어지면",
    "조건1: SK하이닉스 3% 오름\n조건2: SK하이닉스 거래량 3배 이상\n종목: 한미반도체\n수량: 10주\n손절: 2%\n익절: 5%",
    "1. SK하이닉스가 3% 오르고\n2. 거래량이 3배 이상이면\n3. 한미반도체를 10주 산다\n4. 5% 오르거나 2% 떨어지면 판다",
    "매수: SK하이닉스 3% 상승, 거래량 3배 이상이면 한미반도체 10주, 손절: 2%, 익절: 5%",
    # 제목 아래에 한 줄씩
    "매수 종목\n- 한미반도체\n매수 조건\n- SK하이닉스 3% 상승\n- SK하이닉스 거래량 3배 이상\n매수 수량\n- 10주\n"
    "매도 조건\n- 5% 상승\n- 2% 하락",
    "매수 조건:\n1) SK하이닉스 3% 상승\n2) 거래량 3배 이상\n\n종목:\n한미반도체\n\n수량:\n10주\n\n매도 조건:\n- 수익률 5%\n- 손실률 2%",
    "종목\n- 한미반도체\n\n매수 조건\n- SK하이닉스 3% 상승\n- 거래량 3배 이상\n\n수량\n- 10주\n\n익절\n- 5%\n\n손절\n- 2%",
    "[매수 조건]\nSK하이닉스 3% 상승\n거래량 3배 이상\n[매수 종목]\n한미반도체\n[수량]\n10주\n[익절] 5%\n[손절] 2%",
    # 쌍점을 빠뜨린 줄과 아래로 이어진 줄
    "종목: 한미반도체\n매수 SK하이닉스 3% 상승, 거래량 3배 이상\n수량 10주\n익절 5%\n손절 2%",
    "종목: 한미반도체\n조건: SK하이닉스가 3% 오르고\n거래량이 3배 이상이면\n수량: 10주\n매도: 5% 오르거나\n2% 떨어지면",
    # 이름표 하나에 문장을 통째로
    "[매수] SK하이닉스가 3% 오르고 거래량이 3배 이상이면 한미반도체 10주\n[매도] 5% 오르거나 2% 떨어지면",
    # 이름표 없이 번호만. 조건만 적은 줄들은 할 일을 적은 줄에 이어진다
    "① SK하이닉스 3% 이상 상승\n② SK하이닉스 거래량 3배 이상\n③ 한미반도체 10주 매수\n④ 5% 익절, 2% 손절",
    "1) SK하이닉스 3% 상승\n2) 거래량 3배 이상\n위 조건을 모두 만족하면 한미반도체 10주 매수\n익절 5%, 손절 2%",
    # 파는 때 둘을 한 줄에
    "종목: 한미반도체\n진입: SK하이닉스 3% 상승, 거래량 3배 이상\n수량: 10주\n청산: +5% or -2%",
    "종목: 한미반도체\n조건: SK하이닉스 3% 상승, 거래량 3배 이상\n수량: 10주\n매도: 5% 상승 또는 2% 하락",
    # 손절부터 적은 목록
    "손절: 2%\n익절: 5%\n수량: 10주\n조건: SK하이닉스 3% 상승, 거래량 3배 이상\n종목: 한미반도체",
])
def test_a_list_means_the_same_as_the_sentence(told):
    reply = ask(told)
    assert meaning(reply.source) == meaning(ask(SENTENCE).source) and not reply.unsupported


# 이름표 앞뒤의 표시와 줄 사이
MARKS = [*((line, "\n") for line in (
    "{label}:{value}", "{label} ： {value}", "- {label}: {value}", "* {label} : {value}", "• {label}: {value}",
    "  ▶ {label}: {value}", "{n}. {label}: {value}", "{n}) {label}: {value}", "({n}) {label}: {value}",
    "{circled} {label}: {value}", "[{label}] {value}", "【{label}】 {value}", "<{label}> {value}", "({label}) {value}",
    "| {label} | {value} |", "{label} | {value}",
)), *(("{label}: {value}", between) for between in ("\r\n", "\n\n", " / ", " | ", "; ", ", "))]


@pytest.mark.parametrize("line, between", MARKS)
def test_the_marks_around_a_label_do_not_matter(line, between):
    reply = ask(listed(line, between))
    assert meaning(reply.source) == meaning(RULE) and not reply.unsupported


@pytest.mark.parametrize("header", ["| 항목 | 내용 |\n|---|---|", "| 구분 | 내용 |\n| :--- | ---: |", "| | |\n|---|---|"])
def test_the_header_of_a_table_is_not_a_rule(header):
    reply = ask(f"{header}\n{listed('| {label} | {value} |')}")
    assert meaning(reply.source) == meaning(RULE) and not reply.unsupported


# 이름표마다 사람들이 쓰는 다른 말
LABELS = {
    "종목": "종목명, 매수 종목, 매매 대상, 관심 종목, 살 종목, 매수 대상",
    "조건": "매수 조건, 진입 조건, 매수 신호, 매수 시점, 사는 조건, 진입, 매수, 언제",
    "수량": "매수 수량, 주문 수량, 매수량, 주수, 주문, 매수",
    "익절": "익절가, 익절률, 목표가, 목표 수익률, 수익 실현",
    "손절": "손절가, 손절선, 손절률, 스탑로스, 로스컷",
}


@pytest.mark.parametrize("label, word", [(name, word) for name, words in LABELS.items() for word in words.split(", ")])
def test_a_label_in_other_words(label, word):
    reply = ask(listed().replace(f"{label}:", f"{word}:"))
    assert meaning(reply.source) == meaning(RULE) and not reply.unsupported


def test_a_when_label_can_hold_the_order_too():
    reply = ask("진입: 10시 30분, 삼성전자 10주\n청산: 14:30\n손절: 2%")
    assert meaning(reply.source) == meaning(ask("10시 30분에 삼성전자를 10주 사고 2시 반에 팔아 줘. 손절은 2%").source)
    assert not reply.unsupported


@pytest.mark.parametrize("exits", [
    "익절: +5%\n손절: -2%", "익절: 5% 상승\n손절: 매수가 대비 −2%", "익절/손절: 5%/2%", "익절/손절: +5% / -2%", "손절/익절: -2% / +5%",
    "익절/손절: 5/2%", "매도: +5%\n매도: -2%", "매도: 익절 5% / 손절 2%",
])
def test_the_sign_or_the_word_says_which_way_to_sell(exits):
    """"손절: -2%"의 빼기를 버리거나 두 번 읽으면 오를 때 손절하고, 짝을 거꾸로 읽으면 5% 잃을 때까지 기다린다."""
    reply = ask(listed().replace("익절: 5%\n손절: 2%", exits))
    assert meaning(reply.source) == meaning(RULE) and not reply.unsupported


# ---- 한 줄을 더하면 그것만 더해진다 ----------------------------------------------------

SHORT = "종목: 삼성전자\n조건: 3% 상승\n수량: 10주\n손절: 2%"
ROSE = f"삼성전자.{UP} >= 3%"


def short(*more: str, when: str = ROSE, size: str = "10shares", every: str = "1m") -> str:
    return buys("삼성전자", size, when, "stop_loss(삼성전자, 2%)", *more, every=every)


def during(start: str, end: str) -> str:
    return short(when=f'between_time("{start}", "{end}") and {ROSE}')


AT_THE_END = short(sells("삼성전자", 'between_time("15:10", "15:19")'))


@pytest.mark.parametrize("line, want", [
    ("매매 시간: 09:30 ~ 11:00", during("09:30", "11:00")),
    ("매수 시간: 9:30~11:00", during("09:30", "11:00")),
    ("거래 시간: 9시 30분부터 11시까지", during("09:30", "11:00")),
    ("시간: 10시 이후", during("10:00", "15:20")),
    ("시간대: 오전", during("09:00", "12:00")),
    ("매매 시간: 09:30~10:30, 13:00~14:00",
     short(when=f'(between_time("09:30", "10:30") or between_time("13:00", "14:00")) and {ROSE}')),
    ("보유 시간: 30분", short("max_hold(삼성전자, 30m)")),
    ("최대 보유 시간: 1시간 30분", short("max_hold(삼성전자, 90m)")),
    ("홀딩 기간: 최대 2시간", short("max_hold(삼성전자, 120m)")),
    ("청산: 30분 경과", short("max_hold(삼성전자, 30m)")),
    ("매도 시간: 15:10", AT_THE_END), ("청산: 당일", AT_THE_END), ("매도: 15시 10분", AT_THE_END),
    ("봉: 5분봉", short(every="5m")), ("차트: 5분봉", short(every="5m")),
    ("매도: 55,000원 이상", short(sells("삼성전자", "삼성전자.close >= 55000KRW"))),
    ("알림: 켜기", short(f'alert({ROSE}, "…")')), ("알람: O", short(f'alert({ROSE}, "…")')),
    ("알림: 매수할 때", short(f'alert({ROSE}, "…")')),
    ("알림: 없음", short()), ("알림: 안 함", short()), ("알림: X", short()),
    ("알림: 2% 하락", short(f'alert(삼성전자.{UP} <= -2%, "…")')),
    ("하루 손실 한도: 3만원", short().replace("\non bar", "\nguard daily_loss_limit = 30000KRW\non bar")),
    ("슬리피지: 1%", short(size="10shares, max_slip=1%")),
    # 차트에 그리는 줄의 값은 조건도 수량도 아니다
    ("차트: 20분선 그리기", short('plot(sma(삼성전자.close, 20), name="…", color=orange)')),
    ("차트: 5만원 가로선 그리기", short("hline(50000KRW, color=gray)")),
    ("색칠: 거래량 3배 이상", short(f"highlight({usual('삼성전자', 3)}, color=yellow)")),
])
def test_a_line_adds_what_its_label_says(line, want):
    reply = ask(f"{SHORT}\n{line}")
    assert meaning(reply.source) == meaning(want) and not reply.unsupported


@pytest.mark.parametrize("told, want", [
    ("삼성전자가 3% 오르면 10주 사 줘\n손절: 2%\n보유 시간: 30분", short("max_hold(삼성전자, 30m)")),
    (f"코스피가 오를 때만 사 줘\n{SHORT}", short(when=f"{ROSE} and kospi.{UP} > 0%")),
])
def test_a_sentence_before_a_list_counts_too(told, want):
    reply = ask(told)
    assert meaning(reply.source) == meaning(want) and not reply.unsupported


@pytest.mark.parametrize("line", ["금액: 50만원", "매수 금액: 50만 원", "투자금: 50만원", "주문 금액: 500,000원", "수량: 50만원어치"])
def test_an_amount_of_money_is_not_a_number_of_shares(line):
    reply = ask(SHORT.replace("수량: 10주", line))
    assert meaning(reply.source) == meaning(short(size="500000KRW")) and not reply.unsupported


@pytest.mark.parametrize("told", [
    "1. 하루 거래량 100만 주 이상\n2. 3% 상승\n3. 삼성전자 10주 매수\n4. 손절 2%",
    "매수 조건\n- 하루 거래량 100만 주 이상\n- 3% 상승\n종목\n- 삼성전자\n수량\n- 10주\n손절\n- 2%",
])
def test_a_condition_that_starts_like_a_limit_is_a_condition(told):
    """"하루 손실 한도"는 정하는 값이고 "하루 거래량"은 조건이다. 첫말만 보고 가르면 조건 하나가 빠진 채로 산다."""
    reply = ask(told)
    assert meaning(reply.source) == meaning(short(when=f"삼성전자.day_volume >= 1000000shares and {ROSE}"))
    assert not reply.unsupported


# 줄마다 하는 일이 하나씩 정해져 있다
CONDITIONS = {"SK하이닉스 3% 상승": f"SK하이닉스.{UP} >= 3%", "SK하이닉스 거래량 3배 이상": usual("SK하이닉스", 3),
              "코스피 상승": f"kospi.{UP} > 0%", "한미반도체 RSI 30 이하": "rsi(한미반도체.close, 14) <= 30",
              "한미반도체 양봉": "한미반도체.close > 한미반도체.open"}
EXTRAS = {("익절", "+5%"): "take_profit(한미반도체, 5%)", ("보유 시간", "30분"): "max_hold(한미반도체, 30m)",
          ("청산", "15:10"): sells("한미반도체", 'between_time("15:10", "15:19")'),
          ("알림", "2% 하락"): f'alert(한미반도체.{UP} <= -2%, "…")'}


@pytest.mark.parametrize("seed", range(40))
def test_lines_in_any_order_mean_the_same(seed):
    """메모는 적는 차례도 모양도 정해져 있지 않다. 아무 줄이나 골라 섞어도 적은 것만 빠짐없이 들어가야 한다."""
    rnd = random.Random(seed)
    when, more = rnd.sample(list(CONDITIONS), rnd.randint(1, 3)), rnd.sample(list(EXTRAS), rnd.randint(0, 4))
    apart = [(f"조건{n}", text) for n, text in enumerate(when, 1)]
    rows = [("종목", "한미반도체"), ("수량", "10주"), ("손절", "-2%"), *more, *rnd.choice([apart, [("조건", ", ".join(when))]])]
    rnd.shuffle(rows)
    told = listed(*rnd.choice(MARKS), rows)
    reply = ask(told)
    assert meaning(reply.source) == meaning(buys("한미반도체", "10shares", " and ".join(CONDITIONS[text] for text in when),
                                                 "stop_loss(한미반도체, 2%)", *(EXTRAS[row] for row in more))), told
    assert not reply.unsupported, told


@pytest.mark.parametrize("told, name", [
    (f"전략 이름: 5% 오르면 20주 사기\n{SHORT}", "5% 오르면 20주 사기"),
    (f"{SHORT}\n이름: 1호: 돌파", "1호: 돌파"),
    (f"[손절 1% 단타]\n{SHORT}", "손절 1% 단타"),
])
def test_a_title_is_a_name_and_not_a_rule(told, name):
    """제목에 든 숫자를 규칙으로 읽으면 20주를 사거나 손절이 1%가 된다."""
    reply = ask(told)
    assert f'strategy "{name}"' in reply.source and meaning(reply.source) == meaning(short()) and not reply.unsupported


@pytest.mark.parametrize("told", [
    "조건: 3% 상승하면 알려 줘", "조건: 3% 상승\n동작: 알림", "조건: 3% 상승\n알림만", "조건: 3% 상승\n할 일: 알림만 (매수 X)",
    "조건: 3% 상승\n매수: 안 함\n알림: 켜기",
])
def test_a_list_that_only_tells_never_buys(told):
    """목록은 할 일을 안 적으면 사라는 말로 읽는다. 알리기만 하라고 적었으면 사지 않아야 한다."""
    reply = ask(f"종목: 삼성전자\n{told}")
    assert meaning(reply.source) == meaning(code(f'alert({ROSE}, "…")')) and not reply.unsupported


# ---- 메모를 그대로 붙여 넣은 글 --------------------------------------------------------

CROSS = "sma(현대차.close, 5), sma(현대차.close, 20)"
MEMOS = {
    "이어지는 조건": (
        "1. SK하이닉스 거래량이 평균의 4배 이상\n2. 그로부터 10분 안에 한미반도체가 20분 신고가\n3. 20주 매수\n4. 3% 익절 / 1.5% 손절\n"
        "5. 2시 반 이후엔 매수 금지",
        buys("한미반도체", "20shares", f"within({usual('SK하이닉스', 4)}, 10m) and 한미반도체.close >= highest(한미반도체.high[1], 20) "
             'and not between_time("14:30", "15:20")', "take_profit(한미반도체, 3%)", "stop_loss(한미반도체, 1.5%)")),
    "파는 줄 뒤에 또 한 줄": (
        "1. SK하이닉스 3% 상승\n2. 한미반도체 10주 매수\n3. 익절 5%\n4. 손절 2%\n5. 오후 3시 10분 전량 매도",
        buys("한미반도체", "10shares", f"SK하이닉스.{UP} >= 3%", "take_profit(한미반도체, 5%)", "stop_loss(한미반도체, 2%)",
             sells("한미반도체", 'between_time("15:10", "15:19")'))),
    "두 종목": (
        "- 종목 : 카카오, 네이버\n- 진입 : RSI(14) 30 이하\n- 금액 : 종목당 50만원\n- 청산 : RSI 60 이상 or -3%",
        picks('[stock("카카오"), stock("NAVER")]', "rsi(close, 14) <= 30", 2, "500000KRW", "stop_loss(targets, 3%)",
              "leaving = targets where holding(stock) and rsi(close, 14) >= 60",
              "if count(leaving) > 0 {\nsell(leaving)\n}")),
    "선이 만날 때": (
        "구분 | 내용\n종목 | 현대차\n매수 | 5분선이 20분선 상향돌파\n매도 | 5분선이 20분선 하향돌파\n수량 | 3주\n손절 | 2%",
        buys("현대차", "3shares", f"crosses_above({CROSS})", sells("현대차", f"crosses_below({CROSS})"),
             "stop_loss(현대차, 2%)")),
    "공급사": (
        "[반도체 공급사 따라가기]\n대장주: SK하이닉스 3% 상승\n매수 대상: 하이닉스 납품업체 중 거래량 상위 2개\n매수 금액: 각 30만원\n"
        "익절/손절: +4% / -2%\n보유시간: 최대 1시간",
        code(f"if SK하이닉스.{UP} >= 3% {{\nbuy(top(targets, 2, by=volume), 300000KRW)\n}}\n"
             "take_profit(targets, 4%)\nstop_loss(targets, 2%)\nmax_hold(targets, 60m)",
             top="targets = SK하이닉스.suppliers")),
    "시간부터": (
        "1) 시간 09:10~11:00\n2) 삼성전자 시가 대비 2% 하락\n3) 15주 매수\n4) 매수가 대비 2% 상승시 매도, 1% 하락시 매도\n"
        "5) 오후 3시 10분 전량 청산",
        buys("삼성전자", "15shares", 'between_time("09:10", "11:00") '
             "and (삼성전자.close - 삼성전자.day_open) / 삼성전자.day_open <= -2%", "take_profit(삼성전자, 2%)",
             "stop_loss(삼성전자, 1%)", sells("삼성전자", 'between_time("15:10", "15:19")'))),
    "가격으로": (
        "매수: 셀트리온 18만원 돌파시 100만원\n매도: 19만원 도달 or 17만5천원 이탈",
        buys("셀트리온", "1000000KRW", "crosses_above(셀트리온.close, 180000KRW)", sells("셀트리온", "셀트리온.close >= 190000KRW"),
             sells("셀트리온", "crosses_below(셀트리온.close, 175000KRW)"))),
    "셋 다 맞으면": (
        "① 삼전 20분 이평 위\n② 거래량 직전 20개 평균 2배\n③ rsi 70 미만\n셋 다 맞으면 10주\n손절 -2 익절 +3",
        buys("삼성전자", "10shares", f"삼성전자.close > sma(삼성전자.close, 20) and {usual('삼성전자', 2)} "
             "and rsi(삼성전자.close, 14) < 70", "stop_loss(삼성전자, 2%)", "take_profit(삼성전자, 3%)")),
    "가나다 대신 abc": (
        "진입조건\na. 코스닥 플러스\nb. 에코프로비엠 당일 고가 돌파\nc. 오전장만\n주문 5주\n손절 3프로 익절 6프로",
        buys("에코프로비엠", "5shares", f'between_time("09:00", "12:00") and kosdaq.{UP} > 0% '
             "and crosses_above(에코프로비엠.close, 에코프로비엠.day_high[1])", "stop_loss(에코프로비엠, 3%)",
             "take_profit(에코프로비엠, 6%)")),
    "알리기만": (
        "관심종목: 삼전 하닉 현차\n조건: 전일 대비 4% 넘게 빠지면\n할 일: 알림만 (매수 X)",
        code(f'alert(삼성전자.{UP} < -4% or SK하이닉스.{UP} < -4% or 현대차.{UP} < -4%, "…")')),
    "그리기만": (
        "차트에 그릴거\n1. 5분선 빨강\n2. 20분선 파랑\n3. 5만원 가로선",
        code('plot(sma(close, 5), name="…", color=red)\nplot(sma(close, 20), name="…", color=blue)\nhline(50000KRW)')),
}


@pytest.mark.parametrize("told, want", MEMOS.values(), ids=MEMOS)
def test_a_memo_becomes_the_expected_rules(told, want):
    reply = ask(told)
    assert reply.source is not None, (reply.text, reply.unsupported)
    assert meaning(reply.source) == meaning(want) and not reply.unsupported


# ---- 있는 전략을 목록으로 고치기 -------------------------------------------------------


@pytest.mark.parametrize("told, said", [
    ("손절: 2%, 익절: 5%", "손절 2%, 익절 5%"),
    ("손절:2%\n수량:20주", "손절 2%, 수량 20주"),
    ("아래처럼 바꿔 줘: 손절 2%, 익절 5%", "손절 2%, 익절 5%"),
    ("매수 조건: 코스닥 1% 상승", "코스닥이 1% 오를 때만 사 줘"),
    ("매매 시간: 10시 ~ 14시", "10시부터 14시까지만 사 줘"),
    ("매도 조건: 14봉 RSI 70 이상", "14봉 RSI가 70 이상이면 팔아 줘"),
    ("아래 조건이 맞으면 알려 줘: 3% 오르고 거래량 3배 이상", "3% 오르고 거래량이 3배 이상이면 알려 줘"),
    ("전략 이름: 눌림목", "전략 이름을 '눌림목'으로 바꿔 줘"),
])
def test_a_list_changes_a_strategy_like_the_sentence(told, said):
    reply, plain = ask(told, MINE), ask(said, MINE)
    assert reply.source == plain.source and reply.source and not reply.unsupported


STOP, TAKE = ("stop_loss(target, 1.5%", "stop_loss(target, 2%"), ("take_profit(target, 3%", "take_profit(target, 4%")
MORE = ("10shares", "20shares")
KEPT = "stop_loss(target, 1.5%, if_unfilled=alert)"


@pytest.mark.parametrize("told, pairs", [
    ("| 항목 | 내용 |\n|---|---|\n| 손절 | 2% |\n| 익절 | 4% |\n| 수량 | 20주 |", [STOP, TAKE, MORE]),
    ("[손절] 2%\n[익절] 4%", [STOP, TAKE]),
    ("- 손절: -2%", [STOP]), ("익절/손절: +4% / -2%", [STOP, TAKE]), ("손절: 2% / 익절: 4%", [STOP, TAKE]),
    ("손절 2%로 바꿔 줘\n수량: 20주", [STOP, MORE]),
    ("1) 손절을 2%로 바꿔 줘\n2) 노란색을 초록색으로 바꿔 줘", [STOP, ("color=yellow", "color=green")]),
    ("이렇게 바꿔 줘\n손절: 2%\n익절: 4%", [STOP, TAKE]), ("다음과 같이 수정해 줘:\n1. 손절 2%\n2. 익절 4%", [STOP, TAKE]),
    ("수량: 10주 → 20주", [MORE]), ("손절: 1.5%에서 2%로", [STOP]), ("투자금: 50만원", [("10shares", "500000KRW")]),
    ("보유 시간: 40분", [(KEPT, f"{KEPT}\n    max_hold(target, 40m, if_unfilled=alert)")]),
    ("봉: 5분봉", [("bar_close(1m)", "bar_close(5m)")]), ("하루 손실 한도: 2만원", [("30000KRW", "20000KRW")]),
    ("익절: 삭제", [("    take_profit(target, 3%, if_unfilled=alert)\n", "")]),
    ("매수 조건: SK하이닉스 5% 상승", [(f"leader.{UP} >= 3%", f"leader.{UP} >= 5%")]),
])
def test_a_list_changes_only_what_it_names(told, pairs):
    """목록에 없는 줄은 지우라는 말이 아니다. 주석과 띄어쓰기까지 그대로 둔다."""
    want = MINE
    for before, after in pairs:
        assert before in want
        want = want.replace(before, after)
    reply = ask(told, MINE)
    assert reply.source == want and not reply.unsupported


EDITS = {
    ("손절", "2%"): STOP, ("익절", "4%"): TAKE, ("수량", "20주"): MORE, ("봉", "5분봉"): ("bar_close(1m)", "bar_close(5m)"),
    ("하루 손실 한도", "2만원"): ("30000KRW", "20000KRW"), ("슬리피지", "1%"): ("max_slip=0.5%", "max_slip=1%"),
    ("색", "초록색"): ("color=yellow", "color=green"), ("전략 이름", "눌림목"): ('"하이닉스 따라 사기"', '"눌림목"'),
    ("매매 시간", "10:00 ~ 14:00"): (
        f"kospi.{UP} > 0%", f'kospi.{UP} > 0%\n            and between_time("10:00", "14:00")'),
}


@pytest.mark.parametrize("seed", range(30))
def test_any_lines_change_only_their_own_place(seed):
    rnd = random.Random(seed)
    rows = rnd.sample(list(EDITS), rnd.randint(1, 6))
    want = MINE
    for row in rows:
        want = want.replace(*EDITS[row])
    told = listed(between=rnd.choice(["\n", "\n\n", ", "]), rows=rows)
    reply = ask(told, MINE)
    assert reply.source == want and not reply.unsupported, told


def test_the_questions_of_a_draft_can_be_answered_with_a_list():
    said = "SK하이닉스가 3% 오르면 한미반도체를 10주 사 줘"
    draft = ask(said)
    reply = ask("익절: 5%\n손절: 2%\n슬리피지: 1%\n안 팔리면: 알림", draft.source, (said,), draft.questions)
    assert reply.source == draft.source.replace("10shares)", "10shares, max_slip=1%)").removesuffix("}\n") + (
        "    take_profit(target, 5%, if_unfilled=alert)\n    stop_loss(target, 2%, if_unfilled=alert)\n}\n")
    assert not reply.unsupported and not reply.questions


def test_a_list_about_another_stock_is_asked_and_both_answers_work():
    """단추는 목록을 바꾼 문장을 다시 보낸다. 그 문장에서 줄이 빠지면 눌렀을 때 손절 없는 규칙이 생긴다."""
    told = listed().replace("한미반도체", "테크윙")
    asked = ask(told, MINE)
    assert asked.source is None and [q["id"] for q in asked.questions] == ["rewrite"]
    added, fresh = (ask(option["message"], MINE, (told,), asked.questions) for option in asked.questions[0]["options"])
    assert meaning(fresh.source) == meaning(RULE.replace("한미반도체", "테크윙")) and not fresh.unsupported
    assert [line for line in MINE.splitlines() if line not in added.source.splitlines()] == [] and not added.unsupported
    for line in ("buy(target2, 10shares)", "take_profit(target2, 5%", "stop_loss(target2, 2%"):
        assert line in added.source


# ---- 종목마다 적은 목록 ----------------------------------------------------------------


def test_a_list_by_stock():
    assert ask("기아: 손절 2%\n현대차: 손절 3%", TWO).source == TWO.replace("stop_loss(kia, 1%)", "stop_loss(kia, 2%)").replace(
        "stop_loss(hyundai, 2%)", "stop_loss(hyundai, 3%)")


@pytest.mark.parametrize("told, pairs", [
    ("- 기아: 손절 2%, 익절 4%\n- 현대차: 손절 3%, 익절 5%",
     [("stop_loss(kia, 1%", "stop_loss(kia, 2%"), ("take_profit(kia, 3%", "take_profit(kia, 4%"),
      ("stop_loss(hyundai, 2%", "stop_loss(hyundai, 3%"), ("take_profit(hyundai, 4%", "take_profit(hyundai, 5%")]),
    ("기아 손절: 2%\n현대차 익절: 5%",
     [("stop_loss(kia, 1%", "stop_loss(kia, 2%"), ("take_profit(hyundai, 4%", "take_profit(hyundai, 5%")]),
    ("손절: 기아 2%, 현대차 3%",
     [("stop_loss(kia, 1%", "stop_loss(kia, 2%"), ("stop_loss(hyundai, 2%", "stop_loss(hyundai, 3%")]),
    ("1. 기아: 10주\n2. 현대차: 20주", [("5shares", "10shares"), ("3shares", "20shares")]),
    ("현대차: 손절 3%", [("stop_loss(hyundai, 2%", "stop_loss(hyundai, 3%")]),
])
def test_a_line_about_a_stock_leaves_the_other_alone(told, pairs):
    want = TWO
    for before, after in pairs:
        assert before in want
        want = want.replace(before, after)
    reply = ask(told, TWO)
    assert reply.source == want and not reply.unsupported


@pytest.mark.parametrize("told", [
    "- 기아: 1% 오르면 5주, 손절 1%\n- 현대차: 1% 오르면 3주, 손절 2%",
    "1. 기아: 1% 상승 시 5주 매수, 손절 1%\n2. 현대차: 1% 상승 시 3주 매수, 손절 2%",
])
def test_a_new_rule_for_every_stock_keeps_its_own_numbers(told):
    reply = ask(told)
    assert meaning(reply.source) == meaning(ITS_OWN) and not reply.unsupported


# ---- 옮기지 못한 줄은 알린다 -----------------------------------------------------------


@pytest.mark.parametrize("line, told", [
    ("비고: 연습용", "비고 연습용"), ("레버리지: 2배", "레버리지 2배"), ("작성자: 홍길동", "홍길동"), ("주문 방식: 시장가", "시장가"),
    ("비중: 10%", "가진 돈의 비율로는 살 수 없어요"), ("손절가: 47,000원", "손절은 '2%'처럼 말해 주세요"),
    ("매도: 외국인 순매도", "외국인 순매도"), ("청산: 고점 대비 3% 하락", "고점 대비 3% 하락"),
])
@pytest.mark.parametrize("form", ["{0}\n{1}", "{1}\n{0}"], ids=["뒤에", "앞에"])
def test_a_line_that_is_not_known_is_told_and_the_rest_is_written(form, line, told):
    reply = ask(form.format(SHORT, line))
    assert meaning(reply.source) == meaning(short())
    assert len(reply.unsupported) == 1 and told in reply.unsupported[0], reply.unsupported
    assert "켜기 전에 이 부분을 먼저 확인해 주세요" in reply.text


@pytest.mark.parametrize("old, new", [("3% 상승", "외국인 순매수"), ("삼성전자", "엔비디아")])
def test_a_list_without_its_condition_or_stock_buys_nothing(old, new):
    """모르는 줄만 빼고 쓰면 아무 때나 사거나 차트에 열린 종목을 산다."""
    reply = ask(SHORT.replace(old, new))
    assert reply.source is None and any(new in left for left in reply.unsupported)


WIDE = {
    "비고 칸": (
        "| 항목 | 내용 | 비고 |\n|---|---|---|\n| 종목 | 삼성전자 | 대형주 |\n| 조건 | 3% 상승 | 전일 대비 |\n| 수량 | 10주 | |\n"
        "| 손절 | 2% | 꼭 지키기 |", short(), ["삼성전자", "대형주", "3% 상승", "10주", "2%", "지키기"]),
    "두 짝씩": ("| 종목 | 삼성전자 | 수량 | 10주 |\n|---|---|---|---|\n| 조건 | 3% 상승 | 손절 | 2% |", short(),
              ["삼성전자", "10주", "3% 상승", "2%"]),
    "종목마다 한 줄": (
        "종목\t매수가\t수량\t손절\t익절\n삼성전자\t48,000원 이하\t10주\t2%\t3%\n카카오\t41,000원 이하\t20주\t3%\t5%",
        code("if 삼성전자.close <= 48000KRW and not holding(삼성전자) {\nbuy(삼성전자, 10shares)\n}\n"
             "if 카카오.close <= 41000KRW and not holding(카카오) {\nbuy(카카오, 20shares)\n}\nstop_loss(삼성전자, 2%)\n"
             "take_profit(삼성전자, 3%)\nstop_loss(카카오, 3%)\ntake_profit(카카오, 5%)"),
        ["삼성전자", "48,000원", "10주", "2%", "3%", "카카오", "41,000원", "20주", "5%"]),
}


@pytest.mark.parametrize("told, want, cells", WIDE.values(), ids=WIDE)
def test_no_cell_of_a_wide_table_is_lost_quietly(told, want, cells):
    """셋째 칸이 있는 표는 옮기거나, 옮기지 못한 칸을 모두 알린다. 반만 옮기면 손절이 빠진 줄도 모르고 켠다."""
    reply = ask(told)
    if reply.source is None:
        assert [cell for cell in cells if cell not in " ".join(reply.unsupported)] == []
    else:
        assert meaning(reply.source) == meaning(want)


# ---- 목록이 아닌 글 --------------------------------------------------------------------


@pytest.mark.parametrize("told", [
    "요즘 삼성전자가 많이 움직이잖아요. 삼성전자가 3% 오르면 10주 사 줘. 손절 2%",
    "삼성전자로 할게. 3% 오르면 10주 사 줘. 손절 2%", "삼성전자가 3% 오를떄 10주 사 줘. 손절은 2%루",
])
def test_talk_and_typos_around_a_rule_do_not_matter(told):
    """규칙이 아닌 말까지 못 옮겼다고 알리면, 정말로 빠진 말이 있을 때 눈에 띄지 않는다."""
    reply = ask(told)
    assert meaning(reply.source) == meaning(short()) and not reply.unsupported


@pytest.mark.parametrize("plain", [
    "9:10부터 10:30까지만 사 줘", "SK하이닉스가 3.5% 오르면 10주 사 줘\n손절은 2%로 해 줘", "사 줘",
    "삼성전자가 3% 오르면 10주 사고 14:30에 팔아 줘. 단, 9:30 이후에만", "10:00~11:30에만 사 줘", "매도는 14:50에 해 줘",
    "삼성전자 / SK하이닉스 둘 다 3% 오르면 알려 줘", "20/60 이평이 만나면 알려 줘", "S-Oil이 -3%가 되면 5주 사 줘",
    "3% 오르면 → 10주 매수 → 2% 손절", "삼성전자가 3% 오르면 '손절: 2%'라고 알려 줘", "이름을 '매수: 돌파'로 바꿔 줘",
    "(급해요) 손절 2%로 바꿔 줘", "사면 안 돼, 지금은", "가격이 5만 원을 넘으면 알려 줘",
])
def test_an_ordinary_sentence_is_left_alone(plain):
    assert as_sentences(plain) == plain
