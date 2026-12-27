"""함께 맞을 수 없는 조건과, 언제 살지 정하지 않은 매수를 찾아 경고한다: `close > 100KRW and close < 90KRW`, `if not holding(target) { buy(…) }`.

and 로 이은 조건에서 같은 값을 정해진 수와 견준 것만 본다. 이름을 붙인 조건은 이름이 가리키는 식까지, if 안의 if 는 바깥의 조건까지
함께 본다. 확실한 것만 알리고, 모르면 아무 말도 하지 않는다.
"""
from __future__ import annotations

from collections.abc import Hashable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from ..contracts import MICRO
from ..market import rules
from .korean import josa
from .phrases import FLIPPED, OPPOSITE, Phrases
from .report import Reporter
from .source import show
from .values import Branch, Order, Plan, Step, Value, values_of

_CLOCK = "between_time"
MAX_TERMS = 30_000  # 이름을 끝없이 이어 붙인 코드에서도 금방 끝나게, 이만큼 보고 나면 그만 찾는다


@dataclass(frozen=True, slots=True)
class _Edge:
    """이 조건이 맞으려면 값이 넘지 말아야 할 끝."""

    at: Any
    open: bool  # 끝의 값 자체는 빠지는지
    term: Value


Known = dict[Hashable, tuple[_Edge | None, _Edge | None]]  # 견주는 값 → 지금까지 나온 조건이 정한 (아래 끝, 위 끝)


def closing_minutes(interval: int) -> list[int]:
    """봉이 닫히는 시각들(0시부터 센 분). 체결이 없는 15:20~15:30 만 든 봉은 생기지 않고, 종가 단일가는 따로 한 봉이다."""
    first, auction, close, end = (t.hour * 60 + t.minute for t in (
        rules.REGULAR_OPEN, rules.CLOSING_AUCTION, rules.REGULAR_CLOSE, rules.REGULAR_DATA_END))
    return [min(start + interval, close) for start in range(first, auction, interval)] + [end]


class Conflicts:
    def __init__(self, plan: Plan, phrases: Phrases, report: Reporter):
        self._plan, self._phrases, self._report = plan, phrases, report
        self._closes = closing_minutes(plan.interval)
        self._left = MAX_TERMS
        self._seen: set[Value] = set()

    def run(self) -> None:
        self._steps(self._plan.steps, {})

    def _steps(self, steps: tuple[Step, ...], known: Known, around: tuple[Value, ...] = ()) -> None:
        """around 는 이 문장들을 감싼 if 의 조건이고, known 은 그 조건이 정한 것이다."""
        for step in steps:
            if self._left <= 0:
                return
            for value in values_of(step):
                self._inside(value)
            if isinstance(step, Branch):
                inner = dict(known)
                self._left -= len(inner)
                self._together([step.condition], inner)
                self._steps(step.body, inner, (*around, step.condition))
            elif isinstance(step, Order) and step.side == "buy" and around:
                if not any(_decides(term) for term in _flat([*around, *_chosen(step.target)])):
                    self._report.warn("W_NO_ENTRY", around[-1].span, "언제 살지 정한 조건이 없어요. 갖고 있지 않으면 봉이 닫히자마자 사요.",
                                      "가격이나 거래량, 시각처럼 살 때를 정하는 조건을 and로 이으세요.")

    def _inside(self, value: Value) -> None:
        """식 안의 어디에 있든, and 로 이은 조건들과 where 로 고른 조건들."""
        waiting = [value]
        while waiting:
            value = waiting.pop()
            if value in self._seen:
                continue
            self._seen.add(value)
            waiting += value.args
            if value.op in ("and", _CLOCK):
                self._together([value], {})
            elif value.op == "where":
                self._together(_chosen(value), {}, value.args[0])

    def _together(self, terms: list[Value], known: Known, group: Value | None = None) -> None:
        """모두 맞아야 하는 조건들. known 에 더해 가다가 맞을 수 없게 되면 알린다. group 은 종목마다 볼 때의 묶음이다."""
        waiting = terms[::-1]
        while waiting and self._left > 0:
            self._left -= 1
            term = waiting.pop()
            if term.op == "and":
                waiting += reversed(term.args)
            elif found := _limits(term):
                key, low, high = found
                before = known.get(key, (None, None))
                low, high = _higher(before[0], low), _lower(before[1], high)
                if key == _CLOCK:
                    possible = any(low.at <= minute <= high.at for minute in self._closes)
                else:
                    possible = not low or not high or low.at < high.at or low.at == high.at and not (low.open or high.open)
                if not possible:
                    self._warn(low.term, high.term, term, group)
                    return
                known[key] = low, high

    def _warn(self, low: Value, high: Value, last: Value, group: Value | None) -> None:
        """low 와 high 가운데 하나는 마지막에 읽은 조건 last 다."""
        if low is high:
            self._no_bar(last)
            return
        with self._phrases.about(group):
            first, second = (f"“{show(self._phrases.told(t), 60)}”" for t in (high if last is low else low, last))
        self._report.warn("W_NEVER_TRUE", last.span,
                          f"이 조건은 참이 될 수 없어요. {josa(first, '과/와')} {josa(second, '은/는')} 함께 맞을 수 없어요.",
                          "둘 가운데 하나를 고치거나 지우세요.")

    def _no_bar(self, window: Value) -> None:
        start, end = window.data
        near = [m for m in self._closes if m < start][-1:] + [m for m in self._closes if m > end][:1]
        times = [f"{m // 60:02d}:{m % 60:02d}" for m in near]
        self._report.warn("W_NEVER_TRUE", window.span, "이 조건은 참이 될 수 없어요. 이 시각에는 닫히는 봉이 없어요.",
                          f"{self._plan.interval}분봉은 이 앞뒤로 {'과 '.join(times)}에 닫혀요.")


def _flat(terms: Iterable[Value]) -> Iterator[Value]:
    """and 로 이은 조건을 낱낱이."""
    waiting, seen = list(terms), set()
    while waiting:
        term = waiting.pop()
        if term in seen:
            continue
        seen.add(term)
        if term.op == "and":
            waiting += term.args
        else:
            yield term


def _decides(term: Value) -> bool:
    """살 때를 정하는 조건인지. "아직 갖고 있지 않음"이나, 고르지 않은 묶음에 종목이 있는지는 언제 살지를 말해 주지 않는다."""
    if term.const is not None or term.op == "not" and term.args[0].op == "holding":
        return False
    if term.op not in ("gt", "ge") or term.args[0].op != "count":
        return True
    group, least = term.args[0].args[0], term.args[1].const
    while group.op == "top":
        group = group.args[0]
    return group.op == "where" or least is None or least > (0 if term.op == "gt" else MICRO)


def _chosen(target: Value) -> list[Value]:
    """겹쳐 쓴 where 의 조건들. 안쪽이 먼저다."""
    out = []
    while target.op in ("where", "top"):
        if target.op == "where":
            out.append(target.args[1])
        target = target.args[0]
    return out[::-1]


def _limits(term: Value) -> tuple[Hashable, _Edge | None, _Edge | None] | None:
    """(견주는 값, 아래 끝, 위 끝). 정해진 수와 견준 조건이 아니면 None."""
    value, negated = term, False
    while value.op == "not":
        value, negated = value.args[0], not negated
    if value.op == _CLOCK and not negated:
        return _CLOCK, _Edge(value.data[0], False, term), _Edge(value.data[1], False, term)
    if value.op not in FLIPPED:
        return None
    op, (subject, limit) = value.op, value.args
    if limit.const is None:
        op, subject, limit = FLIPPED[op], limit, subject
    if limit.const is None or subject.const is not None:
        return None
    op = OPPOSITE[op] if negated else op
    if op == "ne":
        return None
    edge = _Edge(limit.const, op in ("lt", "gt"), term)
    return _key(subject), None if op in ("lt", "le") else edge, None if op in ("gt", "ge") else edge


def _key(value: Value, depth: int = 3) -> Hashable:
    """같은 값을 읽는 식이면 같은 열쇠. 여러 번 겹친 식은 끝까지 견주지 않고, 같은 식인지만 본다."""
    if not depth and value.args:
        return id(value)
    return value.op, value.data, value.const, *(_key(a, depth - 1) for a in value.args)


def _higher(a: _Edge | None, b: _Edge | None) -> _Edge | None:
    """더 좁히는 아래 끝. 똑같으면 먼저 나온 a 다."""
    return b if a is None or b and (b.at, b.open) > (a.at, a.open) else a


def _lower(a: _Edge | None, b: _Edge | None) -> _Edge | None:
    return b if a is None or b and (b.at, not b.open) < (a.at, not a.open) else a
