"""백테스트와 실행 API. 수집기가 저장한 것과 같은 모양의 시세, 진짜 컴파일러와 VM 으로 처음부터 끝까지 돌리고, 응답의 모양을 types.ts 와 견준다."""
from __future__ import annotations

import asyncio
import re
import threading
import time
from dataclasses import replace
from datetime import date, timedelta
from datetime import time as clock_time
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from clickhouse_connect.driver.exceptions import OperationalError
from conftest import collector_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_core import Disk
from test_engine_paper import Silent
from test_engine_session import Remembering, index_folder, week_database

from app.api import strategies, trading
from app.config import ROOT
from app.db import Database
from app.engine.account import Account, Holding, Trade
from app.engine.service import TradingService
from app.graph.relations import RelationBook
from app.hub import Hub
from app.market import rules
from app.market.matrix import IndexHistory
from app.market.store import Store
from app.market.universe import load_bundled
from app.saved import Saved
from app.services import Services
from app.strategies import StrategyBook

HYNIX, HANMI = "000660", "042700"
REQUEST = {"from": "2026-12-16", "to": "2026-12-23", "cash": 10_000_000, "fee_pct": 0.015}

# 벌기도 하고 잃기도 해서 시험하기 좋다
FOLLOW = """strategy "시험: 하이닉스 따라 사기"

leader = stock("SK하이닉스")
target = stock("한미반도체")

on bar_close(1m) {
    trigger = leader.change_from_prev_close_pct >= 2%
              and leader.volume > sma(leader.volume[1], 20) * 3
    entry = within(trigger, 10m)
            and crosses_above(target.close, highest(target.high[1], 20))

    if entry and not holding(target) {
        buy(target, 10shares, max_slip=0.5%)
    }
    take_profit(target, 3%)
    stop_loss(target, 1.5%)
}
"""


# 종목을 정하지 않아서 차트에 띄운 종목을 사고파는 코드
ANY_STOCK = """strategy "시험: 아무 종목"

on bar_close(1m) {
    if crosses_above(close, highest(high[1], 20)) and not holding(stock) { buy(stock, 1shares) }
    stop_loss(stock, 1%)
}
"""


class Studio:
    """실행 엔진이 쓰는 것만 진짜로 만든 서버. 시장 서비스에서는 최근 가격만 빌린다."""

    def __init__(self, folder: Path, index_files: Path, *, account: Account | None = None, through=lambda store: store):
        settings = collector_settings(week_database(), folder)
        stocks = load_bundled()
        store = through(Remembering(Store(Database(settings), stocks)))
        saved = Saved(folder / "studio.db")
        if account:
            saved.put("paper", {"account": account.dump(), "orders_after": 0})
        self.prices = store.prev_closes(date(2026, 12, 23))
        self.quiet: set[str] = set()  # 요즘 거래가 멈춘 종목
        market = SimpleNamespace(last_price=self.prices.get, has_data=self._has_data)
        self.svc = SimpleNamespace(market=market, settings=settings, universe=stocks, store=store, saved=saved,
                                   hub=Hub(), book=RelationBook.load(stocks), index=IndexHistory(store, index_files),
                                   strategies=StrategyBook(saved))
        self.svc.check_symbol = Services.check_symbol.fget(self.svc)
        self.svc.compile_env = partial(Services.compile_env, self.svc)
        self.svc.trading = TradingService(self.svc)
        app = FastAPI()
        for module in (trading, strategies):
            app.include_router(module.router, prefix="/api")
        app.state.svc = self.svc
        self.client = TestClient(app)

    def _has_data(self, symbol: str, days: tuple[date, ...] | None = None) -> bool:
        if days is None:
            return symbol in self.prices and symbol not in self.quiet
        return self.svc.store.traded(symbol, days)

    def call(self, method: str, path: str, status: int = 200, **json):
        reply = self.client.request(method, f"/api{path}", json=json or None)
        assert reply.status_code == status, reply.text
        return reply.json() if reply.content else None

    def strategy(self, words: str) -> int:
        return next(s["id"] for s in self.svc.strategies.all() if words in s["name"])

    def backtest(self, strategy_id: int, **changes) -> dict:
        found = self.call("POST", "/backtests", **REQUEST | {"strategy_id": strategy_id} | changes)
        deadline = time.monotonic() + 60
        while found["status"] == "running" and time.monotonic() < deadline:
            time.sleep(0.02)
            found = self.call("GET", f"/backtests/{found['id']}")
        assert found["status"] == "done", found["error"]
        return found


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    made = Studio(tmp_path_factory.mktemp("studio"), index_folder(tmp_path_factory))
    yield made
    made.svc.trading._close()


@pytest.fixture(scope="module")
def follow(studio):
    """시험 전략을 6거래일에 돌린 결과."""
    return studio.backtest(studio.svc.strategies.create("시험: 하이닉스 따라 사기", FOLLOW)["id"])


# ---- types.ts 와 견주기 ----------------------------------------------------------


def _interfaces() -> dict[str, dict[str, bool]]:
    """types.ts 의 이름 → {필드: 생략해도 되는지}."""
    out: dict[str, dict[str, bool]] = {}
    current, depth = None, 0
    for line in (ROOT / "web" / "src" / "api" / "types.ts").read_text(encoding="utf-8").splitlines():
        if found := re.match(r"export interface (\w+)(?: extends (\w+))?", line):
            current, depth = out.setdefault(found[1], dict(out.get(found[2], {}))), 0
        if current is not None and depth == 1 and (field := re.match(r"\s*(\w+)(\??):", line)):
            current[field[1]] = bool(field[2])
        depth += line.count("{") - line.count("}")
        if depth == 0:
            current = None
    return out


TYPES = _interfaces()


def fits(value: dict, name: str, *but_not: str) -> None:
    fields = TYPES[name]
    required = {f for f, optional in fields.items() if not optional} - set(but_not)
    assert required <= value.keys() <= fields.keys(), (name, required - value.keys(), value.keys() - fields.keys())


def fits_run(run: dict) -> None:
    fits(run, "Run")
    fits(run["account"], "Account")
    fits(run["drawings"], "Drawings")
    for key, name in {"orders": "Order", "events": "RunEvent", "trades": "Trade", "lights": "Light",
                      "watches": "WatchSpec"}.items():
        for one in run[key]:
            fits(one, name)
    for one in run["account"]["positions"]:
        fits(one, "Position")


# ---- 백테스트 ----------------------------------------------------------------


def test_result_adds_up(studio, follow):
    result = follow["result"]
    fits(follow, "Backtest")
    fits(result, "BacktestResult")
    fits(result["summary"], "BacktestSummary")
    for key, name in {"trades": "Trade", "orders": "Order", "symbols": "StrategySymbol",
                      "watches": "WatchSpec"}.items():
        assert result[key]
        for one in result[key]:
            fits(one, name)
    fits(result["orders"][0]["fills"][0], "Fill")
    s = result["summary"]
    assert s["days"] == 6 and s["trades"] >= 4 and 0 < s["wins"] < s["trades"]
    assert {t["symbol"] for t in result["trades"]} == {HANMI}
    assert all(o["signal_price"] for o in result["orders"])
    hits = result["watch_hits"]
    assert hits["on"].keys() == {w["id"] for w in result["watches"]}
    assert 6 * 380 <= hits["bars"] <= 6 * 391 and all(0 < n < hits["bars"] for n in hits["on"].values())
    assert [x["role"] for x in result["symbols"]] == ["watch", "trade"]
    # 요약을 거래와 주문에서 따로 다시 센다
    closed = [t for t in result["trades"] if t["exit"] != "open"]
    assert (s["trades"], s["wins"]) == (len(closed), sum(t["pnl"] > 0 for t in closed))
    assert s["pnl"] == sum(t["pnl"] for t in result["trades"]) == result["equity"][-1][1] - 10_000_000
    assert s["fees"] == sum(o["fee"] for o in result["orders"])
    assert s["taxes"] == sum(o["tax"] for o in result["orders"])
    for t in closed:
        assert t["pnl"] == round(t["quantity"] * (t["sell_price"] - t["buy_price"])) - t["cost"]
    for o in result["orders"]:
        prices = [f["price"] for f in o["fills"]] or [o["limit_price"]]
        assert max(prices) <= o["limit_price"] if o["side"] == "buy" else min(prices) >= o["limit_price"]


def test_buys_happen_only_after_the_leader_moved(studio, follow):
    """전략의 조건을 엔진을 거치지 않고 저장된 체결로 확인한다: 사기 전 10분 안에 SK하이닉스가 2% 넘게 올라 있었다."""
    store = studio.svc.store
    for t in follow["result"]["trades"]:
        day = rules.day_of(t["buy_t"])
        prev = store.prev_closes(day)[HYNIX]
        rows = store.trades([HYNIX], rules.at(day, rules.REGULAR_OPEN), t["buy_t"], regular=True)
        recent = rows["price"][rows["ts"] >= t["buy_t"] - 11 * 60]
        assert recent.max() >= prev * 1.02


def test_running_twice_gives_the_same_digest(studio, follow):
    again = studio.backtest(follow["strategy_id"])
    assert again["result"]["digest"] == follow["result"]["digest"]
    assert again["result"]["trades"] == follow["result"]["trades"]
    rows = studio.call("GET", "/backtests")
    assert [r["id"] for r in rows[:2]] == [again["id"], follow["id"]]
    fits(rows[0], "BacktestRow")
    studio.call("DELETE", f"/backtests/{again['id']}", 204)
    assert "이미 지웠을 수" in studio.call("GET", f"/backtests/{again['id']}", 404)["detail"]
    summary = follow["result"]["summary"]
    assert studio.svc.trading.last_backtest(follow["strategy_id"]) == {
        "id": follow["id"], "return_pct": summary["return_pct"], "trades": summary["trades"]}


def test_a_backtest_of_days_that_are_gone_is_not_the_result_of_today(studio, follow, monkeypatch):
    first = date.fromisoformat(follow["request"]["from"])
    for stored, shown in (([first], True), ([first + timedelta(days=1)], False), ([], False)):
        monkeypatch.setattr(studio.svc.store, "days", lambda refresh=False, stored=stored: stored)
        assert bool(studio.svc.trading.last_backtest(follow["strategy_id"])) == shown


@pytest.mark.parametrize(("changes", "word"), [
    ({"from": "2026-12-23", "to": "2026-12-01"}, "늦어요"),
    ({"from": "2020-01-01"}, "2026-12-15부터 2026-12-23 사이에서"),
    ({"from": "2026-12-19", "to": "2026-12-20"}, "사이에서 골라"),
    ({"to": "내일"}, "2026-12-24처럼"),
    ({"cash": 99_999}, "100,000원에서"),
    ({"fee_pct": 1.5}, "0%에서 1%"),
])
def test_wrong_backtest_requests_are_explained(studio, changes, word):
    body = REQUEST | {"strategy_id": studio.strategy("하이닉스 따라 사기")} | changes
    assert word in studio.call("POST", "/backtests", 422, **body)["detail"]


def test_backtest_needs_code_that_trades(studio):
    def refused(status: int, **more) -> str:
        return studio.call("POST", "/backtests", status, **REQUEST, **more)["detail"]

    assert "골라 주세요" in refused(422)
    assert "1번째 줄" in refused(422, source="이건 코드가 아님")
    chart = studio.strategy("거래량 급증")
    assert "사고파는 규칙이 없는" in refused(422, strategy_id=chart, symbol=HANMI)
    assert "사고파는 규칙이 없는" in refused(422, strategy_id=chart)  # 종목을 골라도 돌릴 수 없으므로 종목을 묻지 않는다
    assert "어느 종목의 봉을" in refused(422, source=ANY_STOCK)
    assert "없는 전략" in refused(404, strategy_id=999)


# ---- 저장한 전략 --------------------------------------------------------------


def test_strategies_are_made_changed_and_refused(studio):
    made = studio.call("POST", "/strategies", name="새 이름", source='strategy "옛 이름"\non bar_close(1m) { }')
    fits(made, "Strategy")
    assert (made["name"], made["source"]) == ("새 이름", 'strategy "새 이름"\non bar_close(1m) { }')
    path = f"/strategies/{made['id']}"
    source = made["source"].replace("1m", "5m")
    assert studio.call("PUT", path, source=source, base=made["source"])["source"] == source
    said = studio.call("PUT", path, 409, source=made["source"] + "// 다른 곳", base=made["source"])["detail"]
    assert "다른 곳에서" in said and studio.call("GET", path)["source"] == source
    studio.call("DELETE", path, 204)
    assert "없는 전략" in studio.call("PUT", path, 404, source=source, base=source)["detail"]
    named, unnamed = studio.call("POST", "/strategies", name="틀"), studio.call("POST", "/strategies", name="")
    assert named["source"].startswith('strategy "틀"\n') and unnamed["name"] == "새 전략"
    assert named["id"] > made["id"]
    twin = studio.call("POST", "/strategies", source=named["source"])  # 목록에 같은 이름이 둘이면 어느 것인지 알 수 없다
    assert twin["name"] == "틀 2" and twin["source"].startswith('strategy "틀 2"\n')
    for row in (named, unnamed, twin):
        studio.call("DELETE", f"/strategies/{row['id']}", 204)


def test_examples_can_be_read_and_all_compile(studio):
    found = studio.call("GET", "/strategies/examples")
    assert len(found) == 5
    for example in found:
        fits(example, "StrategyExample")
        made = studio.call("POST", "/strategies", source=example["source"])
        assert made["ok"] and made["name"] == example["name"] + " 2"  # 처음 켤 때 넣어 둔 것이 이미 있다
        studio.call("DELETE", f"/strategies/{made['id']}", 204)


# ---- 디버거 ------------------------------------------------------------------


def test_a_shared_chart_does_not_tell_the_trade_rules(studio):
    example = studio.call("GET", "/strategies/examples")[0]
    item = {"title": "두 종목 함께 보기", "description": "", "source": example["source"]}
    shared = studio.call("POST", "/gallery", **item)
    fits(shared, "GalleryItem")
    assert shared["removed"] == 3  # 무엇을 뺐는지는 답하지도 적어 두지도 않는다
    assert shared["source"].startswith('strategy "두 종목 함께 보기"')  # 전략 이름에도 규칙이 적혀 있을 수 있다
    assert studio.call("GET", "/gallery") == [shared]
    [kept] = studio.svc.saved.rows("SELECT * FROM gallery")
    for words in ("buy", "stop_loss", "10주", "익절", "손절", example["name"]):
        assert words not in str(shared) and words not in str(kept)
    studio.call("DELETE", f"/gallery/{shared['id']}", 204)
    assert studio.call("GET", "/gallery") == []
    studio.call("DELETE", f"/gallery/{shared['id']}", 404)


def test_debugger_opens_on_the_bar_that_bought(studio, follow):
    trade = next(t for t in follow["result"]["trades"] if t["pnl"] < 0)
    film = studio.call("GET", f"/backtests/{follow['id']}/debug/{trade['no']}")
    fits(film, "DebugSession")
    frames, start = film["frames"], film["start"]
    assert film["trade"] == trade and len(frames) >= 380
    for frame in (frames[start], frames[start + 1]):
        fits(frame, "DebugFrame")
        for light in frame["lights"]:
            fits(light, "Light", "since")
    # 산 봉에서는 if 에 적은 조건이 모두 켜져 있고, 바로 다음 장에 체결과 보유가 보인다. trigger 를 이루는 두 조건은
    # 10분 안에 맞았으면 되므로 지금은 꺼져 있을 수 있다
    needed = [w["id"] for w in film["watches"] if w["line"] > 8]
    states = {light["id"]: light["state"] for light in frames[start]["lights"]}
    assert len(film["watches"]) == 5 and [states[w] for w in needed] == [True] * 3
    assert "order" in [e["kind"] for e in frames[start]["events"]] and frames[start]["position"] is None
    assert frames[start + 1]["position"]["quantity"] == trade["quantity"]
    assert [m["kind"] for m in film["moments"]] == ["before", "buy", "market", "sell"]
    assert any("시장 등락률이 없어요" in f["text"] for f in film["findings"])
    assert film["interval"] == 1 and all(f["at"] == f["t"] + 2 for f in frames)
    assert "없는 거래" in studio.call("GET", f"/backtests/{follow['id']}/debug/999", 404)["detail"]


def test_a_finished_backtest_opens_whatever_happened_later(studio):
    """그 뒤에 한도를 줄이거나, 가격이 오르거나, 종목의 거래가 멈춰도 그때의 거래를 다시 볼 수 있다."""
    source = FOLLOW.replace("10shares", "12shares")
    found = studio.backtest(studio.svc.strategies.create("시험: 다시 열기", source)["id"], symbol=HYNIX)
    first = found["result"]["trades"][0]
    limits, price = studio.svc.trading.limits, studio.prices[HANMI]
    try:
        studio.svc.trading.limits = lambda: replace(limits(), max_order_amount=500_000)
        studio.prices[HANMI] = price * 3
        studio.quiet.update((HANMI, HYNIX))
        assert "오류가 있어요" in studio.call("POST", "/runs", 422, strategy_id=found["strategy_id"], mode="paper")["detail"]
        film = studio.call("GET", f"/backtests/{found['id']}/debug/{first['no']}")
    finally:
        studio.svc.trading.limits, studio.prices[HANMI] = limits, price
        studio.quiet.clear()
    assert film["trade"] == first and film["frames"][film["start"] + 1]["position"]["quantity"] == first["quantity"]


def test_a_code_that_no_longer_compiles_is_explained_as_a_change(studio, monkeypatch):
    found = studio.backtest(studio.strategy("공급사 따라 사기"), **{"from": "2026-12-16", "to": "2026-12-16"})
    monkeypatch.setattr(studio.svc, "book", RelationBook([], []))
    said = studio.call("GET", f"/backtests/{found['id']}/debug/1", 409)["detail"]
    assert "관계 표가 바뀌어서" in said and "번째 줄" not in said


def test_a_past_period_uses_the_stocks_that_traded_then(studio):
    """요즘 거래가 멈춘 종목도 그때는 샀다. 거꾸로 그때 체결이 없던 종목은 빠지고, 결과에 이름이 적힌다."""
    suppliers = studio.strategy("공급사 따라 사기")
    period = {"from": "2026-12-16", "to": "2026-12-17"}
    whole = studio.backtest(suppliers, **period)["result"]
    traded = {t["symbol"] for t in whole["trades"]}
    assert HANMI in traded
    studio.quiet.add(HANMI)
    try:
        again = studio.backtest(suppliers, **period)["result"]
        replay = studio.call("POST", "/runs", strategy_id=suppliers, mode="replay", day="2026-12-16", start="09:10")
        shown = studio.call("POST", "/alchemy/preview", source=FOLLOW)
    finally:
        studio.quiet.clear()
    assert again["digest"] == whole["digest"]
    assert HANMI in {s["symbol"] for s in replay["symbols"]} and shown["error"] == ""

    real = studio.svc.market.has_data
    studio.svc.market.has_data = lambda s, days=None: s != HANMI and real(s, days)
    try:
        without = studio.backtest(suppliers, **period)["result"]
    finally:
        studio.svc.market.has_data = real
    assert HANMI not in {s["symbol"] for s in without["symbols"]}
    assert [n for n in without["notes"] if "시세가 없어서 뺀 종목" in n and "한미반도체" in n]


# ---- 재생과 모의투자 -------------------------------------------------------------


def test_replaying_a_day_matches_the_backtest_of_that_day(studio, follow):
    day = str(rules.day_of(follow["result"]["trades"][0]["buy_t"]))
    alone = studio.backtest(follow["strategy_id"], **{"from": day, "to": day})["result"]
    run = studio.call("POST", "/runs", strategy_id=follow["strategy_id"], mode="replay", day=day, start="09:30",
                      speed=300)
    fits_run(run)
    assert (run["mode"], run["status"], run["speed"]) == ("replay", "running", 300)
    assert run["clock"] == rules.at(date.fromisoformat(day), clock_time(9, 30))
    middle = alone["trades"][0]["buy_t"] + 1
    halfway = studio.call("POST", f"/runs/{run['id']}/control", action="seek", value=middle)
    [row] = [r for r in studio.call("GET", "/runs") if r["id"] == run["id"]]  # 돌고 있는 실행의 지금 모습
    fits(row, "RunRow")
    assert (row["clock"], row["status"], row["pnl"]) == (middle, "running", halfway["account"]["pnl"])
    assert halfway["clock"] == middle and halfway["account"]["positions"][0]["symbol"] == HANMI
    end = studio.call("POST", f"/runs/{run['id']}/control", action="seek", value=middle + 86_400)
    fits_run(end)
    assert end["status"] == "finished" and end["trades"] == [t for t in alone["trades"] if t["exit"] != "open"]
    assert [{**o, "id": 0} for o in end["orders"]] == [{**o, "id": 0, "run_id": run["id"]} for o in alone["orders"]]
    assert "되감거나" in studio.call("POST", f"/runs/{run['id']}/control", 409, action="pause")["detail"]
    row = studio.call("GET", "/runs")[0]
    fits(row, "RunRow")
    assert row == {k: end[k] for k in row.keys() - {"trades", "pnl"}} | {
        "trades": len(end["trades"]), "pnl": end["account"]["pnl"]}


def test_a_day_that_was_cut_short_is_not_played_to_the_close(studio, follow, monkeypatch):
    """10:45 에 수집이 끊긴 날. 그 뒤의 시세가 있는 것처럼 15:30까지 돌리지 않고, 어디까지 돌렸는지 말한다."""
    day = date(2026, 12, 23)
    cut = rules.at(day, clock_time(10, 45))
    monkeypatch.setattr(studio.svc.store, "collected_until", lambda d: cut * 1_000_000 if d == day else None)
    result = studio.backtest(follow["strategy_id"])["result"]
    assert "마지막 날은 10:45까지의 시세로 돌렸어요." in result["notes"] and result["equity"][-1][0] == cut
    earlier = studio.backtest(follow["strategy_id"], to="2026-12-22")["result"]
    assert not any(note.startswith("마지막 날은") for note in earlier["notes"])
    run = studio.call("POST", "/runs", strategy_id=follow["strategy_id"], mode="replay", day=str(day), start="09:30")
    end = studio.call("POST", f"/runs/{run['id']}/control", action="seek", value=cut + 3_600)
    assert (end["status"], end["status_note"], end["clock"]) == ("finished", "저장된 시세가 있는 데까지 재생했어요.", cut)
    source = studio.svc.strategies.get(follow["strategy_id"])["source"]
    assert studio.call("POST", "/alchemy/preview", source=source, days=1)["to"] == cut


def test_a_replay_goes_on_while_a_backtest_waits_for_the_database(studio, follow, monkeypatch):
    """DB 가 대답하지 않으면 백테스트는 1분까지 기다린다. 그동안 재생이 멈추거나, 재생을 끝내지 못하면 안 된다."""
    run = studio.call("POST", "/runs", strategy_id=follow["strategy_id"], mode="replay", day="2026-12-23")
    waiting, answered, warm = threading.Event(), threading.Event(), studio.svc.index.warm

    def silent(days: list[date]) -> None:
        waiting.set()
        answered.wait(10)
        warm(days)

    monkeypatch.setattr(studio.svc.index, "warm", silent)
    job = studio.call("POST", "/backtests", **REQUEST, strategy_id=follow["strategy_id"])
    try:
        assert waiting.wait(5)
        began = time.monotonic()
        studio.call("POST", f"/runs/{run['id']}/control", action="seek", value=run["clock"] + 600)
        assert studio.call("POST", f"/runs/{run['id']}/control", action="stop")["status"] == "stopped"
        assert time.monotonic() - began < 2
    finally:
        answered.set()
    while studio.call("GET", f"/backtests/{job['id']}")["status"] == "running":
        time.sleep(0.02)


def test_a_replay_reads_its_day_before_it_starts(studio, follow, monkeypatch):
    """시계가 움직이는 동안 DB 를 기다리면, 자물쇠를 함께 쓰는 화면과 끝내기도 기다린다."""
    run = studio.call("POST", "/runs", strategy_id=follow["strategy_id"], mode="replay", day="2026-12-23")

    def silent(*_):
        raise OperationalError("DB 가 대답하지 않는다")

    monkeypatch.setattr(studio.svc.index, "day", silent)
    later = studio.call("POST", f"/runs/{run['id']}/control", action="seek", value=run["clock"] + 600)
    assert later["status"] == "running" and None not in later["market_pct"].values() and len(later["market"]) == 9
    studio.call("POST", f"/runs/{run['id']}/control", action="stop")


@pytest.mark.parametrize("start", ["10:00+09:00", "10:00Z", "열 시"])
def test_a_replay_starts_at_a_time_of_day_in_korea(studio, follow, start):
    said = studio.call("POST", "/runs", 422, strategy_id=follow["strategy_id"], mode="replay", day="2026-12-23", start=start)["detail"]
    assert "09:20처럼" in said


def test_a_replay_that_was_stopped_can_only_be_started_again(studio, follow):
    run = studio.call("POST", "/runs", strategy_id=follow["strategy_id"], mode="replay", day="2026-12-23")
    studio.call("POST", f"/runs/{run['id']}/control", action="stop")
    for action in ("resume", "seek"):
        said = studio.call("POST", f"/runs/{run['id']}/control", 409, action=action, value=run["clock"])["detail"]
        assert "새로 시작해" in said and "되감" not in said


def test_paper_run_life(studio):
    strategy = studio.strategy("하이닉스 따라 사기")
    run = studio.call("POST", "/runs", strategy_id=strategy, mode="paper")
    fits_run(run)
    assert run["mode"] == "paper" and studio.call("GET", f"/strategies/{strategy}")["run"]["id"] == run["id"]
    assert "이미 켜져 있는" in studio.call("POST", "/runs", 409, strategy_id=strategy, mode="paper")["detail"]
    assert "전략을 먼저 꺼" in studio.call("POST", "/account/reset", 409)["detail"]
    assert studio.call("POST", f"/runs/{run['id']}/control", action="pause")["status"] == "paused"
    assert studio.call("POST", f"/runs/{run['id']}/control", action="resume")["status"] == "running"
    assert "재생에서만" in studio.call("POST", f"/runs/{run['id']}/control", 422, action="speed", value=10)["detail"]
    assert studio.call("POST", f"/runs/{run['id']}/control", action="stop")["status"] == "stopped"
    assert studio.call("GET", f"/strategies/{strategy}")["run"] is None
    assert "이미 꺼진 전략" in studio.call("POST", f"/runs/{run['id']}/control", 409, action="resume")["detail"]
    assert "없는 실행" in studio.call("GET", "/runs/999", 404)["detail"]


def test_a_strategy_tells_whether_it_is_on_and_with_which_code(studio):
    made = studio.call("POST", "/strategies", name="시험: 켜고 고치기", source=FOLLOW)
    path, start = f"/strategies/{made['id']}", {"strategy_id": made["id"], "mode": "paper"}
    assert (made["run"], made["run_outdated"], made["needs_stock"]) == (None, False, False)
    first = studio.call("POST", "/runs", **start)
    on = studio.call("GET", path)
    fits(on["run"], "RunRow")
    assert on["run"] == studio.call("GET", "/runs?mode=paper")[0] and on["run"]["id"] == first["id"]
    assert on["run_outdated"] is False and "먼저 꺼" in studio.call("DELETE", path, 409)["detail"]
    named = studio.call("PUT", path, name="시험: 새 이름")
    assert named["source"] != on["source"] and named["run_outdated"] is False  # 이름만 바꾼 것은 고친 것이 아니다
    edited = studio.call("PUT", path, source=named["source"].replace("10shares", "5shares"), base=named["source"])
    assert edited["run_outdated"] is True and edited["run"]["id"] == first["id"]

    second = studio.call("POST", "/runs", **start, restart=True)
    fits_run(second)
    now = studio.call("GET", path)
    assert "5shares" in second["source"] and (now["run"]["id"], now["run_outdated"]) == (second["id"], False)
    old = studio.call("GET", f"/runs/{first['id']}")
    assert (old["status"], old["status_note"]) == ("stopped", "고친 코드로 다시 켰어요.") and "10shares" in old["source"]

    studio.call("PUT", path, source=edited["source"].replace("stop_loss", "stop_los"), base=edited["source"])
    assert "번째 줄에 오류가" in studio.call("POST", "/runs", 422, **start, restart=True)["detail"]
    assert studio.call("GET", path)["run"]["id"] == second["id"]  # 다시 켜지 못하면 켜져 있던 것이 그대로 돈다
    studio.call("POST", f"/runs/{second['id']}/control", action="stop")
    assert [r["id"] for r in studio.call("GET", f"/runs?strategy_id={made['id']}")] == [second["id"], first["id"]]
    assert studio.call("GET", f"/runs?strategy_id={made['id']}&mode=replay") == []
    studio.call("DELETE", path, 204)


def test_code_without_a_stock_runs_on_the_one_that_was_picked(studio):
    made = studio.call("POST", "/strategies", name="시험: 아무 종목", source=ANY_STOCK)
    path, start = f"/strategies/{made['id']}", {"strategy_id": made["id"], "mode": "paper"}
    assert made["ok"] and made["needs_stock"]
    assert "어느 종목의 봉을" in studio.call("POST", "/runs", 422, **start)["detail"]
    first = studio.call("POST", "/runs", **start, symbol=HANMI)
    second = studio.call("POST", "/runs", **start, restart=True)  # 다시 켤 때 종목을 또 고르게 하지 않는다
    assert second["id"] != first["id"] and [s["symbol"] for s in second["symbols"]] == [HANMI]
    studio.call("POST", f"/runs/{second['id']}/control", action="stop")
    # 검사할 때 넣어 보는 종목을 코드에 적었으면 고를 것이 없다
    fixed = made["source"].replace("\n\non bar", f'\ntarget = stock("{studio.svc.check_symbol}")\n\non bar').replace(
        "crosses_above(close, highest(high", "crosses_above(target.close, highest(target.high").replace("(stock", "(target")
    assert studio.call("PUT", path, source=fixed, base=made["source"])["ok"]
    assert studio.call("GET", path)["needs_stock"] is False
    studio.call("DELETE", path, 204)


def test_account_and_orders(studio):
    account = studio.call("POST", "/account/reset")
    fits(account, "Account")
    assert account == studio.call("GET", "/account") and account["equity"] == 10_000_000
    order = studio.call("POST", "/orders", symbol=HANMI, side="sell", quantity=1)
    fits(order, "Order")
    assert order["status"] == "rejected" and order["note"]  # 장중이면 팔 것이 없어서, 아니면 시간이 아니어서 막힌다
    assert order["signal_price"] is None
    assert studio.call("GET", "/orders?limit=5") == [order | {"run_name": "직접 주문"}]

    def refused(status: int, **more) -> str:
        body = {"symbol": HANMI, "side": "buy", "quantity": 1} | more
        return studio.call("POST", "/orders", status, **body)["detail"]

    assert "가까운 가격은 81,000원과 81,100원" in refused(422, limit_price=81_050)
    assert "가장 가까운 가격은 1원이에요" in refused(422, limit_price=0)
    assert "1주 이상" in refused(422, quantity=0)
    assert "종목이 없어요" in refused(404, symbol="999999")
    assert "없는 주문" in studio.call("DELETE", "/orders/12345", 404)["detail"]
    assert "없는 주문" in studio.call("PUT", "/orders/12345", 404, quantity=1)["detail"]
    assert "조건으로 쓸 수 없는 가격이에요. 가까운 가격은 81,000원과 81,100원" in refused(422, trigger={"price": 81_050, "when": "above"})
    for wrong in ({"price": 81_000}, {"price": 81_000, "when": "up"}, {"price": 0.5, "when": "above"}, 81_000):
        studio.call("POST", "/orders", 422, symbol=HANMI, side="buy", quantity=1, trigger=wrong)


def test_orders_are_placed_changed_and_cancelled_while_the_market_is_open(tmp_path_factory, monkeypatch):
    morning = rules.at(date(2026, 12, 23), clock_time(10, 30))
    monkeypatch.setattr(rules, "CLOCK_SHIFT_S", morning - time.time())
    live = Studio(tmp_path_factory.mktemp("orders"), index_folder(tmp_path_factory))
    price = live.svc.trading._paper.session.day.last_price
    now = live.svc.trading._paper.locked(lambda: price(HANMI, live.svc.trading._paper.session.clock))
    low, high = rules.floor_tick(now * 0.9), rules.ceil_tick(now * 1.1)

    order = live.call("POST", "/orders", symbol=HANMI, side="buy", quantity=2, limit_price=low)
    above = {"price": high, "when": "above"}
    waiting = live.call("POST", "/orders", symbol=HANMI, side="buy", quantity=1, trigger=above)
    for one in (order, waiting):
        fits(one, "Order")
        assert one["status"] == "open"
    assert order["trigger"] is None and waiting["limit_price"] is None
    assert waiting["trigger"] == above | {"t": None}

    path = f"/orders/{order['id']}"
    changed = live.call("PUT", path, quantity=3, limit_price=low)
    fits(changed, "Order")
    assert changed == order | {"quantity": 3}
    trigger = {"price": rules.next_tick(high), "when": "above"}
    assert "조건주문이 아니라서" in live.call("PUT", path, 422, quantity=3, limit_price=low, trigger=trigger)["detail"]
    assert "1주 이상" in live.call("PUT", path, 422, quantity=0, limit_price=low)["detail"]
    assert "가까운 가격" in live.call("PUT", path, 422, quantity=3, limit_price=low + 1)["detail"]
    assert "한 건 한도" in live.call("PUT", path, 409, quantity=3_000, limit_price=low)["detail"]

    armed = f"/orders/{waiting['id']}"
    assert "조건 가격도 함께" in live.call("PUT", armed, 422, quantity=2)["detail"]
    assert live.call("PUT", armed, quantity=2, limit_price=high, trigger=trigger)["trigger"] == trigger | {"t": None}
    assert {o["id"]: o["quantity"] for o in live.call("GET", "/orders")} == {order["id"]: 3, waiting["id"]: 2}
    for one in (path, armed):
        assert live.call("DELETE", one)["note"] == "직접 취소했어요."
        late = live.call("PUT", one, 409, quantity=1, limit_price=low, trigger=trigger)
        assert late["detail"] == "이미 끝난 주문이라 고칠 수 없어요."
    live.svc.trading._close()


def test_every_page_answers_when_the_last_day_was_not_collected_to_the_end(tmp_path_factory, monkeypatch):
    """시험하는 DB 는 12월 23일에서 끝난다. 다음 거래일의 전일 종가를 몰라서 10초마다 다시 묻는데, 바로 그때 화면을 연다."""
    account = Account.new(10_000_000)
    account.day = date(2026, 12, 23)
    account.buy(Holding(None, HANMI, Trade(0, HANMI, 70_000, 0)), 70_000, 10, 105)
    cut = Studio(tmp_path_factory.mktemp("cut"), index_folder(tmp_path_factory), account=account, through=Silent)
    store, paper = cut.svc.store, cut.svc.trading._paper
    trades = store.trades([HANMI], rules.at(account.day, rules.REGULAR_OPEN),
                          rules.at(account.day, rules.REGULAR_DATA_END), regular=True)
    last = int(max(trades, key=lambda r: (r["ts"], r["cum"]))["price"])
    run = cut.call("POST", "/runs", strategy_id=cut.strategy("하이닉스 따라 사기"), mode="paper")["id"]

    store.answers.clear()
    store.asked.clear()
    monkeypatch.setattr(rules, "CLOCK_SHIFT_S", rules.CLOCK_SHIFT_S + 11)
    tick = threading.Thread(target=paper.tick)
    tick.start()
    assert store.asked.wait(5)
    began = time.perf_counter()
    [held] = cut.call("GET", "/account")["positions"]
    assert (held["price"], held["quantity"]) == (last, 10)
    for path in ("/constitution", "/runs", "/orders", f"/runs/{run}"):
        cut.call("GET", path)
    cut.call("PUT", "/constitution", daily_loss_limit=50_000)
    for action in ("pause", "resume", "stop"):
        cut.call("POST", f"/runs/{run}/control", action=action)
    cut.call("DELETE", "/orders/1", 404)
    assert time.perf_counter() - began < 1 and tick.is_alive()
    store.answers.set()
    tick.join(5)

    assert cut.call("GET", f"/runs/{run}")["status"] == "stopped"
    # 장이 열려 있지 않거나 가격을 모른다
    assert cut.call("POST", "/orders", symbol=HANMI, side="sell", quantity=1)["status"] == "rejected"
    assert cut.call("POST", "/account/reset")["positions"] == []
    cut.svc.trading._close()


# ---- 거래 헌법과 알림 ------------------------------------------------------------


def test_the_server_can_be_turned_off_with_a_full_disk(tmp_path_factory, caplog):
    folder, index = tmp_path_factory.mktemp("full"), index_folder(tmp_path_factory)
    made = Studio(folder, index)
    strategy = made.strategy("하이닉스 따라 사기")
    paper = made.call("POST", "/runs", strategy_id=strategy, mode="paper")["id"]
    made.call("POST", "/runs", strategy_id=strategy, mode="replay")
    Disk(made.svc.saved).room = 0
    made.svc.trading._close()
    assert len(caplog.records) == 2 and all("저장하지 못했습니다" in r.getMessage() and not r.exc_info for r in caplog.records)
    assert Studio(folder, index).call("GET", f"/runs/{paper}")["status"] == "stopped"


def test_constitution_shows_values_that_wait(studio):
    before = studio.call("GET", "/constitution")
    fits(before, "Constitution")
    assert [(r["id"], r["value"]) for r in before["rules"]] == [
        ("daily_buy_limit", 5_000_000), ("daily_loss_limit", 100_000), ("max_order_amount", 2_000_000),
        ("max_weight_pct", 30), ("repeat_window_min", 10)]
    changed = studio.call("PUT", "/constitution", max_order_amount=1_000_000, daily_loss_limit=300_000)
    after = {r["id"]: r for r in changed["rules"]}
    assert (after["max_order_amount"]["value"], after["max_order_amount"]["pending"]) == (1_000_000, None)
    assert (after["daily_loss_limit"]["value"], after["daily_loss_limit"]["pending"]) == (100_000, 300_000)
    assert studio.svc.trading.limits().max_order_amount == 1_000_000
    assert "1,000원에서" in studio.call("PUT", "/constitution", 422, daily_loss_limit=1)["detail"]


def test_alerts(studio):
    studio.svc.trading.notify("info", "시험", "알림이에요.")
    newest = studio.call("GET", "/alerts")[0]
    fits(newest, "Alert")
    assert (newest["text"], newest["read"]) == ("알림이에요.", False)
    studio.call("POST", "/alerts/read", 204)
    assert all(a["read"] for a in studio.call("GET", "/alerts"))


def test_turning_the_clock_back_forgets_what_has_not_happened_yet(studio, monkeypatch):
    """시계를 되돌려 켜면(run.sh live) 지난번의 주문, 알림, 실행은 앞으로 일어날 일이 된다. 전략은 남는다."""
    code = FOLLOW.replace("10shares", "1shares")
    strategy = studio.call("POST", "/strategies", name="시험: 1주", source=code)["id"]

    def do_both() -> tuple[int, int]:
        run = studio.call("POST", "/runs", strategy_id=strategy, mode="replay", day="2026-12-23")
        return studio.backtest(strategy, **{"from": "2026-12-23"})["id"], run["id"]

    later = do_both()
    monkeypatch.setattr(rules, "CLOCK_SHIFT_S", -7_200)
    earlier = do_both()
    studio.call("POST", "/orders", symbol=HANMI, side="sell", quantity=1)
    studio.svc.trading.notify("info", "시험", "지난번에 온 알림이에요.")
    monkeypatch.setattr(rules, "CLOCK_SHIFT_S", -3_600)
    again = TradingService(studio.svc)
    asyncio.run(again.start())
    asyncio.run(again.stop())
    assert again.orders(5) == [] and again.alerts.recent() == [] and again.account()["equity"] == 10_000_000
    tested, runs = [b["id"] for b in again.backtests()], [r["id"] for r in again.runs()]
    assert earlier[0] in tested and later[0] not in tested
    assert earlier[1] in runs and later[1] not in runs
    kept = studio.svc.strategies.get(strategy)
    assert kept["name"] == "시험: 1주" and kept["created"] <= kept["updated"] <= rules.now()


# ---- 미리보기 -----------------------------------------------------------------


def test_preview_draws_what_the_code_draws(studio):
    source = studio.svc.strategies.get(studio.strategy("거래량 급증"))["source"]
    shown = studio.call("POST", "/alchemy/preview", source=source, symbol=HANMI, days=2)
    fits(shown, "Preview")
    assert shown["error"] == "" and shown["orders"] == [] and [s["symbol"] for s in shown["symbols"]] == [HANMI]
    [line] = shown["drawings"]["plots"]
    assert line["name"] == "오늘 평균 가격" and line["symbol"] == HANMI and len(line["points"]) > 390
    # 그날의 거래대금 ÷ 거래량과 같은지 저장된 체결로 확인한다
    day = studio.svc.trading._lab.stored_days()[-2]
    opens, ends = rules.at(day, rules.REGULAR_OPEN), rules.at(day, rules.REGULAR_DATA_END)
    rows = studio.svc.store.trades([HANMI], opens, ends, regular=True)
    expected = (rows["price"].astype(int) * rows["volume"]).sum() / rows["volume"].sum()
    last = [value for t, value in line["points"] if rules.day_of(t) == day][-1]
    assert last == pytest.approx(expected, rel=1e-3)


def test_preview_of_broken_code_says_what_is_wrong(studio):
    shown = studio.call("POST", "/alchemy/preview", source="on bar_close(1m) {", symbol=HANMI)
    fits(shown, "Preview")
    assert "번째 줄에 오류가 있어요" in shown["error"] and shown["orders"] == []
