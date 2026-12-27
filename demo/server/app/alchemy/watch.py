"""신호등: 조건 하나의 지금 상태와, 왜 그런지 보여 주는 짧은 글("지금 3.5%", "평소의 3.6배", "2분 지남").

컴파일할 때 describe 가 조건에 맞는 글의 모양(form)과 글에 쓸 값을 고르고, 봉마다 VM 이 그 값을 계산해 text 로 글을 만든다.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..contracts import MICRO, WatchSpec
from .fixed import divided
from .korean import decimal, josa, percent, shares
from .nouns import MARKET_NAMES
from .phrases import Phrases, turned
from .units import BOOL, DURATION, KRW, MONEY, NUMBER, PRICE, QUANTITY, RATIO, STRING, TIME
from .values import CROSSES, Value

if TYPE_CHECKING:
    from .bytecode import Light

NO_BAR = "이번 봉에 체결 없음"
NO_ANSWER = "계산할 수 없음"
_MISSING = "값 없음"
_KST = 9 * 3600


@dataclass(frozen=True, slots=True, eq=False)
class Watch:
    """컴파일할 때 정한 신호등 하나."""

    spec: WatchSpec
    value: Value  # 조건
    group: Value | None  # 종목마다 보는 조건이면 그 묶음
    form: str  # 글의 모양. text 의 갈래와 이름이 같다
    reads: tuple[Value, ...] = ()  # 글에 쓸 값
    label: str = ""  # 견주는 값을 부르는 말. now 에서는 숫자 뒤에 붙는 말이다
    missing: str = _MISSING  # 읽은 값이 값없음일 때의 글
    timer: Value | None = None  # form 이 within 이면 그 within


def describe(spec: WatchSpec, value: Value, group: Value | None, phrases: Phrases) -> Watch:
    inner = value
    while inner.op == "not":
        inner = inner.args[0]
    op, args = inner.op, inner.args
    if op == "within":
        return Watch(spec, value, group, "within", timer=inner)
    if op == "between_time":
        return Watch(spec, value, group, "clock")
    if op == "holding":
        quantity = Value("position", QUANTITY, inner.node, data=(inner.data, "quantity"), symbols=inner.symbols,
                         member=inner.member)
        return Watch(spec, value, group, "holding", (inner, quantity))
    if op in ("and", "or"):
        return Watch(spec, value, group, "some", args)
    if op in CROSSES:
        return Watch(spec, value, group, op, (*args, inner), phrases.short(args[1]))
    if op not in ("eq", "ne", "lt", "le", "gt", "ge") or args[0].type == BOOL or all(a.const is not None for a in args):
        return Watch(spec, value, group, "truth")
    now, other = args[::-1] if turned(*args) else args
    missing = "갖고 있지 않음" if now.op == "position" else _MISSING
    if other.const is not None:
        return Watch(spec, value, group, "now", (now, other), "종목" if now.op == "count" else "", missing)
    if found := phrases.multiple(now, other):
        times, whole, own = found
        return Watch(spec, value, group, "times", (now, whole, times), "평소" if own else phrases.short(whole), missing)
    return Watch(spec, value, group, "pair", (now, other), phrases.short(other), missing)


def text(light: Light, state: bool | None, values: list[Any], bars: int, t: int, true_at: int | None) -> str:
    """bars 는 지금까지 받은 봉의 수, true_at 은 within 의 조건이 마지막으로 참이었던 시각."""
    types, label = light.types, light.label
    match light.form:
        case "clock":
            return f"지금 {_clock(t)}"
        case "holding":
            holding, quantity = values
            return "주문 중" if holding and not quantity else f"이 전략이 가진 것 {shares(quantity)}"  # 계좌에는 더 있을 수 있다
        case "some":
            return f"{len(values)}개 가운데 {values.count(True)}개 맞음"
    if state is None or None in values:
        return f"봉 {bars}/{light.warmup}개 모임" if bars < light.warmup else light.missing
    match light.form:
        case "truth":
            return "맞음" if state else "맞지 않음"
        case "within":
            return _since(state, t, true_at)
        case "now":
            return f"지금 {_apart(*values, types[0])}{label}"
        case "times" if values[1] > 0:
            now, whole, times = values
            return f"{label}의 {_apart(divided(now * MICRO, whole), times, RATIO if types[2] == RATIO else _TIMES)}"
    now, other, *crossed = values
    against = f"{label} {_write(other, types[1])}" if label else ""  # 상수는 조건의 문장에 이미 나오므로 다시 쓰지 않는다
    above = light.form == "crosses_above"
    if crossed == [False] and (now > other if above else now < other):  # 전부터 넘어 있어서 이번 봉에 넘어선 것은 아니다
        against = against and (josa(against, "을/를") if above else f"{against}보다") + " "
        against += "이미 넘음" if above else "이미 낮음"
    return f"{against}, 지금 {_apart(now, other, types[0])}".removeprefix(", ")


def _since(state: bool, t: int, true_at: int | None) -> str:
    if true_at is None:
        return "아직 없었음"
    minutes = (t - true_at) // 60
    if state:
        return f"{minutes}분 지남" if minutes else "방금"
    if (t + _KST) // 86_400 != (true_at + _KST) // 86_400:
        return "오늘은 아직 없었음"
    ago = [f"{n}{unit}" for n, unit in zip(divmod(minutes, 60), ("시간", "분")) if n]
    return f"마지막이 {' '.join(ago)} 전"


# ---- 값 쓰기 -----------------------------------------------------------------


def _money(micro: int, places: int) -> str:
    """거래대금은 자릿수가 많아서 어림해 읽는다."""
    for unit, name, shown in ((100_000_000, "억", places), (10_000, "만", places - 1)):
        if abs(micro) >= unit * MICRO:
            return f"{decimal(divided(micro, unit), shown)}{name}원"
    return decimal(micro, places) + "원"


def _clock(t: int) -> str:
    minute = (t + _KST) % 86_400 // 60
    return f"{minute // 60:02d}:{minute % 60:02d}"


_TIMES = "배"  # 몇 배인지는 값의 타입이 아니지만 쓰는 법은 여기에 함께 적는다
# 타입 → (보통 쓰는 소수점 아래 자리 수, 쓰는 법)
_WRITERS: dict[str, tuple[int, Callable[[Any, int], str]]] = {
    RATIO: (2, percent), NUMBER: (2, decimal), MONEY: (1, _money), KRW: (2, lambda v, places: decimal(v, places) + "원"),
    PRICE: (2, lambda v, places: decimal(v, places) + "원"), QUANTITY: (1, lambda v, places: decimal(v, places) + "주"),
    _TIMES: (1, lambda v, places: decimal(v, places) + "배"), DURATION: (0, lambda v, _: f"{v // MICRO:,}분"),
    TIME: (0, lambda v, _: _clock(v)), STRING: (0, lambda v, _: MARKET_NAMES.get(v, v)),
}


def _write(value: Any, type_: str) -> str:
    """한눈에 들어오게 줄인 값."""
    places, writer = _WRITERS[type_]
    return writer(value, places)


def _apart(value: Any, limit: Any, type_: str) -> str:
    """견주는 값과 다른데 반올림하면 같아 보일 때는 자리를 늘려 쓴다. 2.997% 를 "3%"라고 쓰면 왜 3% 이상이 아닌지 알 수 없다."""
    usual, writer = _WRITERS[type_]
    if value != limit:
        for places in range(usual, 7):
            if writer(value, places) != writer(limit, places):
                return writer(value, places)
    return writer(value, usual)
