"""언어: 문서와 보관함의 예제, 낱말 사전, 엉뚱한 입력. 다른 test_alchemy_*.py 가 함께 쓰는 도구도 여기에 있다."""
from __future__ import annotations

import json
import random
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from app.alchemy import chart_only, compile, compile_out, dictionary
from app.alchemy.compiler import parse
from app.alchemy.nodes import Literal, walk
from app.alchemy.source import Source, apply_edits
from app.config import ROOT
from app.contracts import Bar, CompileEnv, Limits, PositionView, Program, TextEdit
from app.graph.relations import RelationBook
from app.market import rules
from app.market.universe import load_bundled

SAMSUNG, HYNIX, HANMI = "005930", "000660", "042700"
STOCKS = load_bundled()
BOOK = RelationBook.load(STOCKS)
DAY0 = 1_797_811_200  # 어느 날의 09:00 KST. 86,400 의 배수라 날마다 09:00 이다


# ---- 도구 ------------------------------------------------------------------


def env(symbol: str | None = SAMSUNG, prices: Mapping[str, int] | None = None, **limits: int) -> CompileEnv:
    """차트에 symbol 을 띄우고 컴파일할 준비. 가격을 주지 않은 종목은 50,000원이다."""
    return CompileEnv(STOCKS, BOOK, Limits(**limits), symbol, lambda s: (prices or {}).get(s, 50_000))


def on(*lines: str, every: str = "1m") -> str:
    return f"on bar_close({every}) {{\n" + "".join(f"    {line}\n" for line in lines) + "}\n"


def program_of(source: str, setting: CompileEnv | None = None) -> Program:
    result = compile(source, setting or env())
    assert result.program, (result.diagnostics, source)
    return result.program


@dataclass
class Market:
    """VM 이 봉 말고 물어보는 값."""

    prev: Mapping[str, int] = field(default_factory=dict)
    index: Mapping[str, int] = field(default_factory=dict)
    positions: Mapping[str, PositionView] = field(default_factory=dict)

    def prev_close(self, symbol: str) -> int | None:
        return self.prev.get(symbol)

    def reference_price(self, symbol: str) -> int | None:
        return self.prev.get(symbol)

    def price_limits(self, symbol: str) -> tuple[int, int] | None:
        return rules.price_limits(self.prev[symbol]) if symbol in self.prev else None

    def index_change_micro(self, market: str) -> int | None:
        return self.index.get(market)

    def position(self, symbol: str) -> PositionView | None:
        return self.positions.get(symbol)


def bar(symbol: str, minute: int, close: int, *, day: int = 0, open: int | None = None, high: int | None = None,
        low: int | None = None, volume: int = 10, value: int | None = None) -> Bar:
    """적지 않은 값은 종가로 채운다."""
    first = close if open is None else open
    return Bar(symbol, DAY0 + day * 86_400 + minute * 60, first, max(first, close) if high is None else high,
               min(first, close) if low is None else low, close, volume, close * volume if value is None else value)


# ---- 예제 -------------------------------------------------------------------

EXAMPLES = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "server/data/examples").glob("*.alchemy"))}
GUIDE = re.findall(r"```text\n(strategy .*?)```", (ROOT / "docs/alchemy.md").read_text(encoding="utf-8"), re.DOTALL)
SETTING = 'leader = stock("SK하이닉스")\ntarget = stock("한미반도체")\ntargets = leader.suppliers\n'


@pytest.mark.parametrize("source", [*EXAMPLES.values(), *GUIDE])
def test_examples_compile_without_a_warning(source):
    result = compile(source, env(prices={HYNIX: 580_000, HANMI: 168_500}))
    assert result.ok and not result.diagnostics, result.diagnostics
    assert [c.label for c in result.checks] == ["문법", "종목 코드", "타입", "미래 데이터 참조", "주문 수량 제한", "중복 주문 방지", "손절 조건",
                                                "거래 헌법 한도"]
    assert all(c.ok for c in result.checks)
    assert result.cards and result.program.watches or not result.program.trade_symbols


def test_there_are_two_examples_in_the_guide_and_five_in_the_library():
    assert len(GUIDE) == 2 and len(EXAMPLES) == 5


def test_what_the_engine_reads_from_the_guide_examples():
    follow, suppliers = (program_of(source) for source in GUIDE)
    assert (follow.name, follow.interval, follow.symbols, follow.trade_symbols) == ("하이닉스 따라 사기", 1, (HYNIX, HANMI),
                                                                                    (HANMI,))
    assert follow.uses_index and follow.guards.daily_loss_limit == 30_000 and not follow.since
    assert [(e.kind, e.symbols, e.value_micro, e.if_unfilled) for e in follow.exits] == [
        ("take_profit", {HANMI}, 30_000, "alert"), ("stop_loss", {HANMI}, 15_000, "alert")]
    known = {m.symbol: m.since for m in BOOK.suppliers(HYNIX)}
    assert set(suppliers.trade_symbols) == set(known) and suppliers.since == known
    assert suppliers.symbols[0] == HYNIX and set(suppliers.symbols) == {HYNIX, *known} and not suppliers.uses_index


# ---- 낱말 사전 ----------------------------------------------------------------

# 사전에 적은 예를 넣어 볼 자리들. 예가 옳으면 이 가운데 한 곳에서는 돌아간다
NAMES = ["trigger = leader.close > leader.open", "entry = trigger", "picks = targets where volume > 1000shares"]
PLACES = [
    "{}",
    "on {} { }",
    "{}\n" + on("x = 1"),
    'leader = stock("SK하이닉스")\n{}\n' + on("x = 1"),
    on("{}"),
    on("x = {}"),
    on("if close > open { {} }", "stop_loss(stock, 1%)"),
    SETTING + on(*NAMES, "{}", "if trigger { buy(target, 1shares) }", "stop_loss(target, 1%)"),
    SETTING + on(*NAMES, "{}", "if trigger { buy(target, 1shares) }"),
    SETTING + on(*NAMES, "{}", "stop_loss(target, 1%)"),
    SETTING + on(*NAMES, "if trigger { {} }", "stop_loss(targets, 1%)"),
    *(SETTING + on(*NAMES, line)
      for line in ("x = {}", "x = leader.{}", 'x = theme("HBM").{}', "x = position(target).{}", "x = targets {}")),
]


def works(text: str) -> bool:
    return any(compile(place.replace("{}", text), env()).ok for place in PLACES)


@pytest.mark.parametrize("word", dictionary(), ids=lambda w: f"{w['kind']}-{w['name']}")
def test_examples_and_snippets_in_the_dictionary_work(word):
    assert word["doc"].endswith("요.") and word["signature"]
    if word["kind"] != "color":
        assert word["name"] in word["example"] and works(word["example"]), word["example"]
    if word["kind"] not in ("param", "color") and ("{" in word["snippet"] or word["kind"] != "keyword"):
        filled = re.sub(r"\$\{\d+:?([^{}]*)\}", r"\1", word["snippet"]).replace("조건", "trigger")  # 사용자가 채울 자리
        assert "$" not in filled and works(filled), filled


def test_the_dictionary_has_every_word_of_the_guide():
    known = {w["name"].removeprefix("stock.").removeprefix("market.") for w in dictionary()}
    text = (ROOT / "docs/alchemy.md").read_text(encoding="utf-8")
    tables = [line for line in text.split("## 4. ")[1].split("## 8. ")[0].splitlines() if line.startswith("| `")]
    names = {name for line in tables for code in re.findall("`([^`]+)`", line.split("|")[1])
             for name in re.findall(r"^\.?([a-z_]+)|\.([a-z_]+)", code)}
    names = {a or b for a, b in names} | set(text.split("색 이름: `")[1].split("`")[0].split())
    names |= {"strategy", "guard", "fn", "if", "where", "on", "signal", "and", "or", "not", "kospi", "kosdaq",
              "suppliers", "members", "theme", "top", "count", "by", "max_slip", "if_unfilled", "name", "color", "text",
              "daily_loss_limit", "daily_buy_limit", "max_order_amount"}
    assert len(names) > 70 and names <= known, names - known


# ---- 화면으로 보내는 모양 ----------------------------------------------------------


def fields_in_types_ts(name: str) -> set[str]:
    text = (ROOT / "web/src/api/types.ts").read_text(encoding="utf-8")
    head, body = re.search(rf"export interface {name}( extends StockRef)? {{\n(.*?)\n}}", text, re.DOTALL).groups()
    return set(re.findall(r"^  (\w+)\??:", body, re.MULTILINE)) | (fields_in_types_ts("StockRef") if head else set())


def test_output_has_the_shape_the_web_expects():
    source = EXAMPLES["2-suppliers"].replace("trigger = ", "x = leader.clse\n    trigger = ")
    good, bad = (json.loads(json.dumps(compile_out(compile(s, env()), STOCKS)))
                 for s in (EXAMPLES["2-suppliers"], source))
    assert (good["ok"], bad["ok"], good["name"], good["interval"]) == (True, False, "하이닉스 공급사 따라 사기", 1)
    error = bad["diagnostics"][0]
    assert error["severity"] == "error" and error["fixes"][0]["edits"][0]["text"] == "close"
    chip = next(p for c in good["cards"] for p in c["parts"] if isinstance(p, dict))
    for value, name in [(good, "CompileOut"), (good["symbols"][0], "StrategySymbol"), (good["checks"][0], "Check"),
                        (good["cards"][0], "Card"), (chip, "Chip"), (good["watches"][0], "WatchSpec"),
                        (error, "Diagnostic"), (error["span"], "Span"), (error["fixes"][0]["edits"][0], "TextEdit"),
                        (dictionary()[0], "Word")]:
        assert set(value) == fields_in_types_ts(name), name
    assert good["symbols"][0] == {"symbol": HYNIX, "name": "SK하이닉스", "market": "KOSPI", "role": "watch"}
    assert {s["role"] for s in good["symbols"][1:]} == {"trade"}


def test_listing_shows_the_code_of_each_line():
    listing = compile(on("signal up = close > sma(close, 3)"), env()).listing
    assert "signal up = close > sma(close, 3)" in listing and "sma" in listing.split("signal up")[1]


# ---- 구문 트리 ----------------------------------------------------------------


def test_code_can_be_edited_through_the_spans_of_the_syntax_tree():
    buying = "if x > 3KRW and not holding(target) { buy(target, 10shares) }"
    source = ('// 😀 시작\ntarget = stock("한미반도체")  // 😀 살 종목\n'
              + on("x = target.close[1] * 2", buying, "stop_loss(target, 1.5%)"))
    nodes, cut = list(walk(parse(source))), Source(source).cut
    assert {type(n).__name__: cut(n.span) for n in reversed(nodes)} == {
        "Module": source, "Assign": 'target = stock("한미반도체")', "Call": 'stock("한미반도체")',
        "Argument": '"한미반도체"', "Literal": '"한미반도체"', "Handler": source[source.index("on bar") :].rstrip("\n"),
        "Binary": "target.close[1] * 2", "Index": "target.close[1]", "Attribute": "target.close", "Name": "target",
        "If": buying, "Logic": "x > 3KRW and not holding(target)", "Unary": "not holding(target)",
        "Action": "buy(target, 10shares)"}
    size = next(n for n in nodes if isinstance(n, Literal) and n.kind == "shares")
    edit = TextEdit(size.span.start, size.span.end, "3shares")
    assert apply_edits(source, [edit]) == source.replace("10shares", "3shares")


# ---- 엉뚱한 입력 --------------------------------------------------------------

_TOKEN = re.compile(r'"[^"\n]*"|//[^\n]*|[A-Za-z_가-힣][A-Za-z_가-힣0-9]*|[0-9.]+[A-Za-z%]*|\s+|.', re.DOTALL)
_ODD = ["😀", "\u00a0", "\r\n", "\ud800", "\x00", "(", ")", "[", "]", "{", "}", ",", "=", "==", "-", "/", "0", '"', "'",
        ";", "#", ":", "3만원", "10주", "where", "and", "not", "if", "signal", "on", "fn", "guard", "top", "holding",
        "position", "theme", "stock", "crosses_above"]


def mangled(source: str, rng: random.Random) -> str:
    """조각을 지우고, 바꾸고, 끼워 넣은 코드."""
    tokens = _TOKEN.findall(source)
    for _ in range(rng.choice([1, 1, 2, 5])):
        at = rng.randrange(len(tokens))
        match rng.randrange(4):
            case 0:
                del tokens[at : at + rng.randrange(1, 6)]
            case 1:
                tokens[at] = rng.choice(_ODD)
            case 2:
                tokens.insert(at, rng.choice(_ODD + tokens))
            case _:
                tokens = tokens[: at + 1]
        tokens = tokens or ["on"]
    return "".join(tokens)


@pytest.mark.parametrize("seed", range(4))
def test_no_input_breaks_the_compiler(seed):
    rng, setting = random.Random(seed), env(prices={HYNIX: 580_000, HANMI: 168_500})
    originals, working = [*EXAMPLES.values(), *GUIDE], 0
    for _ in range(150):
        source = mangled(rng.choice(originals), rng)
        result = compile(source, setting)
        size = len(source.encode("utf-16-le", "surrogatepass")) // 2
        assert result.ok == (not any(d.is_error for d in result.diagnostics)), source
        for d in result.diagnostics:
            assert 0 <= d.span.start <= d.span.end <= size and d.message.endswith("요."), (d, source)
            for fix in d.fixes:
                compile(apply_edits(source, fix.edits), setting)
        for card in result.cards:
            smaller = compile(apply_edits(source, card.remove), setting)
            assert smaller.ok or not result.ok, (card, source, smaller.diagnostics)
        json.dumps(compile_out(result, STOCKS))
        chart, _ = chart_only(source, setting)
        assert not result.ok or compile(chart, setting).ok, source
        working += result.ok
    assert 0 < working < 150  # 돌아가는 코드와 틀린 코드가 모두 나왔다


@pytest.mark.parametrize("source, message", [
    ("a" * 100_001, "코드가 너무 길어요"),
    (on("x = " + "(" * 90_000), "닫을 ')'가 필요해요"),
    (on("signal up = " + "not " * 20_000 + "true"), "식이 너무 길거나 깊어요"),
    (on("if close > open { " * 5_000), "너무 깊"),
    (on("x = " + " + ".join(["close"] * 10_000)), "식이 너무 길거나 깊어요"),
    ("fn f0(x) = x\n" + "\n".join(f"fn f{i}(x) = f{i - 1}(x) + f{i - 1}(x)" for i in range(1, 50)) + "\n"
     + on("a = f49(close)"), "식이 너무 커요"),
    (on(*(f"plot(sma(close + {i}KRW, 60000))" for i in range(20))), "지표가 기억할 값이"),
    (on(*(f"if close > {i}KRW {{ sell(stock) }}" for i in range(1_500))), "1,000개를 넘어요"),
], ids=["long", "brackets", "nots", "ifs", "sum", "functions", "memory", "cards"])
def test_huge_code_gets_a_clear_error_quickly(source, message):
    begin = time.process_time()
    result = compile(source, env())
    assert time.process_time() - begin < 2
    assert not result.ok and message in result.diagnostics[0].message, result.diagnostics[0]
    assert chart_only(source, env()) == (source, [])


def test_too_many_bars_to_remember_is_told_once():
    result = compile(on(*(f"plot(sma(close + {i}KRW, 60000))" for i in range(20))), env())
    assert [d.code for d in result.diagnostics] == ["E_WINDOW"]
