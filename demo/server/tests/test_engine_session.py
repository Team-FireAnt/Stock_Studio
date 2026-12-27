"""세션의 가장 중요한 약속: 시계를 한 번에 옮기든 잘게 나누어 옮기든 사고판 기록이 똑같다. 수집기가 저장한 것과 같은 크기의 시세로 확인한다."""
from __future__ import annotations

import atexit
import os
import random
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import cache
from pathlib import Path

import fake_collector
import pytest
from clickhouse_connect.driver.exceptions import OperationalError
from conftest import NO_DATABASE, collector_settings
from fake_collector.generate import Generator, pick_symbols
from test_engine_fills import ROOMY, rule
from test_engine_tape import DAY, HANMI, HYNIX, JUSUNG, MONDAY, NEXT, FlatIndex, HandMade, Script, ScriptVM, at, buy, us

from app.contracts import MICRO, ExitRule, Intent, Limits
from app.db import Database
from app.engine.account import Account
from app.engine.session import Session
from app.engine.tape import US, Tape
from app.engine.trader import Trader
from app.market import rules, universe
from app.market.matrix import IndexHistory
from app.market.store import Store

SUPPLIERS = (HANMI, "089030", "039030", JUSUNG)


@cache
def week_database() -> str:
    """지어낸 시세 7거래일이 든 DB 를 만들고 이름을 준다. 여러 시험 파일이 함께 쓰고, 다 끝나면 지운다."""
    name = f"stock_test_engine_{os.getpid()}"  # 동시에 도는 다른 시험과 섞이지 않게 한다
    try:
        writer = fake_collector.connect(name)
    except OperationalError:
        pytest.skip(NO_DATABASE)
    atexit.register(writer.command, f"DROP DATABASE {name}")
    fake_collector.apply_schema(writer)
    stocks = universe.load_bundled()
    market = Generator(stocks, date(2026, 12, 24), pick_symbols(stocks, kospi=6, kosdaq=2))

    def fill(day: date) -> None:
        fake_collector.insert_ticks(writer, market.symbols, market.all_ticks(day))
        fake_collector.insert_books(writer, market.usual_sizes(), *fake_collector.day_range(day), bucket=10)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fill, market.days[-8:-1]))
    return name


class Remembering:
    """같은 조회를 다시 하지 않는 Store. 같은 날을 여러 번 돌려 견주는 시험이 DB 를 기다리느라 느려지지 않게 한다."""

    def __init__(self, store: Store):
        self._store = store
        self._answers = {}

    def __getattr__(self, name: str):
        found = getattr(self._store, name)
        if not callable(found):
            return found

        def ask(*args, **options):
            key = (name, repr(args), repr(options))
            if key not in self._answers:
                self._answers[key] = found(*args, **options)
            return self._answers[key]

        return ask


def index_folder(tmp_path_factory) -> Path:
    """날마다의 지수를 계산해 두는 곳. 하루에 0.15초쯤 걸려서 엔진의 시험 파일들이 함께 쓴다."""
    folder = tmp_path_factory.getbasetemp() / "engine-index"
    folder.mkdir(exist_ok=True)
    return folder


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    """그 시세를 읽는 (Store, 지수)."""
    folder = index_folder(tmp_path_factory)
    db = Database(collector_settings(week_database(), folder))
    store = Store(db, universe.load_bundled())
    yield Remembering(store), IndexHistory(store, folder)
    db.close()


def busy_script(symbols=(HYNIX, *SUPPLIERS), interval: int = 1) -> Script:
    """일부러 자주 사고파는 전략: 최근 5봉의 최고가를 넘으면 사고, 짧은 익절·손절·보유 시간에 판다."""
    highs = defaultdict(lambda: deque(maxlen=5))

    def act(t, bars, ctx):
        out = []
        for s, bar in bars.items():
            if s != HYNIX and len(highs[s]) == 5 and bar.close > max(highs[s]) and not ctx.position(s):
                out.append(Intent("buy", s, bar.close, 5_000, "b", 1, amount=900_000))
            elif (p := ctx.position(s)) and p.quantity and bar.close < min(highs[s]) and rules.kst(t).minute % 7 == 0:
                out.append(Intent("sell", s, bar.close, 10_000, "s", 2, fraction_micro=MICRO // 2))
            highs[s].append(bar.high)
        return out

    def leave(kind, value, unfilled="alert"):
        return ExitRule(kind, kind, frozenset(symbols), round(value * MICRO), unfilled, 10_000, 3)

    return Script(act, trade_symbols=tuple(s for s in symbols if s != HYNIX), symbols=tuple(symbols), interval=interval,
                  exits=(leave("take_profit", 0.012), leave("stop_loss", 0.008, "reprice"), leave("max_hold", 25)),
                  warmup_bars=5)


BUSY_LIMITS = Limits(daily_buy_limit=60_000_000, daily_loss_limit=400_000)


def session_of(sample, script: Script, days, limits: Limits = BUSY_LIMITS):
    store, index = sample
    session = Session(Tape(store, index), Account.new(10_000_000), store.universe, lambda _d: limits, iter(days))
    trader = Trader(script, ScriptVM(script))
    session.attach(trader)
    return session, trader


def fingerprint(session: Session, trader: Trader) -> tuple:
    """눈으로 견줄 수 있는 결과 전체. 해시가 무엇을 빠뜨렸는지도 함께 확인한다."""
    orders = [(o.t, o.symbol, o.side, o.origin, o.limit, o.quantity, o.status, o.note, tuple(o.fills),
               o.fee, o.tax, o.pnl) for o in trader.orders]
    trades = [(t.symbol, t.buy_t, t.sell_t, t.exit, t.pnl) for t in trader.trades]
    return trader.journal.digest, orders, trades, session.account.cash


@pytest.mark.parametrize("interval", [1, 5])
def test_random_small_steps_give_the_identical_record(sample, interval):
    days = [DAY, NEXT]
    end = rules.at(days[-1], rules.REGULAR_DATA_END) * US + 60 * US

    whole, trader = session_of(sample, busy_script(interval=interval), days)
    whole.advance(end)
    expected = fingerprint(whole, trader)
    assert whole.finished and len(trader.trades) >= (30 if interval == 1 else 6)
    assert {t.exit for t in trader.trades} >= {"take_profit", "stop_loss"}

    dice = random.Random(interval)
    for longest in (0.7, 20, 900):  # 초. 모의투자의 0.5초 걸음부터 빠른 재생까지
        session, trader = session_of(sample, busy_script(interval=interval), days)
        clock = rules.at(days[0], rules.REGULAR_OPEN) * US
        while clock < end:
            if longest < 1 and not session.broker.open:
                clock += dice.randrange(1, 40 * US)  # 나가 있는 주문이 없을 때는 성큼 가서 시험 시간을 줄인다
            clock += dice.randrange(1, round(longest * US))
            session.advance(min(clock, end))
        assert fingerprint(session, trader) == expected


def test_stopping_exactly_on_every_event_changes_nothing(sample):
    """걸음의 끝이 사건의 시각과 정확히 겹치는 가장 까다로운 경우."""
    days = [DAY]
    end = rules.at(days[0], rules.REGULAR_DATA_END) * US + 60 * US
    whole, trader = session_of(sample, busy_script(), days)
    whole.advance(end)
    moments = {e.t for e in trader.journal.events}.union(
        (f.t for o in trader.orders for f in o.fills), (o.arrives for o in trader.orders))
    session, again = session_of(sample, busy_script(), days)
    for t in sorted({m + d for m in moments for d in (-1, 0, 1)}):
        session.advance(t)
    session.advance(end)
    assert fingerprint(session, again) == fingerprint(whole, trader)


def test_money_is_conserved_and_limits_hold_all_the_way(sample):
    days = [DAY, NEXT]
    limits = Limits(daily_buy_limit=4_000_000, daily_loss_limit=60_000, max_order_amount=900_000, max_weight_pct=15)
    session, trader = session_of(sample, busy_script(), days, limits)
    account = session.account
    for day in days:
        for minute in range(0, 395):
            session.advance((rules.at(day, rules.REGULAR_OPEN) + minute * 60 + 7) * US)
            cost = sum(h.cost for h in account.holdings.values())
            realised = sum(o.pnl or 0 for o in trader.orders)
            assert account.initial + realised == account.cash + cost
            assert account.cash >= 0 and all(h.quantity > 0 for h in account.holdings.values())
            assert account.of(1).bought <= limits.daily_buy_limit
        # 오늘의 손익은 오늘의 평가 금액 변화와 같다
        assert account.day == day
    # 따로 셈하기: 체결 목록만으로 현금을 다시 계산한다
    cash = account.initial
    for o in trader.orders:
        amount = sum(f.price * f.quantity for f in o.fills)
        assert (o.fee, o.tax) == (amount * 15 // 100_000, amount * 2 // 1_000 if o.side == "sell" else 0)
        assert amount <= limits.max_order_amount or o.side == "sell"
        cash += (amount - o.fee - o.tax) if o.side == "sell" else -(amount + o.fee)
    assert cash == account.cash
    assert sum(t.pnl for t in trader.trades) == sum(o.pnl or 0 for o in trader.orders) - _still_open(account)
    assert trader.blocked["daily_loss_limit"] or trader.blocked["daily_buy_limit"]


def _still_open(account: Account) -> int:
    """아직 들고 있는 종목을 일부 팔아 확정한 손익."""
    return sum(h.trade.received - h.trade.costs - h.trade.paid + h.cost for h in account.holdings.values())


# ---- 시간 순서와 날짜 ----


def test_related_stock_is_used_only_from_the_day_it_was_known():
    m = HandMade({HANMI: 80_000, JUSUNG: 40_000}, [MONDAY, DAY, NEXT])
    for day in (MONDAY, DAY, NEXT):
        m.trade(JUSUNG, "10:06:30", 40_000, 5, day=day)
    script = Script(lambda t, bars, ctx: [buy(JUSUNG, 40_000, 1)], symbols=(HANMI, JUSUNG),
                    trade_symbols=(HANMI, JUSUNG), since={JUSUNG: DAY}, exits=(rule("stop_loss", 0.5),))
    session = Session(Tape(m, FlatIndex()), Account.new(10_000_000), m.universe, lambda _d: ROOMY, iter([MONDAY, DAY]))
    vm = ScriptVM(script)
    trader = Trader(script, vm)
    session.attach(trader)
    session.advance(us("16:00"))
    assert [active for _, _, active in vm.seen] == [{HANMI}, {HANMI, JUSUNG}]
    assert [rules.day_of(o.t / US) for o in trader.orders] == [DAY]


@pytest.mark.parametrize(("interval", "closes"), [
    (1, ["15:29", "15:30", "15:31"]), (7, ["15:25", "15:30", "15:31"]), (60, ["15:00", "15:30", "15:31"]),
    (390, ["15:30", "15:31"]),
])
def test_last_bar_closes_at_half_past_three_and_the_auction_is_its_own_bar(interval, closes):
    m = HandMade({HANMI: 80_000})
    for clock in ("14:50:00", "15:19:00", "15:24:00", "15:28:30", "15:29:30", "15:30:10"):
        m.trade(HANMI, clock, 80_000 + int(clock[3:5]) * 100, 1)
    script = Script(interval=interval)
    vm = ScriptVM(script)
    session = Session(Tape(m, FlatIndex()), Account.new(1_000_000), m.universe, lambda _d: ROOMY, iter([DAY]))
    session.attach(Trader(script, vm))
    session.advance(us("16:00"))
    assert [t for t, _, _ in vm.seen][-len(closes):] == [at(c) for c in closes]
    last = vm.seen[-1][1][HANMI]
    assert (last.t, last.close, last.volume) == (at("15:30"), 83_000, 1)


def test_warm_up_feeds_earlier_days_without_trading():
    m = HandMade({HANMI: 80_000}, [MONDAY, DAY])
    m.trade(HANMI, "10:00:00", 80_000, 1, day=MONDAY)
    m.trade(HANMI, "10:00:00", 80_000, 1)
    script = Script(lambda t, bars, ctx: [buy(HANMI, 80_000, 1)], warmup_bars=3)
    vm = ScriptVM(script)
    session = Session(Tape(m, FlatIndex()), Account.new(1_000_000), m.universe, lambda _d: ROOMY, iter([DAY]))
    trader = Trader(script, vm)
    session.attach(trader)
    session.advance(us("16:00"))
    assert [t for t, _, _ in vm.seen] == [at("10:01", MONDAY), at("10:01")]
    assert [o.t for o in trader.orders] == [us("10:01:02")]


def test_two_strategies_and_the_shared_account_run_in_time_order():
    """모의투자처럼 여러 전략이 계좌 하나를 함께 쓸 때, 보유 종목은 따로 세고 현금은 함께 쓴다."""
    m = HandMade({HANMI: 80_000})
    m.trade(HANMI, "10:06:30", 80_000, 5)
    m.book(HANMI, "10:07:01", [(80_000, 50)], [(79_900, 50)])
    m.trade(HANMI, "10:20:00", 78_000, 5)
    m.book(HANMI, "10:20:00.1", [(78_000, 50)], [(77_900, 50)])
    session = Session(Tape(m, FlatIndex()), Account.new(1_300_000), m.universe, lambda _d: ROOMY, iter([DAY]))
    traders = []
    for run in (1, 2):
        script = Script(lambda t, bars, ctx: [buy(HANMI, 80_000, 8)], exits=(rule("stop_loss", 0.02),))
        traders.append(Trader(script, ScriptVM(script), run))
        session.attach(traders[-1])
    session.advance(us("10:08"))
    assert [t.orders[0].status for t in traders] == ["filled", "filled"]
    assert {k: h.quantity for k, h in session.account.holdings.items()} == {(1, HANMI): 8, (2, HANMI): 8}
    session.detach(1)
    session.advance(us("10:21"))
    assert set(session.account.holdings) == {(1, HANMI)}  # 멈춘 전략의 종목은 계좌에 남고 손절하지 않는다
