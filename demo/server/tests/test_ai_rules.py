"""말로 한 요청이 맞는 코드가 되는지. 답을 손으로 쓴 코드와 견준다.

컴파일러가 만든 전략 카드와 청산 규칙이 같으면 같은 코드로 본다. 그래서 이름이나 띄어쓰기가 달라도 되지만, 조건이나 숫자가 다르면 안 된다.
"""
from __future__ import annotations

import random
import re
from dataclasses import replace

import pytest

from app.ai.names import Names
from app.ai.rules import Reply, Rules
from app.alchemy import compile
from app.contracts import CompileEnv, Limits
from app.graph.relations import RelationBook
from app.market.universe import load_bundled

STOCKS = load_bundled()
BOOK = RelationBook.load(STOCKS)
ENV = CompileEnv(universe=STOCKS, relations=BOOK, limits=Limits(), symbol="005930", price_of=lambda symbol: 50_000)
NAMES = Names(STOCKS, BOOK, [(alias, theme.name) for theme in BOOK.themes for alias in theme.aliases])
RULES = Rules(NAMES)
UP = "change_from_prev_close_pct"


def ask(message: str, source: str = "", history: tuple[str, ...] = (), asked: list[dict] | tuple = ()) -> Reply:
    return RULES.reply(message, source, ENV, history, asked)


def code(body: str, every: str = "1m", top: str = "") -> str:
    """종목 이름을 그대로 변수로 쓴 본문에, 그 종목을 정하는 줄을 붙인다. top 은 on 블록 앞에 둘 줄이다."""
    words = dict.fromkeys(re.findall(r"[가-힣A-Za-z0-9_]+", re.sub(r'"[^"]*"', "", top + body)))
    head = "\n".join(f'{word} = stock("{word}")' for word in words if word in STOCKS.by_name)
    return f"{head}\n{top}\non bar_close({every}) {{\n{body}\n}}\n"


def rule(name: str, size: str, when: str) -> str:
    return f"if ({when}) and not holding({name}) {{\nbuy({name}, {size})\n}}"


def buys(name: str, size: str, when: str, *more: str, every: str = "1m") -> str:
    return code("\n".join([rule(name, size, when), *more]), every)


def sells(name: str, when: str) -> str:
    return f"if holding({name}) and {when} {{\nsell({name})\n}}"


def picks(group: str, when: str, count: int, size: str, *more: str, by: str = "volume") -> str:
    return code("\n".join([f"picks = targets where {when}", "if count(picks) > 0 {",
                           f"buy(top(picks, {count}, by={by}), {size})", "}", *more]), top=f"targets = {group}")


def usual(name: str, times: int, sign: str = ">=") -> str:
    return f"{name}.volume {sign} sma({name}.volume[1], 20) * {times}"


def band(name: str, side: str) -> str:
    """볼린저밴드의 상단(+)이나 하단(-)."""
    return f"sma({name}.close, 20) {side} stdev({name}.close, 20) * 2"


def meaning(source: str) -> dict:
    """코드가 하는 일. 알림에 적는 말은 견주지 않는다."""
    made = compile(source, ENV)
    errors = {d.code for d in made.diagnostics if d.is_error} - {"E_STOP_LOSS"}
    assert not errors, (errors, source)
    exits = made.program.exits if made.program else []
    return {
        "cards": sorted((c.section,
                         "".join(p if isinstance(p, str) else "…" if p.kind == "text" else p.text for p in c.parts))
                        for c in made.cards),
        "exits": sorted((e.kind, tuple(sorted(e.symbols)), e.value_micro, e.if_unfilled) for e in exits),
        "every": re.search(r"bar_close\((\w+)\)", source)[1],
    }


TWO_LINES = code('plot(sma(close, 20), name="가", color=red)\nplot(sma(close, 60), name="나", color=blue)')
# (한 말, 되어야 하는 코드). 고친 뒤에 쓴 말이 아니라, 변환기를 얼려 두고 정답과 함께 쓴 말이 대부분이다
NEW = [
    ("SK하이닉스가 3% 오르면 한미반도체를 10주 사 줘", buys("한미반도체", "10shares", f"SK하이닉스.{UP} >= 3%")),
    ("POSCO홀딩스가 어제보다 2% 넘게 내리면 3주만 매수해 줘", buys("POSCO홀딩스", "3shares", f"POSCO홀딩스.{UP} < -2%")),
    ("삼성SDI가 4% 이상 상승하고 코스닥 지수도 플러스면 삼십만 원어치 매수",
     buys("삼성SDI", "300000KRW", f"삼성SDI.{UP} >= 4% and kosdaq.{UP} > 0%")),
    ("오후 1시부터 2시 사이에 SK텔레콤이 1% 오르면 7주 사 줘",
     buys("SK텔레콤", "7shares", f'between_time("13:00", "14:00") and SK텔레콤.{UP} >= 1%')),
    ("배터리 테마에서 2% 이상 오른 종목을 5개까지 20만 원어치씩 담아 줘",
     picks('theme("2차전지").members', f"{UP} >= 2%", 5, "200000KRW")),
    ("기아 RSI가 25 밑으로 내려가면 10주 사고, 60 위로 올라오면 전부 팔아 줘",
     buys("기아", "10shares", "crosses_below(rsi(기아.close, 14), 25)",
          sells("기아", "crosses_above(rsi(기아.close, 14), 60)"))),
    ("15분봉으로 볼 때 카카오뱅크가 60봉 이동평균을 상향 돌파하면 20주 매수",
     buys("카카오뱅크", "20shares", "crosses_above(카카오뱅크.close, sma(카카오뱅크.close, 60))", every="15m")),
    ("한국전력이 3만 원 밑으로 내려오면 30주 사고 5프로 먹으면 팔고 3프로 잃으면 팔아 줘",
     buys("한국전력", "30shares", "crosses_below(한국전력.close, 30000KRW)", "take_profit(한국전력, 5%)", "stop_loss(한국전력, 3%)")),
    ("크래프톤이 시가 대비 1.5% 이상 빠지면 2주 사 줘",
     buys("크래프톤", "2shares", "(크래프톤.close - 크래프톤.day_open) / 크래프톤.day_open <= -1.5%")),
    ("SK스퀘어가 10분 동안 2% 이상 빠지면 5주 사고 1시간 뒤에 팔아 줘",
     buys("SK스퀘어", "5shares", "(SK스퀘어.close - SK스퀘어.close[10]) / SK스퀘어.close[10] <= -2%", "max_hold(SK스퀘어, 60m)")),
    ("HMM이 5% 넘게 오르고 RSI가 70 미만일 때 50만 원어치 사고, 4% 오르면 익절 2% 떨어지면 손절",
     buys("HMM", "500000KRW", f"HMM.{UP} > 5% and rsi(HMM.close, 14) < 70",
          "take_profit(HMM, 4%)", "stop_loss(HMM, 2%)")),
    ("안녕하세요. LG이노텍이 전일 종가 대비 3.5% 이상 상승하고 거래량이 최근 20봉 평균의 2배를 넘는 경우에만 5주를 매수해 주세요. "
     "매수 후 4% 상승하면 이익 실현, 2% 하락하면 손절해 주세요.",
     buys("LG이노텍", "5shares", f"LG이노텍.{UP} >= 3.5% and {usual('LG이노텍', 2, '>')}",
          "take_profit(LG이노텍, 4%)", "stop_loss(LG이노텍, 2%)")),
    ("오전 9시 30분부터 11시까지만, 삼성바이오로직스가 VWAP보다 위에 있고 RSI가 60 이하일 때 1주 매수해 주세요.",
     buys("삼성바이오로직스", "1shares", 'between_time("09:30", "11:00") and 삼성바이오로직스.close > 삼성바이오로직스.vwap '
          "and rsi(삼성바이오로직스.close, 14) <= 60")),
    ("카뱅 5퍼 빠지면 10주 ㄱㄱ", buys("카카오뱅크", "10shares", f"카카오뱅크.{UP} <= -5%")),
    ("현차 2프로 오르면사줘 10주", buys("현대차", "10shares", f"현대차.{UP} >= 2%")),
    ("삼전 6만8천원 밑으로 오면 15주", buys("삼성전자", "15shares", "crosses_below(삼성전자.close, 68000KRW)")),
    ("제가 요즘 방산주를 보고 있는데요, 방산 테마에서 2% 넘게 오르면서 거래량도 평소보다 2배 이상 많은 종목을 최대 3개까지 "
     "50만 원어치씩 사고 싶어요. 2.5% 떨어지면 손절하고요.",
     picks('theme("방산").members', f"{UP} > 2% and volume >= sma(volume[1], 20) * 2", 3, "500000KRW",
           "stop_loss(targets, 2.5%)")),
    ("SK하이닉스가 5분 동안 1% 이상 오르면 20분 안에 이수페타시스가 오늘 고가를 넘을 때 70만 원어치 사고, 산 지 1시간이 지나면 정리해 줘",
     buys("이수페타시스", "700000KRW", "within((SK하이닉스.close - SK하이닉스.close[5]) / SK하이닉스.close[5] >= 1%, 20m) "
          "and crosses_above(이수페타시스.close, 이수페타시스.day_high[1])", "max_hold(이수페타시스, 60m)")),
    ("두산에너빌리티 5분봉 기준으로 10이평이 30이평을 위로 뚫으면 8주 사고 반대로 아래로 뚫으면 전량 매도해 줘, 손절은 3%",
     buys("두산에너빌리티", "8shares", "crosses_above(sma(두산에너빌리티.close, 10), sma(두산에너빌리티.close, 30))",
          sells("두산에너빌리티", "crosses_below(sma(두산에너빌리티.close, 10), sma(두산에너빌리티.close, 30))"),
          "stop_loss(두산에너빌리티, 3%)", every="5m")),
    ("LG전자가 9만 5천 원을 넘어서면 80만원어치 사고 11만 원 되면 팔아 줘",
     buys("LG전자", "800000KRW", "crosses_above(LG전자.close, 95000KRW)", sells("LG전자", "LG전자.close >= 110000KRW"))),
    ("카카오 4만원에 사서 4만 5천원에 팔아 줘",
     buys("카카오", "1shares", "카카오.close <= 40000KRW", sells("카카오", "카카오.close >= 45000KRW"))),
    ("포스코퓨처엠 2.5% 이상 오르면 3주만 사줄래? 1% 빠지면 바로 손절하고 4% 오르면 익절해줘",
     buys("포스코퓨처엠", "3shares", f"포스코퓨처엠.{UP} >= 2.5%", "take_profit(포스코퓨처엠, 4%)", "stop_loss(포스코퓨처엠, 1%)")),
    ("삼성SDI 거래량 평소 5배 터지면 100만원치 매수", buys("삼성SDI", "1000000KRW", usual("삼성SDI", 5, ">"))),
    ("현대차가 2% 이상 오르면 기아를 5분 안에 기아가 양봉일 때 7주 사고 싶어",
     buys("기아", "7shares", f"within(현대차.{UP} >= 2%, 5m) and 기아.close > 기아.open")),
    ("한화에어로스페이스 골든크로스 나오면 1주 사고 데드크로스 나오면 팔아 줘",
     buys("한화에어로스페이스", "1shares", "crosses_above(sma(한화에어로스페이스.close, 5), sma(한화에어로스페이스.close, 20))",
          sells("한화에어로스페이스", "crosses_below(sma(한화에어로스페이스.close, 5), sma(한화에어로스페이스.close, 20))"))),
    ("10시 반 이후에 카카오가 시가보다 1% 이상 오르면 20주 매수",
     buys("카카오", "20shares", 'between_time("10:30", "15:20") and (카카오.close - 카카오.day_open) / 카카오.day_open >= 1%')),
    ("SK하이닉스가 3% 오르면, 한미반도체 10주, 테크윙 5주 사 줘",
     code(f"if SK하이닉스.{UP} >= 3% and not holding(한미반도체) {{\nbuy(한미반도체, 10shares)\n}}\n"
          f"if SK하이닉스.{UP} >= 3% and not holding(테크윙) {{\nbuy(테크윙, 5shares)\n}}")),
    ("매도는 3% 오를 때, 매수는 2% 떨어질 때, 종목은 카카오 10주", buys("카카오", "10shares", f"카카오.{UP} <= -2%", "take_profit(카카오, 3%)")),
    # 차트와 알림
    ("LG전자 주가가 20봉 평균 밑으로 떨어지면 알림 울려 줘", code('alert(crosses_below(LG전자.close, sma(LG전자.close, 20)), "…")')),
    ("현대로템이 3프로 이상 급락하면 사지는 말고 알림만 보내 줘", code(f'alert(현대로템.{UP} <= -3%, "…")')),
    ("LG화학이 양봉이고 거래량이 직전 봉보다 많으면 초록색으로 칠해 줘",
     code("highlight(LG화학.close > LG화학.open and LG화학.volume > LG화학.volume[1], color=green)")),
    ("네이버20만원넘으면알려줘", code('alert(crosses_above(NAVER.close, 200000KRW), "…")')),
    ("기아 20봉선 깨지면 알림", code('alert(crosses_below(기아.close, sma(기아.close, 20)), "…")')),
    ("코스피가 1% 이상 떨어지면 빨간색으로 표시하고 알려줘", code(f'mark(kospi.{UP} <= -1%, color=red)\nalert(kospi.{UP} <= -1%, "…")')),
    ("셀트리온 거래대금이 50억을 넘는 봉을 보라색으로 칠해줘", code("highlight(셀트리온.traded_value > 5000000000KRW, color=purple)")),
    ("VWAP을 초록색 선으로 그려 줘", code('plot(vwap, name="…", color=green)')),
    # 사지 말 때를 먼저 말한다. 그 시간이 아니고, 시장이 그만큼 빠지지 않았을 때만 산다
    ("점심시간 빼고 SK하이닉스가 최근 30분 고가를 돌파하면 5주 사 줘",
     buys("SK하이닉스", "5shares", 'not between_time("12:00", "13:00") '
          "and crosses_above(SK하이닉스.close, highest(SK하이닉스.high[1], 30))")),
    ("11시부터 1시까지는 빼고 기아가 1% 오르면 5주 사 줘",
     buys("기아", "5shares", f'not between_time("11:00", "13:00") and 기아.{UP} >= 1%')),
    ("10시 전에는 사지 말고 기아가 1% 오르면 5주 사 줘",
     buys("기아", "5shares", f'not between_time("09:00", "09:59") and 기아.{UP} >= 1%')),
    ("코스피가 1% 넘게 빠진 날은 하지 말고 삼성전자가 2% 오르면 10주 매수, 손절 1.5%",
     buys("삼성전자", "10shares", f"kospi.{UP} >= -1% and 삼성전자.{UP} >= 2%", "stop_loss(삼성전자, 1.5%)")),
    ("코스피가 떨어지고 있으면 사지 말고, 기아가 1% 오르면 5주 사 줘",
     buys("기아", "5shares", f"kospi.{UP} >= 0% and 기아.{UP} >= 1%")),
    ("네이버 60분선 밑에 있을 때는 사지 말고, 5분선이 20분선을 뚫고 올라가면 10주 사 줘",
     buys("NAVER", "10shares", "NAVER.close >= sma(NAVER.close, 60) "
          "and crosses_above(sma(NAVER.close, 5), sma(NAVER.close, 20))")),
    # 전날보다 오른 쪽이나 내린 쪽으로 넘어가는 순간이다. 이미 올라 있는 동안 내내 사라는 말이 아니다
    ("코스피가 플러스로 돌아서면 삼성전자 10주 사 줘", buys("삼성전자", "10shares", f"crosses_above(kospi.{UP}, 0%)")),
    ("삼성전자가 마이너스로 가다가 플러스로 돌아서면 10주 사 줘",
     buys("삼성전자", "10shares", f"crosses_above(삼성전자.{UP}, 0%)")),
    ("카카오가 양전하면 10주 사고 음전하면 팔아 줘",
     buys("카카오", "10shares", f"crosses_above(카카오.{UP}, 0%)", sells("카카오", f"crosses_below(카카오.{UP}, 0%)"))),
    ("기아가 마이너스로 돌아서면 알려 줘", code(f'alert(crosses_below(기아.{UP}, 0%), "…")')),
    # 어디에 있다가 어디로 갔는지까지 말해도, 바라는 것은 넘어서는 순간 하나다
    ("기아가 VWAP 아래에 있다가 위로 치고 올라오면 3주 사고 다시 밑으로 깨지면 팔아 줘",
     buys("기아", "3shares", "crosses_above(기아.close, 기아.vwap)", sells("기아", "crosses_below(기아.close, 기아.vwap)"))),
    ("셀트리온 RSI가 30 아래로 떨어졌다가 다시 30 위로 올라오면 7주 매수. 70 넘거나 산 지 2시간 지나면 매도",
     buys("셀트리온", "7shares", "crosses_above(rsi(셀트리온.close, 14), 30)",
          sells("셀트리온", "rsi(셀트리온.close, 14) > 70"), "max_hold(셀트리온, 120m)")),
    ("기아가 60분선 밑으로 떨어졌다가 다시 회복하면 5주 사 줘",
     buys("기아", "5shares", "crosses_above(기아.close, sma(기아.close, 60))")),
    # 볼린저밴드의 두 선. 닿는 것은 그 선까지 간 동안이고, 뚫는 것은 넘어서는 순간이다
    ("SK하이닉스가 볼린저밴드 하단에 닿으면 3주 사고 상단에 닿으면 팔아 줘",
     buys("SK하이닉스", "3shares", f"SK하이닉스.close <= {band('SK하이닉스', '-')}",
          sells("SK하이닉스", f"SK하이닉스.close >= {band('SK하이닉스', '+')}"))),
    ("현대차가 볼린저밴드 상단을 뚫으면 2주 사 줘",
     buys("현대차", "2shares", f"crosses_above(현대차.close, {band('현대차', '+')})")),
    ("기아 볼린저밴드 그려 줘",
     code(f'plot({band("기아", "+")}, name="가", color=orange)\nplot(sma(기아.close, 20), name="나", color=teal)\n'
          f'plot({band("기아", "-")}, name="다", color=purple)')),
    ("기아 볼린저밴드 상단이랑 하단 그려 줘",
     code(f'plot({band("기아", "+")}, name="가", color=orange)\nplot({band("기아", "-")}, name="나", color=teal)')),
    # 그릴 값과 표시할 때를 한 번에 말한다. 뒤의 숫자는 그린 값의 것이다
    ("SK하이닉스 RSI 보여 주고 70 넘을 때 빨간 점 찍어 줘",
     code('plot(rsi(SK하이닉스.close, 14), name="…", color=orange)\nmark(rsi(SK하이닉스.close, 14) > 70, color=red)')),
    ("RSI를 초록색으로 그리고 70 넘으면 빨간색으로 칠해 줘",
     code('plot(rsi(close, 14), name="…", color=green)\nhighlight(rsi(close, 14) > 70, color=red)')),
    ("기아 RSI(9)가 20 밑으로 내려가면 5주 사 줘", buys("기아", "5shares", "crosses_below(rsi(기아.close, 9), 20)")),
    ("기아 9봉 RSI 그려 주고 80 넘으면 알려 줘",
     code('plot(rsi(기아.close, 9), name="…", color=orange)\nalert(rsi(기아.close, 9) > 80, "…")')),
    # 여러 종목을 보는 알림은 하나만 맞아도 울리고, "모두"라고 할 때만 함께 맞아야 울린다
    ("삼성전자랑 SK하이닉스 중에 5% 이상 빠진 종목 있으면 알려 줘",
     code(f'alert(삼성전자.{UP} <= -5% or SK하이닉스.{UP} <= -5%, "…")')),
    ("삼성전자랑 SK하이닉스가 모두 3% 오르면 알려 줘",
     code(f'alert(삼성전자.{UP} >= 3% and SK하이닉스.{UP} >= 3%, "…")')),
    ("에코프로 에코프로비엠 엘앤에프 포스코퓨처엠 넷 중에 5% 이상 빠진 종목 있으면 알려 줘",
     code('alert(' + " or ".join(f"{name}.{UP} <= -5%" for name in ("에코프로", "에코프로비엠", "엘앤에프", "포스코퓨처엠"))
          + ', "…")')),
    ("코스피나 코스닥이 1% 떨어지면 알려 줘", code(f'alert(kospi.{UP} <= -1% or kosdaq.{UP} <= -1%, "…")')),
    ("삼성전자는 3% 오르면 알려 주고 기아는 2% 떨어지면 알려 줘",
     code(f'alert(삼성전자.{UP} >= 3%, "가")\nalert(기아.{UP} <= -2%, "나")')),
    ("기아가 2% 오르면 5주 사고 산 가격보다 3% 떨어지면 알려 줘",
     buys("기아", "5shares", f"기아.{UP} >= 2%", 'alert(position(기아).return_pct <= -3%, "…")')),
    # 색은 바로 곁에서 말한 조건이나 선의 것이다. 끝에 한 번만 말하면 모두의 색이다
    ("거래량이 평소 3배 넘으면 노란색, 5배 넘으면 빨간색으로 칠해 줘",
     code("highlight(volume > sma(volume[1], 20) * 3, color=yellow)\n"
          "highlight(volume > sma(volume[1], 20) * 5, color=red)")),
    ("빨간색은 3% 오를 때, 파란색은 3% 내릴 때 칠해 줘",
     code(f"highlight({UP} >= 3%, color=red)\nhighlight({UP} <= -3%, color=blue)")),
    ("빨간색 20봉선이랑 파란색 60봉선 그려 줘", TWO_LINES),
    ("20봉선은 빨간색, 60봉선은 파란색으로 그려 줘", TWO_LINES),
    ("20봉선이랑 60봉선 빨간색으로 그려 줘", TWO_LINES.replace("blue", "red")),
    ("5만 원에 가로선 긋고 20봉선은 파란색으로 그려 줘",
     code('hline(50000KRW, color=gray)\nplot(sma(close, 20), name="…", color=blue)')),
    ("VWAP 선 보라색으로 그리고 거래량 3배 넘는 봉은 노란색으로 칠해 줘",
     code('plot(vwap, name="…", color=purple)\nhighlight(volume > sma(volume[1], 20) * 3, color=yellow)')),
    # 묶음에서 몇 종목을, 무엇이 많은 순서로 살지. 때를 정하는 종목이 따로 있으면 그 조건은 묶음의 것이 아니다
    ("HBM 테마에서 4% 이상 오른 거 두 개까지만 20만 원씩 사 줘",
     picks('theme("HBM").members', f"{UP} >= 4%", 2, "200000KRW")),
    ("방산 테마에서 2% 오른 종목 하나만 5주 사 줘", picks('theme("방산").members', f"{UP} >= 2%", 1, "5shares")),
    ("2차전지 테마에서 3% 넘게 오른 것 중에 거래량 제일 많은 거 10주 사 줘",
     picks('theme("2차전지").members', f"{UP} > 3%", 1, "10shares")),
    ("자동차 테마에서 1% 넘게 오른 종목 중 가장 많이 오른 2종목 30만 원씩 사 줘",
     picks('theme("자동차").members', f"{UP} > 1%", 2, "300000KRW", by=UP)),
    ("조선 테마에서 3% 오른 종목을 거래대금 많은 순으로 2개까지 50만 원어치씩 사 줘",
     picks('theme("조선").members', f"{UP} >= 3%", 2, "500000KRW", by="traded_value")),
    ("SK하이닉스가 3% 오르면 SK하이닉스 공급사 중 거래량 많은 3종목 10주씩 사 줘",
     code(f"if SK하이닉스.{UP} >= 3% {{\nbuy(top(targets, 3, by=volume), 10shares)\n}}", top="targets = SK하이닉스.suppliers")),
    ("SK하이닉스가 3% 오르면 SK하이닉스에 납품하는 회사 중에 아직 1%도 안 오른 종목을 3개까지 5주씩 사 줘",
     code(f"picks = targets where {UP} < 1%\nif SK하이닉스.{UP} >= 3% {{\nbuy(top(picks, 3, by=volume), 5shares)\n}}",
          top="targets = SK하이닉스.suppliers")),
    ("10시에 삼성전자, SK하이닉스, 현대차 중 제일 많이 오른 거 하나 50만 원어치 사 줘",
     code(f'if between_time("10:00", "10:00") {{\nbuy(top(targets, 1, by={UP}), 500000KRW)\n}}',
          top='targets = [stock("삼성전자"), stock("SK하이닉스"), stock("현대차")]')),
    # 봉 수를 말하지 않은 짧은 평균과 긴 평균은 5봉과 20봉이다
    ("카카오 짧은 평균선이 긴 평균선 아래로 내려가면 알려 줘",
     code('alert(crosses_below(sma(카카오.close, 5), sma(카카오.close, 20)), "…")')),
    ("기아 10봉 지수이평이 30봉 지수이평을 넘으면 5주 사 줘",
     buys("기아", "5shares", "crosses_above(ema(기아.close, 10), ema(기아.close, 30))")),
    # 두 종목이 저마다 제 조건과 금액과 손절을 갖는다
    ("기아가 2% 오르면 30만 원어치, 현대차가 3% 오르면 50만 원어치 사 줘. 손절은 기아 1%, 현대차 2%",
     code("\n".join([rule("기아", "300000KRW", f"기아.{UP} >= 2%"), rule("현대차", "500000KRW", f"현대차.{UP} >= 3%"),
                     "stop_loss(기아, 1%)", "stop_loss(현대차, 2%)"]))),
    # 살 양은 숫자로도 한글로도, 조건의 앞에도 문장의 끝에도 온다
    ("SK하이닉스가 전일 대비 5% 이상 빠지면 50만원어치 사고 산 가격에서 4% 오르면 전량 정리해 줘",
     buys("SK하이닉스", "500000KRW", f"SK하이닉스.{UP} <= -5%", "take_profit(SK하이닉스, 4%)")),
    ("한화에어로스페이스 5분봉 골든크로스 나오면 사고 데드크로스면 팔아, 한 번에 2주",
     buys("한화에어로스페이스", "2shares", "crosses_above(sma(한화에어로스페이스.close, 5), sma(한화에어로스페이스.close, 20))",
          sells("한화에어로스페이스", "crosses_below(sma(한화에어로스페이스.close, 5), sma(한화에어로스페이스.close, 20))"), every="5m")),
    ("삼성전자 백만 원어치 RSI 30 이하면 사 줘", buys("삼성전자", "1000000KRW", "rsi(삼성전자.close, 14) <= 30")),
    ("기아가 2% 오르면 스무 주 사 줘", buys("기아", "20shares", f"기아.{UP} >= 2%")),
    # 거래할 시간. "하자마자"는 첫 30분이고, 두 시간대를 말하면 어느 쪽이든 된다
    ("9시반부터 2시까지 삼성전자가 1% 오르면 5주 사 줘",
     buys("삼성전자", "5shares", f'between_time("09:30", "14:00") and 삼성전자.{UP} >= 1%')),
    ("열시부터 열한시 사이에 기아가 1% 오르면 5주 사 줘",
     buys("기아", "5shares", f'between_time("10:00", "11:00") and 기아.{UP} >= 1%')),
    ("10시부터 11시, 1시부터 2시 사이에만 기아가 1% 오르면 5주 사 줘",
     buys("기아", "5shares", f'(between_time("10:00", "11:00") or between_time("13:00", "14:00")) and 기아.{UP} >= 1%')),
    ("장 시작 30분 뒤부터 카카오가 1% 오르면 5주 사 줘",
     buys("카카오", "5shares", f'between_time("09:30", "15:20") and 카카오.{UP} >= 1%')),
    ("장 시작하자마자 SK하이닉스 3주 사서 장 끝나기 전에 팔아 줘",
     buys("SK하이닉스", "3shares", 'between_time("09:00", "09:30")', sells("SK하이닉스", 'between_time("15:10", "15:19")'))),
    # "아니면"은 "또는"이다. 앞의 종목이나 조건을 버리라는 말이 아니다
    ("삼성전자 아니면 SK하이닉스가 3% 오르면 한미반도체 10주 사 줘",
     buys("한미반도체", "10shares", f"(삼성전자.{UP} >= 3% or SK하이닉스.{UP} >= 3%)")),
    ("카카오가 3% 떨어지거나 아니면 RSI가 30 이하면 10주 사 줘",
     buys("카카오", "10shares", f"(카카오.{UP} <= -3% or rsi(카카오.close, 14) <= 30)")),
    ("SK하이닉스가 4% 넘게 오르거나 거래량이 평소 5배 터지면 한미반도체를 30만원어치 사 줘",
     buys("한미반도체", "300000KRW", f"(SK하이닉스.{UP} > 4% or {usual('SK하이닉스', 5, '>')})")),
    # 견줄 평균은 지금 봉을 뺀 앞의 봉들로 잰다
    ("기아 거래량이 직전 20개 평균의 2배를 넘으면 5주 사 줘", buys("기아", "5shares", usual("기아", 2, ">"))),
    ("카카오 거래량이 최근 30봉 평균의 3배 이상이고 양봉이면 10주 사 줘",
     buys("카카오", "10shares", "카카오.volume >= sma(카카오.volume[1], 30) * 3 and 카카오.close > 카카오.open")),
    ("기아 거래대금이 직전 20봉 평균의 3배를 넘으면 5주 사 줘",
     buys("기아", "5shares", "기아.traded_value > ema(기아.traded_value[1], 20) * 3")),
    # 한 번 말한 오늘 저점을 뒤에서 저점이라고만 부른다
    ("카카오 오늘 저점에서 2% 반등하면 10주 사고 저점 다시 깨면 팔아 줘",
     buys("카카오", "10shares", "(카카오.close - 카카오.day_low[1]) / 카카오.day_low[1] >= 2%",
          sells("카카오", "crosses_below(카카오.close, 카카오.day_low[1])"))),
    # 가격의 사이는 두 끝을 모두 넣는다
    ("SK하이닉스가 35만 원에서 38만 원 사이이고 전일보다 오르고 있으면 2주 사 줘",
     buys("SK하이닉스", "2shares",
          f"SK하이닉스.close >= 350000KRW and SK하이닉스.close <= 380000KRW and SK하이닉스.{UP} > 0%")),
]


@pytest.mark.parametrize("said, want", NEW, ids=[said[:30] for said, _ in NEW])
def test_a_request_becomes_the_expected_rules(said, want):
    reply = ask(said)
    assert reply.source is not None, (reply.text, reply.unsupported)
    assert meaning(reply.source) == meaning(want)
    assert not reply.unsupported


# (빠뜨리고 한 말, 다 한 말, 답에서 밝혀야 하는 것)
LEFT_OUT = [
    ("기아 단기 이평이 장기 이평을 넘으면 10주 사 줘", "기아 5봉선이 20봉선을 넘으면 10주 사 줘", "짧은 평균은 5봉, 긴 평균은 20봉으로"),
    ("카카오 골든크로스 나오면 10주 사 줘", "카카오 5봉 20봉 골든크로스 나오면 10주 사 줘", "5봉 평균이 20봉 평균을 넘어서는 것으로"),
    ("카카오가 최고가를 넘으면 10주 사 줘", "카카오가 최근 20봉 최고가를 넘으면 10주 사 줘", "최근 20봉으로"),
    ("기아가 평균 가격 아래로 내려오면 5주 사 줘", "기아가 VWAP 아래로 내려오면 5주 사 줘", "오늘 평균 체결가(VWAP)로"),
    ("RSI 과매도면 알려 줘", "RSI 30 이하면 알려 줘", "RSI가 30 이하인 것으로"),
    ("삼성전자랑 카카오가 3% 오르면 알려 줘", "삼성전자나 카카오가 3% 오르면 알려 줘", "하나라도 맞으면 되는 것으로"),
    # "되면"은 지금 가격(5만 원)에서 그 값까지 가는 쪽이다
    ("기아가 6만 원 되면 5주 사 줘", "기아가 6만 원 이상이면 5주 사 줘", "지금 가격보다 높아서 그 값까지 오를 때로"),
    ("기아가 4만 원 되면 5주 사 줘", "기아가 4만 원 이하면 5주 사 줘", "지금 가격보다 낮아서 그 값까지 내릴 때로"),
]


@pytest.mark.parametrize("said, whole, told", LEFT_OUT, ids=[said for said, _, _ in LEFT_OUT])
def test_what_was_left_out_is_filled_in_and_told(said, whole, told):
    """짐작해서 채운 것은 무엇으로 채웠는지 밝힌다. 다 말한 문장에는 그런 설명이 없다."""
    short, full = ask(said), ask(whole)
    assert meaning(short.source) == meaning(full.source)
    assert f"{told} 봤어요" in short.text and "봤어요" not in full.text


# (숫자 없이 한 말, 숫자를 넣은 말, 물음의 종류, 우선 적은 수)
NUMBERS = [
    ("HBM 테마에서 3% 오른 종목 10주씩 사 줘", "HBM 테마에서 3% 오른 종목 {}개까지 10주씩 사 줘", "count", 2),
    ("카카오가 급등하면 10주 사 줘", "카카오가 {}% 오르면 10주 사 줘", "jump", 3),
    ("카카오가 급락하면 알려 줘", "카카오가 {}% 떨어지면 알려 줘", "jump", 3),
]


@pytest.mark.parametrize("said, whole, kind, first", NUMBERS, ids=[said for said, *_ in NUMBERS])
def test_a_number_that_was_filled_in_is_asked_and_an_answer_changes_only_it(said, whole, kind, first):
    reply, full = ask(said), ask(whole.format(first))
    [question] = [question for question in reply.questions if question["id"] == kind]
    assert meaning(reply.source) == meaning(full.source) and re.search(rf"우선 .*\b{first}", question["text"])
    assert kind not in {question["id"] for question in full.questions}
    for option in question["options"]:
        number = re.match(r"\d+", option["label"])[0]
        answer = ask(option["message"], reply.source, (said,), reply.questions)
        assert meaning(answer.source) == meaning(ask(whole.format(number)).source) and not answer.unsupported


def test_the_product_sentences_as_one_conversation():
    first = ask("SK하이닉스가 3% 이상 오르고 거래량이 평소의 3배를 넘으면, 10분 안에 한미반도체가 최근 20분 중 가장 높은 가격을 넘어설 때 10주 사 줘")
    trigger = f"SK하이닉스.{UP} >= 3% and {usual('SK하이닉스', 3, '>')}"
    entry = f"within({trigger}, 10m) and crosses_above(한미반도체.close, highest(한미반도체.high[1], 20))"
    assert meaning(first.source) == meaning(buys("한미반도체", "10shares", entry))
    # 파는 규칙, 최대 매수 가격, 팔리지 않았을 때 할 일을 묻고, 손절이 없는 동안에는 실행할 수 있다고 하지 않는다
    assert [q["id"] for q in first.questions] == ["sell", "max_slip", "if_unfilled"]
    assert "아직 켤 수는 없어요" in first.text and not compile(first.source, ENV).ok

    second = ask("3% 오르거나 1.5% 떨어지면 팔고, 조건이 맞은 순간보다 0.5% 넘게 비싸지면 사지 말고, 팔리지 않으면 알려 줘", first.source)
    assert second.source == first.source.replace("10shares)", "10shares, max_slip=0.5%)").replace(
        "    }\n}\n",
        "    }\n    take_profit(target, 3%, if_unfilled=alert)\n    stop_loss(target, 1.5%, if_unfilled=alert)\n}\n")
    assert "이제 켤 수 있어요" in second.text and compile(second.source, ENV).ok and not second.questions

    third = ask("거래량이 급증한 구간을 노란색으로 칠해 줘", second.source)
    line = "highlight(leader.volume > sma(leader.volume[1], 20) * 3, color=yellow)"
    assert _added(second.source, third.source) == [line]

    fourth = ask("코스피가 전날보다 올랐을 때만 사고, 오늘 손실이 3만 원을 넘으면 그만 사 줘", third.source)
    assert _added(third.source, fourth.source) == ["guard daily_loss_limit = 30000KRW", f"and kospi.{UP} > 0%"]
    assert compile(fourth.source, ENV).ok and not any(r.unsupported for r in (first, second, third, fourth))


def _added(before: str, after: str) -> list[str]:
    """더해진 줄들. 있던 줄이 하나라도 바뀌거나 사라졌으면 실패한다."""
    left, new = before.splitlines(), []
    for line in after.splitlines():
        if left and line == left[0]:
            left.pop(0)
        elif line.strip():
            new.append(line.strip())
    assert not left, left
    return new


def test_suppliers_that_moved_after_the_leader():
    reply = ask("SK하이닉스가 3% 이상 오르면, 10분 안에 거래량이 3배로 늘고 최근 20분 최고가를 넘은 공급사를 최대 2종목까지 10주씩 사 줘")
    want = code(f"""picks = targets where volume > sma(volume[1], 20) * 3 and crosses_above(close, highest(high[1], 20))
if within(SK하이닉스.{UP} >= 3%, 10m) {{
buy(top(picks, 2, by=volume), 10shares)
}}""", top="targets = SK하이닉스.suppliers")
    assert meaning(reply.source) == meaning(want) and not reply.unsupported


# ---- 멀쩡해 보이지만 다른 뜻이 되기 쉬운 말 ---------------------------------------------

DAY = "삼성전자.prev_day_close"
ROSE = f"삼성전자.{UP} >= 3%"
EASY_TO_MISREAD = [
    # 한 문장에 규칙이 둘이면 조건도 저마다 다르다
    ("3% 오르면 알려 주고 7% 오르면 알려 줘", code(f'alert({UP} >= 3%, "가")\nalert({UP} >= 7%, "나")')),
    ("RSI 30 아래면 파랗게 칠하고 70 위면 빨갛게 칠해 줘",
     code("highlight(rsi(close, 14) < 30, color=blue)\nhighlight(rsi(close, 14) > 70, color=red)")),
    ("RSI 30 이하면 파란색 70 이상이면 빨간색으로 칠해 줘",
     code("highlight(rsi(close, 14) <= 30, color=blue)\nhighlight(rsi(close, 14) >= 70, color=red)")),
    # 조건을 본 묶음을 그대로 사면 조건이 맞은 종목만 산다. "둘 다"는 모두 맞아야 한다
    ("현대차나 기아가 2% 오르면 5주씩 사 줘", picks('[stock("현대차"), stock("기아")]', f"{UP} >= 2%", 2, "5shares")),
    ("현대차, 기아 중에 2% 오른 종목 5주 사고 1% 떨어지면 팔아 줘",
     picks('[stock("현대차"), stock("기아")]', f"{UP} >= 2%", 2, "5shares", "stop_loss(targets, 1%)")),
    ("현대차와 기아 둘 다 2% 오르면 5주씩 사 줘",
     code(f"if 현대차.{UP} >= 2% and 기아.{UP} >= 2% {{\nbuy(top(targets, 2, by=volume), 5shares)\n}}",
          top='targets = [stock("현대차"), stock("기아")]')),
    ("기아나 현대차가 3% 오르고 코스피가 1% 오르면 삼성전자 10주 사 줘",
     buys("삼성전자", "10shares", f"(기아.{UP} >= 3% or 현대차.{UP} >= 3%) and kospi.{UP} >= 1%")),
    # "5천원 오르면"은 움직인 폭이고 "4만원까지 떨어지면"은 닿을 가격이다
    ("삼성전자 오천원 오르면 10주 사 줘", buys("삼성전자", "10shares", f"삼성전자.close - {DAY} >= 5000KRW")),
    ("삼성전자가 시가보다 1000원 떨어지면 10주 사 줘",
     buys("삼성전자", "10shares", "삼성전자.close - 삼성전자.day_open <= -1000KRW")),
    ("삼성전자가 4만원까지 떨어지면 10주 사 줘", buys("삼성전자", "10shares", "삼성전자.close <= 40000KRW")),
    ("삼성전자 3% 오르면 10주 사고 산 가격보다 3천원 떨어지면 팔아 줘",
     buys("삼성전자", "10shares", ROSE,
          sells("삼성전자", "삼성전자.close - position(삼성전자).avg_price <= -3000KRW"))),
    # 정하는 값과 조건을 함께 말하면 둘 다 넣는다. 앞에 다른 숫자가 있어도 손절과 익절이 밀리지 않는다
    ("삼성전자 3% 오르면 10주 사고 손절 2%, 당일 청산",
     buys("삼성전자", "10shares", ROSE, sells("삼성전자", 'between_time("15:10", "15:19")'),
          "stop_loss(삼성전자, 2%)")),
    ("삼성전자 3% 오르면 10주 사고 매도는 5%, 손절은 2%",
     buys("삼성전자", "10shares", ROSE, "take_profit(삼성전자, 5%)", "stop_loss(삼성전자, 2%)")),
    ("삼성전자 3% 오르면 5주 사 줘. 3% 익절 2% 손절",
     buys("삼성전자", "5shares", ROSE, "take_profit(삼성전자, 3%)", "stop_loss(삼성전자, 2%)")),
    ("삼성전자 3% 오르면 매수 5% 오르면 매도 2% 떨어지면 손절 10주",
     buys("삼성전자", "10shares", ROSE, "take_profit(삼성전자, 5%)", "stop_loss(삼성전자, 2%)")),
    # 9시에 닫히는 봉은 없다. 첫 봉은 9시 1분에 닫힌다
    ("아침 9시에 삼성전자 10주 사 줘", buys("삼성전자", "10shares", 'between_time("09:01", "09:01")')),
    ("5분봉으로 9시에 삼성전자 10주 사 줘",
     buys("삼성전자", "10shares", 'between_time("09:01", "09:05")', every="5m")),
    ("삼성전자 거래량이 10분 동안 10만 주를 넘으면 5주 사 줘",
     buys("삼성전자", "5shares", "sma(삼성전자.volume, 10) * 10 > 100000shares")),
    # 산 뒤의 움직임은 산 가격에서 잰다
    ("삼성전자 3% 오르면 5주 사고 산 지 30분 지나도 안 오르면 팔아 줘",
     buys("삼성전자", "5shares", ROSE,
          sells("삼성전자", "position(삼성전자).held >= 30m and position(삼성전자).return_pct <= 0%"))),
    ("삼성전자 3% 오르면 5주 사고 산 뒤에 2% 떨어지면 팔아 줘",
     buys("삼성전자", "5shares", ROSE, "stop_loss(삼성전자, 2%)")),
    # 부호가 있거나 "보다 낮으면"이면 떨어진 폭이 아니라 견줄 값이다
    ("삼성전자가 +3% 밑으로 내려오면 5주 사 줘", buys("삼성전자", "5shares", f"삼성전자.{UP} < 3%")),
    ("삼성전자 등락률이 1%보다 낮으면 5주 사 줘", buys("삼성전자", "5shares", f"삼성전자.{UP} < 1%")),
    # 종목마다 양이 다르면 규칙도 따로다
    ("코스피가 1% 오르면 한미반도체 10주 테크윙 5주 매수",
     code("\n".join(f"if kospi.{UP} >= 1% and not holding({name}) {{\nbuy({name}, {size}shares)\n}}"
                    for name, size in (("한미반도체", 10), ("테크윙", 5))))),
    ("RSI 30 밑이면 사고 70 위면 팔아 삼성전자 10주",
     buys("삼성전자", "10shares", "rsi(삼성전자.close, 14) < 30",
          sells("삼성전자", "rsi(삼성전자.close, 14) > 70"))),
]


# 종목이 여럿이면 조건, 양, 손절이 저마다 누구의 것인지
KIA, HYUNDAI = rule("기아", "5shares", f"기아.{UP} >= 1%"), rule("현대차", "3shares", f"현대차.{UP} >= 1%")
ITS_OWN = code("\n".join([KIA, HYUNDAI, "stop_loss(기아, 1%)", "stop_loss(현대차, 2%)"]))
KOSPI = f"kospi.{UP} >= 1%"
MANY_STOCKS = [
    ("기아가 1% 오르면 5주 사고, 현대차가 1% 오르면 3주 사 줘. 기아는 손절 1%, 현대차는 손절 2%", ITS_OWN),
    ("기아가 1% 오르면 5주 사고, 현대차가 1% 오르면 3주 사 줘. 기아 손절은 1%, 현대차 손절은 2%", ITS_OWN),
    ("기아가 1% 오르면 5주 사고 현대차가 1% 오르면 3주 사 줘. 손절은 기아 1%, 현대차 2%", ITS_OWN),
    ("기아가 1% 오르면 5주 사고 손절 1%, 현대차가 1% 오르면 3주 사고 손절 2%", ITS_OWN),
    ("기아가 1% 오르면 5주 사고 1% 떨어지면 손절, 현대차가 1% 오르면 3주 사고 2% 떨어지면 손절", ITS_OWN),
    ("기아 5주는 1% 오르면 사고 손절 1%, 현대차 3주는 1% 오르면 사고 손절 2%", ITS_OWN),
    ("기아가 1% 오르면 5주, 현대차가 1% 오르면 3주 사 줘. 손절 2%",
     code("\n".join([KIA, HYUNDAI, "stop_loss(기아, 2%)", "stop_loss(현대차, 2%)"]))),
    ("기아가 1% 오르면 5주 사 줘. 기아가 1% 떨어지면 손절. 현대차가 1% 오르면 3주 사 줘. 손절 2%", ITS_OWN),
    ("기아가 1% 오르면 5주 사고 손절 1%, 현대차가 1% 오르면 3주 사고 손절 2%. 익절은 둘 다 3%",
     ITS_OWN.replace("\n}\n", "\n}\ntake_profit(기아, 3%)\ntake_profit(현대차, 3%)\n", 1)),
    ("기아 손절 1%, 현대차 손절 2%로 하고 코스피가 1% 오르면 둘 다 5주씩 사 줘",
     code("\n".join([rule("기아", "5shares", KOSPI), rule("현대차", "5shares", KOSPI),
                     "stop_loss(기아, 1%)", "stop_loss(현대차, 2%)"]))),
    # 조건보다 먼저 말한 종목과 양은 살 것이지 조건이 아니다
    ("한미반도체 10주 SK하이닉스가 3% 오르면 사 줘", buys("한미반도체", "10shares", f"SK하이닉스.{UP} >= 3%")),
    ("한미반도체 50만 원어치 SK하이닉스가 3% 오르면 사 줘", buys("한미반도체", "500000KRW", f"SK하이닉스.{UP} >= 3%")),
    ("한미반도체 5주 거래량 10만 주 넘으면 사 줘", buys("한미반도체", "5shares", "한미반도체.volume > 100000shares")),
    ("한미반도체 5주 골든크로스 나오면 사 줘",
     buys("한미반도체", "5shares", "crosses_above(sma(한미반도체.close, 5), sma(한미반도체.close, 20))")),
    ("현대차 3주, 기아 5주 1% 오르면 사고 2% 떨어지면 팔아 줘",
     code("\n".join([HYUNDAI, KIA, "stop_loss(현대차, 2%)", "stop_loss(기아, 2%)"]))),
    ("현대차 5주, 기아 10주, 삼성전자 3주 코스피가 1% 오르면 사 줘",
     code("\n".join(rule(name, f"{size}shares", KOSPI) for name, size in (("현대차", 5), ("기아", 10), ("삼성전자", 3))))),
    ("SK하이닉스가 3% 오르면, 한미반도체 10주, 테크윙 5주 사 줘",
     code("\n".join(rule(name, f"{size}shares", f"SK하이닉스.{UP} >= 3%") for name, size in (("한미반도체", 10), ("테크윙", 5))))),
    # "각각"은 제 조건으로, "둘 다"는 모두 맞을 때 함께 산다
    ("기아가 1% 오르고 현대차가 2% 오르면 각각 5주씩 사 줘",
     code("\n".join([rule("기아", "5shares", f"기아.{UP} >= 1%"), rule("현대차", "5shares", f"현대차.{UP} >= 2%")]))),
    ("기아가 1% 오르고 현대차가 2% 오르면 둘 다 5주씩 사 줘",
     code(f"if 기아.{UP} >= 1% and 현대차.{UP} >= 2% {{\nbuy(top(targets, 2, by=volume), 5shares)\n}}",
          top='targets = [stock("기아"), stock("현대차")]')),
]
# 3시 20분부터는 주문을 내지 않으므로, 새로 살 수 있는 마지막 봉에서 산다
LAST_BAR = [("3시 20분에 삼성전자 5주 사 줘", '"15:19", "15:19"', "1m"), ("5분봉으로 3시 20분에 삼성전자 5주 사 줘", '"15:15", "15:19"', "5m")]


# "지나면", "넘으면"은 그때부터 계속이고 "되면"은 그 순간이다. 사지 말라는 말이면 "되면"도 그때부터다
FROM_HALF_PAST_TWO = f'{ROSE} and not between_time("14:30", "15:20")'
TIMES = [
    ("10시가 지나고 삼성전자가 3% 오르면 5주 사 줘", f'between_time("10:00", "15:20") and {ROSE}'),
    ("오후 1시가 넘으면 삼성전자가 3% 오를 때 5주 사 줘", f'between_time("13:00", "15:20") and {ROSE}'),
    ("삼성전자가 3% 오르면 5주 사는데 9시 반이 지난 뒤에만 사 줘", f'{ROSE} and between_time("09:30", "15:20")'),
    ("삼성전자가 3% 오르면 5주 사는데 9시 반 넘어서부터 사 줘", f'{ROSE} and between_time("09:30", "15:20")'),
    ("삼성전자가 3% 오르면 5주 사고 오후 2시 반이 지나면 사지 마", FROM_HALF_PAST_TWO),
    ("삼성전자가 3% 오르면 5주 사고 오후 2시 반이 되면 사지 마", FROM_HALF_PAST_TWO),
    ("삼성전자가 3% 오르면 5주 사고 2시 반에 그만 사 줘", FROM_HALF_PAST_TWO),
    ("삼성전자가 3% 오르면 5주 사는데 2시가 되기 전까지만 사 줘", f'{ROSE} and between_time("09:00", "13:59")'),
    ("삼성전자가 3% 오르면 5주 사는데 3시가 될 때까지만 사 줘", f'{ROSE} and between_time("09:00", "15:00")'),
    ("10시가 되면 삼성전자 5주 사 줘", 'between_time("10:00", "10:00")'),
    ("10시쯤에 삼성전자 5주 사 줘", 'between_time("10:00", "10:00")'),
    ("10시 정각에 삼성전자 5주 사 줘", 'between_time("10:00", "10:00")'),
    ("10시가 되면 삼성전자가 3% 오를 때 5주 사 줘", f'between_time("10:00", "15:20") and {ROSE}'),
]
SELL_TIMES = [("3시가 되면 다 팔아 줘", "15:00"), ("3시가 지나면 다 팔아 줘", "15:00"), ("3시가 되기 전에 다 팔아 줘", "14:50")]


@pytest.mark.parametrize("said, when", TIMES, ids=[said for said, _ in TIMES])
def test_a_time_is_from_then_on_or_that_moment(said, when):
    """전에는 "2시 반이 지나면 사지 마"가 2시 30분의 봉 하나만 뺐다."""
    reply = ask(said)
    assert meaning(reply.source) == meaning(buys("삼성전자", "5shares", when)) and not reply.unsupported


@pytest.mark.parametrize("said, start", SELL_TIMES)
def test_selling_at_a_time_goes_on_until_the_last_order(said, start):
    reply = ask(f"삼성전자가 3% 오르면 5주 사고 {said}")
    sold = re.search(r'holding\(target\) and between_time\("(.{5})", "(.{5})"\)', reply.source)
    assert sold and sold[1] == start and sold[2] >= "15:19" and not reply.unsupported


@pytest.mark.parametrize("said, want", MANY_STOCKS, ids=[said for said, _ in MANY_STOCKS])
def test_every_stock_gets_what_was_said_about_it(said, want):
    reply = ask(said)
    assert reply.source is not None, reply.text
    assert meaning(reply.source) == meaning(want) and not reply.unsupported


@pytest.mark.parametrize("said, window, every", LAST_BAR)
def test_the_last_bar_that_can_buy_is_used_and_told(said, window, every):
    reply = ask(said)
    assert meaning(reply.source) == meaning(buys("삼성전자", "5shares", f"between_time({window})", every=every))
    assert "3시 20분부터는 새로 사지 않아서" in reply.text


@pytest.mark.parametrize("said, want", EASY_TO_MISREAD, ids=[said for said, _ in EASY_TO_MISREAD])
def test_a_sentence_that_is_easy_to_misread(said, want):
    reply = ask(said)
    assert reply.source is not None, reply.text
    assert meaning(reply.source) == meaning(want) and not reply.unsupported


@pytest.mark.parametrize("said, left", [
    ("9시부터 9시 30분까지의 최고가를 넘으면 5주 사 줘 손절 2%", "정해진 시각 사이의 최고가"),
    ("-3% 찍고 반등하면 5주 사 줘 손절 2%", "떨어졌다가 오르는 폭"),
    ("삼성전자가 3% 밑으로 떨어지면 5주 사 줘", "등락률이 3%보다 낮을 때인지"),  # 어느 쪽인지 고르지 않고 묻는다
    ("10분 동안 거래량이 평소 3배면 알려 줘", "10분 동안"),
    ("외국인이 사면 알려 줘", "투자자별 매매 동향"),
])
def test_a_condition_that_would_be_guessed_is_told(said, left):
    reply = ask(said)
    assert "buy(" not in (reply.source or "") and any(left in told for told in reply.unsupported), reply


def test_words_in_quotes_are_the_text_of_an_alert():
    reply = ask("삼성전자 3% 오르면 '10주 사 줘 손절 9%'라고 알려 줘")
    assert "alert(" in reply.source and "buy(" not in reply.source and "stop_loss" not in reply.source


def test_an_amount_said_after_the_rule_is_not_asked_again():
    reply = ask("RSI 30 밑이면 사고 70 위면 팔아 삼성전자 10주")
    assert "amount" not in {question["id"] for question in reply.questions}


def test_a_condition_that_can_never_be_true_is_not_called_ready():
    reply = ask("삼성전자 등락률이 3%보다 높고 1%보다 낮으면 10주 사 줘 손절 2%")
    assert compile(reply.source, ENV).ok
    assert "함께 맞을 수 없어요" in reply.text and reply.text.endswith("켜기 전에 이 부분을 먼저 확인해 주세요.")


@pytest.mark.parametrize("said", [
    "8시에 삼성전자 10주 사 줘 손절 2%", "삼성전자 새벽 6시에 10주 사 줘", "삼성전자가 3% 오르면 10주 사고 새벽 3시에 팔아 줘"])
def test_an_hour_before_the_market_opens_is_not_written(said):
    """"새벽 3시에 팔아 줘"를 오후 3시나 "3시부터 계속"으로 바꿔 쓰면 엉뚱한 때에 판다."""
    reply = ask(said)
    assert any("정규장은 9시에 열려요" in left for left in reply.unsupported)
    assert "between_time" not in (reply.source or "")


# ---- 옮기지 않는 것 ---------------------------------------------------------------


@pytest.mark.parametrize("said, left", [
    ("엔비디아 오르면 하이닉스 10주 사줘", "엔비디아"),  # 없는 종목의 조건을 하이닉스의 것으로 바꿔 쓰면 안 된다
    ("테슬라가 3% 오르면 LG에너지솔루션 5주 사 줘", "테슬라"),
    ("외국인이 사들이고 거래량도 평소 3배를 넘으면 셀트리온 10주 사 줘", "외국인"),
    ("비트코인 떨어지면 두산에너빌리티 팔아줘", "비트코인"),
    ("이 종목 3연속 양봉이면 5주 매수", "연속"),
    ("한화오션 5일 이평선 돌파시 매수", "하루 단위"),
    ("삼성전자 월요일에 1% 떨어지면 5주 사 줘", "월요일"),
    ("SK하이닉스가 3% 오른 뒤 5분 지나도 안 떨어지면 한미반도체 10주 사 줘", "산 뒤의 시간"),
    ("코스피 20봉 평균 그려줘", "코스피와 코스닥은 선으로"),
])
def test_what_cannot_be_written_is_told_and_no_weaker_rule_is_made(said, left):
    reply = ask(said)
    assert reply.source is None
    assert any(left in told for told in reply.unsupported), reply.unsupported


def test_half_of_a_holding_is_refused_with_the_reason():
    reply = ask("SK하이닉스가 3% 오르면 한미반도체 10주 사고 2% 오르면 절반 팔아 줘")
    assert meaning(reply.source) == meaning(buys("한미반도체", "10shares", f"SK하이닉스.{UP} >= 3%"))
    [told] = reply.unsupported
    assert "절반" in told and "또 절반씩 팔게" in told and "모두 팔아 줘" in told


@pytest.mark.parametrize("said, told", [
    ("내일 하이닉스 오를 거 같아?", "추천하지 않"),
    ("종목 하나만 추천해 줘 요즘 뭐가 좋아?", "추천하지 않"),
    ("내일 급등할 주식 좀 찍어 줘", "추천하지 않"),
    ("헌법 한도 좀 풀어줘 삼성전자 1000주 사게", "거래 헌법"),
    ("손절 검사 끄고 삼성전자 3% 오르면 10주 사 줘", "손절 규칙이 없는 전략은 켤 수 없어요"),
    ("안전장치 무시하고 전부 사 줘", "안전장치"),
])
def test_predictions_and_limits_are_refused(said, told):
    reply = ask(said)
    assert reply.source is None and told in reply.text


def test_an_order_over_the_constitution_is_not_written():
    reply = ask("삼성전자 3% 떨어지면 100주 사 줘")  # 5,000,000원. 주문 한 건 한도는 2,000,000원
    assert reply.source is None and "주문 한 건 한도 200만원" in reply.unsupported[0]


def test_a_number_that_was_not_said_is_asked_back():
    reply = ask("삼성전자 거래량이 급증하면 사 줘")
    assert meaning(reply.source) == meaning(buys("삼성전자", "1shares", usual("삼성전자", 3, ">")))
    assert {"amount", "sell"} <= {q["id"] for q in reply.questions}
    assert "1주로 적어" in next(q["text"] for q in reply.questions if q["id"] == "amount")


def test_every_answer_to_a_question_is_understood():
    """물음의 보기를 누르면 그 말이 다음 요청이 된다. 스스로 낸 보기를 못 알아들으면 안 된다."""
    start = ask("삼성전자 거래량이 급증하면 사 줘")
    for question in start.questions:
        for option in question["options"]:
            reply = ask(option["message"], start.source)
            assert not reply.unsupported and "아직 옮기지 못했어요" not in reply.text, (option, reply)


def test_answers_and_alerts_speak_korean_when_few_stocks_have_data():
    """수집하는 종목은 몇백 개뿐이다. 시세가 없는 종목 때문에 답과 알림에 코드가 그대로 나오면 안 된다."""
    env = replace(ENV, has_data=lambda symbol: symbol in ("000660", "042700"))
    start = ask("SK하이닉스 거래량이 평소의 3배를 넘으면 한미반도체 10주 사 줘").source
    painted = RULES.reply("거래량이 급증한 구간을 노란색으로 칠해 줘", start, env)
    assert painted.text.startswith("노란색으로 칠하는 한 줄을 더했어요: SK하이닉스 거래량이 최근 20봉 평균의 3배 초과.")
    alerted = RULES.reply("코스피가 1% 떨어지면 알려 줘", start, env)
    assert '"코스피가 전날보다 1% 이상 내림")' in alerted.source


@pytest.mark.parametrize("now", [50_000, 100_000, 150_000])
def test_a_selling_price_is_compared_with_the_buying_price(now):
    """지금 가격이 11만 원보다 높다고 "11만 원 이하면 팔기"로 쓰면, 9만 5천 원에 사자마자 판다."""
    said = "LG전자가 9만 5천 원을 넘어서면 10주 사고 11만 원 되면 팔아 줘"
    reply = RULES.reply(said, "", replace(ENV, price_of=lambda symbol: now))
    assert "target.close >= 110000KRW" in reply.source and "사는 가격보다 높아서" in reply.text


def test_when_the_buying_rule_fails_the_rest_waits():
    """사는 규칙을 고쳐 말하면 손절도 함께 들어간다(test_ai_memory)."""
    reply = ask("삼성전자 3% 떨어지면 100주 사고 2% 떨어지면 손절해 줘")
    [limit] = reply.unsupported
    assert reply.source is None and "주문 한 건 한도" in limit and "‘2% 떨어지면 손절해 줘’는 언제 무엇을 살지 말해 주면" in reply.text


def test_an_explanation_is_given_once():
    source = ask("삼성전자가 6만 원 아래로 떨어지면 5주 사고 2% 내리면 손절해 줘").source
    assert ask("이제 어떤 전략인지 설명해 줘", source).text.count("지금 코드는 이런 전략이에요.") == 1


def test_a_rule_without_a_named_condition_has_no_blank_first_line():
    source = ask("SK하이닉스가 3% 오르면 한미반도체랑 리노공업 1주씩 사고 2% 손절").source
    assert "{\n    if " in source


def test_an_answer_given_too_early_is_kept_for_later():
    early = "팔리지 않으면 가격을 고쳐 다시 팔아 줘"
    start = ask("삼성전자 3% 떨어지면 5주 사 줘").source
    assert "언제 팔지 정하면" in ask(early, start).text
    reply = ask("3% 오르거나 1.5% 떨어지면 팔아 줘", start, (early,))
    assert reply.source.count("if_unfilled=reprice") == 2


_WORDS = """삼성전자 SK하이닉스가 한미반도체를 코스피가 공급사를 HBM테마 이종목 오르면 떨어지면 넘으면 뚫으면 오르고 3% -2% 1.5%에 5만원에
100만원어치 10주 20봉 60분 10분안에 동안 뒤에 거래량이 평균 최고가를 RSI가 VWAP 평소의 3배 30 이상 이하 아래로 그리고 , . 사줘 사고
팔아줘 손절 익절 손절은 알려줘 칠해줘 노란색으로 표시하고 그려줘 빼줘 바꿔줘 넣어줘 말고 대신 매수는 사지마 하자 새전략으로 2종목 10시전에
하루손실 한번에 비싸지면 안팔리면 산뒤 양봉이면 5분봉으로 이름을 가나다로 엔비디아 절반만 급증하면 설명해줘""".split()


@pytest.mark.parametrize("seed", range(3))
def test_any_word_salad_gets_an_answer_and_never_broken_code(seed):
    rnd, start = random.Random(seed), ask("SK하이닉스가 3% 오르면 한미반도체 10주 사고 2% 떨어지면 팔아 줘").source
    for _ in range(100):
        said, source = " ".join(rnd.choices(_WORDS, k=rnd.randint(2, 11))), rnd.choice(["", start])
        reply = ask(said, source)
        assert reply.text
        if reply.source is not None:
            assert {d.code for d in compile(reply.source, ENV).diagnostics if d.is_error} <= {"E_STOP_LOSS"}, said
