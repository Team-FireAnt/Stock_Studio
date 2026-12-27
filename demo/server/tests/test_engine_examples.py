"""문서와 보관함의 예제를 진짜 컴파일러와 VM 으로 엔진에서 돌린다. 날짜를 고정해 지어낸 시세를 쓴다."""
from __future__ import annotations

import random
import re
from collections import Counter
from datetime import date, time

import pytest
from test_engine_api import FOLLOW, HANMI, HYNIX, Studio
from test_engine_session import fingerprint, index_folder

from app.alchemy import VM, compile
from app.config import ROOT
from app.contracts import Limits, Program
from app.engine.account import Costs
from app.engine.lab import Lab, Plan, close_of
from app.engine.tape import US
from app.market import rules

EXAMPLES = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / "server/data/examples").glob("*.alchemy"))}
GUIDE = re.findall(r"```text\n(strategy .*?)```", (ROOT / "docs/alchemy.md").read_text(encoding="utf-8"), re.DOTALL)
SUPPLIERS = EXAMPLES["2-suppliers"]
DAYS = (date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23))

GUARD = "guard daily_loss_limit = 10000KRW\n"
# 하루 종일 신호가 나와서, 손실 한도에 닿은 뒤에도 사려고 하는 전략
BUSY = f"""strategy "시험: 자주 사고팔기"

targets = stock("SK하이닉스").suppliers
{GUARD}
on bar_close(1m) {{
    if between_time("09:05", "15:00") {{
        buy(top(targets where crosses_above(close, highest(high[1], 5)), 1, by=volume), 200000KRW)
    }}
    take_profit(targets, 0.8%)
    stop_loss(targets, 0.6%)
    max_hold(targets, 8m)
}}
"""


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    made = Studio(tmp_path_factory.mktemp("examples"), index_folder(tmp_path_factory))
    yield made
    made.svc.trading._close()


def program_of(studio: Studio, source: str) -> Program:
    result = compile(source, studio.svc.compile_env(HANMI))
    assert result.ok, result.diagnostics
    return result.program


def open_session(studio: Studio, program: Program, days: tuple[date, ...], trace: bool = False):
    plan = Plan(program, days, close_of(days[-1]), 10_000_000, Costs(), Limits())
    return Lab(studio.svc.store, studio.svc.index, VM).open(plan, trace=trace)


def test_the_guide_and_the_shelf_have_programs():
    assert len(GUIDE) == 2 and len(EXAMPLES) == 5


@pytest.mark.parametrize("source", [*GUIDE, *EXAMPLES.values()], ids=["문서 1", "문서 2", *EXAMPLES])
def test_every_example_runs_a_whole_day(studio, source):
    program = program_of(studio, source)
    session, trader = open_session(studio, program, DAYS[-1:], trace=True)
    session.advance(close_of(DAYS[-1]))
    assert session.finished and (trader.skipped, trader.error) == (0, "")
    assert set(trader.lights) == {w.id for w in program.watches}
    assert trader.closed_at == rules.at(DAYS[-1], rules.REGULAR_CLOSE) + 60  # 종가 단일가 봉까지 모두 판단했다


@pytest.mark.parametrize("source", [FOLLOW, SUPPLIERS], ids=["두 종목", "공급사"])
def test_real_programs_give_the_identical_record_in_small_steps(studio, source):
    program, days = program_of(studio, source), DAYS[:2]
    whole, trader = open_session(studio, program, days)
    whole.advance(close_of(days[-1]))
    assert trader.trades

    dice = random.Random(7)
    session, again = open_session(studio, program, days, trace=True)  # 신호등을 켜도 사고판 기록은 같다
    clock = rules.at(days[0], rules.REGULAR_OPEN) * US
    while not session.finished:
        clock += dice.randrange(1, 40 * US)
        session.advance(clock)
    assert fingerprint(session, again) == fingerprint(whole, trader)


def test_supplier_strategy_does_only_what_its_code_says(studio):
    """코드에 적힌 조건을 엔진의 기록과 저장된 체결에서 따로 확인한다."""
    found = studio.backtest(studio.strategy("공급사 따라 사기"), **{"from": "2026-12-16", "to": "2026-12-21"})
    result, store = found["result"], studio.svc.store
    since = {m.symbol: m.since for m in studio.svc.book.suppliers(HYNIX)}
    bought = [o for o in result["orders"] if o["side"] == "buy" and o["status"] != "rejected"]
    assert len(bought) >= 20
    for o in bought:
        day, at = rules.day_of(o["t"]), rules.kst(o["t"]).time()
        assert since[o["symbol"]] <= day and time(9, 5) <= at <= time(14, 50, 2)
        assert o["limit_price"] * o["quantity"] <= 500_000 < o["limit_price"] * (o["quantity"] + 1)
        rows = store.trades([HYNIX], rules.at(day, rules.REGULAR_OPEN), o["t"], regular=True)
        assert rows["price"][rows["ts"] >= o["t"] - 11 * 60].max() >= store.prev_closes(day)[HYNIX] * 1.01
    assert max(Counter(o["t"] for o in bought).values()) <= 2  # 한 번에 많아야 두 종목

    for t in result["trades"]:
        change = t["sell_price"] / t["buy_price"] - 1
        assert {"take_profit": change > 0.015, "stop_loss": change < -0.012,
                "max_hold": t["sell_t"] - t["buy_t"] >= 1_800}[t["exit"]], t


def test_the_loss_limit_in_the_code_stops_buying_for_the_day(studio):
    """한도에 닿기 전까지는 한도가 없는 전략과 똑같이 사고, 닿은 뒤로는 그날 하나도 사지 않는다. 팔기는 계속한다."""
    def run(source: str):
        session, trader = open_session(studio, program_of(studio, source), DAYS[:1])
        session.advance(close_of(DAYS[0]))
        assert not session.account.holdings
        bought = [o for o in trader.orders if o.side == "buy" and o.status != "rejected"]
        return trader, [(o.t, o.symbol, o.quantity) for o in bought]

    limited, some = run(BUSY)
    _, more = run(BUSY.replace(GUARD, ""))
    refused = next(o.t for o in limited.orders if "전략에 적은 한도 10,000원" in o.note)
    assert some == [buy for buy in more if buy[0] < refused] and 10 <= len(some) < len(more)
    assert sum(t.pnl for t in limited.trades) <= -10_000


def test_debugger_shows_the_light_of_every_supplier(studio):
    found = studio.backtest(studio.strategy("공급사 따라 사기"), **{"from": str(DAYS[0]), "to": str(DAYS[-1])})
    trade = found["result"]["trades"][-1]
    film = studio.call("GET", f"/backtests/{found['id']}/debug/{trade['no']}")
    lights = {light["id"]: light for light in film["frames"][film["start"]]["lights"]}
    per_member = [w["id"] for w in film["watches"] if w["per_member"]]
    assert len(per_member) == 2
    for watch in per_member:
        assert {m["symbol"]: m["state"] for m in lights[watch]["members"]}[trade["symbol"]] is True
    assert all(lights[w["id"]]["state"] for w in film["watches"] if not w["per_member"])


def test_signals_and_alerts_are_logged_with_their_stock(studio):
    day = date(2026, 12, 16)
    session, trader = open_session(studio, program_of(studio, EXAMPLES["4-golden-cross"]), (day,))
    session.advance(close_of(day))
    crossed = [("signal", HANMI, "한미반도체 신호: 골든크로스"), ("alert", HANMI, "짧은 평균이 긴 평균을 넘어섰어요")]
    assert [(e.kind, e.symbol, e.text) for e in trader.journal.events] == crossed * 2  # 이날은 두 번 만난다


def test_five_minute_averages_match_the_stored_bars(studio):
    """5분봉 예제가 그린 선을 저장된 1분봉에서 따로 계산한 값과 견준다."""
    shown = studio.call("POST", "/alchemy/preview", source=EXAMPLES["4-golden-cross"], symbol=HANMI, days=2)
    assert shown["error"] == "" and shown["orders"] == []
    days = DAYS[-2:]
    closes: dict[int, int] = {}
    for day in days:
        for bar in studio.svc.store.session_bars([HANMI], day, frozen=True):
            closes[int(bar["t"]) // 300 * 300] = int(bar["close"])  # 15:30 의 종가 단일가는 따로 한 봉이 된다
    times = list(closes)
    drawn = {line["name"]: dict(line["points"]) for line in shown["drawings"]["plots"]}
    checked = [t for t in times if rules.day_of(t) == days[-1]]
    assert len(checked) == 76 + 1  # 15:20 까지 5분씩 76개와 종가 단일가. 그 사이의 동시호가에는 체결이 없다
    for name, n in {"짧은 평균": 5, "긴 평균": 20}.items():
        for t in checked:
            i = times.index(t)
            assert drawn[name][t] == pytest.approx(sum(closes[x] for x in times[i - n + 1 : i + 1]) / n, abs=0.01)
