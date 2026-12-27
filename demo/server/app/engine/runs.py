"""실행 하나를 화면에 보여 주고 보관한다. 모의투자(paper.py)와 재생(replay.py)이 함께 쓰고, 시계를 움직이는 일은 그 둘이 한다."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from clickhouse_connect.driver.exceptions import ClickHouseError

from ..hub import Hub
from ..market import rules
from ..saved import Saved
from . import views
from .session import KEEPS, Session
from .tape import US, BarTuple
from .trader import Trader

log = logging.getLogger("stock-studio.engine")

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, strategy_id INTEGER NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL,
    body TEXT NOT NULL
);
"""
SHOWN = 20
# 저장된 실행(Run)에서 요약(RunRow)만 꺼낸다. 하루치 그림과 사건까지 모두 읽으면 목록 하나에 몇 초가 걸린다
ROWS = """
SELECT id, strategy_id, mode, status, body ->> 'name' AS name, body ->> 'status_note' AS status_note,
       body ->> 'day' AS day, body ->> 'clock' AS clock, body ->> 'started' AS started, json_array_length(body, '$.trades') AS trades,
       CASE mode WHEN 'replay' THEN body ->> '$.account.pnl' ELSE
           (SELECT coalesce(sum(value ->> 'pnl'), 0) FROM json_each(body, '$.trades')) +
           (SELECT coalesce(sum(value ->> 'pnl'), 0) FROM json_each(body, '$.account.positions')
            WHERE value ->> 'run_id' = runs.id) END AS pnl
FROM runs
WHERE (:strategy_id IS NULL OR strategy_id = :strategy_id) AND (:mode IS NULL OR mode = :mode) AND body != '{}'
ORDER BY id DESC LIMIT :limit
"""
MANUAL = "직접 주문"
SHUT_DOWN = "서버가 꺼졌다 켜져서"

Mode = Literal["paper", "replay"]
Status = Literal["running", "paused", "stopped", "finished", "halted"]


@dataclass(slots=True)
class _Sent:
    """화면에 이미 보낸 것. 다음에는 여기서 달라진 것만 보낸다."""

    clock: int | None = None  # 지난번에 보낸 때의 시계(초)
    day: date | None = None  # 그때의 거래일
    events: int = 0
    trades: int = 0
    bars: dict[str, dict[int, BarTuple]] = field(default_factory=dict)  # 종목마다 마지막 두 봉
    values: dict[str, Any] = field(default_factory=dict)  # 신호등, 계좌처럼 통째로 바꾸는 것


class Run:
    def __init__(self, run_id: int, strategy_id: int, mode: Mode, session: Session, trader: Trader,
                 run_name_of: Callable[[int | None], str], start: str | None = None):
        self.id = run_id
        self.strategy_id = strategy_id
        self.mode = mode
        self.session = session
        self.trader = trader
        self.start = start  # 재생을 시작한 시각("09:20"). 모의투자는 None
        self.speed = 1
        self.paused = False
        self.ended: Literal["", "stopped", "finished"] = ""
        self.end_note = ""
        self.started = int(rules.now())
        self._run_name_of = run_name_of
        self._sent = _Sent()

    # ---- 지금 상태 ------------------------------------------------------------

    def status(self) -> tuple[Status, str]:
        """(상태, 덧붙일 말)"""
        s, account = self.session, self.session.account
        if self.ended:
            return self.ended, self.end_note
        keeps = KEEPS if s.protects(self.trader) else ""
        buys = bool(self.trader.program.trade_symbols)
        mine = self.trader.program.guards.daily_loss_limit is not None and account.halted_today(self.id)
        if buys and s.counts_today and (account.halted or mine):  # 어제 닿은 한도는 오늘을 막지 않는다
            until = " 다음 거래일에 풀려요." if self.mode == "paper" else ""
            return "halted", f"오늘 손실이 한도에 닿아서 새로 사지 않아요.{keeps}{until}"
        if self.paused:
            return "paused", f"새로 사지 않아요.{keeps}" if self.mode == "paper" else ""
        if s.over:
            return "running", "파일의 정규장 시세가 끝나서 새로 판단할 봉이 없어요."
        if s.waiting:
            return "running", f"장이 열리는 {views.day_words(s.waiting)} 09:00부터 판단해요."
        if not s.trading:
            return "running", "15:20부터는 종가 동시호가라서 오늘은 더 사고팔지 않아요." if buys else ""
        lost = "새 시세가 들어오지 않아 새로 사지 않아요." if buys else "새 시세가 들어오지 않아요."
        return "running", lost if s.feed_lost else ""

    def end(self, how: Literal["stopped", "finished"], note: str) -> None:
        self.ended, self.end_note = how, note

    def out(self) -> dict[str, Any]:
        """types.ts 의 Run."""
        s, t = self.session, self.trader
        status, note = self.status()
        return {
            "id": self.id, "strategy_id": self.strategy_id, "name": t.name, "mode": self.mode,
            "status": status, "status_note": note, "day": s.day.day.isoformat(), "start": self.start,
            "clock": s.clock // US, "speed": self.speed, "started": self.started, "source": t.program.source,
            "symbols": views.symbols(t.program, s.universe), "watches": views.watches(t.program),
            "lights": views.lights(t, s.name), "met": views.met(t, s.name),
            "orders": [views.order(o, s.name) for o in t.orders],
            "events": [views.event(e) for e in t.journal.events], "trades": views.closed_trades(t.trades, s.name),
            "drawings": t.drawings.out(), "account": self._account(), "market_pct": views.market_pct(s),
            "market": [(t, views.pct_of_micro(change)) for t, change in s.day.index_until("KOSPI", s.clock)],
        }

    def row(self) -> dict[str, Any]:
        """types.ts 의 RunRow. 목록에 한 줄로 보여 줄 요약이다. 끝난 실행의 같은 값은 RunShelf.recent 가 저장된 모양에서 뽑는다."""
        s, t = self.session, self.trader
        status, note = self.status()
        if self.mode == "replay":
            pnl = s.account.equity(s.price) - s.account.initial
        else:  # 모의 계좌는 여러 전략이 함께 쓴다. 이 실행이 사고판 것과 갖고 있는 것만 더한다
            held = [h for h in s.account.holdings.values() if h.run_id == self.id]
            pnl = sum(x.pnl for x in t.trades) + sum(s.account.value(h, s.price(h.symbol)) - h.cost for h in held)
        return {"id": self.id, "strategy_id": self.strategy_id, "name": t.name, "mode": self.mode, "status": status,
                "status_note": note, "day": s.day.day.isoformat(), "clock": s.clock // US, "started": self.started,
                "trades": len(t.trades), "pnl": pnl}

    def _account(self) -> dict[str, Any]:
        return account_of(self.session, self._run_name_of)

    # ---- 바뀐 것만 보내기 --------------------------------------------------------

    def patch(self) -> dict[str, Any]:
        """types.ts 의 RunPatch. 지난번에 부른 뒤 바뀐 것만 담는다."""
        s, t, sent = self.session, self.trader, self._sent
        status, note = self.status()
        out: dict[str, Any] = {"clock": s.clock // US, "status": status, "status_note": note, "speed": self.speed}
        if sent.day not in (None, s.day.day):  # 새 거래일이 열렸다. 등락률 선과 날짜를 처음부터 다시 읽게 한다
            out["reload"] = True
        # 시세를 더 읽어야 할 수 있는 값을 먼저 구한다. 거기서 멈췄다가 처음부터 다시 해도(Paper.locked) 보낼 것을 잃지 않는다
        whole = {"market_pct": views.market_pct(s), "lights": views.lights(t, s.name), "met": views.met(t, s.name),
                 "account": self._account()}
        if bars := self._bars():
            out["bars"] = bars
        for name, value in whole.items():
            if sent.values.get(name) != value:
                out[name] = sent.values[name] = value
        if events := t.journal.events[sent.events :]:
            out["events"] = [views.event(e) for e in events]
        if trades := t.trades[sent.trades :]:
            out["trades"] = views.closed_trades(trades, s.name)
        if t.touched:
            out["orders"] = [views.order(o, s.name) for o in t.touched.values()]
        if drawings := t.drawings.news():
            out["drawings"] = drawings
        sent.clock, sent.day = s.clock // US, s.day.day
        sent.events, sent.trades = len(t.journal.events), len(t.trades)
        t.touched.clear()
        return out

    def _bars(self) -> list[dict[str, Any]]:
        """전략이 보는 종목의 1분봉 가운데 달라진 것. 늦게 온 체결로 바로 앞 봉이 바뀌는 일이 있어 두 봉을 견준다."""
        s, out = self.session, []
        if s.clock < s.day.open_s * US:
            return out
        s.day.load_ticks(self.trader.program.symbols, s.clock)
        since = s.clock // US if self._sent.clock is None else self._sent.clock  # 그사이에 분이 바뀌었어도 앞 봉을 빠뜨리지 않는다
        for symbol in self.trader.program.symbols:
            sent = self._sent.bars.get(symbol, {})
            bars = s.day.candles(symbol, min(sent, default=since), s.clock)
            out += [{"symbol": symbol, "bar": b} for b in bars if sent.get(b[0]) != b]
            if bars:
                self._sent.bars[symbol] = {b[0]: b for b in bars[-2:]}
        return out

    def publish(self, hub: Hub) -> None:
        """보고 있는 화면에 바뀐 것을 보낸다."""
        if str(self.id) in hub.wanted("run:"):
            hub.publish(f"run:{self.id}", self.patch())

    def open(self, hub: Hub) -> dict[str, Any]:
        """화면이 열릴 때 읽는 전부. 이미 보고 있던 화면에는 여기까지 바뀐 것을 먼저 보내고, 이 뒤로는 새로 바뀐 것만 보낸다."""
        hub.publish(f"run:{self.id}", self.patch())
        return self.out()

    def rewound(self, hub: Hub) -> None:
        """시계를 크게 옮겼다. 화면이 전부 다시 읽게 한다."""
        self._sent = _Sent()
        hub.publish(f"run:{self.id}", self.patch() | {"reload": True})


def account_of(session: Session, run_name_of: Callable[[int | None], str]) -> dict[str, Any]:
    """types.ts 의 Account. 새 거래일의 장이 열리기 전에는 계좌가 아직 지난 거래일의 것을 세고 있으므로 오늘 값은 0이다."""
    out = views.account(session.account, session.price, session.name, run_name_of)
    return out if session.counts_today else out | {"day_pnl": 0, "day_pnl_pct": 0.0, "day_buy": 0}


def left_behind(holdings: int) -> str:
    """멈춘 실행의 종목이 계좌에 남았을 때 덧붙일 말."""
    return f" 산 종목 {holdings}개는 계좌에 남아 있고, 이제 익절·손절을 지키지 않아요." if holdings else ""


def cut_short(order: dict[str, Any]) -> dict[str, Any]:
    """서버가 꺼질 때 나가 있던 주문을 끝난 것으로 고친다. order 는 types.ts 의 Order 다."""
    what = "" if awaits_trigger(order) else " 남은 수량을"
    return order | {"status": "partial" if order["filled"] else "cancelled", "note": f"{SHUT_DOWN}{what} 거뒀어요."}


def awaits_trigger(order: dict[str, Any]) -> bool:
    """저장된 주문이 조건을 기다리는 조건주문인지."""
    return bool(order.get("trigger")) and order["trigger"]["t"] is None


class RunShelf:
    """끝난 실행도 다시 볼 수 있게, 화면에 보내는 모양(types.ts 의 Run) 그대로 저장한다."""

    def __init__(self, saved: Saved):
        self._saved = saved
        self._marks: dict[int, Any] = {}  # 실행마다 마지막으로 저장한 때의 상태
        self._names: dict[int, str] = {}
        saved.init(SCHEMA)

    def new(self, strategy_id: int, mode: Mode) -> int:
        return self._saved.run("INSERT INTO runs (strategy_id, mode, status, body) VALUES (?, ?, 'running', '{}')",
                               (strategy_id, mode))

    def save(self, run: Run) -> None:
        self._write(run.id, run.out())

    def _write(self, run_id: int, body: dict[str, Any]) -> None:
        self._saved.run("UPDATE runs SET status = ?, body = ? WHERE id = ?",
                        (body["status"], json.dumps(body, ensure_ascii=False), run_id))

    def save_if_changed(self, run: Run) -> None:
        """새로운 일이 생겼을 때만, 그리고 봉이 쌓이면 5분마다 저장한다. 봉마다 통째로 쓰면 디스크를 많이 쓴다."""
        mark = (run.status(), len(run.trader.journal.events), run.trader.closed_at // 300)
        if self._marks.get(run.id) != mark:
            self.save(run)
            self._marks[run.id] = mark

    def get(self, run_id: int) -> dict[str, Any] | None:
        row = self._saved.one("SELECT body FROM runs WHERE id = ?", (run_id,))
        if row is None:
            return None
        body = json.loads(row["body"])
        return body | {"orders": [views.stored_order(o) for o in body["orders"]]} if body else body

    def recent(self, strategy_id: int | None = None, mode: Mode | None = None) -> list[dict[str, Any]]:
        """최신부터 20개. types.ts 의 RunRow 모양이다. 전략이나 갈래를 주면 그것만 준다."""
        return self._saved.rows(ROWS, {"strategy_id": strategy_id, "mode": mode, "limit": SHOWN})

    def forget_after(self, t: int) -> None:
        """t(초) 뒤에 시작한 실행을 지운다. 시계를 되돌려 켜면 그것들은 앞으로 일어날 일이 되기 때문이다."""
        self._saved.run("DELETE FROM runs WHERE body ->> 'started' > ?", (t,))

    def of_strategy(self, strategy_id: int) -> set[int]:
        return {r["id"] for r in self._saved.rows("SELECT id FROM runs WHERE strategy_id = ?", (strategy_id,))}

    def name_of(self, run_id: int | None) -> str:
        if run_id is None:
            return MANUAL
        if run_id not in self._names:
            row = self._saved.one("SELECT body ->> 'name' AS name FROM runs WHERE id = ?", (run_id,))
            if not row or not row["name"]:  # 이제 막 만드는 실행이다. 저장한 뒤에 다시 찾는다
                return ""
            self._names[run_id] = row["name"]
        return self._names[run_id]

    def interrupted(self, held: Counter[int]) -> list[dict[str, Any]]:
        """서버가 꺼질 때 돌고 있던 실행을 멈춘 것으로 고치고 돌려준다. held 는 실행마다 모의 계좌에 남은 종목의 수다."""
        out = []
        for row in self._saved.rows("SELECT id, body FROM runs WHERE status IN ('running', 'paused', 'halted')"):
            body = json.loads(row["body"])
            if not body:  # 만들다가 꺼졌다. 보여 줄 것이 없다
                self._saved.run("DELETE FROM runs WHERE id = ?", (row["id"],))
                continue
            left = left_behind(held[row["id"]])
            note = (f"{SHUT_DOWN} 전략도 꺼졌어요.{left} 이어서 하려면 다시 켜 주세요." if body["mode"] == "paper" else
                    f"{SHUT_DOWN} 멈췄어요. 이어서 보려면 다시 시작해 주세요.")
            orders = [cut_short(o) if o["status"] == "open" else o for o in body["orders"]]
            body |= {"status": "stopped", "status_note": note, "orders": orders}
            self._write(row["id"], body)
            out.append(body)
        return out


class Ticker(threading.Thread):
    """정한 간격으로 일을 되풀이한다. 실패하면 다음 번에 다시 하고, 같은 실패가 이어지는 동안은 한 번만 적는다."""

    def __init__(self, name: str, period_s: float, job: Callable[[], None]):
        super().__init__(name=name, daemon=True)
        self._period = period_s
        self._job = job
        self._stopping = threading.Event()

    def run(self) -> None:
        failed = False
        while not self._stopping.wait(self._period):
            try:
                self._job()
                failed = False
            except Exception as e:
                if not failed:  # DB 가 꺼졌거나 디스크가 가득 찬 것이 아니면 어디서 났는지도 적는다
                    ours = not isinstance(e, (ClickHouseError, sqlite3.Error))
                    log.error("%s 에서 오류가 났습니다. 계속 다시 합니다: %.200s", self.name, e, exc_info=ours)
                failed = True

    def stop(self) -> None:
        """하던 일까지만 하고 끝낸다. 끝나기를 기다리려면 join 을 부른다."""
        self._stopping.set()
