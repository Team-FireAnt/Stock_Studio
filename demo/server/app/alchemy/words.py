"""이 언어의 낱말. 검사기는 여기서 이름과 타입을 읽고, 편집기는 자동완성과 설명을 읽는다.

v0 표시가 있는 이름은 팀의 v0 명세에 있는 것이라 변수 이름으로 다시 쓸 수 없다. 나머지는 데모에서 더한 것이라,
v0 에서 그 이름을 변수로 쓴 코드가 깨지지 않도록 사용자가 정한 이름을 먼저 본다.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .units import (
    BOOL, DURATION, MARKET, MONEY, NUMBER, POSITION, PRICE, QUANTITY, RATIO, STOCK, STOCKS, STRING, THEME, TIME,
)


@dataclass(frozen=True, slots=True)
class Word:
    """types.ts 의 Word."""

    name: str
    kind: str
    signature: str
    doc: str
    type: str
    v0: bool
    snippet: str
    example: str


def _word(kind: str, name: str, signature: str, doc: str, type_: str, snippet: str, example: str,
          v0: bool = False) -> Word:
    return Word(name, kind, signature, doc, type_, v0, snippet or name, example)


# ---- 봉에서 읽는 값 ------------------------------------------------------------

_FIELDS = [
    # 이름, 타입, 뜻, 예, v0
    ("open", PRICE, "이 봉의 시가. 봉에서 처음 체결된 가격이에요.", "close > open", True),
    ("high", PRICE, "이 봉의 고가. 봉에서 가장 높게 체결된 가격이에요.", "highest(high[1], 20)", True),
    ("low", PRICE, "이 봉의 저가. 봉에서 가장 낮게 체결된 가격이에요.", "lowest(low[1], 10)", True),
    ("close", PRICE, "이 봉의 종가. 봉에서 마지막으로 체결된 가격이에요. close[1]은 바로 앞 봉의 종가예요.", "close > close[1]", True),
    ("volume", QUANTITY, "이 봉의 거래량이에요.", "volume > sma(volume[1], 20) * 3", True),
    ("traded_value", MONEY, "이 봉의 거래대금. 체결가와 수량을 곱해 모두 더한 금액이에요.", "traded_value >= 100000000KRW", True),
    ("bar_open_time", TIME, "봉이 시작한 시각이에요.", "bar_open_time > bar_open_time[1]", True),
    ("bar_close_time", TIME, "봉이 닫힌 시각이에요.", "bar_close_time > bar_open_time", True),
    ("prev_day_close", PRICE, "직전 거래일의 정규장 종가예요.", "open > prev_day_close", True),
    ("reference_price", PRICE, "그날의 기준가예요. 권리락이 있는 날은 전 거래일 종가와 다를 수 있어요.", "close > reference_price", True),
    ("change_from_prev_close_pct", RATIO, "전 거래일 종가보다 얼마나 올랐거나 내렸는지 나타내는 등락률이에요.", "change_from_prev_close_pct >= 3%",
     True),
    ("day_open", PRICE, "오늘 정규장의 시가예요.", "close > day_open", True),
    ("day_high", PRICE, "오늘 지금까지의 고가예요. day_high[1]은 오늘 한 봉 앞까지의 고가이고, 어제 고가는 아니에요.", "close == day_high", True),
    ("day_low", PRICE, "오늘 지금까지의 저가예요.", "close == day_low", True),
    ("day_volume", QUANTITY, "오늘 지금까지의 누적 거래량이에요.", "day_volume > 1000000shares", True),
    ("day_traded_value", MONEY, "오늘 지금까지의 누적 거래대금이에요.", "day_traded_value > 10000000000KRW", True),
    ("vwap", PRICE, "오늘 지금까지 체결된 가격의 평균이에요. 많이 체결된 가격일수록 크게 쳐요.", "crosses_above(close, vwap)", False),
    ("upper_limit_price", PRICE, "오늘의 상한가예요. 직전 종가로 계산해요.", "close == upper_limit_price", False),
    ("lower_limit_price", PRICE, "오늘의 하한가예요. 직전 종가로 계산해요.", "close > lower_limit_price", False),
]
FIELDS: dict[str, str] = {name: type_ for name, type_, *_ in _FIELDS}

STOCK_TEXTS = ("ticker", "exchange")  # 종목 이름 뒤에 붙이는 글자 값
POSITION_FIELDS = {"quantity": QUANTITY, "avg_price": PRICE, "return_pct": RATIO, "held": DURATION}
MARKETS = {"kospi": "KOSPI", "kosdaq": "KOSDAQ"}
MARKET_FIELD = "change_from_prev_close_pct"

_MORE_FIELDS = [
    _word("field", "stock.ticker", "stock.ticker", "차트에 띄운 종목의 종목코드예요.", STRING, "", 'stock.ticker == "005930"', True),
    _word("field", "stock.exchange", "stock.exchange", '상장된 거래소예요. 언제나 "KRX"예요.', STRING, "", 'stock.exchange == "KRX"',
          True),
    _word("field", "market.name", "market.name", '종목이 속한 시장이에요. "KOSPI"나 "KOSDAQ"이에요.', STRING, "",
          'market.name == "KOSPI"', True),
    _word("field", "suppliers", "종목.suppliers", "지식 그래프에서 이 회사에 납품하는 회사들을 가져와요.", STOCKS, "",
          "targets = leader.suppliers"),
    _word("field", "members", 'theme("이름").members', "테마에 속한 종목들이에요.", STOCKS, "", 'targets = theme("HBM").members'),
    _word("field", "quantity", "position(종목).quantity", "갖고 있는 수량이에요. 없으면 0주예요.", QUANTITY, "",
          "position(target).quantity > 0shares"),
    _word("field", "avg_price", "position(종목).avg_price", "평균 매입가예요. 갖고 있지 않으면 값이 없어요.", PRICE, "",
          "close < position(target).avg_price"),
    _word("field", "return_pct", "position(종목).return_pct", "산 가격과 비교한 수익률이에요. 갖고 있지 않으면 값이 없어요.", RATIO, "",
          "position(target).return_pct >= 2%"),
    _word("field", "held", "position(종목).held", "산 뒤로 지난 시간이에요. 갖고 있지 않으면 값이 없어요.", DURATION, "",
          "position(target).held >= 30m"),
]

# ---- 함수 -------------------------------------------------------------------

# 이름 → 인자의 이름. 인자는 순서대로 쓰거나 이름을 붙여 쓴다
FUNCTIONS: dict[str, tuple[str, ...]] = {
    "sma": ("series", "bars"), "highest": ("series", "bars"), "lowest": ("series", "bars"),
    "crosses_above": ("a", "b"), "crosses_below": ("a", "b"),
    "ema": ("series", "bars"), "rsi": ("series", "bars"), "stdev": ("series", "bars"),
    "abs": ("x",), "min": ("a", "b"), "max": ("a", "b"), "tick_size": ("price",),
    "within": ("condition", "time"), "between_time": ("start", "end"),
    "holding": ("stock",), "position": ("stock",),
    "stock": ("name",), "theme": ("name",), "top": ("stocks", "count", "by"), "count": ("stocks",),
}
_FUNCTIONS = [
    _word("function", "sma", "sma(값, 봉 수)", "최근 n봉의 평균이에요. 지금 봉을 빼려면 volume[1]처럼 값 뒤에 [1]을 붙여요.",
          "Price, Quantity", "sma(${1:close}, ${2:20})", "sma(close, 20)", True),
    _word("function", "highest", "highest(값, 봉 수)", "최근 n봉에서 가장 큰 값이에요. 직전 봉까지만 보려면 high[1]처럼 써요.", "Price, Quantity",
          "highest(${1:high[1]}, ${2:20})", "close > highest(high[1], 20)", True),
    _word("function", "lowest", "lowest(값, 봉 수)", "최근 n봉에서 가장 작은 값이에요.", "Price, Quantity",
          "lowest(${1:low[1]}, ${2:20})", "close < lowest(low[1], 10)", True),
    _word("function", "crosses_above", "crosses_above(a, b)", "바로 앞 봉에서는 a가 b 이하였고 이번 봉에서 b를 넘어섰을 때만 참이에요.", BOOL,
          "crosses_above(${1:close}, ${2:sma(close, 20)})", "crosses_above(close, highest(high[1], 20))", True),
    _word("function", "crosses_below", "crosses_below(a, b)", "바로 앞 봉에서는 a가 b 이상이었고 이번 봉에서 b 아래로 내려갔을 때만 참이에요.", BOOL,
          "crosses_below(${1:close}, ${2:sma(close, 20)})", "crosses_below(close, sma(close, 20))", True),
    _word("function", "ema", "ema(값, 봉 수)", "최근 값일수록 크게 치는 이동평균이에요.", "값과 같은 단위", "ema(${1:close}, ${2:12})",
          "ema(close, 12) > ema(close, 26)"),
    _word("function", "rsi", "rsi(값, 봉 수)", "오른 폭과 내린 폭을 비교한 0~100의 숫자예요. 높을수록 많이 올랐어요.", NUMBER,
          "rsi(${1:close}, ${2:14})", "rsi(close, 14) < 30"),
    _word("function", "stdev", "stdev(값, 봉 수)", "최근 n봉의 표준편차예요. 값이 얼마나 출렁이는지 나타내요.", "값과 같은 단위",
          "stdev(${1:close}, ${2:20})", "close > sma(close, 20) + stdev(close, 20) * 2"),
    _word("function", "abs", "abs(값)", "부호를 뗀 크기예요.", "값과 같은 단위", "abs(${1:close - open})",
          "abs(close - open) > 1000KRW"),
    _word("function", "min", "min(a, b)", "둘 가운데 작은 값이에요.", "값과 같은 단위", "min(${1:open}, ${2:close})",
          "min(open, close)"),
    _word("function", "max", "max(a, b)", "둘 가운데 큰 값이에요.", "값과 같은 단위", "max(${1:open}, ${2:close})",
          "max(open, close)"),
    _word("function", "tick_size", "tick_size(가격)", "그 가격에서 쓰는 호가 단위예요.", PRICE, "tick_size(${1:close})",
          "close - open > tick_size(close) * 3"),
    _word("function", "within", "within(조건, 시간)", "최근 그 시간 안에 조건이 참인 봉이 있었는지 봐요.", BOOL, "within(${1:조건}, ${2:10m})",
          "within(trigger, 10m)"),
    _word("function", "between_time", 'between_time("09:05", "14:50")', "봉이 닫힌 시각이 이 사이인지 봐요. 양끝을 포함해요.", BOOL,
          'between_time("${1:09:05}", "${2:14:50}")', 'between_time("09:05", "14:50")'),
    _word("function", "holding", "holding(종목)", "이 전략이 그 종목을 갖고 있는지 봐요. 주문이 나가 있는 동안도 참이에요.", BOOL,
          "holding(${1:target})", "not holding(target)"),
    _word("function", "position", "position(종목)", "보유 상태예요. 뒤에 .quantity .avg_price .return_pct .held를 붙여 읽어요.",
          POSITION, "position(${1:target}).${2:return_pct}", "position(target).return_pct"),
    _word("function", "stock", 'stock("종목명")', "종목명이나 종목코드로 종목을 정해요.", STOCK, 'stock("${1:SK하이닉스}")',
          'target = stock("한미반도체")'),
    _word("function", "theme", 'theme("이름")', "테마를 찾아요. 뒤에 .members를 붙이면 종목들이 나와요.", THEME, 'theme("${1:HBM}").members',
          'theme("HBM").members'),
    _word("function", "top", "top(종목 묶음, 개수, by=값)", "값이 큰 순서로 몇 종목만 골라요.", STOCKS,
          "top(${1:picks}, ${2:2}, by=${3:volume})", "buy(top(picks, 2, by=volume), 10shares)"),
    _word("function", "count", "count(종목 묶음)", "묶음에 든 종목의 수예요.", NUMBER, "count(${1:picks})", "count(picks) >= 3"),
]

# ---- 주문, 청산, 차트 문장 --------------------------------------------------------

# 이름 → (인자의 이름, 꼭 써야 하는 인자의 수)
ACTIONS: dict[str, tuple[tuple[str, ...], int]] = {
    "buy": (("target", "amount", "max_slip"), 2),
    "sell": (("target", "amount", "max_slip", "if_unfilled"), 1),
    "take_profit": (("target", "rate", "max_slip", "if_unfilled"), 2),
    "stop_loss": (("target", "rate", "max_slip", "if_unfilled"), 2),
    "max_hold": (("target", "time", "max_slip", "if_unfilled"), 2),
    "plot": (("value", "name", "color"), 1),
    "hline": (("value", "name", "color"), 1),
    "highlight": (("condition", "color", "name"), 1),
    "mark": (("condition", "text", "color"), 1),
    "alert": (("condition", "text"), 2),
}
ORDERS = ("buy", "sell")
EXITS = ("take_profit", "stop_loss", "max_hold")
CHARTS = ("plot", "hline", "highlight", "mark", "alert")
_ACTIONS = [
    _word("action", "buy", "buy(종목, 수량이나 금액, max_slip=0.5%)",
          "조건이 맞을 때 사요. if 안에만 쓸 수 있고, 신호가 난 가격보다 max_slip 넘게 비싸면 사지 않아요.", "",
          "buy(${1:target}, ${2:10shares}, max_slip=${3:0.5%})", "buy(target, 10shares)"),
    _word("action", "sell", "sell(종목, 수량이나 비율)", "갖고 있는 것을 팔아요. 수량을 안 쓰면 모두 팔아요. if 안에만 쓸 수 있어요.", "",
          "sell(${1:target})", "sell(target, 50%)"),
    _word("action", "take_profit", "take_profit(종목, 3%)", "산 가격보다 그만큼 오르면 모두 팔아요. 봉이 닫히기를 기다리지 않고 체결마다 봐요. 1분봉만 있는 시세에서는 1분봉이 끝날 때마다 봐요.", "",
          "take_profit(${1:target}, ${2:3%})", "take_profit(target, 3%)"),
    _word("action", "stop_loss", "stop_loss(종목, 1.5%)", "산 가격보다 그만큼 내리면 모두 팔아요. 사는 종목에는 꼭 있어야 해요.", "",
          "stop_loss(${1:target}, ${2:1.5%})", "stop_loss(target, 1.5%)"),
    _word("action", "max_hold", "max_hold(종목, 60m)", "산 지 그 시간이 지나면 모두 팔아요.", "", "max_hold(${1:target}, ${2:60m})",
          "max_hold(target, 60m)"),
    _word("action", "plot", 'plot(값, name="이름", color=orange)', "값을 선으로 그려요. 가격은 봉 위에, 다른 단위는 아래 칸에 그려요.", "",
          'plot(${1:sma(close, 20)}, name="${2:20봉 평균}", color=${3:orange})',
          'plot(sma(close, 20), name="20봉 평균", color=orange)'),
    _word("action", "hline", "hline(70000KRW, color=gray)", "가로선을 그어요. 변하지 않는 값만 쓸 수 있어요.", "",
          "hline(${1:70000KRW}, color=${2:gray})", "hline(70000KRW, color=gray)"),
    _word("action", "highlight", "highlight(조건, color=yellow)", "조건이 참인 봉의 배경을 칠해요.", "",
          "highlight(${1:조건}, color=${2:yellow})", "highlight(trigger, color=yellow)"),
    _word("action", "mark", 'mark(조건, text="돌파", color=red)', "조건이 참인 봉에 표시를 붙여요.", "",
          'mark(${1:조건}, text="${2:돌파}", color=${3:red})', 'mark(crosses_above(close, vwap), text="돌파", color=red)'),
    _word("action", "alert", 'alert(조건, "하이닉스 급등")', "조건이 거짓에서 참으로 바뀔 때 알려 줘요.", "", 'alert(${1:조건}, "${2:알릴 말}")',
          'alert(trigger, "하이닉스 급등")'),
]

# 함수와 문장을 부르는 예
EXAMPLES: dict[str, str] = {w.name: w.example for w in (*_FUNCTIONS, *_ACTIONS)}
# 빠진 인자를 알려 줄 때 부르는 말
PARAMETERS: dict[str, str] = {
    "series": "값", "bars": "봉 수", "a": "첫 번째 값", "b": "두 번째 값", "x": "값", "price": "가격", "condition": "조건",
    "time": "시간", "start": "시작하는 시각", "end": "끝나는 시각", "stock": "종목", "name": "이름", "stocks": "종목 묶음",
    "count": "종목 수", "by": "순서를 매길 값(by)", "target": "종목", "amount": "수량", "rate": "비율", "value": "값",
    "text": "알릴 말",
}

OPTIONS = ("by", "max_slip", "if_unfilled", "name", "text", "color")  # `color=red` 처럼 이름을 붙여 쓰는 인자

# ---- 나머지 ------------------------------------------------------------------

COLORS = ("red", "blue", "green", "orange", "yellow", "purple", "pink", "teal", "gray")
COLOR_NAMES = dict(zip(COLORS, ("빨간색", "파란색", "초록색", "주황색", "노란색", "보라색", "분홍색", "청록색", "회색"), strict=True))
UNFILLED = ("alert", "reprice")
GUARDS = {"daily_loss_limit": "하루 손실", "daily_buy_limit": "하루 매수 금액", "max_order_amount": "주문 한 건의 금액"}

_KEYWORDS = [
    _word("keyword", "on", "on bar_close(1m) { }", "봉이 닫힐 때마다 { } 안을 한 번 실행해요. 한 파일에 하나만 써요.", "",
          "on bar_close(${1:1m}) {\n    ${2}\n}", "on bar_close(1m) { signal up = close > open }", True),
    _word("keyword", "bar_close", "bar_close(1m)", "봉이 닫히는 때예요. 1m은 1분봉, 5m은 5분봉이에요.", "", "bar_close(${1:1m})",
          "on bar_close(5m) { }", True),
    _word("keyword", "signal", "signal 이름 = 조건", "조건이 참인 봉마다 신호를 내보내요.", "", "signal ${1:up} = ${2:close > open}",
          "signal up = close > open", True),
    _word("keyword", "and", "조건 and 조건", "둘 다 참일 때 참이에요.", BOOL, "", "close > open and volume > 1000shares", True),
    _word("keyword", "or", "조건 or 조건", "하나라도 참이면 참이에요.", BOOL, "", "close > day_high or close < day_low", True),
    _word("keyword", "not", "not 조건", "참과 거짓을 뒤집어요.", BOOL, "", "not holding(target)", True),
    _word("keyword", "true", "true", "참이에요.", BOOL, "", "true", True),
    _word("keyword", "false", "false", "거짓이에요.", BOOL, "", "false", True),
    _word("keyword", "strategy", 'strategy "이름"', "전략의 이름이에요. 맨 위에 한 번 써요.", "", 'strategy "${1:전략 이름}"',
          'strategy "하이닉스 따라 사기"'),
    _word("keyword", "guard", "guard daily_loss_limit = 30000KRW", "이 전략에만 거는 한도예요. 거래 헌법과 같거나 더 엄격해야 해요.", "",
          "guard ${1:daily_loss_limit} = ${2:30000KRW}", "guard daily_loss_limit = 30000KRW"),
    _word("keyword", "fn", "fn 이름(인자) = 식", "자주 쓰는 식에 이름을 붙여요. 부른 자리에 그대로 펼쳐져요.", "",
          "fn ${1:gap}(${2:a, b}) = ${3:(a - b) / b}", "fn gap(a, b) = (a - b) / b"),
    _word("keyword", "if", "if 조건 { }", "조건이 참일 때만 { } 안을 실행해요. 값이 없으면 실행하지 않아요.", "", "if ${1:조건} {\n    ${2}\n}",
          "if entry and not holding(target) { buy(target, 10shares) }"),
    _word("keyword", "where", "종목 묶음 where 조건", "조건에 맞는 종목만 골라요. 조건 안의 close, volume은 종목마다 그 종목의 값이에요.", STOCKS,
          "where ${1:volume > 1000shares}", "targets where volume > sma(volume[1], 20) * 3"),
]
_OBJECTS = [
    _word("object", "stock", "stock", "차트에 띄운 종목이에요. where 안에서는 지금 살펴보는 종목이에요.", STOCK, "", "buy(stock, 10shares)",
          True),
    _word("object", "market", "market.name", "차트에 띄운 종목이 속한 시장이에요.", MARKET, "market.name", 'market.name == "KOSDAQ"',
          True),
    _word("object", "kospi", "kospi.change_from_prev_close_pct", "코스피예요. 전날 대비 등락률을 읽어요.", MARKET,
          "kospi.change_from_prev_close_pct", "kospi.change_from_prev_close_pct > 0%"),
    _word("object", "kosdaq", "kosdaq.change_from_prev_close_pct", "코스닥이에요. 전날 대비 등락률을 읽어요.", MARKET,
          "kosdaq.change_from_prev_close_pct", "kosdaq.change_from_prev_close_pct > 0%"),
]
_PARAMS = [
    _word("param", "max_slip", "max_slip=0.5%", "신호가 난 가격보다 이만큼 넘게 불리하면 거래하지 않아요. 안 쓰면 살 때는 0.5%, 팔 때는 1%예요.", RATIO,
          "max_slip=${1:0.5%}", "buy(target, 10shares, max_slip=0.5%)"),
    _word("param", "if_unfilled", "if_unfilled=reprice", "팔리지 않으면 어떻게 할지 정해요. alert는 알리기만 하고 reprice는 가격을 고쳐 다시 주문해요.",
          "", "if_unfilled=${1:reprice}", "stop_loss(target, 1.5%, if_unfilled=reprice)"),
    _word("param", "by", "by=volume", "top이 순서를 매길 값이에요. 큰 순서로 골라요.", "", "by=${1:volume}", "top(picks, 2, by=volume)"),
    _word("param", "name", 'name="20봉 평균"', "차트에 보이는 이름이에요.", STRING, 'name="${1:20봉 평균}"',
          'plot(sma(close, 20), name="20봉 평균")'),
    _word("param", "text", 'text="돌파"', "표시에 붙일 짧은 글이에요.", STRING, 'text="${1:돌파}"', 'mark(close > open, text="양봉")'),
    _word("param", "color", "color=orange", "그림의 색이에요.", "", "color=${1:orange}", "highlight(trigger, color=yellow)"),
    *(_word("param", name, f"guard {name} = {amount}", f"{label}의 한도예요. 거래 헌법과 같거나 더 엄격해야 해요.", MONEY,
            f"{name} = ${{1:{amount}}}", f"guard {name} = {amount}")
      for (name, label), amount in zip(GUARDS.items(), ("30000KRW", "1000000KRW", "500000KRW"), strict=True)),
]
WORDS: tuple[Word, ...] = (
    *_KEYWORDS, *_OBJECTS, *(_word("field", n, n, doc, t, "", example, v0) for n, t, doc, example, v0 in _FIELDS),
    *_MORE_FIELDS, *_FUNCTIONS, *_ACTIONS, *_PARAMS,
    *(_word("color", c, c, f"{COLOR_NAMES[c]}이에요.", "", "", f"color={c}") for c in COLORS),
)

# 변수로 다시 정할 수 없는 이름. v0 명세의 필드, 함수, 객체, 핸들러다
RESERVED: dict[str, str] = {
    w.name: w.doc for w in WORDS if w.v0 and w.kind in ("field", "function", "object") and "." not in w.name
} | {"bar_close": "봉이 닫히는 때예요."}

# ---- 이 언어에 없는 것 -----------------------------------------------------------

# 이름 → (왜 없는지, 대신 무엇을 쓰는지)
UNSUPPORTED: dict[str, tuple[str, str]] = {
    "stock.vi": ("VI 발동과 해제는 아직 모으지 않아서 쓸 수 없어요.", "급하게 오른 것은 change_from_prev_close_pct나 close / close[5]로 볼 수 있어요."),
    "market.sidecar": ("사이드카 정보는 아직 모으지 않아서 쓸 수 없어요.", "시장의 움직임은 kospi.change_from_prev_close_pct로 볼 수 있어요."),
    "market.circuit_breaker": ("서킷브레이커 정보는 아직 모으지 않아서 쓸 수 없어요.", "시장의 움직임은 kospi.change_from_prev_close_pct로 볼 수 있어요."),
    "stock.reason": ("오른 이유는 그래프에 늦게 들어와서 조건으로 쓸 수 없어요.", "종목 화면의 분석 탭에서 그날 있던 일을 확인하고, 코드에는 등락률과 거래량을 쓰세요."),
    "stock.disclosure": ("공시는 아직 조건으로 쓸 수 없어요.", "공시 뒤의 움직임은 거래량이나 등락률로 볼 수 있어요."),
    "stock.news": ("뉴스는 아직 조건으로 쓸 수 없어요.", "뉴스 뒤의 움직임은 거래량이나 등락률로 볼 수 있어요."),
    "stock.theme_peers": ("theme_peers는 아직 없어요.", '테마 이름을 알면 theme("HBM").members를 쓰세요.'),
    "account": ("계좌의 값은 코드에서 읽을 수 없어요.", "하루 손실 한도는 guard daily_loss_limit = 30000KRW처럼 걸 수 있어요."),
    "best_bid": ("호가는 아직 코드에서 읽을 수 없어요.", "마지막 체결가 close를 쓰세요."),
    "best_ask": ("호가는 아직 코드에서 읽을 수 없어요.", "마지막 체결가 close를 쓰세요."),
    "event_count": ("사건의 수를 세는 함수는 아직 없어요.", "조건이 최근에 참이었는지는 within(조건, 10m)으로 볼 수 있어요."),
    "contains_stock": ("contains_stock은 아직 없어요.", "묶음에서 고르려면 where를 쓰세요."),
    "macd": ("macd 함수는 아직 없어요.", "MACD 선은 ema(close, 12) - ema(close, 26)으로 구할 수 있어요."),
    "bollinger": ("볼린저 밴드 함수는 아직 없어요.", "위쪽 선은 sma(close, 20) + stdev(close, 20) * 2로 구할 수 있어요."),
    "sum": ("합계를 구하는 함수는 아직 없어요.", "20봉의 합은 sma(volume, 20) * 20으로 구할 수 있어요."),
}
# 다른 이름 → 이 언어의 이름. 고칠 코드를 바로 넣어 준다
RENAMED: dict[str, str] = {
    "change_from_prev_close": "change_from_prev_close_pct", "stock_count": "count", "plot_marker": "mark",
    "shares": "quantity", "avg_entry_price": "avg_price",
}
# 다른 언어나 우리말로 적은 이름 → 이 언어의 이름. 없는 이름의 후보를 찾을 때만 쓴다
OTHER_NAMES: dict[str, str] = {
    "avg": "sma", "average": "sma", "mean": "sma", "ma": "sma", "moving_average": "sma", "이동평균": "sma", "이평": "sma",
    "지수이동평균": "ema", "std": "stdev", "표준편차": "stdev", "max_of": "highest", "min_of": "lowest", "hhv": "highest",
    "llv": "lowest", "최고가": "highest", "최저가": "lowest", "len": "count", "size": "count",
    "crossover": "crosses_above", "crossup": "crosses_above", "crossunder": "crosses_below",
    "crossdown": "crosses_below", "c": "close", "price": "close", "last": "close", "last_price": "close",
    "close_price": "close", "closing_price": "close", "종가": "close", "현재가": "close", "o": "open",
    "open_price": "open", "시가": "open",
    "h": "high", "high_price": "high", "고가": "high", "l": "low", "low_price": "low", "저가": "low",
    "v": "volume", "vol": "volume", "거래량": "volume", "amount": "traded_value", "turnover": "traded_value",
    "거래대금": "traded_value", "change_pct": "change_from_prev_close_pct", "change_rate": "change_from_prev_close_pct",
    "등락률": "change_from_prev_close_pct", "코스피": "kospi", "코스닥": "kosdaq", "공급사": "suppliers", "매수": "buy", "매도": "sell",
    "tp": "take_profit", "익절": "take_profit", "sl": "stop_loss", "손절": "stop_loss", "보유": "holding", "알림": "alert",
}


def dictionary() -> list[dict[str, Any]]:
    """자동완성과 설명에 쓰는 낱말. types.ts 의 Word[]."""
    return [asdict(w) for w in WORDS]
