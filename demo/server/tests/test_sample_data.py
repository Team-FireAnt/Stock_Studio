"""demo 와 나란히 있는 sample_data 폴더를 그대로 읽어, 화면에 나오는 숫자가 파일과 똑같은지 본다. 기대값은 서버의 코드를 쓰지 않고 파일에서 바로 센다."""
from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import collector_settings, need_files
from fastapi import HTTPException

from app import live_clock
from app.ai.service import AiService
from app.alchemy import VM, compile
from app.config import ROOT
from app.contracts import CompileEnv, Limits
from app.engine.account import Costs
from app.engine.lab import Lab, Plan, close_of
from app.engine.service import TradingService
from app.graph.relations import RelationBook
from app.hub import Hub
from app.market import rules, universe
from app.market.candle_store import CandleStore
from app.market.matrix import IndexHistory
from app.market.service import MarketService
from app.saved import Saved

need_files()
FOLDER = ROOT.parent / "sample_data"
ROWS = [json.loads(line) for file in sorted(FOLDER.glob("*candles*.jsonl")) for line in file.read_text(encoding="utf-8").splitlines() if line]
SYMBOLS = sorted({r["code"] for r in ROWS})
LAST = max(r["time"] for r in ROWS)[:10]  # 파일에 담긴 마지막 날
OVER = datetime.fromisoformat(f"{LAST}T21:00:00+09:00")  # 그날이 모두 지난 때
STOCKS = universe.load_bundled()
MINUTES = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "60m": 60, "120m": 120, "240m": 240}


def epoch(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


@pytest.fixture(scope="module")
def store() -> CandleStore:
    return CandleStore(FOLDER, STOCKS, now=OVER.timestamp)


@pytest.fixture(scope="module")
def market(store, tmp_path_factory) -> Iterator[MarketService]:
    """파일의 마지막 날이 모두 지난 뒤의 시장."""
    folder: Path = tmp_path_factory.mktemp("sample-data")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rules, "now_kst", lambda: OVER)
        index = IndexHistory(store, folder)
        yield MarketService(collector_settings("", folder), store, Saved(":memory:"), Hub(), RelationBook([], []), index)


def bars_of(market: MarketService, symbol: str, tf: str, hours: str) -> list[tuple]:
    """왼쪽 끝까지 이어서 읽은 봉."""
    found, before = [], None
    while True:
        page = market.pages.candles(symbol, tf, 150, before, all_hours=hours == "all")
        found = [tuple(b) for b in page["bars"]] + found
        if not page["more"]:
            return found
        before = page["bars"][0][0]


def joined(rows: list[dict], start_of) -> list[tuple]:
    out: dict[int, list] = {}
    for r in rows:
        t = start_of(datetime.fromisoformat(r["time"]))
        b = out.setdefault(int(t.timestamp()), [r["open"], r["high"], r["low"], r["close"], 0, 0])
        b[1:4] = max(b[1], r["high"]), min(b[2], r["low"]), r["close"]
        b[4] += r["volume"]
        b[5] += r["traded_value"]
    return [(t, *b) for t, b in out.items()]


@pytest.mark.parametrize("symbol", SYMBOLS)
@pytest.mark.parametrize("hours", ["regular", "all"])
def test_every_minute_chart_is_the_file_added_up(market, symbol, hours):
    rows = sorted((r for r in ROWS if r["code"] == symbol and (hours == "all" or r["session"] == "regular")), key=lambda r: r["time"])
    assert rows
    for tf, n in MINUTES.items():
        def start_of(t: datetime, n: int = n) -> datetime:
            """장 시작 전은 08:00, 나머지는 09:00 부터 n 분씩 나눈다. 애프터마켓의 첫 봉은 15:40 에 시작한다."""
            opened = t.replace(hour=8 if t.hour == 8 else 9, minute=0)
            start = opened + (t - opened) // timedelta(minutes=n) * timedelta(minutes=n)
            return max(start, t.replace(hour=15, minute=40)) if (t.hour, t.minute) >= (15, 40) else start

        assert bars_of(market, symbol, tf, hours) == joined(rows, start_of), tf


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_the_longer_charts_and_the_head_of_the_page(market, symbol):
    rows = sorted((r for r in ROWS if r["code"] == symbol and r["session"] == "regular"), key=lambda r: r["time"])
    days = joined(rows, lambda t: t.replace(hour=9, minute=0))
    assert [b[1:] for b in bars_of(market, symbol, "1d", "regular")] == [b[1:] for b in days]
    weeks = joined(rows, lambda t: (t - timedelta(days=t.weekday())).replace(hour=9, minute=0))
    assert bars_of(market, symbol, "1w", "regular") == weeks
    page, today = market.pages.detail(symbol), [r for r in rows if r["time"].startswith(LAST)]
    assert (page["price"], page["prev_close"], page["open"]) == (today[-1]["close"], today[0]["prev_close"], today[0]["open"])
    assert (page["high"], page["low"]) == (max(r["high"] for r in today), min(r["low"] for r in today))
    assert (page["volume"], page["value"]) == (sum(r["volume"] for r in today), sum(r["traded_value"] for r in today))
    after = max((r for r in ROWS if r["code"] == symbol and r["session"] == "after" and r["time"].startswith(LAST)), key=lambda r: r["time"])
    assert (page["off_hours"]["price"], page["off_hours"]["t"]) == (after["close"], epoch(after["time"]))


def test_the_question_box_tells_the_numbers_of_the_file(market, monkeypatch):
    """종가를 정하는 거래는 15:30 의 봉에 있고, 구간을 말한 최고가와 정규장 밖의 거래량은 봉을 세어야 나온다."""
    monkeypatch.setattr(rules, "now", OVER.timestamp)
    book = RelationBook([], [])
    ai = AiService(SimpleNamespace(settings=SimpleNamespace(anthropic_api_key="", anthropic_model=""), universe=STOCKS, book=book, market=market,
                                   graph=None, store=SimpleNamespace(has=market.pages._store.has)))
    for symbol in SYMBOLS:
        rows = [r for r in ROWS if r["code"] == symbol and r["time"].startswith(LAST)]
        regular = [r for r in rows if r["session"] == "regular"]
        morning = [r for r in regular if r["time"] < f"{LAST}T12:00"]
        early, late = (sum(r["volume"] for r in rows if r["session"] == part) for part in ("pre", "after"))
        for question, told in {
            "15:30에 얼마였어?": f"오후 3시 30분에는 {regular[-1]['close']:,}원이었어요.",
            "9시에 얼마였어?": f"시가는 {regular[0]['open']:,}원이에요. 전날 종가보다",
            "오전 최고가는?": f"9시부터 12시까지 가장 높은 값은 {max(r['high'] for r in morning):,}원, "
                        f"가장 낮은 값은 {min(r['low'] for r in morning):,}원이에요.",
            "시간외 거래량은?": f"거래량은 정규장이 열리기 전에 {early:,}주, 끝난 뒤에 {late:,}주예요.",
            "얼마에 시작했어?": f"이날 시가는 {regular[0]['open']:,}원",
        }.items():
            said = [line["text"] for block in ai.ask(symbol, question)["blocks"] for line in block["lines"]]
            assert any(told in line for line in said) and not any("저장된 시세는" in line for line in said), (question, said)


def test_before_the_first_session_only_the_early_price_is_known(tmp_path, monkeypatch):
    """파일의 첫 거래일이 열리기 전. 정규장 시세는 없고, 장 시작 전의 마지막 가격만 있다."""
    first = min(r["time"] for r in ROWS)[:10]
    now = datetime.fromisoformat(f"{first}T08:30:20+09:00")
    monkeypatch.setattr(rules, "now_kst", lambda: now)
    early = CandleStore(FOLDER, STOCKS, now=now.timestamp)
    market = MarketService(collector_settings("", tmp_path), early, Saved(":memory:"), Hub(), RelationBook([], []), IndexHistory(early, tmp_path))
    for symbol in SYMBOLS:
        rows = [r for r in ROWS if r["code"] == symbol and r["time"] < f"{first}T08:30"]
        page = market.pages.detail(symbol)
        assert (page["price"], page["open"], page["change_pct"]) == (rows[0]["prev_close"], None, None)
        assert page["off_hours"] == {"price": rows[-1]["close"], "t": epoch(rows[-1]["time"]),
                                     "change_pct": pytest.approx((rows[-1]["close"] / rows[0]["prev_close"] - 1) * 100, abs=1e-5)}
        assert market.pages.candles(symbol, "1m", 100, None)["bars"] == []


def test_the_data_page_counts_a_bar_as_soon_as_it_is_over(tmp_path, monkeypatch):
    """파일의 봉을 세는 일은 금방 끝나서 답을 기억해 두지 않는다. 기억해 두면 첫 봉이 끝난 뒤에도 정규장의 봉이 0개라고 한다."""
    clock = [datetime.fromisoformat(f"{LAST}T09:00:59+09:00")]
    monkeypatch.setattr(rules, "now_kst", lambda: clock[0])
    store = CandleStore(FOLDER, STOCKS, now=lambda: clock[0].timestamp())
    market = MarketService(collector_settings("", tmp_path), store, Saved(":memory:"), Hub(), RelationBook([], []), IndexHistory(store, tmp_path))
    day = clock[0].date()
    before = {row["symbol"]: row["regular"] for row in market.pipeline(day)["bars"]}
    clock[0] += timedelta(seconds=1)
    after = {row["symbol"]: row["regular"] for row in market.pipeline(day)["bars"]}
    opened = {r["code"] for r in ROWS if r["time"].startswith(f"{LAST}T09:00")}
    assert not any(before.values()) and {symbol for symbol, count in after.items() if count} == opened


@pytest.mark.parametrize(("clock", "told"), [("08:30:20", "첫 1분봉이 끝나는 09:01부터"), ("09:01:01", "첫 1분봉이 끝나는 09:01부터"),
                                             ("09:01:03", "아직 저장된 시세가 없어요"), ("16:00:00", "아직 저장된 시세가 없어요")])
def test_a_backtest_before_the_first_bar_says_when_to_come_back(monkeypatch, clock, told):
    now = datetime.fromisoformat(f"{LAST}T{clock}+09:00")
    monkeypatch.setattr(rules, "now", now.timestamp)
    monkeypatch.setattr(rules, "now_kst", lambda: now)
    with pytest.raises(HTTPException, match=told) as refused:
        TradingService._stored_days(SimpleNamespace(_lab=SimpleNamespace(stored_days=list)))
    assert refused.value.status_code == 409


def test_what_is_missing_is_not_made_up(market):
    symbol = SYMBOLS[0]
    status = market.status()
    assert status["has"] == {"trades": False, "book": False, "index": False, "news": False, "filings": False}
    assert status["feed"]["state"] == "ended" and status["label"].startswith("sample_data · ")
    assert market.indices()["items"] == [] and "지수가 없어요" in market.indices()["note"]
    assert market.pages.candles(symbol, "tick", 100, None)["bars"] == []
    assert market.pages.trades(symbol, 50) == market.pages.news(symbol) == market.pages.disclosures(symbol) == []
    assert {row["symbol"] for row in market.ranking()["rows"]} == set(SYMBOLS)
    assert all(row["strength"] is None for row in market.ranking()["rows"])


# ---- 예제 전략 ----------------------------------------------------------------


EXAMPLES = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "server/data/examples").glob("*.alchemy"))}
BUYERS = {name: code for name, code in EXAMPLES.items() if "buy(" in code}
FIRST_FILE = "20261224-candles.jsonl"  # 예제의 숫자는 이 파일의 하루에 맞춰 정했다


@pytest.mark.skipif(not (FOLDER / FIRST_FILE).exists(), reason=f"sample_data 에 {FIRST_FILE} 이 없다")
@pytest.mark.parametrize("name", BUYERS)
def test_every_example_that_buys_finds_something_to_buy(store, tmp_path, name):
    env = CompileEnv(universe=STOCKS, relations=RelationBook.load(STOCKS), limits=Limits(), symbol=None, price_of=lambda s: None,
                     has_data=lambda s: s in store.symbols, has_index=False)
    result = compile(BUYERS[name], env)
    assert result.ok, result.diagnostics
    day = datetime.fromisoformat("2026-12-24").date()
    session, trader = Lab(store, IndexHistory(store, tmp_path), VM, now=lambda: float(rules.at(day, rules.AFTER_CLOSE))).open(
        Plan(result.program, (day,), close_of(day), 10_000_000, Costs(), Limits()))
    session.advance(close_of(day))
    assert trader.trades and trader.error == ""


# ---- run.sh live 의 시각 --------------------------------------------------------


def test_live_starts_shortly_before_the_examples_buy():
    day = datetime.fromisoformat("2026-12-24").date()
    assert live_clock.opening(day) == epoch("2026-12-24T10:42:00+09:00")
    assert live_clock.opening(day, "14:15") == epoch("2026-12-24T14:15:00+09:00")
    for wrong, told in {"7:00": "09:00 처럼", "아침": "09:00 처럼", "14:15Z": "09:00 처럼", "14:15+09:00": "09:00 처럼",
                        "07:59": "08:00 부터", "20:00": "19:59 사이"}.items():
        with pytest.raises(SystemExit, match=told):
            live_clock.opening(day, wrong)


def test_live_plays_the_last_day_with_a_session(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DEMO_SAMPLE_DATA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["live_clock", "14:15"])
    file = tmp_path / "x-candles.jsonl"
    file.write_text("".join(json.dumps(r) + "\n" for r in ROWS if r["session"] == "pre"), encoding="utf-8")
    with pytest.raises(SystemExit, match="다시 볼 날이 없습니다"):
        live_clock.main()
    file.write_text("".join(json.dumps(r) + "\n" for r in ROWS), encoding="utf-8")
    live_clock.main()
    said = datetime.fromisoformat(f"{LAST}T14:15:00+09:00")
    assert capsys.readouterr().out == f"{int(said.timestamp())} {said:%-m월 %-d일 %H:%M}\n"
