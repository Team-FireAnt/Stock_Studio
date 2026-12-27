"""전략 하나를 새 계좌로 돌려 보는 곳. 백테스트, 미리보기, 디버거, 재생이 모두 여기서 세션을 만든다."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from clickhouse_connect.driver.exceptions import ClickHouseError

from ..contracts import VM, Limits, Program
from ..market import rules
from ..market.matrix import IndexHistory
from ..market.store import Store
from .account import Account, Costs
from .session import Session
from .tape import US, Tape, horizon
from .trader import Trader

CHUNK_DAYS = 20  # 시세를 한 번에 읽어 두는 날 수. 긴 기간을 돌려도 메모리가 계속 늘지 않는다


@dataclass(frozen=True, slots=True)
class Plan:
    """같은 결과를 다시 만드는 데 필요한 것 전부."""

    program: Program
    days: tuple[date, ...]
    until: int  # 이 시각(마이크로초)까지 도착한 시세만 쓴다. 마지막 날이 오늘이거나 도중에 끊긴 날일 때만 뜻이 있다
    cash: int
    costs: Costs
    limits: Limits
    left_out: tuple[str, ...] = ()  # 이 날들에 체결이 없어서 종목 묶음에서 빠진 종목


class Lab:
    def __init__(self, store: Store, index: IndexHistory, make_vm: Callable[[Program], VM],
                 now: Callable[[], float] = rules.now):
        self.universe = store.universe
        self.has = store.has
        self._store = store
        self._index = index
        self._make_vm = make_vm
        self._now = now

    def tape(self) -> Tape:
        return Tape(self._store, self._index, self._now)

    def horizon(self, last: date) -> int:
        """last 에 끝나는 날들을 지금 돌리면 쓸 수 있는 마지막 도착 시각. 그날의 수집이 도중에 끊겼으면 거기까지다."""
        now, cut = horizon(self._now()), self._store.collected_until(last)
        return min(now, cut) if cut else now

    def trader(self, program: Program, run_id: int = 1, *, name: str = "", trace: bool = False) -> Trader:
        return Trader(program, self._make_vm(program), run_id, name=name, trace=trace)

    def stored_days(self) -> list[date]:
        return self._store.days()

    def open(self, plan: Plan, *, run_id: int = 1, name: str = "", trace: bool = False,
             tape: Tape | None = None, kind: type[Session] = Session) -> tuple[Session, Trader]:
        """계획대로 돌릴 준비가 끝난 세션. 시계는 첫날의 장이 열리기 전에 멈춰 있다."""
        tape = tape or self.tape()
        account = Account.new(plan.cash, plan.costs)
        session = kind(tape, account, self.universe, lambda _day: plan.limits, iter(plan.days))
        trader = self.trader(plan.program, run_id, name=name, trace=trace)
        tape.prepare(plan.program.symbols, tape.before(plan.days[0], plan.program.warmup_bars, plan.program.interval))
        session.attach(trader)
        return session, trader


def why_stopped(e: Exception) -> str:
    """도중에 멈춘 까닭을 사용자가 읽을 문장으로."""
    if isinstance(e, ClickHouseError):
        return "시세를 읽지 못해서 멈췄어요. 시세 DB가 켜져 있는지 확인하고 다시 해 주세요."
    if isinstance(e, sqlite3.Error):
        return "결과를 저장하지 못했어요. 디스크에 남은 공간이 있는지 확인하고 다시 돌려 주세요."
    return "계산하다가 오류가 나서 멈췄어요. 자세한 내용은 서버 기록에 남겼어요."


def close_of(day: date) -> int:
    """그날의 일이 모두 끝난 시각(마이크로초). 마지막 봉을 판단하는 15:31:02 보다 조금 뒤다."""
    return (rules.at(day, rules.REGULAR_DATA_END) + 60) * US
