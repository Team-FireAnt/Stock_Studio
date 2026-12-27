"""신호와 차트 문장을 검사한다(데모 문법 7절)."""
from __future__ import annotations

import re

from ..contracts import MICRO, PlotSpec
from . import functions
from .arguments import match
from .expressions import Expressions
from .guesses import closest
from .korean import named
from .nodes import Action, Argument, Broken, Expr, Literal, Name, Signal
from .phrases import Phrases
from .report import change, replace
from .source import show
from .units import BOOL, KRW, MONEY, NUMBER, PRICE, QUANTITY, RATIO, UNKNOWN
from .values import Draw, Value
from .words import ACTIONS, COLORS

_COLORS = {"hline": "gray", "highlight": "yellow", "mark": "red", "alert": "orange", "signal": "blue"}
_LINES = ("orange", "teal", "purple", "blue", "pink", "green", "red")  # 색을 안 정한 선에 차례로 쓴다
_UNITS = {PRICE: "price", KRW: "price", QUANTITY: "quantity", MONEY: "money", RATIO: "ratio", NUMBER: "number",
          BOOL: "bool"}


class Charts:
    def __init__(self, x: Expressions, phrases: Phrases):
        self._x = x
        self._phrases = phrases
        self._count = 0
        self._lines = 0

    def signal(self, node: Signal) -> Draw | None:
        value = self._x.condition(node.value, "signal에는")
        return None if value.type == UNKNOWN else self._draw("signal", node, value, name=node.name)

    def statement(self, node: Action) -> Draw | None:
        """plot, hline, highlight, mark, alert. 틀렸으면 오류를 적고 None."""
        x, kind = self._x, node.call.function
        names, required = ACTIONS[kind]
        found = match(x, node.call, names, required)
        if found is None:
            return None
        x.in_chart = True  # 신호 이름은 차트 문장 안에서만 값으로 쓸 수 있다
        value = self._value(node, found["condition" if "condition" in found else "value"])
        x.in_chart = False
        text = found.get("text" if "text" in names else "name")
        given = text and self._text(kind, text)
        color = found.get("color")
        chosen = color and self._color(color)
        if value.type == UNKNOWN or text and given is None or color and chosen is None:
            return None
        return self._draw(kind, node, value, text=given, color=chosen, colored=color and color.value)

    def _draw(self, kind: str, node: Signal | Action, value: Value, *, name: str = "", text: Value | None = None,
              color: str | None = None, colored: Expr | None = None) -> Draw:
        self._count += 1
        if color is None and kind == "plot":
            color = _LINES[self._lines % len(_LINES)]
            self._lines += 1
        name = name or (text.const if text else self._phrases.label(value, node.call.arguments[0].value))
        return Draw(f"{kind}{self._count}", kind, name, color or _COLORS[kind], value, node, text, colored)

    def _value(self, node: Action, argument: Argument) -> Value:
        x, kind = self._x, node.call.function
        if kind in ("highlight", "mark", "alert"):
            return x.condition(argument.value, f"{kind}에는")
        value = x.check(argument.value)
        if kind == "plot" and value.type == BOOL:
            return x.error("E_TYPE", argument, "조건은 선으로 그릴 수 없어요.", "조건이 참인 봉을 칠하려면 highlight를 쓰세요.",
                           fixes=[change(node.call.function_span, "highlight")])
        value = functions.numeric(x, value, argument, f"{kind}에는")
        if kind == "hline" and value.type != UNKNOWN and value.const is None:
            return x.error("E_ARGUMENT", argument, "가로선은 변하지 않는 값에만 그을 수 있어요.", "봉마다 달라지는 값은 plot으로 그리세요.",
                           fixes=[change(node.call.function_span, "plot")])
        return value

    def _text(self, kind: str, argument: Argument) -> Value | None:
        x = self._x
        given = functions.constant_text(x, argument, f"{kind}의 글은 큰따옴표로 감싸 넣어요.", '"돌파"처럼 쓰세요.')
        if given and re.fullmatch("#[0-9A-Fa-f]{6}", given.const):
            x.error("E_UNSUPPORTED", argument, "색은 번호가 아니라 이름으로 써요.",
                    f"color=blue처럼 쓰세요. 쓸 수 있는 색: {', '.join(COLORS)}", check="type")
            return None
        return given

    def _color(self, argument: Argument) -> str | None:
        """색 이름. 변수처럼 생겼지만 이 자리에서는 언제나 색이다."""
        x, node = self._x, argument.value
        if isinstance(node, Name) and node.name in COLORS:
            return node.name
        if isinstance(node, Broken):  # #ff0000 처럼 쓴 색. 앞에서 이미 알렸다
            return None
        written = x.text(node).strip('"') if isinstance(node, Name | Literal) else ""
        if written in COLORS:
            x.error("E_ARGUMENT", argument, "색 이름은 큰따옴표 없이 써요.", f"color={written}처럼 쓰세요.",
                    fixes=[replace("큰따옴표 빼기", node.span, written)])
            return None
        meant = closest(x, written, COLORS) if written else None
        message = f"{named(show(written), '이라는/라는')} 색은 없어요." if written else "색 자리에는 색 이름이 와야 해요."
        x.error("E_ARGUMENT", argument, message, f"쓸 수 있는 색: {', '.join(COLORS)}",
                fixes=[change(node.span, meant)] if meant else [])
        return None


def plot_spec(draw: Draw, first: str) -> PlotSpec:
    """엔진과 화면이 읽는 모양. 그림은 식이 가장 먼저 읽는 종목의 차트에 그리고, 읽는 종목이 없으면 first 에 그린다."""
    unit = _UNITS[draw.value.type]
    if draw.kind == "hline" and unit == "money":  # 이름을 붙인 금액. 가로선으로 그을 때는 가격으로 본다
        unit = "price"
    return PlotSpec(draw.id, draw.kind, draw.name, draw.color, "price" if unit in ("price", "bool") else "own", unit,
                    draw.value.symbols[:1] or (first,), draw.node.span.line,
                    draw.value.const / MICRO if draw.kind == "hline" else None)
