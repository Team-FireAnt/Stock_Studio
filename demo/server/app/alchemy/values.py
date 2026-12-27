"""검사를 통과한 식과 문장. 구문 트리와 달리 이름이 모두 풀려 있고, 타입과 읽는 종목이 붙어 있다.

이름을 붙인 식은 그 이름을 읽는 곳에서 **같은 Value 객체**를 가리킨다. 그래서 코드 생성기는 지표를 이름마다 한 번만 갱신한다.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from ..contracts import MICRO, ExitRule, Guards, Span
from .nodes import Action, Assign, Expr, Guard, If, Signal
from .units import PRICE, STOCK

# 지난 봉의 값을 기억해야 하는 연산. 조건을 평가하든 말든 봉마다 한 번씩 갱신한다
WINDOWS = ("sma", "highest", "lowest", "ema", "rsi", "stdev")
CROSSES = ("crosses_above", "crosses_below")
STATEFUL = frozenset({*WINDOWS, *CROSSES, "lag", "within"})


@dataclass(slots=True, eq=False)
class Value:
    """식 하나.

    op                      data                                  args
    const                                                         접기 전의 식이 있으면 그 피연산자
    field                   (종목, 필드 이름, 몇 봉 전)
    text                    (종목, ticker | exchange | market)
    index                   KOSPI | KOSDAQ
    add sub mul div neg abs min max tick_size                     피연산자
    eq ne lt le gt ge and or not                                  피연산자
    lag                     몇 봉 전                                식
    sma highest lowest ema rsi stdev    봉 수                      식
    crosses_above crosses_below                                   a, b
    within                  초                                     조건
    between_time            (시작 분, 끝 분)
    holding                 종목
    position                (종목, quantity | avg_price | return_pct | held)
    stock                   종목
    stocks                  StockList
    where                                                         묶음, 조건
    top                     몇 종목                                 묶음, 순서를 매길 값
    count                                                         묶음
    종목 자리의 None 은 where 나 by 안에서 지금 살펴보는 종목이다.
    """

    op: str
    type: str
    node: Expr
    args: tuple[Value, ...] = ()
    data: Any = None
    given: tuple[Value, ...] = ()  # 봉 수나 시간처럼 data 를 정한 인자. 조건 카드가 고칠 자리를 여기서 찾는다
    const: int | bool | str | None = None
    whole: bool = False  # 봉 개수로 쓸 수 있는 정수 상수인지
    symbols: tuple[str, ...] = ()  # 읽는 종목. 나온 순서다
    member: bool = False  # where 나 by 안에서 지금 살펴보는 종목을 읽는지
    warmup: int = 0  # 값을 내려면 봉이 몇 개 있어야 하는지

    @property
    def span(self) -> Span:
        return self.node.span


def is_change(value: Value) -> bool:
    """`(a - b) / b` 처럼 b 에서 a 로 얼마나 오르내렸는지 구하는 식인지."""
    return value.op == "div" and value.args[0].op == "sub" and _same(value.args[0].args[1], value.args[1])


def is_level(value: Value) -> bool:
    """종가나 20봉 평균가처럼 주가 언저리의 값인지. 두 가격의 차이나 표준편차, 호가 단위는 아니다."""
    while value.op in ("sma", "ema", "highest", "lowest", "lag"):
        value = value.args[0]
    return value.type == PRICE and value.op in ("field", "position")


def _same(a: Value, b: Value, depth: int = 3) -> bool:
    """두 식이 같은 값을 읽는지. 이름을 여러 번 겹친 식까지 끝까지 견주지는 않는다."""
    if a is b:
        return True
    alike = (a.op, a.data, a.const, len(a.args)) == (b.op, b.data, b.const, len(b.args))
    return alike and depth > 0 and all(_same(x, y, depth - 1) for x, y in zip(a.args, b.args, strict=True))


@dataclass(frozen=True, slots=True)
class StockList:
    """컴파일할 때 정해진 종목 묶음."""

    kind: Literal["list", "suppliers", "theme"]
    members: tuple[tuple[str, date | None], ...]  # (종목, 관계가 알려진 날). 직접 적은 종목은 날짜가 없다
    of: str = ""  # 공급사를 찾은 회사의 종목코드나 테마 이름


def base(value: Value) -> Value:
    """where 와 top 을 벗겨 낸 처음의 종목이나 묶음."""
    while value.op in ("where", "top"):
        value = value.args[0]
    return value


def base_list(value: Value) -> StockList:
    """처음의 묶음에 든 종목들. 종목 하나는 원소가 하나인 목록으로 본다."""
    value = base(value)
    return StockList("list", ((value.data, None),)) if value.type == STOCK else value.data


def possible_symbols(value: Value) -> tuple[str, ...]:
    return tuple(symbol for symbol, _ in base_list(value).members)


def most(value: Value) -> int | None:
    """이 대상에 많아야 몇 종목이 드는지. 정해 두지 않았으면 None."""
    limits = []
    while value.op in ("where", "top"):
        if value.op == "top":
            limits.append(value.data)
        value = value.args[0]
    size = len(possible_symbols(value))
    if limits:
        return min(*limits, size)
    return 1 if value.type == STOCK or value.data.kind == "list" and size == 1 else None


# ---- 문장 ------------------------------------------------------------------


@dataclass(frozen=True, slots=True, eq=False)
class Bind:
    """이름 = 식."""

    name: str
    value: Value
    node: Assign


@dataclass(frozen=True, slots=True, eq=False)
class Draw:
    """신호, 선, 배경, 표시, 알림. 가로선은 봉마다 계산할 것이 없어서 value 의 상수만 쓴다."""

    id: str
    kind: Literal["plot", "hline", "highlight", "mark", "alert", "signal"]
    name: str
    color: str
    value: Value
    node: Signal | Action
    text: Value | None = None  # 이름이나 문구를 적은 자리
    colored: Expr | None = None  # 색을 적은 자리


@dataclass(frozen=True, slots=True, eq=False)
class Order:
    """buy 나 sell. quantity, amount, fraction_micro 가운데 하나만 채운다."""

    id: str
    side: Literal["buy", "sell"]
    target: Value
    size: Value | None  # 수량, 금액, 비율. 안 쓴 sell 은 None
    max_slip_micro: int
    if_unfilled: Literal["alert", "reprice"]
    node: Action
    quantity: int | None = None
    amount: int | None = None
    fraction_micro: int | None = None
    slip: Value | None = None  # max_slip 을 적은 자리


@dataclass(frozen=True, slots=True, eq=False)
class Exit:
    """take_profit, stop_loss, max_hold."""

    rule: ExitRule
    target: Value
    size: Value
    node: Action
    slip: Value | None = None


@dataclass(frozen=True, slots=True, eq=False)
class Branch:
    condition: Value
    body: tuple[Step, ...]
    node: If


Step = Bind | Draw | Order | Exit | Branch


@dataclass(frozen=True, slots=True, eq=False)
class Declared:
    """on 블록 밖에서 이름을 붙인 종목이나 묶음."""

    name: str
    value: Value
    node: Assign


@dataclass(frozen=True, slots=True, eq=False)
class Limit:
    """guard 한 줄."""

    name: str
    value: Value
    node: Guard


@dataclass(slots=True)
class Plan:
    """소스 하나를 검사한 결과."""

    name: str = ""
    interval: int = 1
    declared: list[Declared] = field(default_factory=list)
    limits: list[Limit] = field(default_factory=list)
    steps: tuple[Step, ...] = ()
    on: Span | None = None  # on 블록에서 봉의 길이를 적은 자리. 블록이 없으면 None
    symbols: tuple[str, ...] = ()
    since: dict[str, date] = field(default_factory=dict)
    uses_index: bool = False

    @property
    def guards(self) -> Guards:
        return Guards(**{g.name: g.value.const // MICRO for g in self.limits})

    @property
    def traded(self) -> tuple[str, ...]:
        """살 수 있는 종목. 나머지는 보기만 한다."""
        bought = {s for step in every_step(self.steps) if isinstance(step, Order) and step.side == "buy"
                  for s in possible_symbols(step.target)}
        return tuple(s for s in self.symbols if s in bought)


def every_step(steps: tuple[Step, ...]) -> Iterator[Step]:
    """if 블록 안에 든 것까지 모든 문장. 코드에 적힌 순서다."""
    for step in steps:
        yield step
        if isinstance(step, Branch):
            yield from every_step(step.body)


def values_of(step: Step) -> tuple[Value, ...]:
    """이 문장이 봉마다 계산하는 식."""
    match step:
        case Bind(value=value) | Draw(value=value):
            return (value,)
        case Branch(condition=condition):
            return (condition,)
        case Order(target=target):
            return (target,)
    return ()  # 청산은 체결마다 엔진이 본다
