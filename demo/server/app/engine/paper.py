"""모의투자. 계좌 하나를 모든 전략과 손으로 낸 주문이 함께 쓰고, 시계는 저장된 시세를 따라 지금보다 2~10초 늦게 간다.
시세가 1분봉뿐이면 늦추지 않고 지금 그대로 간다.

계좌와 주문은 바뀔 때마다 SQLite 에 함께 저장한다. 서버를 다시 켜면 계좌는 그대로고 실행은 멈춰 있다. 꺼져 있던 동안의
가격을 모르는 채로 이어서 사고팔지 않기 위해서다.

디스크가 가득 차서 저장하지 못하면 사용자가 시킨 일은 하지 않은 것으로 하고(멈추는 일만 빼고), 이미 체결된 것은 들고 있다가
다시 저장할 수 있을 때까지 시계를 세운다. 그래야 "하지 못했다"고 답한 주문이 나중에 체결되지 않는다.

계좌를 보거나 고치는 일은 모두 `locked`로 한다. lock 을 쥐고 하다가, 시세 DB 를 기다리는 동안에는 lock 을 놓는다. DB 가
답하지 않아도 계좌를 보고 실행을 멈출 수 있어야 하기 때문이다.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import date
from itertools import count
from typing import Any, TypeVar

from ..contracts import Limits, Program, Side
from ..hub import Hub
from ..market import rules
from ..saved import Saved
from . import views
from .account import Account, Holding
from .broker import Order, Trigger, withdrawn
from .lab import Lab
from .constitution import Block
from .runs import SHUT_DOWN, Run, RunShelf, account_of, awaits_trigger, cut_short, left_behind
from .session import Notify, Session, has_exit
from .tape import US, LiveTape, Unread

log = logging.getLogger("stock-studio.engine")

T = TypeVar("T")

INITIAL_CASH = 10_000_000
STUCK_ALERT_S = 30
# 시계가 이만큼 멈춰 있으면 알릴 말과, 다시 움직이면 알릴 말
UNREAD = (("시세를 읽지 못하고 있어요", "시세 DB에 연결되지 않아서 사고파는 판단을 쉬고 있어요. 다시 연결되면 이어서 해요."),
          ("시세를 다시 읽고 있어요", "시세 DB에 다시 연결돼서 이어서 판단해요."))
UNSAVED = (("모의투자를 저장하지 못하고 있어요", "저장하지 못해서 사고파는 일을 쉬고 있어요. 디스크에 남은 공간이 있는지 확인해 주세요."),
           ("모의투자를 다시 저장하고 있어요", "다시 저장할 수 있어서 이어서 사고팔아요."))
SCHEMA = "CREATE TABLE IF NOT EXISTS paper_orders (id INTEGER PRIMARY KEY, status TEXT NOT NULL, body TEXT NOT NULL);"


class Refused(Exception):
    """지금은 할 수 없는 요청. 문장을 그대로 사용자에게 보여 준다."""


class Mismatched(Exception):
    """이 주문에는 맞지 않는 값을 보낸 요청. 문장을 그대로 사용자에게 보여 준다."""


def trading_days(now: float) -> Iterator[date]:
    """지금부터 이어지는 거래일. 오늘 장이 이미 끝났으면 다음 거래일부터다."""
    day = rules.day_of(now)
    if not rules.is_trading_day(day) or now >= rules.at(day, rules.REGULAR_DATA_END):
        day = rules.next_trading_day(day)
    while True:
        yield day
        day = rules.next_trading_day(day)


def _stored(account: Account, orders_after: int) -> dict[str, Any]:
    """저장하는 모양."""
    return {"account": account.dump(), "orders_after": orders_after}


class Paper:
    KEY = "paper"

    def __init__(self, lab: Lab, saved: Saved, shelf: RunShelf, hub: Hub, limits: Callable[[date], Limits],
                 notify: Notify, now: Callable[[], float] = rules.now):
        self.lock = threading.RLock()
        self._busy = False  # locked 가 일을 하는 중이다
        self.runs: dict[int, Run] = {}  # 켜 둔 것만
        self._ended: dict[int, Run] = {}  # 끝났지만 아직 저장하지 못한 실행
        self._lab = lab
        self._saved = saved
        self._shelf = shelf
        self._hub = hub
        self._limits = limits
        self._notify = notify
        self._now = now
        saved.init(SCHEMA)
        stored = saved.get(self.KEY)
        self._orders_after = stored["orders_after"] if stored else 0  # 계좌를 새로 시작하기 전의 주문은 보여 주지 않는다
        last = saved.one("SELECT coalesce(max(id), 0) AS id FROM paper_orders")
        self._order_ids = count(max(last["id"], self._orders_after) + 1)
        self._sent_account: dict[str, Any] | None = None
        self._sent_runs: list[dict[str, Any]] | None = None
        self._stuck_since: float | None = None  # 시계를 움직이지 못하기 시작한 시각
        self._told_stuck: tuple[tuple[str, str], tuple[str, str]] | None = None  # 알린 까닭
        self._saved_state: dict[str, Any] | None = None
        self._tape: LiveTape = lab.tape().live()
        self._tape.follow()
        account = Account.restore(stored["account"]) if stored else Account.new(INITIAL_CASH)
        self.session = self.locked(lambda: self._open(account))
        self._drop_unfinished()

    def _open(self, account: Account) -> Session:
        session = Session(self._tape, account, self._lab.universe, self._limits, trading_days(self._now()),
                          clock=self._tape.horizon(), order_ids=self._order_ids, notify=self._notify)
        session.day.prepare(session.watched(), session.clock)
        return session

    def _drop_unfinished(self) -> None:
        """서버가 꺼질 때 나가 있던 주문과 돌고 있던 실행을 끝난 것으로 고치고, 멈춘 실행을 알린다."""
        cut = [json.loads(r["body"]) for r in self._saved.rows("SELECT body FROM paper_orders WHERE status = 'open'")]
        for order in cut:
            self._write_order(cut_short(order))
        if armed := sum(awaits_trigger(order) for order in cut):  # 손절 대신 걸어 둔 것일 수 있다. 모르고 지나가면 안 된다
            self._notify("warn", "내 주문", f"{SHUT_DOWN} 기다리던 조건주문 {armed}건을 거뒀어요. 필요하면 다시 걸어 주세요.", "/my")
        # 시계를 되돌려 켜면 계좌를 곧 비우므로(TradingService.start) 계좌에 남았다고 적지 않는다
        held = Counter(h.run_id for h in self.session.account.holdings.values() if h.run_id is not None and not rules.CLOCK_SHIFT_S)
        for run in self._shelf.interrupted(held):
            if run["mode"] == "paper":
                self._notify("warn", run["name"], run["status_note"], f"/runs/{run['id']}")

    # ---- 시계 ---------------------------------------------------------------

    def locked(self, job: Callable[[], T]) -> T:
        """lock 을 쥐고 job 을 한다. 시세를 더 읽어야 하면 lock 을 놓고 읽은 뒤 job 을 처음부터 다시 한다.

        그래서 job 은 도중에 멈췄다가 처음부터 다시 해도 결과가 같아야 한다. job 안에서 또 부르면 가장 바깥에서 다시 한다.
        """
        while True:
            with self.lock:
                if self._busy:
                    return job()
                self._busy = True
                try:
                    return job()
                except Unread as e:
                    read = e.read
                finally:
                    self._busy = False
            read()

    def _advance(self, job: Callable[[], T]) -> T:
        """시계를 지금까지 옮기고, 그사이에 체결된 것을 저장한 다음 job 을 한다."""
        until = self._tape.follow()

        def work() -> T:
            self._save()  # 지난번에 저장하지 못한 것이 있으면 그것부터. 저장될 때까지는 더 나아가지 않는다
            try:
                self.session.advance(until)
            finally:  # 도중에 멈추더라도 이미 체결된 것은 저장한다
                self._save()
            return job()

        return self.locked(work)

    def tick(self) -> None:
        """0.5초마다 부른다. 새로 온 시세까지 시계를 옮기고, 바뀐 것을 저장하고 보낸다."""
        try:
            self._advance(self._settle)
        except Exception as e:
            now, unsaved = self._now(), isinstance(e, sqlite3.Error)
            self._stuck_since = now if self._stuck_since is None else self._stuck_since
            # 시세를 보고 판단할 일이 없으면 읽지 못해도 알릴 일이 아니다. 저장하지 못한 것은 사용자의 돈과 주문이라서 언제나 알린다
            matters = self.runs or self.session.broker.armed or unsaved
            if matters and not self._told_stuck and now - self._stuck_since > STUCK_ALERT_S:
                self._told_stuck = UNSAVED if unsaved else UNREAD
                self._notify("warn", *self._told_stuck[0])
            raise
        if self._told_stuck:
            self._notify("good", *self._told_stuck[1])
        self._stuck_since = self._told_stuck = None

    def _settle(self) -> None:
        """옮긴 시계까지 일어난 일을 보고 있는 화면에 보내고 실행마다 저장한다."""
        while self.session.broken:
            if run := self.runs.get(self.session.broken[0].run_id):  # 없으면 그사이에 사용자가 멈췄다
                self._end(run, "코드를 돌리다가 오류가 나서 꺼졌어요. 자세한 내용은 서버 기록에 남겼어요.")
                self._notify("bad", run.trader.name, run.end_note, f"/runs/{run.id}")
            self.session.broken.pop(0)
        for run in self.runs.values():
            run.publish(self._hub)
        self._tell_runs()
        if self._hub.wanted("account") and (account := self.account()) != self._sent_account:
            self._sent_account = account
            self._hub.publish("account", account)
        for run in self.runs.values():
            self._shelf.save_if_changed(run)

    def _tell_runs(self) -> None:
        """켜 둔 것이 달라졌으면 보낸다. 상단의 등과 전략 목록이 듣는다. 시계만 움직인 것은 달라진 것이 아니다."""
        if not self._hub.wanted("runs"):
            self._sent_runs = None  # 다음에 듣기 시작하는 화면에는 그대로여도 한 번 보낸다
            return
        rows = [run.row() for run in self.runs.values()]
        still = [row | {"clock": 0} for row in rows]
        if still != self._sent_runs:
            self._sent_runs = still
            self._hub.publish("runs", rows)

    # ---- 저장 ---------------------------------------------------------------

    def _save(self) -> None:
        """계좌, 바뀐 주문, 끝난 실행을 함께 저장한다. 하나만 저장되면 돈과 주문이 어긋난다. 실패하면 들고 있다가 다음에 다시 한다."""
        state = _stored(self.session.account, self._orders_after)
        if not self.session.touched and not self._ended and state == self._saved_state:
            return
        with self._saved.together():
            self._saved.put(self.KEY, state)
            for o in self.session.touched.values():
                self._write_order(views.order(o, self.session.name))
            for run in self._ended.values():
                self._shelf.save(run)
        self.session.touched.clear()
        self._ended.clear()
        self._saved_state = state

    def _save_or_later(self) -> None:
        """이미 한 일을 저장한다. 저장하지 못해도 다음 tick 이 다시 하므로, 하지 못했다고 답하지 않는다."""
        try:
            self._save()
        except sqlite3.Error as e:
            log.warning("모의 계좌를 저장하지 못했습니다. 다시 합니다: %s", e)

    def _write_order(self, order: dict[str, Any]) -> None:
        self._saved.run("INSERT OR REPLACE INTO paper_orders (id, status, body) VALUES (?, ?, ?)",
                        (order["id"], order["status"], json.dumps(order, ensure_ascii=False)))

    # ---- 전략을 켜고 끄기 -------------------------------------------------------

    def start(self, strategy_id: int, name: str, program: Program, *, again: bool = False) -> Run:
        """전략을 켠다. again 이면 켜져 있던 것을 끄고 이 코드로 다시 켠다. 켜지 못하면 켜져 있던 것이 그대로 돈다."""
        self._refuse_second(strategy_id, again)
        day = self.session.day.day
        trader = self._lab.trader(program, name=name, trace=True)
        trader.warm(self._lab.tape(), day)  # 앞선 날의 봉을 넣는 동안에는 다른 전략을 멈춰 두지 않는다

        def begin() -> Run | None:
            self._refuse_second(strategy_id, again)
            session = self.session
            if session.day.day != day:  # 준비하는 사이에 다음 거래일이 됐다
                return None
            session.day.prepare(program.symbols, session.clock)
            trader.run_id = self._shelf.new(strategy_id, "paper")
            session.join(trader, session.account.runs() & self._shelf.of_strategy(strategy_id))
            run = Run(trader.run_id, strategy_id, "paper", session, trader, self._shelf.name_of)
            try:
                self._shelf.save(run)
            except sqlite3.Error:
                session.detach(run.id)
                raise
            for old in self._older(run):
                session.detach(old.id)  # 나가 있는 주문을 거둔 뒤에 산 종목을 넘겨받는다
            self.runs[run.id] = run
            self._take_over(run)
            self._save_or_later()
            return run

        run = self._advance(begin)
        if run is None:
            return self.start(strategy_id, name, program, again=again)
        for old in self._older(run):
            self.stop(old, "고친 코드로 다시 켰어요.")
        self.locked(self._tell_runs)
        return run

    def _refuse_second(self, strategy_id: int, again: bool) -> None:
        if not again and self.running(strategy_id):
            raise Refused("이미 켜져 있는 전략이에요.")

    def _older(self, run: Run) -> list[Run]:
        """같은 전략을 먼저 켜 둔 것."""
        return [r for r in list(self.runs.values()) if r.strategy_id == run.strategy_id and r.id < run.id]

    def _take_over(self, run: Run) -> None:
        """같은 전략이 지난번에 산 종목을 이어받는다. 멈춰 있던 동안의 가격으로는 팔지 않고, 지금부터 본다."""
        session, trader = self.session, run.trader
        left: list[Holding] = []
        for old in sorted(session.account.runs() & self._shelf.of_strategy(run.strategy_id) - {run.id}):
            moved, stay = session.account.hand_over(old, run.id, lambda s: has_exit(trader.program, s), session.price)
            for h in moved:
                h.seen = max(h.seen, session.clock)
                trader.opened = max(trader.opened, h.trade.no)
            left += stay
        if left:
            what = ", ".join(f"{session.name(h.symbol)} {h.quantity:,}주" for h in left)
            text = f"지난번에 산 {what}는 지키지 않아요. 지금 코드에 그 종목의 익절·손절이 없어요."
            trader.journal.add(session.clock, "alert", text, level="warn")
            self._notify("warn", trader.name, text, f"/runs/{run.id}")

    def pause(self, run: Run, paused: bool) -> None:
        """새로 사지 않게 하거나, 다시 사게 한다. 산 종목의 익절·손절은 그동안에도 지킨다."""
        def switch() -> None:
            if paused:
                buys = [o for o in self.session.broker.open if o.run_id == run.id and o.side == "buy"]
                self._withdraw(buys, "새로 사지 않기로 해서 거뒀어요.")
            run.paused, run.trader.buying = paused, not paused

        self.locked(switch)
        self.locked(self._tell_runs)

    def stop(self, run: Run, why: str = "전략을 껐어요.") -> None:
        def end() -> None:
            if run.id not in self.runs:  # 끄기를 잇따라 두 번 눌렀다
                return
            self.session.detach(run.id)
            self._end(run, why)
            self._save_or_later()

        self.locked(end)
        self.locked(self._tell_runs)

    def _end(self, run: Run, why: str) -> None:
        run.end("stopped", why + left_behind(sum(h.run_id == run.id for h in self.session.account.holdings.values())))
        run.publish(self._hub)
        self._ended[run.id] = run
        del self.runs[run.id]

    def find(self, run_id: int) -> Run | None:
        """메모리에 있는 실행. 끝나서 저장된 실행은 RunShelf 에 있다."""
        return self.runs.get(run_id) or self._ended.get(run_id)

    def running(self, strategy_id: int) -> Run | None:
        """이 전략을 켜 둔 것. 다시 켜는 사이에는 잠깐 둘일 수 있어서 나중 것을 준다."""
        return next((r for r in reversed(list(self.runs.values())) if r.strategy_id == strategy_id), None)

    # ---- 손으로 낸 주문과 계좌 -----------------------------------------------------

    def order(self, side: Side, symbol: str, quantity: int, limit_price: int | None,
              trigger: Trigger | None = None) -> dict[str, Any]:
        asked = int(self._now() * US)

        def send() -> dict[str, Any]:
            order = self.session.manual(side, symbol, quantity, limit_price, trigger, asked)
            try:
                self._save()
            except sqlite3.Error:
                self.session.take_back(order)
                raise
            return views.order(order, self.session.name)

        return self._advance(send)

    def change(self, order_id: int, quantity: int, limit_price: int | None,
               trigger: Trigger | None) -> dict[str, Any] | None:
        """정정. 고치지 못하면 원래 주문은 그대로다. 없는 주문이면 None."""
        asked = int(self._now() * US)

        def fix() -> dict[str, Any] | None:
            if (old := self._unfinished(order_id)) is None:
                return None
            _check_change(old, quantity, trigger)
            new = self.session.change(old, quantity, limit_price, trigger, asked)
            if isinstance(new, Block):
                raise Refused(new.text)
            if new is not old:
                try:
                    self._save()
                except sqlite3.Error:
                    self.session.change_back(new, old)
                    raise
            return views.order(new, self.session.name)

        return self._advance(fix) or self._ended_order(order_id, "고칠")

    def cancel(self, order_id: int) -> dict[str, Any] | None:
        """없는 주문이면 None."""
        def withdraw() -> dict[str, Any] | None:
            if (order := self._unfinished(order_id)) is None:
                return None
            self._withdraw([order], "직접 취소했어요.")
            return views.order(order, self.session.name)

        return self.locked(withdraw) or self._ended_order(order_id, "취소할")

    def _unfinished(self, order_id: int) -> Order | None:
        return next((o for o in self.session.broker.unfinished if o.id == order_id), None)

    def _ended_order(self, order_id: int, what: str) -> None:
        """기다리는 주문 가운데 없다. 끝난 주문이면 그래서 what 수 없다고 거절하고, 처음부터 없던 주문이면 None 이다."""
        if self._saved.one("SELECT id FROM paper_orders WHERE id = ?", (order_id,)):
            raise Refused(f"이미 끝난 주문이라 {what} 수 없어요.")

    def _withdraw(self, orders: list[Order], why: str) -> None:
        """사용자가 시켜서 주문을 거둔다. 거둔 모습을 먼저 적으므로, 적지 못하면 주문은 그대로 나가 있다."""
        if not orders:
            return
        self._save()  # 아직 저장하지 못한 체결은 돈과 함께 먼저 적는다
        with self._saved.together():
            self._write_withdrawn(orders, why)
        for o in orders:
            self.session.broker.cancel(o, why, "info")

    def _write_withdrawn(self, orders: list[Order], why: str) -> None:
        for o in orders:
            status, note = withdrawn(o, why)
            self._write_order(views.order(o, self.session.name) | {"status": status, "note": note})

    def orders(self, limit: int) -> list[dict[str, Any]]:
        """최신부터 limit 개와, 그보다 오래된 주문 가운데 아직 기다리는 것 모두. 기다리는 주문이 빠지면 고치거나 거둘 수 없다."""
        rows = self._saved.rows(
            "SELECT body FROM paper_orders WHERE id > :after AND (status = 'open' OR id IN"
            " (SELECT id FROM paper_orders WHERE id > :after ORDER BY id DESC LIMIT :limit)) ORDER BY id DESC",
            {"after": self._orders_after, "limit": limit})
        orders = [views.stored_order(json.loads(r["body"])) for r in rows]
        return [o | {"run_name": self._shelf.name_of(o["run_id"])} for o in orders]

    def account(self) -> dict[str, Any]:
        return self.locked(lambda: account_of(self.session, self._shelf.name_of))

    def reset(self, keep_today: bool = True) -> dict[str, Any]:
        """계좌를 처음으로 되돌린다. 지난 주문은 지우지 않고 목록에서만 뺀다.

        오늘 산 금액과 손실 한도에 닿은 일은 남긴다. keep_today 를 끄는 것은 시계를 되돌려 켜서 그것이 앞날의 일이 됐을 때뿐이다.
        """
        def restart() -> dict[str, Any]:
            if self.runs:
                raise Refused("켜 둔 전략이 있어서 계좌를 새로 시작할 수 없어요. 전략을 먼저 꺼 주세요.")
            old = self.session
            old.check_loss()  # 이미 닿은 한도를 다음 분이 되기 전에 되돌려서 피할 수 없게 한다
            fresh = self._open(old.account.start_over() if keep_today else Account.new(INITIAL_CASH))
            self._save()
            waiting, why, after = old.broker.unfinished, "계좌를 새로 시작해서 거뒀어요.", next(self._order_ids) - 1
            with self._saved.together():
                self._write_withdrawn(waiting, why)
                self._saved.put(self.KEY, _stored(fresh.account, after))
            for o in waiting:
                old.broker.cancel(o, why, "info")
            self.session, self._orders_after = fresh, after
            account = self.account()
            self._hub.publish("account", account)
            return account

        return self.locked(restart)

    def limits_changed(self) -> None:
        """거래 헌법이 바뀌었다. 줄인 손실 한도에 이미 닿아 있으면 다음 분을 기다리지 않고 바로 멈춘다."""
        def look() -> None:
            self.session.check_loss()
            self._save_or_later()

        self.locked(look)

    def close(self) -> None:
        """서버가 꺼진다. 마지막 모습을 저장한다."""
        def keep() -> None:
            self._save()
            for run in self.runs.values():
                self._shelf.save(run)

        self.locked(keep)


def _check_change(order: Order, quantity: int, trigger: Trigger | None) -> None:
    """이 주문을 이렇게 고칠 수 있는지. 돈과 주식이 되는지는 세션의 문이 본다."""
    if order.run_id is not None:
        raise Refused("전략이 낸 주문은 고칠 수 없어요. 직접 낸 주문만 고칠 수 있어요.")
    if order.armed and trigger is None:
        raise Mismatched("조건을 기다리는 주문이에요. 조건 가격도 함께 보내 주세요.")
    if trigger and not order.armed:
        raise Mismatched("이미 조건이 맞아서 나간 주문이라 조건은 고칠 수 없어요." if order.trigger else
                         "조건주문이 아니라서 조건을 붙일 수 없어요.")
    if quantity <= order.filled:
        raise Refused(f"이미 {order.filled:,}주가 체결됐어요. 전체 수량은 {order.filled + 1:,}주부터 정할 수 있어요.")
