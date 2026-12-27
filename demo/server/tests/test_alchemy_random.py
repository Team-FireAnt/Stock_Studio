"""무작위로 만든 프로그램을 느리지만 뻔한 계산기와 견준다.

식을 만들 때 코드와 함께 같은 뜻의 파이썬 함수를 만든다. 파이썬 쪽은 app.alchemy 의 계산을 쓰지 않는다. 지금까지의 값을 모두
적어 두고 봉마다 처음부터 다시 계산하므로, 느리지만 문서와 견주어 읽기 쉽다.
"""
from __future__ import annotations

import operator
import random
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from fractions import Fraction
from typing import Any

import pytest
from test_alchemy import HANMI, HYNIX, SAMSUNG, Market, bar, env, program_of

from app.alchemy import VM, chart_only
from app.contracts import MICRO, Bar

STOCKS = {"a": HYNIX, "b": HANMI, "c": SAMSUNG}
HEADER = """a = stock("SK하이닉스")
b = stock("한미반도체")
c = stock("삼성전자")
all = [a, b, c]
fn gap(x, y) = (x - y) / y
fn near(x, y) = x > y and x < y * 1.01 or x == y
"""
TODAY = ("day_open", "day_high", "day_low", "day_volume", "vwap")  # 오늘의 봉에서만 읽는 필드. 어제의 봉이면 값없음이다


class Broken(Exception):
    """0 으로 나눴다. 이 봉은 버린다."""


def rounded(x: Fraction | int) -> Fraction:
    """소수 6자리로. 파이썬의 round 도 정확히 절반이면 짝수로 간다."""
    return Fraction(round(x * MICRO), MICRO)


def divided(a: Fraction, b: Fraction) -> Fraction:
    if b == 0:
        raise Broken
    return rounded(a / b)


@dataclass(frozen=True)
class Made:
    """식 하나. now(m) 은 지금의 값이고, m 은 where 안에서 살펴보는 종목이다."""

    text: str
    now: Callable[[str], Any]
    reads: frozenset[str] = frozenset()
    member: bool = False  # 살펴보는 종목마다 값이 다른지
    before: Callable[[str, int], Any] | None = None  # 봉에서 읽는 값이면, 거기서 몇 봉 더 앞의 값


class World:
    """지금까지 들어온 봉과, 지표마다 적어 둔 값."""

    def __init__(self, prev: dict[str, int]):
        self.prev = prev
        self.bars: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.today: dict[str, dict[str, int]] = {}
        self.day = self.t = 0
        self.new: set[str] = set()
        self.notes: list[Callable[[], None]] = []  # 봉마다 지표의 입력을 적는 함수. 안쪽 지표가 먼저다
        self.written: list[list] = []  # 이번 봉에 적은 목록들

    def arrive(self, t: int, bars: dict[str, Bar]) -> None:
        self.t, self.new, self.written = t, set(bars), []
        if t // 86_400 != self.day:
            self.day, self.today = t // 86_400, {}
        for s, b in bars.items():
            d = self.today.setdefault(s, {"open": b.open, "high": b.high, "low": b.low, "volume": 0, "value": 0})
            d["high"], d["low"] = max(d["high"], b.high), min(d["low"], b.low)
            d["volume"], d["value"] = d["volume"] + b.volume, d["value"] + b.value
            self._write(self.bars[s], {
                "day": self.day, "open": b.open, "high": b.high, "low": b.low, "close": b.close, "volume": b.volume,
                "traded_value": b.value, "change_from_prev_close_pct": self._change(s, b.close),
                "day_open": d["open"], "day_high": d["high"], "day_low": d["low"], "day_volume": d["volume"],
                "vwap": rounded(Fraction(d["value"], d["volume"]))})

    def _write(self, where: list, item: Any) -> None:
        where.append(item)
        self.written.append(where)

    def _change(self, s: str, close: int) -> Fraction:
        return rounded(Fraction(close - self.prev[s], self.prev[s]))

    def discard(self) -> None:
        """오류가 난 봉을 없던 일로 한다. 오늘의 누적은 남는다."""
        for where in self.written:
            where.pop()

    def field(self, s: str, name: str, lag: int) -> Fraction | None:
        bars = self.bars[s]
        if len(bars) <= lag:
            return None
        if name in TODAY and bars[-1 - lag]["day"] != self.day:
            return None
        return Fraction(bars[-1 - lag][name])

    def remember(self, inputs: Callable[[str], Any], reads: frozenset[str], member: bool,
                 every: bool = False) -> Callable[[str], list]:
        """새 봉이 생길 때마다 inputs 의 값을 적어 두는 목록. every 면 읽는 종목 모두에 새 봉이 있어야 적는다."""
        kept: dict[str, list] = defaultdict(list)

        def note() -> None:
            for m in STOCKS.values() if member else ("",):
                needed = reads | {m} if member else reads
                if needed <= self.new if every else not needed or needed & self.new:
                    self._write(kept[m], (self.t, inputs(m)))
        self.notes.append(note)
        return lambda m: kept[m if member else ""]


def mean(xs: list[Fraction]) -> Fraction:
    return rounded(sum(xs) / len(xs))


def stdev(xs: list[Fraction]) -> Fraction:
    average = sum(xs) / len(xs)
    spread = sum((x - average) ** 2 for x in xs) / len(xs)
    with localcontext(prec=80):
        root = (Decimal(spread.numerator) / Decimal(spread.denominator)).sqrt()
        return Fraction(root.quantize(Decimal("0.000001"), ROUND_HALF_EVEN))


def ema(xs: list[Fraction], n: int) -> Fraction | None:
    if len(xs) < n:
        return None
    value = mean(xs[:n])
    for x in xs[n:]:
        value = rounded((2 * x + (n - 1) * value) / (n + 1))
    return value


def rsi(xs: list[Fraction], n: int) -> Fraction | None:
    changes = [b - a for a, b in zip(xs, xs[1:])]
    if len(changes) < n:
        return None
    up, down = mean([max(c, 0) for c in changes[:n]]), mean([max(-c, 0) for c in changes[:n]])
    for c in changes[n:]:
        up, down = rounded((up * (n - 1) + max(c, 0)) / n), rounded((down * (n - 1) + max(-c, 0)) / n)
    return rounded(100 * up / (up + down)) if up + down else Fraction(50)


def since_missing(xs: list) -> list:
    """값없음이 있으면 그 뒤만."""
    last = max((i for i, x in enumerate(xs) if x is None), default=-1)
    return xs[last + 1 :]


WINDOWS: dict[str, Callable[[list, int], Any]] = {
    "sma": lambda xs, n: mean(xs[-n:]) if len(xs) >= n else None,
    "highest": lambda xs, n: max(xs[-n:]) if len(xs) >= n else None,
    "lowest": lambda xs, n: min(xs[-n:]) if len(xs) >= n else None,
    "stdev": lambda xs, n: stdev(xs[-n:]) if len(xs) >= n else None,
    "ema": ema, "rsi": rsi,
}
COMPARISONS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "==": operator.eq,
               "!=": operator.ne}


class Maker:
    """무작위 식. depth 가 0 이면 더 겹치지 않는다. inside 면 where 안이라 close 처럼 종목 없이 쓴 값도 만든다."""

    def __init__(self, dice: random.Random, world: World):
        self.dice, self.world = dice, world
        self.names: dict[str, list[Made]] = defaultdict(list)  # 종류 → 이름을 붙인 식
        self.inside = False

    def make(self, kind: str, depth: int) -> Made:
        if self.names[kind] and self.dice.random() < 0.25:
            return self.dice.choice(self.names[kind])
        return getattr(self, kind)(depth)

    # ---- 재료 ----------------------------------------------------------------

    def _field(self, *names: str) -> Made:
        name, lag = self.dice.choice(names), self.dice.choice((0, 0, 0, 1, 2))
        after = f"[{lag}]" if lag else ""
        if self.inside and self.dice.random() < 0.7:
            return Made(name + after, lambda m: self.world.field(m, name, lag), member=True,
                        before=lambda m, k: self.world.field(m, name, lag + k))
        owner = self.dice.choice("abc")
        s = STOCKS[owner]
        return Made(f"{owner}.{name}{after}", lambda m: self.world.field(s, name, lag), frozenset({s}),
                    before=lambda m, k: self.world.field(s, name, lag + k))

    def _number(self, *choices: str) -> Made:
        text = self.dice.choice(choices)
        return Made(text, lambda m, value=Fraction(text): value)

    def _join(self, text: str, f: Callable, *parts: Made) -> Made:
        """값을 받아 값을 내는 식. 하나라도 값없음이면 값없음이다."""
        def now(m: str) -> Any:
            values = [p.now(m) for p in parts]
            return None if None in values else f(*values)
        return Made(text.format(*(p.text for p in parts)), now, frozenset().union(*(p.reads for p in parts)),
                    any(p.member for p in parts))

    def _window(self, kind: str, depth: int, *ops: str) -> Made:
        x, op, n = self.make(kind, depth - 1), self.dice.choice(ops), self.dice.choice((1, 2, 3, 5))
        kept = self.world.remember(x.now, x.reads, x.member)
        return Made(f"{op}({x.text}, {n})", lambda m: WINDOWS[op](since_missing([v for _, v in kept(m)]), n), x.reads,
                    x.member)

    def _ago(self, kind: str, depth: int) -> Made:
        x, k = self.make(kind, depth - 1), self.dice.choice((1, 2))
        if x.before:  # (day_high[1])[2] 는 day_high[3] 이다. 어제의 봉이면 값없음이다
            return replace(x, text=f"({x.text})[{k}]", now=lambda m: x.before(m, k),
                           before=lambda m, more: x.before(m, k + more))
        kept = self.world.remember(x.now, x.reads, x.member)
        return Made(f"({x.text})[{k}]", lambda m: kept(m)[-1 - k][1] if len(kept(m)) > k else None, x.reads, x.member)

    def _any(self, depth: int, simple: Callable[[], Made], *deeper: Callable[[], Made]) -> Made:
        return simple() if depth <= 0 or self.dice.random() < 0.2 else self.dice.choice(deeper)()

    # ---- 종류마다 ---------------------------------------------------------------

    def price(self, depth: int) -> Made:
        again = lambda: self.make("price", depth - 1)  # noqa: E731
        return self._any(
            depth,
            lambda: self._field("open", "high", "low", "close", "close", "day_open", "day_high", "day_low", "vwap"),
            lambda: self._join("({} + {})", lambda a, b: a + b, again(), again()),
            lambda: self._join("({} - {})", lambda a, b: a - b, again(), again()),
            lambda: self._join("{} * {}", lambda a, b: rounded(a * b), again(), self.make("number", 0)),
            lambda: self._join("max({}, {})", max, again(), again()),
            lambda: self._join("abs({} - {})", lambda a, b: abs(a - b), again(), again()),
            lambda: self._join("{} / {}", divided, self._field("traded_value"), self.quantity(0)),
            lambda: self._window("price", depth, "sma", "highest", "lowest", "ema", "stdev"),
            lambda: self._ago("price", depth))

    def quantity(self, depth: int) -> Made:
        again = lambda: self.make("quantity", depth - 1)  # noqa: E731
        return self._any(
            depth, lambda: self._field("volume", "volume", "day_volume"),
            lambda: self._join("({} - {})", lambda a, b: a - b, again(), again()),
            lambda: self._join("min({}, {})", min, again(), again()),
            lambda: self._window("quantity", depth, "sma", "highest", "lowest", "ema"),
            lambda: self._ago("quantity", depth))

    def ratio(self, depth: int) -> Made:
        kind = self.dice.choice(("price", "quantity"))
        part = lambda: self.make(kind, depth - 1)  # noqa: E731
        return self._any(
            depth, lambda: self._field("change_from_prev_close_pct"),
            lambda: self._join("{} / ({})", divided, part(), part()),
            lambda: self._join("gap({}, {})", lambda x, y: divided(x - y, y), part(), part()),
            lambda: self._join("{} / ({} - {})", lambda x, y, z: divided(x, y - z),
                               *(self.quantity(0) for _ in range(3))),  # 자주 0 이 된다
            lambda: self._join("-({})", lambda a: -a, self.make("ratio", depth - 1)),
            lambda: self._ago("ratio", depth))

    def number(self, depth: int) -> Made:
        return self._any(
            depth, lambda: self._number("2", "0.5", "1.003", "3", "0.333333"),
            lambda: self._window("price", depth, "rsi"),
            lambda: self._join("({} + {})", lambda a, b: a + b, self.make("number", depth - 1),
                               self.make("number", depth - 1)),
            lambda: self.count(depth) if not self.inside else self._number("7"))

    def bool(self, depth: int) -> Made:
        again = lambda: self.make("bool", depth - 1)  # noqa: E731
        return self._any(
            depth, self._compare, self._compare, self._compare,
            lambda: self._logic("and", again(), again()),
            lambda: self._logic("or", again(), again()),
            lambda: self._join("not ({})", lambda a: not a, again()),
            lambda: self._cross(depth), lambda: self._cross(depth),
            lambda: self._within(again()), lambda: self._ago("bool", depth), lambda: self._near(depth))

    def _compare(self) -> Made:
        kind, op = self.dice.choice(("price", "quantity", "ratio")), self.dice.choice(list(COMPARISONS))
        return self._join(f"({{}} {op} {{}})", COMPARISONS[op], self.make(kind, 1), self.make(kind, 1))

    def _near(self, depth: int) -> Made:
        """같은 인자를 여러 번 읽는 fn. 앞에서 답이 정해지면 뒤는 계산하지 않는다."""
        x, y = self.make("price", depth - 1), self.make("price", depth - 1)
        first = self._logic("and", self._join("", operator.gt, x, y),
                            self._join("", lambda a, b: a < rounded(b * Fraction("1.01")), x, y))
        whole = self._logic("or", first, self._join("", operator.eq, x, y))
        return Made(f"near({x.text}, {y.text})", whole.now, whole.reads, whole.member)

    def _logic(self, word: str, a: Made, b: Made) -> Made:
        decides = word == "or"

        def now(m: str) -> bool | None:
            left = a.now(m)
            if left is decides:
                return left  # 오른쪽은 보지 않는다. 0 으로 나누는 식이 있어도 괜찮다
            right = b.now(m)
            return right if right is decides or left is not None else None
        return Made(f"({a.text} {word} {b.text})", now, a.reads | b.reads, a.member or b.member)

    def _cross(self, depth: int) -> Made:
        a, b = self.make("price", depth - 1), self.make("price", depth - 1)
        reads, member, above = a.reads | b.reads, a.member or b.member, self.dice.random() < 0.5
        kept = self.world.remember(lambda m: (a.now(m), b.now(m)), reads, member, every=True)

        def now(m: str) -> bool | None:
            if not all(s in self.world.new for s in (reads | {m} if member else reads)):
                return False
            pairs = [pair for _, pair in kept(m)[-2:]]
            if len(pairs) < 2 or any(None in pair for pair in pairs):
                return None
            (a0, b0), (a1, b1) = pairs
            return a0 <= b0 and a1 > b1 if above else a0 >= b0 and a1 < b1
        return Made(f"crosses_{'above' if above else 'below'}({a.text}, {b.text})", now, reads, member)

    def _within(self, x: Made) -> Made:
        minutes = self.dice.choice((1, 2, 4))
        kept = self.world.remember(x.now, x.reads, x.member)

        def now(m: str) -> bool | None:
            if not kept(m):
                return None
            recent = [v for t, v in kept(m) if t > self.world.t - 60 * minutes]
            return True if True in recent else None if None in recent else False
        return Made(f"within({x.text}, {minutes}m)", now, x.reads, x.member)

    # ---- 묶음 ----------------------------------------------------------------

    def member(self, kind: str, depth: int) -> Made:
        """where 나 by 안의 식."""
        self.inside = True
        before = len(self.world.notes)
        while not (made := self.make(kind, depth)).member:
            del self.world.notes[before:]  # 버린 식의 지표는 갱신하지 않는다
        self.inside = False
        return made

    def chosen(self, depth: int) -> tuple[str, Callable[[], list[str]], frozenset[str]]:
        condition = self.member("bool", depth)
        return (f"all where {condition.text}",
                lambda: [s for s in STOCKS.values() if s in self.world.new and condition.now(s) is True],
                frozenset(STOCKS.values()) | condition.reads)

    def count(self, depth: int) -> Made:
        text, now, reads = self.chosen(depth - 1)
        return Made(f"count({text})", lambda m: Fraction(len(now())), reads)


class Statements:
    """무작위 문장들과, 그 문장이 이번 봉에 내야 하는 것."""

    def __init__(self, dice: random.Random, world: World):
        self.dice, self.world, self.maker = dice, world, Maker(dice, world)
        self.lines: list[str] = []
        self.checks: list[Callable[[], Iterable[tuple]]] = []  # 봉마다 (문장 번호, 값) 을 낸다
        self.plots = 0
        for i in range(dice.randrange(4, 9)):
            self._add(i)

    def _add(self, i: int) -> None:
        maker, dice = self.maker, self.dice
        kind = dice.choice(("price", "quantity", "ratio", "number", "bool", "bool"))
        what = dice.random()
        if what < 0.4:
            made = maker.make(kind, 3)
            self.lines.append(f"v{i} = {made.text}")
            self.checks.append(lambda: (made.now(""), [])[1])  # 읽지 않는 이름도 계산은 한다. 0 으로 나누면 오류다
            maker.names[kind].append(Made(f"v{i}", made.now, made.reads))
        elif what < 0.75:
            line, check = self._draw(kind)
            self.lines.append(line)
            self.checks.append(check)
        elif what < 0.9:
            condition = maker.make("bool", 2)
            skipped = [] if kind == "bool" else [(self.plots, None)]  # if 를 건너뛰면 그 안의 선은 끊긴다
            line, check = self._draw(kind)
            self.lines.append(f"if {condition.text} {{ {line} }}")
            self.checks.append(lambda: check() if condition.now("") is True else skipped)
        else:
            self._order()

    def _draw(self, kind: str) -> tuple[str, Callable[[], Iterable[tuple]]]:
        at, self.plots = self.plots, self.plots + 1
        made = self.maker.make(kind, 3)
        if kind == "bool":
            return f"highlight({made.text})", lambda: [(at, True)] if made.now("") is True else []
        return f"plot({made.text})", lambda: [(at, None if (v := made.now("")) is None else float(v))]

    def _order(self) -> None:
        if any("buy(" in line for line in self.lines):  # 같은 종목을 사는 문장은 하나만 쓸 수 있다
            return
        if self.dice.random() < 0.3:
            text, chosen = "all", lambda: [s for s in STOCKS.values() if s in self.world.new]
        else:
            text, chosen, _ = self.maker.chosen(1)
        by = self.maker.member(self.dice.choice(("price", "quantity", "ratio")), 1)

        def check() -> Iterable[tuple]:
            ranked = [(-value, s) for s in chosen() if (value := by.now(s)) is not None]
            return [("buy", s) for _, s in sorted(ranked)[:2]]
        self.lines += [f"if true {{ buy(top({text}, 2, by={by.text}), 1shares) }}", "stop_loss(all, 5%)"]
        self.checks.append(check)

    def source(self) -> str:
        return HEADER + "on bar_close(1m) {\n" + "".join(f"    {line}\n" for line in self.lines) + "}\n"

    def step(self, t: int, bars: dict[str, Bar]) -> list[tuple] | None:
        """이 봉에 나와야 하는 것. 버려야 하는 봉이면 None."""
        self.world.arrive(t, bars)
        try:
            for note in self.world.notes:
                note()
            return [item for check in self.checks for item in check()]
        except Broken:
            self.world.discard()
            return None


def bars_of(dice: random.Random, prices: dict[str, int], count: int) -> Iterable[dict[str, Bar]]:
    """이틀에 걸친 봉. 값이 자주 같아지게 몇 원씩만 움직이고, 종목마다 봉이 없는 시각이 있다."""
    for i in range(count):
        day, minute = (0, i) if i < count // 2 else (1, i - count // 2)
        bars = {}
        for s in prices:
            if dice.random() < 0.8:
                first = prices[s]
                prices[s] = close = max(first + dice.choice((-3, -1, 0, 0, 1, 2)), 1)
                volume = dice.choice((1, 2, 2, 3, 7))
                bars[s] = bar(s, minute, close, day=day, open=first, high=max(first, close) + dice.randrange(2),
                              low=min(first, close), volume=volume, value=close * volume)
        if bars:
            yield bars


@pytest.mark.parametrize("seed", range(8))
def test_random_programs_match_a_slow_calculator(seed):
    dice, failed_bars, compared = random.Random(seed), 0, 0
    for _ in range(25):
        prices = {HYNIX: 100, HANMI: 103, SAMSUNG: 98}
        world = World(dict(prices))
        made = Statements(dice, world)
        program = program_of(made.source())
        vm, market = VM(program), Market(prev=dict(prices))
        charts, ids = [plot.symbols[0] for plot in program.plots], {plot.id: i for i, plot in enumerate(program.plots)}
        for bars in bars_of(dice, prices, 60):
            t = next(iter(bars.values())).t + 60
            expected = made.step(t, bars)
            got = vm.step(t, bars, market, frozenset(program.trade_symbols), trace=dice.random() < 0.3)
            if expected is None:
                assert got.error and not (got.drawings or got.intents), made.source()
                failed_bars += 1
                continue
            bought = [item for item in expected if item[0] == "buy"]
            drawn = [item for item in expected if item[0] != "buy" and charts[item[0]] in bars]  # 새 봉이 있는 차트에만 그린다
            assert not got.error, (got.error, made.source())
            assert [(ids[d.id], d.value) for d in got.drawings] == drawn, (t, made.source())
            assert [(i.side, i.symbol) for i in got.intents] == bought, (t, made.source())
            compared += len(drawn) + len(bought)
    assert compared > 1_000 and failed_bars > 10  # 정말로 견준 것이 있고, 버린 봉도 있었다


@pytest.mark.parametrize("seed", range(4))
def test_states_alone_are_the_same_as_in_the_lights(seed):
    """켜진 횟수만 셀 때 쓰는 빠른 길도 화면의 신호등과 같은 답을 낸다."""
    dice, on = random.Random(seed), 0
    for _ in range(25):
        prices = {HYNIX: 100, HANMI: 103, SAMSUNG: 98}
        source = Statements(dice, World(dict(prices))).source()
        program = program_of(source)
        slow, fast, market = VM(program), VM(program), Market(prev=dict(prices))
        for bars in bars_of(dice, prices, 40):
            t = next(iter(bars.values())).t + 60
            lights = slow.step(t, bars, market, frozenset(program.trade_symbols), trace=True).watches
            if not fast.step(t, bars, market, frozenset(program.trade_symbols)).error:
                assert fast.states() == {w.id: w.state for w in lights}, (t, source)
                on += sum(w.state is True for w in lights)
    assert on > 200


@pytest.mark.parametrize("seed", range(4))
def test_charts_without_the_trading_rules_draw_the_same(seed):
    dice, compared, with_rules = random.Random(seed), 0, 0
    for _ in range(40):
        prices = {HYNIX: 100, HANMI: 103, SAMSUNG: 98}
        source = Statements(dice, World(dict(prices))).source()
        chart, removed = chart_only(source, env())
        assert ("buy(" in source) == bool(removed) and (removed or chart == source)
        with_rules += bool(removed)
        whole, only, market = program_of(source), program_of(chart), Market(prev=dict(prices))
        assert not only.trade_symbols and [p.symbols for p in whole.plots] == [p.symbols for p in only.plots], source
        vms = VM(whole), VM(only)
        for bars in bars_of(dice, prices, 40):
            t = next(iter(bars.values())).t + 60
            before, after = (vm.step(t, bars, market, frozenset(whole.trade_symbols)) for vm in vms)
            if before.error:  # 버린 봉은 지표에 남지 않는다. 뺀 규칙 때문에 버렸으면 그 뒤의 값이 다를 수 있다
                break
            drawn, again = ([(d.symbol, d.value) for d in result.drawings] for result in (before, after))
            assert drawn == again, source
            compared += len(drawn)
    assert compared > 1_000 and with_rules > 10
