"""Alchemy 명세 테스트(test_spec_*.py)가 함께 쓰는 도구.

명세 테스트는 `app/alchemy` 의 코드를 보지 않고 문서만 읽고 썼다. 그래서 `compile` 과 `VM` 만 부른다.
식의 값은 두 가지 방법으로 꺼내 본다.

- `truth(식)`: 마지막 봉에서 참(True), 거짓(False), 값없음(None) 가운데 무엇인지. v0 문법만 쓴다.
- `values(식, 봉들)`: 봉마다의 숫자. 확장 문법인 plot 을 쓰고, 값없음은 None 이다.

`mistakes` 와 `misjudged` 는 표에서 틀린 줄만 모아 돌려준다. 여러 줄이 틀리면 한 번에 모두 보려는 것이다.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, time

from app import alchemy
from app.alchemy import VM
from app.contracts import (
    MICRO, Bar, CompileEnv, CompileResult, Diagnostic, Intent, Limits, MarketName, Member, PlotSpec, PositionView,
    Program, StepResult, TextEdit,
)
from app.market import rules
from app.market.universe import load_bundled

SAMSUNG, HYNIX, HANMI, JUSUNG, TECHWING = "005930", "000660", "042700", "036930", "089030"
DAY, NEXT_DAY = date(2026, 12, 23), date(2026, 12, 24)  # 이어진 두 거래일

# 오류 코드의 갈래. [데모 8장]의 검사 표를 옮겼다.
SYNTAX_CODES = ("E_DELIMITER", "E_SYNTAX", "E_LITERAL")
TYPE_CODES = ("E_UNIT", "E_TYPE", "E_NAME", "E_WINDOW", "E_ARGUMENT")


# ---- 컴파일 환경 ----


class FakeRelations:
    """시험하려고 지어낸 관계와 날짜다. 실제 납품 관계가 아니다."""

    SUPPLIERS = {HYNIX: (Member(JUSUNG, date(2026, 12, 10)), Member(HANMI, date(2023, 9, 1)),
                         Member(TECHWING, date(2024, 3, 15)))}
    THEMES = {"HBM": (Member(HYNIX, date(2022, 6, 1)), Member(HANMI, date(2022, 6, 1))),
              "유리기판": (Member(JUSUNG, date(2025, 1, 2)),)}

    def suppliers(self, symbol: str) -> Sequence[Member]:
        return self.SUPPLIERS.get(symbol, ())

    def theme(self, name: str) -> Sequence[Member] | None:
        return self.THEMES.get("".join(name.split()).upper())

    def theme_names(self) -> Sequence[str]:
        return list(self.THEMES)


# 주문 금액을 손으로 계산하기 쉽게 정한 값이다. 실제 시세가 아니다.
PRICES = {SAMSUNG: 70_000, HYNIX: 200_000, HANMI: 100_000, JUSUNG: 40_000, TECHWING: 30_000}
ENV = CompileEnv(universe=load_bundled(), relations=FakeRelations(), limits=Limits(), symbol=SAMSUNG,
                 price_of=PRICES.get)


@dataclass
class FakeContext:
    """봉 말고 VM 이 물어볼 수 있는 값. 적지 않은 것은 모르는 값이다."""

    prev: Mapping[str, int] = field(default_factory=dict)
    reference: Mapping[str, int] = field(default_factory=dict)
    index: Mapping[MarketName, int] = field(default_factory=dict)
    positions: Mapping[str, PositionView] = field(default_factory=dict)

    def prev_close(self, symbol: str) -> int | None:
        return self.prev.get(symbol)

    def reference_price(self, symbol: str) -> int | None:
        return self.reference.get(symbol)

    def price_limits(self, symbol: str) -> tuple[int, int] | None:
        return rules.price_limits(self.prev[symbol]) if symbol in self.prev else None

    def index_change_micro(self, market: MarketName) -> int | None:
        return self.index.get(market)

    def position(self, symbol: str) -> PositionView | None:
        return self.positions.get(symbol)


Contexts = FakeContext | Sequence[FakeContext]  # 하나면 모든 봉에서 같고, 목록이면 봉마다 다르다


# ---- 소스와 봉 만들기 ----


def code(*body: str, top: Sequence[str] = (), every: str = "1m") -> str:
    """핸들러 본문의 줄로 프로그램을 만든다. top 은 핸들러 앞에 놓을 줄이고, 없으면 본문은 둘째 줄에서 시작한다."""
    return "\n".join([*top, f"on bar_close({every}) {{", *(f"    {line}" for line in body), "}"]) + "\n"


def draw(expr: str, name: str = "값") -> str:
    """식의 값을 봉마다 꺼내 보려고 그리는 선."""
    return f'plot({expr}, name="{name}", color=orange)'


def bar(minute: int, close: int, open: int | None = None, high: int | None = None, low: int | None = None,
        volume: int = 100, value: int | None = None, symbol: str = SAMSUNG, day: date = DAY) -> Bar:
    """09:00 에서 minute 분 뒤에 시작한 봉. 적지 않은 가격은 체결이 한 가격에서만 있었던 것처럼 채운다."""
    open = close if open is None else open
    high = max(open, close) if high is None else high
    low = min(open, close) if low is None else low
    value = close * volume if value is None else value
    return Bar(symbol, rules.at(day, time(9)) + minute * 60, open, high, low, close, volume, value)


def candles(*closes: int, **same: int | str) -> list[Bar]:
    """09:00 부터 1분마다 이어지는 봉."""
    return [bar(minute, close, **same) for minute, close in enumerate(closes)]


# ---- 컴파일하기 ----


def compile_alchemy(source: str, env: CompileEnv) -> CompileResult:
    """컴파일러는 어떤 글자를 받아도 예외가 아니라 진단으로 답해야 한다. 예외가 나면 그때의 코드를 함께 보여 준다."""
    try:
        return alchemy.compile(source, env)
    except Exception as crash:
        crash.add_note(f"컴파일하던 코드:\n{source}")
        raise


def errors(result: CompileResult) -> list[Diagnostic]:
    return [d for d in result.diagnostics if d.is_error]


def accept(source: str, env: CompileEnv = ENV) -> Program:
    result = compile_alchemy(source, env)
    assert result.program is not None, [f"{d.span.line}번째 줄 {d.code}: {d.message}" for d in errors(result)] + [source]
    return result.program


def reject(source: str, *codes: str, env: CompileEnv = ENV) -> Diagnostic:
    """컴파일되지 않아야 한다. 오류는 처음 원인에서만 내므로([v0 6장]) codes 에 없는 오류가 섞여도 실패다."""
    result = compile_alchemy(source, env)
    found = errors(result)
    assert result.program is None and found, f"컴파일되면 안 되는 코드다.\n{source}"
    assert not codes or {d.code for d in found} <= set(codes), [f"{d.code}: {d.message}" for d in found] + [source]
    return found[0]


def misjudged(sources: Iterable[str], *codes: str) -> dict[str, set[str]]:
    """그대로 컴파일됐거나 codes 에 없는 오류가 나온 소스와 그 오류 코드. 모두 제대로 거절하면 비어 있다."""
    got = {source: {d.code for d in errors(compile_alchemy(source, ENV))} for source in sources}
    return {source: found for source, found in got.items() if not found or (codes and not found <= set(codes))}


# ---- 돌려 보기 ----


@dataclass(frozen=True)
class Replay:
    program: Program
    results: list[StepResult]

    def plot(self, name: str) -> PlotSpec:
        [found] = [p for p in self.program.plots if p.name == name]
        return found

    def drawn(self, plot: PlotSpec) -> list[float | bool | None]:
        """봉마다 그린 값. 그리지 않은 봉은 None 이다."""
        out = []
        for result in self.results:
            [value] = [d.value for d in result.drawings if d.id == plot.id] or [None]
            out.append(value)
        return out

    def fired(self, name: str) -> list[int]:
        """이 이름의 신호가 나온 봉의 번호. 문서의 표처럼 1부터 센다."""
        return [number for number, value in enumerate(self.drawn(self.plot(name)), 1) if value is True]

    def orders(self) -> list[tuple[int, Intent]]:
        """(봉 번호, 주문 의도)."""
        return [(number, intent) for number, result in enumerate(self.results, 1) for intent in result.intents]

    def bought(self) -> list[tuple[int, str]]:
        return [(number, intent.symbol) for number, intent in self.orders() if intent.side == "buy"]


def replay(source: str, steps: Sequence[Bar | Sequence[Bar]], ctx: Contexts = FakeContext(), env: CompileEnv = ENV,
           active: Iterable[str] | None = None, trace: bool = False) -> Replay:
    """봉을 차례로 넣는다. 한 단계에 여러 종목이 있으면 목록으로 묶는다."""
    program = accept(source, env)
    vm = VM(program)
    live = frozenset(program.trade_symbols if active is None else active)
    results = []
    for number, step in enumerate(steps):
        bars = [step] if isinstance(step, Bar) else step
        now = ctx if isinstance(ctx, FakeContext) else ctx[number]
        results.append(vm.step(bars[0].t + program.interval * 60, {b.symbol: b for b in bars}, now, live, trace=trace))
    return Replay(program, results)


SAMPLE = (bar(0, 100, open=90, high=110, low=80, volume=20, value=1_950),)


def truth(expr: str, *before: str, bars: Sequence[Bar] = SAMPLE, ctx: Contexts = FakeContext(), env: CompileEnv = ENV,
          top: Sequence[str] = ()) -> bool | None:
    """마지막 봉에서 식의 값. `not` 도 값없음을 그대로 넘기므로 신호 두 개로 거짓과 값없음을 가른다."""
    source = code(*before, f"answer = {expr}", "signal is_true = answer", "signal is_false = not answer", top=top)
    run = replay(source, bars, ctx, env)
    assert [r.error for r in run.results] == [""] * len(bars)
    return True if len(bars) in run.fired("is_true") else False if len(bars) in run.fired("is_false") else None


def mistakes(table: Mapping[str, bool | None], *before: str, **where) -> dict[str, bool | None]:
    """마지막 봉에서 기대와 다른 식과 실제로 나온 값. 모두 맞으면 비어 있다."""
    got = {expr: truth(expr, *before, **where) for expr in table}
    return {expr: value for expr, value in got.items() if value is not table[expr]}


def values(expr: str, bars: Sequence[Bar], *before: str, ctx: Contexts = FakeContext(),
           top: Sequence[str] = ()) -> list[float | None]:
    run = replay(code(*before, draw(expr), top=top), bars, ctx)
    assert [r.error for r in run.results] == [""] * len(bars)
    return run.drawn(run.plot("값"))


def micro(line: Sequence[float | None]) -> list[int | None]:
    """소수 여섯째 자리까지 정확히 견주려고 1,000,000 을 곱한 정수로 바꾼다."""
    return [None if value is None else round(value * MICRO) for value in line]


# ---- 위치와 편집: 편집기처럼 UTF-16 단위로 센다 ----


def utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def place(source: str, fragment: str) -> tuple[int, int]:
    """fragment 가 처음 나오는 자리의 [start, end)."""
    start = utf16(source[:source.index(fragment)])
    return start, start + utf16(fragment)


def cut(source: str, start: int, end: int) -> str:
    return source.encode("utf-16-le")[2 * start:2 * end].decode("utf-16-le")


def edited(source: str, edits: Sequence[TextEdit]) -> str:
    """뒤에서부터 고친다. 그래야 앞의 자리가 그대로다. 같은 자리에 넣는 글자는 적힌 순서대로 놓인다."""
    raw = source.encode("utf-16-le")
    for _, edit in sorted(enumerate(edits), key=lambda e: (e[1].start, e[0]), reverse=True):
        raw = raw[:2 * edit.start] + edit.text.encode("utf-16-le") + raw[2 * edit.end:]
    return raw.decode("utf-16-le")


def repaired(source: str, env: CompileEnv = ENV) -> str:
    """오류가 없어질 때까지 고칠 방법 버튼을 하나씩 누른 소스."""
    for _ in range(10):
        broken = errors(compile_alchemy(source, env))
        if not broken:
            return source
        buttons = [d.fixes[0] for d in broken if d.fixes]
        assert buttons, [f"고칠 방법이 없다. {d.code}: {d.message}" for d in broken] + [source]
        source = edited(source, buttons[0].edits)
    raise AssertionError(f"열 번을 고쳐도 컴파일되지 않는다.\n{source}")
