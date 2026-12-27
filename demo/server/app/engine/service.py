"""실행 엔진의 바깥 문. API 와 다른 부분은 이 파일의 TradingService 만 부른다."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import date, time
from typing import TYPE_CHECKING, Any

from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import HTTPException

from ..alchemy import VM, compile
from ..contracts import MICRO, CompileEnv, Limits, Program
from ..market import rules
from ..market.memo import Memo
from ..market.store import GRACE_S
from . import views
from .account import Costs
from .alerts import Alerts
from .broker import Trigger
from .constitution import RULES, Constitution
from .debugger import Changed, debug
from .drawings import DrawingBook
from .jobs import BacktestJobs
from .lab import Lab, Plan, close_of
from .paper import INITIAL_CASH, Mismatched, Paper, Refused
from .replay import SPEEDS, Replay, Replays
from .runs import Mode, Run, RunShelf, Ticker
from .tape import US

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger("stock-studio.engine")

CASH = (100_000, 10_000_000_000)
MAX_FEE_PCT = 1
PREVIEW_DAYS = 10
PAPER_PERIOD_S = 0.5
REPLAY_PERIOD_S = 0.2
STOP_S = 3


class TradingService:
    def __init__(self, svc: Services):
        self._svc = svc
        self.alerts = Alerts(svc.saved, svc.hub, svc.settings.slack_webhook_url)
        self._law = Constitution(svc.saved)
        self._lab = Lab(svc.store, svc.index, VM)
        self._jobs = BacktestJobs(svc.saved, self._lab)
        self._films = Memo(16)  # 최근에 연 디버거. 단계를 오갈 때마다 다시 돌리지 않는다
        self._shelf = RunShelf(svc.saved)
        self._paper = Paper(self._lab, svc.saved, self._shelf, svc.hub, self._law.limits, self.notify)
        self._replays = Replays(self._lab, self._shelf, svc.hub)
        self._tickers: list[Ticker] = []

    async def start(self) -> None:
        if rules.CLOCK_SHIFT_S:  # 시계를 되돌려 켰다. 지난번의 주문, 알림, 실행은 앞으로 일어날 일이 되므로 지운다
            now = int(rules.now())
            self._paper.reset(keep_today=False)
            self.alerts.clear()
            self._jobs.forget_after(now)
            self._shelf.forget_after(now)
            self._svc.strategies.not_after(now)
            self._law.apply_waiting()
        self._tickers = [Ticker("모의투자", PAPER_PERIOD_S, self._paper.tick),
                         Ticker("재생", REPLAY_PERIOD_S, self._replays.tick)]
        for ticker in self._tickers:
            ticker.start()

    async def stop(self) -> None:
        await asyncio.to_thread(self._close)

    def _close(self) -> None:
        for ticker in self._tickers:
            ticker.stop()
        for ticker in self._tickers:
            ticker.join(STOP_S)  # 더 걸리면 DB 의 대답을 기다리는 것이다. 모의투자는 그동안 계좌의 자물쇠를 쥐지 않는다
        self._jobs.close()
        for keep in (self._paper.close, self._replays.close):
            try:
                keep()
            except sqlite3.Error as e:
                log.warning("끄면서 마지막 모습을 저장하지 못했습니다: %s", e)
        self.alerts.close()

    # ---- 다른 부분이 부르는 것 ------------------------------------------------------

    def limits(self) -> Limits:
        """오늘 적용되는 거래 헌법."""
        return self._law.limits(_today())

    def running(self, strategy_id: int) -> tuple[dict[str, Any], str] | None:
        """이 전략이 켜져 있으면 (types.ts 의 RunRow, 돌고 있는 코드)."""
        if (run := self._paper.running(strategy_id)) is None:
            return None
        with _reading():
            row = self._paper.locked(run.row)
        return None if run.ended else (row, run.trader.program.source)  # 보는 사이에 꺼졌을 수 있다

    def last_backtest(self, strategy_id: int) -> dict[str, Any] | None:
        return self._jobs.last_of(strategy_id)

    def notify(self, level: str, title: str, text: str, link: str = "") -> None:
        self.alerts.add(level, title, text, link)

    def preview(self, source: str, symbol: str | None = None, days: int = 2) -> dict[str, Any]:
        """types.ts 의 Preview. 코드에 오류가 있으면 error 에 적고 나머지는 비운다."""
        if not 1 <= days <= PREVIEW_DAYS:
            raise HTTPException(422, f"미리보기는 1일에서 {PREVIEW_DAYS}일까지 할 수 있어요.")
        chosen = tuple(self._stored_days()[-days:])
        try:
            program, _ = self._past_program(source, symbol, chosen)
        except HTTPException as e:
            return {"from": 0, "to": 0, "symbols": [], "drawings": DrawingBook((), 1).out(), "orders": [], "trades": [],
                    "error": e.detail}
        with _reading():
            plan = Plan(program, chosen, self._lab.horizon(chosen[-1]), INITIAL_CASH, Costs(), self.limits())
            session, trader = self._lab.open(plan)
            session.tape.prepare(program.symbols, chosen)
            session.advance(min(close_of(chosen[-1]), plan.until))
            return {
                "from": rules.at(chosen[0], rules.REGULAR_OPEN), "to": session.clock // US,
                "symbols": views.symbols(program, self._svc.universe), "drawings": trader.drawings.out(),
                "orders": [views.order(o, session.name) for o in trader.orders],
                "trades": views.all_trades(session, trader),
                "error": f"봉 {trader.skipped}개는 계산할 수 없어 건너뛰었어요. {trader.error}" if trader.skipped else "",
            }

    # ---- 백테스트 ------------------------------------------------------------

    def start_backtest(self, request: dict[str, Any]) -> dict[str, Any]:
        """request 는 types.ts 의 BacktestRequest."""
        source, name = self._source_of(request)
        cash, fee_pct = request["cash"], request["fee_pct"]
        if not 0 <= fee_pct <= MAX_FEE_PCT:
            raise HTTPException(422, f"수수료는 0%에서 {MAX_FEE_PCT}% 사이로 정해 주세요.")
        _check_cash(cash)
        days = self._days_between(request["from"], request["to"])
        symbol = request.get("symbol")
        program, left_out = self._past_program(source, symbol or self._svc.check_symbol, days)
        if not program.trade_symbols:
            raise HTTPException(422, "사고파는 규칙이 없는 코드예요. 매수 규칙을 더한 뒤에 돌려 주세요.")
        if not symbol and self._svc.check_symbol in program.symbols:  # 사고파는 코드다. 종목을 골라야 하는지는 종목 없이 다시 본다
            program, left_out = self._past_program(source, None, days)
        with _reading():
            until = self._lab.horizon(days[-1])
        plan = Plan(program, days, until, cash, _costs(fee_pct), self.limits(), left_out)
        kept = {k: v for k, v in request.items() if k != "source"}  # 돌린 코드는 따로 저장한다
        return self.backtest(self._jobs.start(name or program.name or "이름 없는 전략", kept, plan))

    def _source_of(self, request: Mapping[str, Any]) -> tuple[str, str]:
        """돌릴 코드와 이름. 저장한 전략이거나, 저장하지 않은 코드다."""
        if request.get("strategy_id") is not None:
            row = self._strategy(request["strategy_id"])
            return request.get("source") or row["source"], request.get("name") or row["name"]
        if not request.get("source"):
            raise HTTPException(422, "돌릴 전략을 골라 주세요.")
        return request["source"], request.get("name") or ""

    def _days_between(self, first: str, last: str) -> tuple[date, ...]:
        stored = self._stored_days()
        a, b = _date(first), _date(last)
        if a > b:
            raise HTTPException(422, "시작하는 날이 끝나는 날보다 늦어요.")
        days = tuple(d for d in stored if a <= d <= b)
        if a < stored[0] or b > stored[-1] or not days:
            raise HTTPException(422, f"시세가 저장된 {stored[0]}부터 {stored[-1]} 사이에서 골라 주세요.")
        return days

    def backtests(self) -> list[dict[str, Any]]:
        return self._jobs.rows()

    def backtest(self, backtest_id: int) -> dict[str, Any]:
        if found := self._jobs.get(backtest_id):
            return found
        raise HTTPException(404, "없는 백테스트예요. 이미 지웠을 수 있어요.")

    def delete_backtest(self, backtest_id: int) -> None:
        self.backtest(backtest_id)
        self._jobs.delete(backtest_id)

    def debug(self, backtest_id: int, no: int) -> dict[str, Any]:
        """types.ts 의 DebugSession."""
        found = self.backtest(backtest_id)
        if found["status"] != "done":
            raise HTTPException(409, "백테스트가 끝난 뒤에 열 수 있어요.")
        trade = next((t for t in found["result"]["trades"] if t["no"] == no), None)
        if trade is None:
            raise HTTPException(404, "이 백테스트에 없는 거래예요.")
        try:
            with _reading():
                return self._films.get((backtest_id, no), lambda: self._film(found, trade))
        except Changed as e:
            raise HTTPException(409, str(e)) from e

    def _film(self, found: dict[str, Any], trade: dict[str, Any]) -> dict[str, Any]:
        """그때의 한도와 그때 돌린 날들로 다시 컴파일한다. 지금 가격이나 지금 한도에 걸려 열리지 않으면 안 된다."""
        request, frozen = found["request"], self._jobs.frozen(found["id"])
        days, limits = tuple(map(date.fromisoformat, frozen["days"])), Limits(**frozen["limits"])
        try:
            program, _ = self._past_program(found["source"], request.get("symbol"), days, limits=limits,
                                            price_of=lambda _symbol: None)
        except HTTPException as e:  # 그때는 돌던 코드다. 코드가 읽는 관계나 종목이 없어졌다
            if e.status_code == 422:
                raise Changed from e
            raise
        plan = Plan(program, days, frozen["until"], request["cash"], _costs(request["fee_pct"]), limits)
        return {"backtest_id": found["id"], "source": found["source"]} | debug(self._lab, plan, trade, self._svc.book)

    # ---- 실행 ---------------------------------------------------------------

    def start_run(self, request: dict[str, Any]) -> dict[str, Any]:
        """request 는 types.ts 의 RunRequest."""
        row = self._strategy(request["strategy_id"])
        with _reading():
            if request["mode"] == "paper":
                run = self._switch_on(row, request.get("symbol"), request["restart"])
            else:
                run = self._replays.start(row["id"], row["name"], *self._replay_plan(request, row["source"]))
        return self.run(run.id)

    def _switch_on(self, row: Mapping[str, Any], symbol: str | None, again: bool) -> Run:
        """전략을 켠다. 종목을 적지 않은 코드를 다시 켤 때는 지금 사고파는 종목을 그대로 쓴다."""
        if again and not symbol and (now := self._paper.running(row["id"])):
            symbol = (now.trader.program.trade_symbols or now.trader.program.symbols)[-1]
        program = self._program(row["source"], self._svc.compile_env(symbol))
        return self._paper.start(row["id"], row["name"], program, again=again)

    def _replay_plan(self, request: Mapping[str, Any], source: str) -> tuple[Plan, int, int]:
        """(계획, 시작할 시각, 배속)"""
        stored = self._stored_days()
        day = _date(request["day"]) if request.get("day") else stored[-1]
        if day not in stored:
            raise HTTPException(422, f"{day}에는 저장된 시세가 없어요. 다른 날을 골라 주세요.")
        speed, cash = request.get("speed", 1), request.get("cash", INITIAL_CASH)
        _check_speed(speed)
        _check_cash(cash)
        start = rules.at(day, _time(request.get("start") or "09:00"))
        program, left_out = self._past_program(source, request.get("symbol"), (day,))
        return Plan(program, (day,), self._lab.horizon(day), cash, Costs(), self.limits(), left_out), start, speed

    def runs(self, strategy_id: int | None = None, mode: Mode | None = None) -> list[dict[str, Any]]:
        """types.ts 의 RunRow 목록. 최근 20개를 최신부터 주고, 돌고 있는 것은 지금 모습이다. 전략이나 갈래를 주면 그것만 준다."""
        out = []
        for row in self._shelf.recent(strategy_id, mode):
            if run := self._paper.find(row["id"]):
                with _reading():
                    row = self._paper.locked(run.row)
            elif replay := self._replays.get(row["id"]):
                with replay.lock:
                    row = replay.run.row()
            out.append(row)
        return out

    def run(self, run_id: int) -> dict[str, Any]:
        """화면이 열릴 때 읽는 전부. 그 뒤로는 `run:{id}` 채널로 바뀐 것만 보낸다."""
        if run := self._paper.find(run_id):
            with _reading():
                return self._paper.locked(lambda: run.open(self._svc.hub))
        if replay := self._replays.get(run_id):
            with replay.lock:
                return replay.run.open(self._svc.hub)
        if found := self._shelf.get(run_id):
            return found
        raise HTTPException(404, "없는 실행이에요.")

    def control(self, run_id: int, action: str, value: float | None) -> dict[str, Any]:
        with _reading():
            if run := self._paper.runs.get(run_id):
                if action in ("speed", "seek"):
                    raise HTTPException(422, "빠르기와 시각은 재생에서만 바꿀 수 있어요.")
                if action == "stop":
                    self._paper.stop(run)
                else:
                    self._paper.pause(run, action == "pause")
            elif replay := self._replays.get(run_id):
                with replay.lock:
                    self._control_replay(replay, action, value)
            else:
                over = "이미 꺼진 전략이에요. 다시 하려면 새로 켜 주세요." if self.run(run_id)["mode"] == "paper" else (
                    "이미 끝난 재생이에요. 다시 보려면 새로 시작해 주세요.")
                raise HTTPException(409, over)
        return self.run(run_id)

    def _control_replay(self, replay: Replay, action: str, value: float | None) -> None:
        run = replay.run
        if run.ended == "stopped":
            raise HTTPException(409, "이미 멈춘 재생이에요. 다시 보려면 새로 시작해 주세요.")
        if run.ended and action != "seek":
            raise HTTPException(409, "이미 끝난 재생이에요. 다시 보려면 되감거나 새로 시작해 주세요.")
        if action == "stop":
            self._replays.stop(replay)
        elif action == "seek":
            if value is None:
                raise HTTPException(422, "옮길 시각을 정해 주세요.")
            replay.seek(int(value), self._svc.hub)
        elif action == "speed":
            run.speed = _check_speed(value)
        else:
            run.paused = action == "pause"

    # ---- 모의 계좌 ------------------------------------------------------------

    def account(self) -> dict[str, Any]:
        with _reading():
            return self._paper.account()

    def reset_account(self) -> dict[str, Any]:
        with _reading():
            return self._paper.reset()

    def orders(self, limit: int) -> list[dict[str, Any]]:
        return self._paper.orders(limit)

    def order(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """request 는 types.ts 의 OrderRequest."""
        symbol = request["symbol"]
        if symbol not in self._svc.universe:
            raise HTTPException(404, f"{symbol} 종목이 없어요. 종목코드를 확인해 주세요.")
        amounts = _order_amounts(request)
        with _reading():
            return self._paper.order(request["side"], symbol, *amounts)

    def change_order(self, order_id: int, request: Mapping[str, Any]) -> dict[str, Any]:
        """request 는 types.ts 의 OrderChange."""
        amounts = _order_amounts(request)
        with _reading():
            if order := self._paper.change(order_id, *amounts):
                return order
        raise HTTPException(404, "없는 주문이에요.")

    def cancel_order(self, order_id: int) -> dict[str, Any]:
        with _reading():
            if order := self._paper.cancel(order_id):
                return order
        raise HTTPException(404, "없는 주문이에요.")

    # ---- 거래 헌법 ------------------------------------------------------------

    def constitution(self) -> dict[str, Any]:
        """types.ts 의 Constitution."""
        today = _today()

        def look() -> tuple[Any, ...]:
            limits, mine = asdict(self._law.limits(today)), self._paper.session.account
            counts = mine.day == today
            return limits, self._law.pending(today), self._paper.account(), counts, counts and mine.halted

        with _reading():
            limits, (waiting, since), account, counts, halted = self._paper.locked(look)
        used = {"daily_buy_limit": account["day_buy"] if counts else 0,
                "daily_loss_limit": max(0, -account["day_pnl"]) if counts else 0}
        weights: Counter[str] = Counter()
        for p in account["positions"]:
            weights[p["symbol"]] += p["value"]
        used["max_weight_pct"] = views.percent(max(weights.values(), default=0), account["equity"])
        opens = views.day_words(rules.next_trading_day(today))
        return {
            "rules": [{"id": r.id, "label": r.label, "effect": r.effect, "unit": r.unit, "value": limits[r.id],
                       "pending": waiting.get(r.id), "used": used.get(r.id)} for r in RULES],
            "pending_from": since.isoformat() if since else None, "halted": halted,
            "halted_note": f"오늘 손실이 한도에 닿아서 새로 사지 않아요. {opens}에 풀려요." if halted else "",
        }

    def change_constitution(self, values: Mapping[str, Any]) -> dict[str, Any]:
        try:
            with self._paper.lock:
                self._law.change(values, _today())
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        with _reading():
            self._paper.limits_changed()
        return self.constitution()

    # ---- 함께 쓰는 것 ----------------------------------------------------------

    def _strategy(self, strategy_id: int) -> dict[str, Any]:
        if row := self._svc.strategies.get(strategy_id):
            return row
        raise HTTPException(404, "없는 전략이에요. 이미 지웠을 수 있어요.")

    def _past_program(self, source: str, symbol: str | None, days: tuple[date, ...],
                      **then: Any) -> tuple[Program, tuple[str, ...]]:
        """지난 날들에 돌릴 프로그램과, 그날들에 체결이 없어서 묶음에서 빠진 종목. then 은 지금과 다르게 볼 CompileEnv 의 값이다."""
        env, there = self._svc.compile_env(symbol, days), {}

        def has_data(asked: str) -> bool:
            if asked not in there:
                there[asked] = env.has_data(asked)
            return there[asked]

        with _reading():
            program = self._program(source, replace(env, has_data=has_data, **then))
        return program, tuple(s for s, yes in there.items() if not yes)

    def _program(self, source: str, env: CompileEnv) -> Program:
        result = compile(source, env)
        if result.program:
            return result.program
        first = next(d for d in result.diagnostics if d.is_error)
        raise HTTPException(422, f"코드 {first.span.line}번째 줄에 오류가 있어요. {first.message}")

    def _stored_days(self) -> list[date]:
        with _reading():
            days = self._lab.stored_days()
        if not days:
            today = rules.now_kst().date()
            if rules.is_trading_day(today) and rules.now() < rules.at(today, rules.REGULAR_OPEN) + 60 + GRACE_S:
                raise HTTPException(409, "아직 정규장의 시세가 없어요. 첫 1분봉이 끝나는 09:01부터 볼 수 있어요.")
            raise HTTPException(409, "아직 저장된 시세가 없어요.")
        return days


@contextmanager
def _reading() -> Iterator[None]:
    """엔진이 거절한 까닭과 시세 DB 의 오류를 사용자가 읽을 문장으로 바꾼다."""
    try:
        yield
    except Refused as e:
        raise HTTPException(409, str(e)) from e
    except Mismatched as e:
        raise HTTPException(422, str(e)) from e
    except ClickHouseError as e:
        raise HTTPException(503, "시세를 읽지 못했어요. 시세 DB가 켜져 있는지 확인하고 다시 해 주세요.") from e


def _today() -> date:
    return rules.now_kst().date()


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as e:
        raise HTTPException(422, f"날짜는 2026-12-24처럼 적어 주세요: {text}") from e


def _time(text: str) -> time:
    try:
        found = time.fromisoformat(text)
        if found.tzinfo:  # 언제나 한국 시각이다
            raise ValueError(text)
    except ValueError as e:
        raise HTTPException(422, f"시각은 09:20처럼 적어 주세요: {text}") from e
    if not rules.REGULAR_OPEN <= found <= rules.REGULAR_CLOSE:
        raise HTTPException(422, "시작 시각은 09:00에서 15:30 사이로 정해 주세요.")
    return found


def _costs(fee_pct: float) -> Costs:
    return Costs(round(fee_pct * MICRO / 100))


def _order_amounts(request: Mapping[str, Any]) -> tuple[int, int | None, Trigger | None]:
    """주문이나 정정에 적힌 (수량, 가격, 조건). 있을 수 없는 값은 시세를 읽기 전에 돌려보낸다."""
    quantity, limit_price, trigger = request["quantity"], request["limit_price"], request["trigger"]
    if quantity < 1:
        raise HTTPException(422, "수량은 1주 이상으로 정해 주세요.")
    for what, price in (("주문할 수 없는 가격", limit_price), ("조건으로 쓸 수 없는 가격", trigger and trigger["price"])):
        if price is not None and not rules.is_valid_price(price):
            low, high = rules.floor_tick(max(price, 1)), rules.ceil_tick(max(price, 1))
            near = f"가까운 가격은 {low:,}원과 {high:,}원" if low < high else f"가장 가까운 가격은 {low:,}원"
            raise HTTPException(422, f"{what}이에요. {near}이에요.")
    return quantity, limit_price, trigger and Trigger(**trigger)


def _check_cash(cash: int) -> None:
    if not CASH[0] <= cash <= CASH[1]:
        raise HTTPException(422, f"시작 금액은 {CASH[0]:,}원에서 {CASH[1]:,}원 사이로 정해 주세요.")


def _check_speed(speed: float | None) -> int:
    if speed not in SPEEDS:
        raise HTTPException(422, f"빠르기는 {', '.join(f'{s}배' for s in SPEEDS)} 가운데서 골라 주세요.")
    return int(speed)
