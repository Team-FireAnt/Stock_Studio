"""검사를 마친 값을 한국어로 부른다. "종가", "최근 20봉 최고가", "거래량의 3배". 조건을 읽는 문장은 phrases.py 가 이 이름으로 만든다.

소스에 바로 적은 숫자는 Chip 으로 넣는다. 화면에서 그 숫자를 누르면 소스의 그 자리만 바뀐다. 상수에 이름을 붙였으면 이름을
정한 자리를 가리킨다.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from ..contracts import MICRO, Chip
from .korean import decimal, josa, money, percent, price, shares
from .nodes import Expr, Literal, Unary
from .source import Source, show
from .units import BOOL, DURATION, KRW, MARKET, MONEY, NUMBER, PRICE, QUANTITY, RATIO, STRING
from .values import WINDOWS, Value, base, base_list, is_change

Parts = list[str | Chip]

FIELD_NAMES = {
    "open": "시가", "high": "고가", "low": "저가", "close": "종가", "volume": "거래량", "traded_value": "거래대금",
    "bar_open_time": "봉이 시작한 시각", "bar_close_time": "봉이 닫힌 시각", "prev_day_close": "전날 종가", "reference_price": "기준가",
    "change_from_prev_close_pct": "전날 대비 등락률", "day_open": "오늘 시가", "day_high": "오늘 고가", "day_low": "오늘 저가",
    "day_volume": "오늘 거래량", "day_traded_value": "오늘 거래대금", "vwap": "오늘 평균 체결가", "upper_limit_price": "상한가",
    "lower_limit_price": "하한가", "quantity": "보유 수량", "avg_price": "평균 매입가", "return_pct": "수익률", "held": "보유한 시간",
    "ticker": "종목코드", "exchange": "거래소", "market": "시장",
}
MARKET_NAMES = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}
_RUNNING = ("day_high", "day_low", "day_volume", "day_traded_value", "vwap")  # 그 봉까지 쌓은 값
_WINDOWS = {"sma": "평균", "ema": "지수평균", "stdev": "표준편차", "rsi": "RSI", "highest": "최댓값", "lowest": "최솟값"}
_CHIP_KINDS = {NUMBER: "number", RATIO: "ratio", KRW: "krw", PRICE: "krw", MONEY: "krw", QUANTITY: "shares",
               DURATION: "minutes"}
SIGNS = {"add": (" + ", 1), "sub": (" - ", 1), "mul": (" × ", 2), "div": (" ÷ ", 2)}
# 연산 → (앞의 값에 붙는 조사, 뒤의 값에 붙는 조사, 끝맺는 말)
_WORDS = {"add": ("에/에", "을/를", "더한 값"), "sub": ("에서/에서", "을/를", "뺀 값"), "mul": ("에/에", "을/를", "곱한 값"),
          "div": ("을/를", "으로/로", "나눈 값")}
_BIG = 100_000_000 * MICRO  # 1억 원부터는 0 을 세지 않게 "10억원"으로 쓴다
NOBODY = ""  # 앞에서 부른 종목이 없다. None 은 where 안에서 살펴보는 종목이다
# 이보다 길거나 여러 겹인 식은 풀어 쓰지 않고, 사용자가 붙인 이름이나 소스 글자를 그대로 보여 준다
LONG, DEEP = 60, 5


def said(parts: Iterable[str | Chip]) -> str:
    """이어 붙인 문장."""
    return "".join(p if isinstance(p, str) else p.text for p in parts)


def join(*pieces: str | Chip | Parts) -> Parts:
    """조각을 이어 붙인다. 글자끼리는 하나로 합친다."""
    out: Parts = []
    for piece in pieces:
        for part in piece if isinstance(piece, list) else [piece]:
            if isinstance(part, str) and out and isinstance(out[-1], str):
                out[-1] += part
            elif part:
                out.append(part)
    return out


def tail(parts: Parts, pair: str) -> Parts:
    """맨 뒤에 알맞은 조사를 붙인다."""
    text = said(parts)
    return join(parts, josa(text, pair)[len(text):])


def amount(micro: Any, type_: str) -> str:
    """값 하나를 단위까지 붙여 쓴다."""
    if type_ == RATIO:
        return percent(micro, 4)
    if type_ in (PRICE, MONEY, KRW):
        return money(micro) if abs(micro) >= _BIG else price(micro)
    if type_ == QUANTITY:
        return shares(micro)
    return decimal(micro) + ("분" if type_ == DURATION else "")


class Nouns:
    def __init__(self, source: Source, universe: Any, chart: str | None):
        """chart 는 종목을 정하지 않은 프로그램이 묶인 종목. 어떤 종목에나 쓰는 코드라 이름을 부르지 않는다."""
        self._source = source
        self._universe = universe
        self._chart = chart
        self._member = ""  # where 안의 조건을 읽는 동안 그 묶음을 부르는 말
        self._said: str | None = NOBODY  # 한 문장 안에서 이미 부른 종목
        self._depth = 0
        self.names: dict[Value, str] = {}  # 소스에서 이름을 붙인 값

    def stock(self, symbol: str | None) -> str:
        """종목명. 차트에 띄운 종목이면 빈 글자."""
        return self._member if symbol is None else "" if symbol == self._chart else self._universe.name(symbol)

    @contextmanager
    def about(self, stocks: Value | None) -> Iterator[None]:
        """이 묶음의 종목마다 보는 조건을 읽는다. "SK하이닉스 공급사 거래량이 …" 처럼 묶음의 이름이 주어가 된다."""
        outer, self._member = self._member, said(self.group(base(stocks))) if stocks else ""
        yield
        self._member = outer

    # ---- 고칠 수 있는 값 --------------------------------------------------------

    def chip(self, value: Value, text: str | None = None, kind: str | None = None, *, signed: bool = True) -> Parts:
        """상수 하나. signed 가 거짓이면 빼기를 "내림"처럼 말로 풀어 쓴 자리라서 빼기 뒤의 숫자만 보이고 고친다."""
        if text is None and value.type == STRING:
            text, kind = value.const, kind or "text"
        elif text is None:
            text = amount(value.const if signed else abs(value.const), value.type)
        node = value.node
        number = node.operand if isinstance(node, Unary) else node
        if not isinstance(number, Literal):  # 계산해서 나온 상수는 고칠 자리가 하나가 아니다
            return [text]
        span = (node if signed else number).span
        return [Chip(text, kind or _CHIP_KINDS[value.type], span, self._source.cut(span))]

    def colored(self, node: Expr, name: str) -> Chip:
        """소스에 적은 색 이름."""
        return Chip(name, "color", node.span, self._source.cut(node.span))

    def bars(self, value: Value) -> Parts:
        return self.chip(value, decimal(value.const) + "봉", "bars")

    # ---- 값 -----------------------------------------------------------------

    def noun(self, value: Value, known: str | None = NOBODY, *, rank: int = 0) -> Parts:
        """값의 이름. known 은 앞에서 이미 부른 종목이라 다시 부르지 않는다. rank 는 바깥 연산의 순위다."""
        if value.const is not None:
            return [("참" if value.const else "거짓")] if value.type == BOOL else self.chip(value)
        self._depth += 1
        parts = self._noun(value, known, rank) if self._depth <= DEEP else []
        self._depth -= 1
        return parts if parts and len(said(parts)) <= LONG else [self._as_written(value)]

    def _as_written(self, value: Value) -> str:
        return self.names.get(value) or show(self._source.cut(value.span), LONG)

    def _noun(self, value: Value, known: str | None, rank: int) -> Parts:
        op, args = value.op, value.args
        match op:
            case "field":
                symbol, name, lag = value.data
                return join(self._owner(symbol, known), self._ago(lag, value.given, name), FIELD_NAMES[name])
            case "text" | "position":
                return join(self._owner(value.data[0], known), FIELD_NAMES[value.data[1]])
            case "index":
                return [MARKET_NAMES[value.data]
                        + ("" if value.type == MARKET else " " + FIELD_NAMES["change_from_prev_close_pct"])]
            case "lag":
                return join(self._ago(value.data, value.given), self.noun(args[0], known, rank=9))
            case "div" if is_change(value):
                now, before = args[0].args
                rate = "등락률" if before.type in (PRICE, KRW) else "증감률"
                return join(tail(self.noun(now, known, rank=9), "의/의"), " ",
                            self.noun(before, symbol_of(now), rank=9), f" 대비 {rate}")
            case "add" | "sub" | "mul" | "div":
                return self._arithmetic(value, known, rank)
            case "neg":
                return join("-", self.noun(args[0], known, rank=9))
            case "abs" if args[0].op == "sub":
                a, b = self._both(args[0].args, known, rank=1)
                return join(tail(a, "과/와"), " ", b, "의 차이")
            case "abs":
                return join(self.noun(args[0], known, rank=9), "의 크기")
            case "min" | "max":
                a, b = self._both(args, known)
                return join(tail(a, "과/와"), " ", b, " 가운데 ", "작은 값" if op == "min" else "큰 값")
            case "tick_size":
                return join(self.noun(args[0], known, rank=9), " 호가 단위")
            case "count":
                some = args[0].op == "where"
                return join(self.group(base(args[0]) if some else args[0]), " 가운데 조건에 맞는 종목의 수" if some else "의 수")
        return self._window(value, known) if op in WINDOWS else []

    def _arithmetic(self, value: Value, known: str | None, rank: int) -> Parts:
        """사칙연산. 간단하면 "고가에서 저가를 뺀 값"처럼 말로 쓰고, 여러 번 겹치면 "(고가 + 저가) ÷ 2"처럼 기호로 쓴다."""
        if value.op == "mul" and (found := times_of(value)):
            times, whole = found
            if whole.op not in SIGNS:
                return join(self.noun(whole, known, rank=9), "의 ", self.chip(times),
                            "배" if times.type == NUMBER else "")
        elif rank == 0 and not any(v.op in SIGNS and not times_of(v) for v in value.args):
            first, second, ending = _WORDS[value.op]
            left, right = self._both(value.args, known, rank=1)
            return join(tail(left, first), " ", tail(right, second), " ", ending)
        symbol, own = SIGNS[value.op]
        left, right = self._both(value.args, known, rank=own, more=value.op in ("sub", "div"))
        return join("(", left, symbol, right, ")") if own < rank else join(left, symbol, right)

    def _both(self, values: tuple[Value, Value], known: str | None, *, rank: int = 0,
              more: bool = False) -> tuple[Parts, Parts]:
        """나란히 쓰는 두 값. 종목이 같으면 뒤에서는 부르지 않는다. more 는 뒤의 값을 더 세게 묶어야 하는지."""
        a, b = values
        of = symbol_of(a)
        return self.noun(a, known, rank=rank), self.noun(b, known if of == NOBODY else of, rank=rank + more)

    # ---- 값의 부분 --------------------------------------------------------------

    def _owner(self, symbol: str | None, known: str | None) -> str:
        name = "" if symbol in (known, self._said) else self.stock(symbol)
        return name and name + " "

    def _ago(self, lag: int, given: tuple[Value, ...], name: str = "") -> Parts:
        """몇 봉 전의 값인지. name 은 그 값의 필드다."""
        if lag == 0:
            return []
        until = "까지의 " if name in _RUNNING else "의 " if " " in FIELD_NAMES.get(name, "") else " "
        if lag == 1:
            return ["직전 봉" + until]
        return join(self.bars(given[0]) if len(given) == 1 else f"{lag}봉", " 전" + until)

    def _window(self, value: Value, known: str | None = NOBODY, *, same_as: str = "") -> Parts:
        """이동평균과 최고·최저. same_as 는 앞에서 이미 말한 값이라 "거래량이 최근 20봉 평균의 3배"처럼 줄여 쓴다."""
        op, (series,), bars = value.op, value.args, self.bars(value.given[0])
        if series.op != "field" or series.data[2] > 1:
            return join(tail(self.noun(series, known, rank=9), "의/의"), " ", bars, " ", _WINDOWS[op])
        symbol, name, lag = series.data
        if op in ("highest", "lowest"):
            when = "직전 " if lag else "최근 "  # 지금 봉을 빼고 보는지
        else:
            when = "최근 " if lag else ""
        return join(self._owner(symbol, known), when, bars, " ",
                    _WINDOWS[op] if name == same_as else _window_name(op, name, series.type))

    def short(self, value: Value) -> str:
        """신호등의 짧은 글에서 값을 부르는 말. 상수는 값만 보이면 되므로 부르지 않는다."""
        if value.const is not None:
            return ""
        if value.op in WINDOWS and value.args[0].op == "field":
            name = _window_name(value.op, value.args[0].data[1], value.args[0].type)
            return name if value.op in ("highest", "lowest") else f"{value.data}봉 {name}"
        return said(self.noun(value, symbol_of(value)))

    def group(self, value: Value) -> Parts:
        """종목이나 종목 묶음."""
        if value.op == "stock":
            return [self.stock(value.data) or "이 종목"]
        if value.op == "where":
            return ["조건에 맞는 종목"]
        if value.op == "top":
            stocks, order = value.args
            more = {QUANTITY: "많은", MONEY: "많은", DURATION: "긴"}.get(order.type, "높은")
            return join(tail(self.group(stocks), "을/를"), " ", tail(self.noun(order), "이/가"), f" {more} 순서로 ",
                        self.chip(value.given[0]), "종목까지")
        stocks = value.data
        if stocks.kind == "suppliers":
            return [f"{self._universe.name(stocks.of)} 공급사"]
        if stocks.kind == "theme":
            return [f"{stocks.of} 테마 종목"]
        names = [self._universe.name(s) for s, _ in base_list(value).members]
        return [", ".join(names) if len(names) <= 3 else f"{names[0]} 외 {len(names) - 1}종목"]


def _window_name(op: str, name: str, type_: str) -> str:
    """ "평균가", "평균 거래량", "최고가", "최저 종가", "최대 거래량" """
    field = FIELD_NAMES[name]
    if op in ("highest", "lowest"):
        if (op, name) in (("highest", "high"), ("lowest", "low")):
            return "최고가" if op == "highest" else "최저가"
        top, bottom = ("최고", "최저") if type_ == PRICE else ("최대", "최소")
        return f"{top if op == 'highest' else bottom} {field}"
    if op in ("sma", "ema"):
        return _WINDOWS[op] + ("가" if name == "close" else f" {field}")
    return _WINDOWS[op] if op == "rsi" else f"{field} {_WINDOWS[op]}"


def times_of(value: Value) -> tuple[Value, Value] | None:
    """값에 0보다 큰 상수를 곱한 식이면 (몇 배, 그 값)."""
    if value.op != "mul" or value.const is not None:
        return None
    times, whole = value.args if value.args[0].const is not None else value.args[::-1]
    return (times, whole) if times.const is not None and times.const > 0 and times.type in (NUMBER, RATIO) else None


def symbol_of(value: Value) -> str | None:
    """값이 읽는 종목이 하나면 그 종목."""
    if value.member:
        return NOBODY if value.symbols else None
    return value.symbols[0] if len(value.symbols) == 1 else NOBODY
