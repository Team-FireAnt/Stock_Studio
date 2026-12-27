"""조각끼리 주고받는 데이터의 모양. 언어, 엔진, 시세, 그래프, AI 가 모두 이 파일만 보고 맞춘다.

숫자의 단위
- 가격과 금액은 원(int), 수량은 주(int), 시각은 epoch 초(int), 수신 시각은 epoch 마이크로초(int)다.
- `_micro` 가 붙은 값은 1,000,000 을 곱한 정수다(언어의 고정소수점). 비율 3% 는 30_000 이다.
- 화면으로 나가는 JSON 의 `_pct` 는 퍼센트 숫자다. 3% 는 3.0 이다.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol

MICRO = 1_000_000

Side = Literal["buy", "sell"]
MarketName = Literal["KOSPI", "KOSDAQ"]
ExitKind = Literal["take_profit", "stop_loss", "max_hold"]
IfUnfilled = Literal["alert", "reprice"]


# ---- 시세 ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bar:
    """확정된 봉. t 는 봉이 시작한 시각."""

    symbol: str
    t: int
    open: int
    high: int
    low: int
    close: int
    volume: int
    value: int


# ---- 지식 그래프의 관계 표 ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class Member:
    """관계로 찾은 종목 하나. since 는 이 관계가 알려진 날이고, 그 전 날짜의 백테스트에는 쓰지 않는다."""

    symbol: str
    since: date


class Relations(Protocol):
    def suppliers(self, symbol: str) -> Sequence[Member]:
        """이 회사에 납품하는 상장사. 없으면 빈 목록."""

    def theme(self, name: str) -> Sequence[Member] | None:
        """테마에 속한 종목. 없는 테마면 None. 띄어쓰기와 대소문자는 무시한다."""

    def theme_names(self) -> Sequence[str]: ...


# ---- 거래 헌법 ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Limits:
    """거래 헌법에서 지금 적용되는 한도. 기본값은 docs/engine.md 의 표."""

    daily_buy_limit: int = 5_000_000
    daily_loss_limit: int = 100_000
    max_order_amount: int = 2_000_000
    max_weight_pct: float = 30.0
    repeat_window_min: int = 10


# ---- 컴파일 --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompileEnv:
    """컴파일러가 코드 밖에서 알아야 하는 것."""

    universe: Any  # app.market.universe.Universe
    relations: Relations
    limits: Limits
    symbol: str | None = None  # 차트에 띄운 종목. 종목을 선언하지 않은 프로그램은 여기에 묶인다
    price_of: Callable[[str], int | None] = lambda _symbol: None  # 주문 금액을 미리 계산할 최근 가격
    has_data: Callable[[str], bool] = lambda _symbol: True  # 쓸 수 있는 시세가 있는 종목인지
    has_index: bool = True  # 시장 등락률을 아는지


@dataclass(frozen=True, slots=True)
class Span:
    """소스의 [start, end). 오프셋은 UTF-16 단위라서 편집기에 그대로 쓴다. 줄과 칸은 1부터."""

    start: int
    end: int
    line: int
    col: int
    end_line: int
    end_col: int


@dataclass(frozen=True, slots=True)
class TextEdit:
    start: int
    end: int
    text: str


@dataclass(frozen=True, slots=True)
class Fix:
    """버튼 하나로 적용하는 고칠 방법."""

    label: str
    edits: tuple[TextEdit, ...]


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str  # E_… 오류, W_… 경고
    message: str  # 무엇이 잘못됐는지 한 문장
    span: Span
    hint: str = ""  # 어떻게 고치는지
    fixes: tuple[Fix, ...] = ()
    related: tuple[tuple[str, Span], ...] = ()  # (설명, 위치). 예: 처음 연 괄호
    check: str = ""  # 이 오류가 걸린 검사(Check.id). 경고는 비어 있다

    @property
    def is_error(self) -> bool:
        return self.code.startswith("E_")


@dataclass(frozen=True, slots=True)
class Check:
    """기획서의 검사 항목 하나. 앞 단계가 실패해 아직 검사하지 못했으면 ok 는 None."""

    id: str  # syntax stock type future order duplicate stop_loss constitution
    label: str
    ok: bool | None
    detail: str = ""


# ---- 조건 카드: 코드를 한국어로 보여 주고, 숫자를 눌러 고친다 ------------------------


@dataclass(frozen=True, slots=True)
class Chip:
    """카드 안에서 고칠 수 있는 값 하나. 고치면 span 을 새 글자로 바꾸고 다시 컴파일한다."""

    text: str  # 화면에 보이는 글자. "3%", "10주", "SK하이닉스"
    kind: Literal["ratio", "krw", "shares", "minutes", "bars", "number", "stock", "theme", "time", "color", "text"]
    span: Span
    source: str  # 지금 소스에 있는 글자. "3%", "10shares", "\"SK하이닉스\""


@dataclass(frozen=True, slots=True)
class Card:
    id: str
    section: Literal["stocks", "when", "buy", "sell", "guard", "chart", "signal"]
    parts: tuple[str | Chip, ...]  # 이어 붙이면 한 문장이 된다
    span: Span  # 코드에서의 위치
    watch: str | None = None  # 이 조건의 신호등
    remove: tuple[TextEdit, ...] = ()  # 이 카드를 지우는 편집. 지울 수 없으면 비어 있다
    depth: int = 0  # 다른 조건 안에 든 조건이면 1부터 3까지. 그 조건을 쓰는 카드 바로 앞에 놓인다
    text: str = ""  # 고칠 자리 없이 글로만 읽을 때의 문장. "0%보다 높음" 대신 "전날보다 오름"이라고 쓴다


@dataclass(frozen=True, slots=True)
class WatchSpec:
    """신호등 하나. 매수 조건을 and 로 쪼갠 가장 작은 조건이다."""

    id: str
    text: str  # "SK하이닉스가 전날보다 3% 이상 오름"
    symbol: str | None  # 이 조건이 보는 종목. 시장이나 시각이면 None
    per_member: bool  # targets where … 처럼 종목마다 따로 판단하는 조건
    line: int


@dataclass(frozen=True, slots=True)
class PlotSpec:
    id: str
    kind: Literal["plot", "hline", "highlight", "mark", "alert", "signal"]
    name: str
    color: str
    pane: Literal["price", "own"]
    unit: Literal["price", "quantity", "money", "ratio", "number", "bool"]
    symbols: tuple[str, ...]  # 그릴 차트
    line: int
    value: float | None = None  # hline


@dataclass(frozen=True, slots=True)
class ExitRule:
    id: str
    kind: ExitKind
    symbols: frozenset[str]
    value_micro: int  # 비율. max_hold 는 분 × MICRO
    if_unfilled: IfUnfilled
    max_slip_micro: int
    line: int


@dataclass(frozen=True, slots=True)
class Guards:
    """전략이 스스로 건 한도. 없으면 None."""

    daily_loss_limit: int | None = None
    daily_buy_limit: int | None = None
    max_order_amount: int | None = None


class Program(Protocol):
    """컴파일 결과 가운데 엔진이 읽는 부분. 바이트코드는 VM 만 안다."""

    name: str
    source: str
    interval: int  # 봉의 분
    symbols: tuple[str, ...]  # 봉이 필요한 모든 종목
    trade_symbols: tuple[str, ...]  # 살 수 있는 종목
    since: Mapping[str, date]  # 관계로 찾은 종목이 알려진 날. 여기 없는 종목은 언제나 쓸 수 있다
    uses_index: bool
    warmup_bars: int  # 시작하기 전에 넣어 둘 봉 수. 이만큼 넣으면 지표 값이 언제부터 넣었는지와 상관없다
    exits: tuple[ExitRule, ...]
    guards: Guards
    watches: tuple[WatchSpec, ...]
    plots: tuple[PlotSpec, ...]


@dataclass(frozen=True, slots=True)
class CompileResult:
    program: Program | None  # 오류가 하나라도 있으면 None
    diagnostics: tuple[Diagnostic, ...]
    checks: tuple[Check, ...]
    cards: tuple[Card, ...]  # 문법 오류가 있어도 읽을 수 있는 데까지는 채운다
    listing: str = ""  # 사람이 읽는 바이트코드
    name: str = ""
    # 손절이 빠진 초안처럼 식을 모두 읽었으면 program 이 없어도 채운다
    interval: int = 1
    symbols: tuple[str, ...] = ()
    trade_symbols: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.program is not None


# ---- VM: 봉 하나를 넣으면 주문 의도와 그림이 나온다 ------------------------------------


@dataclass(frozen=True, slots=True)
class PositionView:
    quantity: int
    avg_price_micro: int
    opened_at: int  # 처음 체결된 시각
    pending: bool = False  # 주문이 나가 있음


class StepContext(Protocol):
    """봉 말고 VM 이 물어볼 수 있는 값. 모두 그 순간에 알 수 있던 값이다."""

    def prev_close(self, symbol: str) -> int | None: ...
    def reference_price(self, symbol: str) -> int | None: ...
    def price_limits(self, symbol: str) -> tuple[int, int] | None: ...  # (하한가, 상한가)
    def index_change_micro(self, market: MarketName) -> int | None: ...
    def position(self, symbol: str) -> PositionView | None: ...


@dataclass(frozen=True, slots=True)
class Intent:
    """전략이 내고 싶어 하는 주문. 실제로 나갈지는 거래 헌법과 체결 엔진이 정한다."""

    side: Side
    symbol: str
    signal_price: int  # 신호가 난 봉의 종가
    max_slip_micro: int
    rule: str  # 주문 문장의 id. 같은 주문의 반복을 가려낸다
    line: int
    quantity: int | None = None  # 셋 가운데 하나만 채운다
    amount: int | None = None  # 원
    fraction_micro: int | None = None  # 보유 수량의 비율. 모두 팔기는 MICRO
    if_unfilled: IfUnfilled = "alert"


@dataclass(frozen=True, slots=True)
class WatchValue:
    """신호등의 지금 상태. state 가 None 이면 값없음(이력 부족 등)."""

    id: str
    state: bool | None
    value: str  # "지금 3.5%", "평소의 3.6배", "2분 지남"
    members: Mapping[str, tuple[bool | None, str]] = field(default_factory=dict)  # per_member 일 때 종목마다


@dataclass(frozen=True, slots=True)
class Drawing:
    """그림 하나의 이번 봉 값. mark·highlight·alert·signal 은 value 가 True 일 때만 나온다."""

    id: str
    symbol: str
    value: float | bool | None


@dataclass(slots=True)
class StepResult:
    t: int  # 봉이 닫힌 시각
    intents: list[Intent] = field(default_factory=list)  # 코드에 적힌 순서
    drawings: list[Drawing] = field(default_factory=list)
    alerts: list[tuple[str, str]] = field(default_factory=list)  # (PlotSpec.id, 문구)
    watches: list[WatchValue] = field(default_factory=list)  # trace=True 일 때만
    error: str = ""  # 실행 오류(0으로 나누기, 범위 초과). 이 봉의 결과는 모두 버린다


class VM(Protocol):
    """app.alchemy.VM(program). 상태를 가지며, 봉을 시간 순서대로 한 번씩만 넣는다."""

    def __init__(self, program: Program) -> None: ...

    def step(self, close_t: int, bars: Mapping[str, Bar], ctx: StepContext, active: frozenset[str],
             trace: bool = False) -> StepResult:
        """close_t 에 닫힌 봉들을 넣는다. bars 에는 그 시각에 새 봉이 생긴 종목만 들어 있다.

        active 는 그날 쓸 수 있는 관계 종목을 거른 trade_symbols 의 부분집합이다. 여기 없는 종목은 묶음에서 빠진다.
        """

    def states(self) -> dict[str, bool | None]:
        """마지막에 넣은 봉에서 신호등(WatchSpec.id)마다 켜졌는지. 글이 필요 없을 때는 trace 보다 빠르다."""


# app.alchemy 가 내보내는 것
#   compile(source: str, env: CompileEnv) -> CompileResult
#   VM(program)
#   dictionary() -> list[dict]             자동완성과 설명에 쓰는 낱말
#   chart_only(source, env) -> tuple[str, list[str]]   매매 규칙과 내 보유를 보는 그림을 뺀 소스, 뺀 문장의 설명
