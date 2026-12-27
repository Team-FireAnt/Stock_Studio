"""소스를 받아 실행할 프로그램, 오류, 검사 결과, 조건 카드를 만든다.

    글자 → lexer → layout → parser → checker → cards → codegen → Program

앞 단계에 오류가 있어도 갈 수 있는 데까지 가서 오류를 한 번에 알려 준다. 오류가 하나라도 있으면 Program 은 만들지 않는다.
"""
from __future__ import annotations

from ..contracts import CompileEnv, CompileResult
from .cards import Cards
from .checker import Checker
from .codegen import generate
from .conflicts import Conflicts
from .layout import Layout
from .lexer import Lexer
from .listing import listing
from .nodes import Module
from .parser import Parser
from .report import CHECKS, Reporter, TooLarge
from .source import Source

MAX_SOURCE = 100_000  # 글자 수. 손으로 쓰는 전략은 몇천 자를 넘지 않는다
# 문장은 모두 읽었지만 지키지 않은 규칙이 있는 검사. 이것만 통과하지 못한 코드는 어느 종목을 몇 분 봉으로 보는지 안다
_RULES = frozenset({"stop_loss", "duplicate", "constitution"})


def compile(source: str, env: CompileEnv) -> CompileResult:
    """어떤 글자를 넣어도 예외를 던지지 않고, 무엇이 틀렸는지 diagnostics 로 알려 준다."""
    report = Reporter(Source(source))
    if len(source) > MAX_SOURCE:
        report.error("E_SYNTAX", report.source.span(0, 0), f"코드가 너무 길어요. {MAX_SOURCE:,}자까지 쓸 수 있어요.", "쓰지 않는 줄을 지우세요.")
        return _failed(report)
    try:
        return _compile(report, env)
    except (RecursionError, TooLarge) as e:
        message = "식이 너무 깊어요." if isinstance(e, RecursionError) else str(e)
        report.error("E_ARGUMENT", report.source.span(0, 0), message, "전략을 나누거나 겹친 부분을 줄이세요.")
        return _failed(report)


def parse(source: str) -> Module:
    """코드를 고치는 쪽이 쓸 구문 트리. 문법이 틀려도 예외 없이 읽은 데까지 돌려주고, 읽지 못한 자리에는 Broken 이 들어 있다."""
    return read(Reporter(Source(source)))


def read(report: Reporter) -> Module:
    """소스를 구문 트리로 만들고, 문법 오류를 report 에 적는다."""
    return Parser(Layout(Lexer(report).run(), report).run(), report).run()


def _compile(report: Reporter, env: CompileEnv) -> CompileResult:
    module = read(report)
    broken = report.failed
    checker = Checker(module, env, report)
    plan = checker.run()
    if broken:
        report.cannot_judge(*(id_ for id_, _ in CHECKS))
    elif "stock" in report.failed:  # 어느 종목인지 모르는 값은 타입도 모른다
        report.cannot_judge("type")
    cards = Cards(plan, module, checker.phrases, report.source)
    Conflicts(plan, checker.phrases, report).run()
    program = None
    if not report.failed:
        markets = {s: env.universe.get(s).market for s in plan.symbols if s in env.universe}
        program = generate(plan, cards.watches, report.source.text, markets)
    text = listing(program, env.universe.name) if program else ""
    known = (plan.interval, plan.symbols, plan.traded) if report.failed <= _RULES else ()
    return CompileResult(program, report.diagnostics(), report.checks(), cards.cards, text, plan.name, *known)


def _failed(report: Reporter) -> CompileResult:
    """어디에서 멈췄는지만 아는 결과."""
    report.cannot_judge(*(id_ for id_, _ in CHECKS))
    return CompileResult(None, report.diagnostics(), report.checks(), ())
