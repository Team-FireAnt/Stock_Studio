"""켜 둔 매매 전략 하나를 돌린다(FE-RUN-04).

끝난 봉과 보유 종목의 체결을 VM에 넣고, VM이 하려는 주문을 계좌에 내고, 그 결과를 다시 VM에 알린다. 일은 온 순서대로 하나씩 한다.
VM에 넣은 줄은 주문을 내기 전에 적어 둔다. 그래서 언제 꺼져도 그 줄을 다시 넣으면 같은 상태가 되고,
VM이 주문에 붙인 번호가 같아서 두 번 내지 않는다(Alchemy 명세 11.3).
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import tempfile
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path

import numpy as np

from app import accounts, alerts, config, db, events, orders
from app.accounts import OPEN_STATUSES
from app.clients.market import Bar, MarketClient, MarketUnavailable
from app.errors import Refused
from app.korean import clock_text, won
from app.live import runs
from app.live.bar_feed import BarFeed
from app.live.journal import Journal, JournalBroken
from app.live.leader import LeaderRelations
from app.live.market_queue import RecentTrades, day_of
from app.live.report import fills_of
from app.live.vm import Answer, VmRefused, VmStopped, VmStream
from app.matching import MarketTrade
from app.orders import Draft, LiveTag
from app.vm_rows import Bars, RowMaker, columns_for, from_market
from shared import clock, market_calendar

log = logging.getLogger(__name__)

_RETRY_REST_SECONDS = 600  # VM이 이 안에 또 꺼지면 다시 켜지 않는다
_MARKET_RETRY_SECONDS = 1.0
_REGULAR = ((9, 0), (15, 20))  # 봉이 끊기지 않아야 하는 시간. 그 앞뒤에는 거래가 없는 종목이 많다
_CONDITION_KEYS = ("text", "left", "right", "unit", "passed")

Work = Callable[[], Awaitable[None]]


@dataclass(frozen=True)
class Tools:
    """켜 둔 전략들이 함께 쓰는 것"""

    db: db.Database
    market: MarketClient
    vm: Path
    feed: BarFeed
    recent: RecentTrades
    relations: LeaderRelations
    folder: Path
    preparing: asyncio.Semaphore  # 여럿이 한꺼번에 지난 줄을 다시 넣으면 모두 늦어진다
    delays: deque[float] = field(default_factory=deque)  # 봉이 끝난 때부터 판단을 마친 때까지. 1분마다 비운다


@dataclass
class _Asked:
    """VM이 하려던 주문 하나와, 그 결과를 VM에 어디까지 알렸는지"""

    intent: Answer
    told_fills: int = 0
    told_shares: int = 0
    is_closed: bool = False
    is_unwanted: bool = False  # 손절이 먼저라서 거둬 달라고 했다

    @property
    def is_over(self) -> bool:
        return self.is_closed or self.told_shares >= self.intent["shares"]


class CannotResume(Exception):
    """앞의 상태를 되살리지 못했다. 짐작으로 이어 가지 않는다."""


class Runner:
    def __init__(self, tools: Tools, row: db.Row) -> None:
        checked = row["checked"]
        self._tools = tools
        self._db = tools.db
        self._row = row
        self.id: str = row["id"]
        self.epoch: int = row["epoch"]
        self.strategy_id: int = row["strategy_id"]
        self.held: dict[str, int] = {}  # VM이 아는 보유. 이 종목의 체결만 받는다
        self._codes: list[str] = row["request"]["codes"]
        self._leader: str | None = checked["leader"]["code"] if checked["leader"] else None
        self._columns, _ = columns_for(checked)
        self._started = clock.now()
        self._silent_since: float | None = None
        self._start_over()

    def _start_over(self) -> None:
        """VM을 새로 켤 때마다 비우는 것"""
        self.held.clear()
        self._inbox: asyncio.Queue[Work] = asyncio.Queue()
        self._maker = RowMaker(self._codes, 1, self._columns)
        self._journal = Journal(self._db, self.id, self.epoch)
        self._asked: dict[str, _Asked] = {}
        self._seen: dict[str, tuple[float, tuple[int, int]]] = {}  # 종목 → 이보다 늦게 받고 이 자리보다 뒤인 체결만 넣는다
        self._fed: dict[str, int] = {}  # 종목 → 마지막으로 넣은 봉
        self._last_t = 0
        self._lamps: dict[str, list[Answer]] = {}
        self._told_late: set[tuple[str, int]] = set()

    # --- 바깥에서 부른다 ---

    def take_trade(self, trade: MarketTrade) -> None:
        self._inbox.put_nowait(partial(self._take_trade, trade))

    def take_order(self, order_id: int) -> None:
        self._inbox.put_nowait(partial(self._take_order, order_id))

    def match_account(self) -> None:
        """사용자가 전략이 산 주식을 팔았거나, 소식을 놓쳤을 수 있다."""
        self._inbox.put_nowait(self._match_account)

    def _on_bars(self) -> None:
        self._inbox.put_nowait(self._take_bars)

    async def run(self) -> None:
        """꺼질 때까지 돈다. 스스로 멈추면 까닭을 남긴다(FE-RUN-10)."""
        retried = -math.inf
        try:
            while True:
                try:
                    await self._run_vm()
                except VmStopped as error:
                    log.warning("vm of %s stopped: %s", self.id, error)
                    if time.monotonic() - retried < _RETRY_REST_SECONDS:
                        await self._end("전략을 계산하는 프로그램이 거듭 멈춰서 껐으니, 코드를 확인한 뒤 다시 켜 주세요.")
                        return
                    retried = time.monotonic()
        except VmRefused as error:
            await self._end(f"전략을 계산할 수 없어서 껐으니, 코드를 고친 뒤 다시 켜 주세요. {error}".strip())
        except (JournalBroken, CannotResume) as error:
            log.error("cannot resume %s: %s", self.id, error)
            await self._end("앞의 판단을 그대로 되살리지 못해서 껐으니, 보유와 주문을 확인한 뒤 다시 켜 주세요.")
        except db.UNAVAILABLE:
            raise
        except Exception:
            log.exception("strategy %s failed", self.id)
            await self._end("전략을 돌리다 문제가 생겨서 껐으니, 잠시 뒤에 다시 켜 주세요.")
        finally:
            self._tools.feed.leave(self._on_bars)

    async def _end(self, reason: str) -> None:
        await runs.finish(self._db, self.id, "error", reason)

    # --- 켜기와 되살리기 ---

    async def _run_vm(self) -> None:
        self._start_over()
        await self._tools.feed.follow(self._watched, self._on_bars)
        self._tools.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="live-", dir=self._tools.folder) as folder:
            async with self._tools.preparing:
                saved = await self._journal.read()
                # 켜기 전에 끝난 봉으로는 주문하지 않는다
                self._trade_from: int = int(clock.now()) + 1 if saved is None else saved[0]["trade_from"]
                self._vm = await VmStream.open(
                    self._tools.vm, Path(folder), self._row["request"]["source"], self._maker.header, trade_from=self._trade_from
                )
                try:
                    await (self._begin() if saved is None else self._resume(saved[1]))
                except BaseException:
                    await self._vm.close()
                    raise
            self._on_bars()  # 준비하는 동안 끝난 봉
            try:
                while True:
                    work = await self._inbox.get()
                    await work()
            finally:
                await self._vm.close()

    @property
    def focus(self) -> set[str]:
        """빠진 체결을 먼저 채워야 하는 종목. 사고파는 종목과 기준 종목이다."""
        leader = [self._leader] if self._leader else []
        return {*self._codes, *leader}

    @property
    def _watched(self) -> list[str]:
        """봉을 받을 종목. 기준 종목의 가격을 쓰면 그것도 받는다."""
        if self._leader is None or not self._maker.needs_leader_bars or self._leader in self._codes:
            return self._codes
        return [*self._codes, self._leader]

    async def _begin(self) -> None:
        """지표를 준비할 봉과, 이 전략이 계좌에 이미 가진 주식을 넣는다."""
        self._journal.start(trade_from=self._trade_from)
        lines = await self._make_lines({code: await self._read_warmup(code) for code in self._watched})
        async for _ in self._vm.ask_all(lines):
            pass
        for line in lines:
            self._journal.add(line)
            self._note_bar(line)
        await self._match_account()
        await self._journal.save()

    async def _read_warmup(self, code: str) -> Bars:
        """켜기 전의 봉. 오늘 것이 모자라면 앞 거래일의 것을 앞에 잇는다."""
        checked = self._row["checked"]
        today, start = self._tools.feed.today(code), clock.day_start(clock.today())
        count = checked["warmup_bars"] - len(today)
        if count <= 0:
            return today
        older = await _patiently(lambda: self._tools.market.bars_before(code, "1m", count, start + 1))
        if checked["warmup_from_day_start"] and older:
            older = await self._read_from_day_of(code, older[0].t)
        return np.concatenate([from_market(older), today])

    async def _read_from_day_of(self, code: str, t: int) -> list[Bar]:
        """t에 끝난 봉이 든 날의 첫 봉부터 어제까지."""
        first, start = clock.day_start(clock.to_kst(t - 1).date()), clock.day_start(clock.today())
        return await _patiently(lambda: self._tools.market.bars(code, "1m", first + 1, start))

    async def _resume(self, lines: list[str]) -> None:
        """적어 둔 줄을 다시 넣는다. 그때 낸 주문은 다시 내지 않고, 끝맺지 못한 것만 이어서 한다."""
        number = 0
        async for answer in self._vm.ask_all(lines):
            self._note_line(lines[number])
            self._learn(answer)
            number += 1
        placed = await self._check_same_orders()
        await self._match_account()
        for order_id, asked in list(self._asked.items()):
            if asked.is_over:
                continue
            if order_id not in placed:
                await self._place(asked.intent)
            elif asked.is_unwanted:
                await self._withdraw(order_id)
        for code in list(self.held):
            await self._take_recent_trades(code)

    async def _check_same_orders(self) -> set[str]:
        """되살린 VM이 하려던 주문이 저장된 주문과 같은지 보고, 이미 낸 주문의 번호를 돌려준다."""
        async with self._db.begin() as conn:
            rows = await db.many(
                conn,
                "SELECT vm_order_id, code, side, (SELECT max(t) FROM order_fills WHERE order_id = orders.id) AS last_fill_t"
                " FROM orders WHERE live_id = %s AND live_epoch = %s",
                (self.id, self.epoch),
            )
        for row in rows:
            asked = self._asked.get(row["vm_order_id"])
            if asked is None:
                if not _is_made_up(row["vm_order_id"]):
                    raise CannotResume(f"order {row['vm_order_id']} did not come back")
            elif (asked.intent["code"], asked.intent["side"]) != (row["code"], row["side"]):
                raise CannotResume(f"order {row['vm_order_id']} came back different")
            if row["last_fill_t"] is not None:
                self._forget_trades_before(row["code"], row["last_fill_t"], (0, 0))
        return {row["vm_order_id"] for row in rows}

    def _note_line(self, line: str) -> None:
        """다시 넣은 줄로, 꺼지기 전에 어디까지 했는지 되살린다."""
        if not line.startswith("{"):
            self._note_bar(line)
            return
        message = json.loads(line)
        match message["type"]:
            case "tick":
                self._forget_trades_before(message["code"], 0, (day_of(message["t"]), message["cum_volume"]))
            case "position":
                self._hold(message["code"], message["shares"])
            case "order":
                self._note_told(self._asked[message["order_id"]], message)

    # --- 봉 ---

    async def _take_bars(self) -> None:
        if 0 < self._last_t < clock.day_start(clock.today()):
            # 며칠 꺼져 있었을 수 있다. 그사이의 봉을 빼면 지표가 떨어진 두 날을 이어진 것으로 센다
            await self._feed_bars({code: from_market(await self._read_from_day_of(code, self._last_t)) for code in self._watched})
        await self._feed_bars(self._ready_bars())

    def _ready_bars(self) -> dict[str, Bars]:
        """지금 판단해도 되는 봉. 기준 종목의 봉을 기다리는 동안은 다른 종목의 그 봉도 미룬다. 앞 봉의 값으로 판단하게 되기 때문이다."""
        feed = self._tools.feed
        until = feed.held_from(self._leader) if self._leader and self._maker.needs_leader_bars else math.inf
        return {code: bars[bars["t"] < until] for code, bars in ((code, feed.today(code)) for code in self._watched)}

    async def _feed_bars(self, bars: Mapping[str, Bars]) -> None:
        lines = await self._make_lines(bars)
        for line in lines:
            answer = await self._vm.ask(line)
            self._journal.add(line)
            t, code = self._note_bar(line)
            if t >= self._trade_from:
                self._lamps[code] = [{"code": code} | {key: item[key] for key in _CONDITION_KEYS} for item in answer["conditions"]]
            await self._act(answer)
        if lines:
            await self._save_progress()

    async def _make_lines(self, bars: Mapping[str, Bars]) -> list[str]:
        """아직 넣지 않은 봉의 줄. 같은 분의 봉이 종목마다 따로 와도 넣고, 이미 넣은 분보다 앞선 것은 넣지 않는다."""
        mine = {code: bars[code] for code in self._codes}
        after = {code: max(self._fed.get(code, 0), self._last_t - 1) for code in self._codes}
        new = [t for code, rows in mine.items() for t in rows["t"][rows["t"] > after[code]].tolist()]
        if not new:
            return []
        if self._leader is not None and self._maker.needs_leader_bars:
            self._maker.add_leader(bars[self._leader])
        if self._leader is not None and self._maker.needs_relations:
            self._maker.set_relations(await self._tools.relations.between(self._leader, min(new), max(new)))
        return self._maker.lines(mine, after)

    def _note_bar(self, line: str) -> tuple[int, str]:
        t, code = self._maker.read(line)
        self._fed[code] = self._last_t = t
        return t, code

    async def _save_progress(self) -> None:
        """마지막으로 판단한 봉과 그때의 조건을 남긴다(FE-RUN-07, 08)."""
        await self._journal.save()
        if self._last_t < self._trade_from:
            return
        self._tools.delays.append(clock.now() - self._last_t)
        self._silent_since = None
        lamps = [lamp for code in self._codes for lamp in self._lamps.get(code, ())]
        async with self._db.begin() as conn:
            await conn.execute(
                "UPDATE live_runs SET judged_t = %s, conditions = %s, no_data_since = NULL WHERE id = %s AND epoch = %s AND state = 'on'",
                (self._last_t, db.json_value(lamps), self.id, self.epoch),
            )
            await events.publish(conn, "live", user=self._row["user_id"], id=self.id)

    # --- 보유 종목의 체결 ---

    async def _take_trade(self, trade: MarketTrade) -> None:
        """체결가 손절을 판단하게 한다. 이 전략이 산 뒤에 난 체결만 넣는다(Alchemy 명세 8.2)."""
        after, place = self._seen.get(trade.code, (0.0, (0, 0)))
        here = (day_of(trade.t), trade.cum_volume)
        if trade.code not in self.held or trade.received <= after or here <= place:
            return
        self._seen[trade.code] = (after, here)
        line = json.dumps({"type": "tick", "code": trade.code, "price": trade.price, "cum_volume": trade.cum_volume, "t": trade.t})
        answer = await self._vm.ask(line)
        if answer["intents"] or answer["cancels"]:
            self._journal.add(line)
            await self._act(answer)
        else:
            self._journal.add_quiet_trade(trade.code, line)

    async def _take_recent_trades(self, code: str) -> None:
        """보유가 생긴 것을 알기 전에 지나간 체결도 본다."""
        for trade in self._tools.recent.of(code):
            await self._take_trade(trade)

    def _forget_trades_before(self, code: str, received: float, place: tuple[int, int]) -> None:
        before = self._seen.get(code, (0.0, (0, 0)))
        self._seen[code] = (max(before[0], received), max(before[1], place))

    # --- 주문 ---

    def _learn(self, answer: Answer) -> None:
        """VM이 하려는 주문을 적어 둔다."""
        for intent in answer["intents"]:
            self._asked[intent["order_id"]] = _Asked(intent)
        for cancel in answer["cancels"]:
            self._asked[cancel["order_id"]].is_unwanted = True

    async def _act(self, answer: Answer) -> None:
        """VM이 하려는 일을 계좌에 한다. 그 결과를 VM에 알리면 이어서 할 일이 또 나올 수 있다."""
        self._learn(answer)
        unplaced = [item for item in answer["unfilled"] if item["reason"] == "first_bar" or item.get("near_prices")]
        if not (answer["intents"] or answer["cancels"] or unplaced):
            return
        await self._journal.save()
        for item in unplaced:
            await self._record_unplaced(item)
        for cancel in answer["cancels"]:
            await self._withdraw(cancel["order_id"])
        for intent in answer["intents"]:
            await self._place(intent)

    async def _place(self, intent: Answer) -> None:
        is_late = clock.now() - intent["ordered_at"] > config.LATE_BAR_SECONDS
        if intent["side"] == "buy" and is_late:
            await self._refuse_late(intent)
            return
        order = await orders.submit_for_strategy(self._db, self._tools.market, self._row["user_id"], self._row["account_id"], self._draft(intent))
        if order is not None:  # None이면 그사이 전략이 꺼졌다. 곧 이 일도 멈춘다
            await self._report(order)

    async def _refuse_late(self, intent: Answer) -> None:
        """늦은 판단으로 지금 가격에 사지 않는다. 파는 주문은 늦어도 낸다(Alchemy 명세 12.3)."""
        key = (intent["code"], day_of(clock.now()))
        if key in self._told_late:  # 오래 꺼져 있었으면 봉마다 나온다. 하루에 하나만 남긴다
            await self._tell_closed(self._asked[intent["order_id"]], "stale_data")
            return
        self._told_late.add(key)
        reason = f"{clock_text(intent['ordered_at'])}에 끝난 봉의 판단이 늦게 나와서, 그사이 달라진 가격으로 사지 않았어요."
        await self._report(await self._reject(intent, Refused(409, "stale_data", reason)))

    async def _record_unplaced(self, item: Answer) -> None:
        """VM이 스스로 내지 않기로 한 주문도 까닭과 함께 남긴다(FE-RUN-13). VM은 이런 주문의 번호를 알려 주지 않는다."""
        ordered_at = int(datetime.fromisoformat(item["ordered_at"]).timestamp())
        intent = item | {
            "order_id": _make_up_id(item["code"], ordered_at), "ordered_at": ordered_at, "expires_t": None, "reason": item["order_reason"],
        }
        if item["reason"] == "first_bar":
            refused = Refused(409, "first_bar", "장의 첫 봉이라서, 쉬는 동안 벌어진 가격에 사지 않으려고 주문하지 않았어요.")
        else:
            near = "이나 ".join(won(price) for price in item["near_prices"] if price is not None)
            refused = Refused(
                422, "invalid_price", f"{item['limit_price']:,}원은 호가 단위에 맞지 않아서 주문하지 않았으니, 가까운 {near}이 되게 코드를 고쳐 주세요."
            )
        await self._reject(intent, refused)

    async def _reject(self, intent: Answer, refused: Refused) -> db.Row:
        return await orders.reject_for_strategy(self._db, self._row["user_id"], self._row["account_id"], self._draft(intent), refused)

    async def _withdraw(self, vm_order_id: str) -> None:
        async with self._db.begin() as conn:
            order_id = await db.value(
                conn, "SELECT id FROM orders WHERE live_id = %s AND live_epoch = %s AND vm_order_id = %s", (self.id, self.epoch, vm_order_id)
            )
        if order_id is not None:  # 그사이 전략이 꺼져서 내지 않은 주문이면 없다
            await self._report(await orders.cancel_for_stop_loss(self._db, order_id))

    def _draft(self, intent: Answer) -> Draft:
        fee_pct, tax_pct = runs.rates(self._row["request"])
        price = intent["limit_price"]
        return Draft(
            code=intent["code"],
            side=intent["side"],
            order_type=intent["order_type"],
            shares=intent["shares"],
            limit_price=None if price is None else int(price),
            fee_pct=fee_pct,
            tax_pct=tax_pct,
            live=LiveTag(
                live_id=self.id,
                epoch=self.epoch,
                vm_order_id=intent["order_id"],
                strategy_id=self.strategy_id,
                strategy_name=self._row["name"],
                reason=intent["reason"],
                judged_t=intent["ordered_at"],
                signal_price=intent["signal_price"],
                conditions=intent["conditions"],
                had_gap=any(self._tools.feed.has_gap(code, intent["ordered_at"]) for code in {intent["code"], self._leader or intent["code"]}),
                expires_t=intent["expires_t"],
            ),
        )

    # --- 주문의 결과를 VM에 알리기 ---

    async def _take_order(self, order_id: int) -> None:
        async with self._db.begin() as conn:
            row = await db.one(conn, "SELECT * FROM orders WHERE id = %s AND live_id = %s AND live_epoch = %s", (order_id, self.id, self.epoch))
        if row is not None:
            await self._report(row)

    async def _report(self, order: db.Row) -> None:
        """주문에 새로 생긴 체결과 끝남을 알린다. 이미 알린 것은 다시 알리지 않는다."""
        asked = self._asked.get(order["vm_order_id"])
        if asked is None or asked.is_over:
            return
        async with self._db.begin() as conn:
            fills = (await fills_of(conn, [order["id"]]))[order["id"]]
        for fill in fills[asked.told_fills :]:
            self._forget_trades_before(order["code"], fill["t"], (day_of(fill["t"]), fill["cum_volume"] or 0))
            message = {name: fill[name] for name in ("shares", "price", "fee", "tax")} | {"t": int(fill["t"])}
            await self._tell_order(asked, {"status": "filled"} | message)
        if order["status"] not in OPEN_STATUSES and not asked.is_over:
            await self._tell_closed(asked, order["unfilled"] or "not_enough")
        if order["side"] == "buy" and fills:
            await self._take_recent_trades(order["code"])

    async def _tell_closed(self, asked: _Asked, reason: str) -> None:
        await self._tell_order(asked, {"status": "closed", "reason": reason, "t": int(clock.now())})

    async def _tell_order(self, asked: _Asked, news: Answer) -> None:
        message = {"type": "order", "order_id": asked.intent["order_id"]} | news
        self._note_told(asked, message)
        await self._tell(message)

    def _note_told(self, asked: _Asked, message: Answer) -> None:
        if message["status"] == "closed":
            asked.is_closed = True
            return
        code, shares = asked.intent["code"], message["shares"]
        asked.told_fills += 1
        asked.told_shares += shares
        self._hold(code, self.held.get(code, 0) + (shares if asked.intent["side"] == "buy" else -shares))

    async def _tell(self, message: Answer) -> None:
        line = json.dumps(message)
        answer = await self._vm.ask(line)
        self._journal.add(line)
        await self._act(answer)

    def _hold(self, code: str, shares: int) -> None:
        if shares > 0:
            self.held[code] = shares
        else:
            self.held.pop(code, None)

    async def _match_account(self) -> None:
        """계좌에 남은 전략의 몫과 VM이 아는 보유를 맞춘다. 사용자가 전략이 산 주식을 팔면 달라진다(Alchemy 명세 12.3)."""
        while True:
            lots, news = await self._read_account()
            if not news:
                break
            for order in news:
                await self._report(order)
        for code in self._codes:
            lot, before = lots.get(code), self.held.get(code, 0)
            shares = lot.shares if lot else 0
            if shares == before:
                continue
            self._hold(code, shares)
            await self._tell({"type": "position", "code": code, "shares": shares, "avg_entry_price": lot.average if lot else 0})
            if shares < before:
                await self._journal.save()  # 알린 뒤에 꺼져도 다시 켜서 또 알리지 않는다
                await self._alert_fewer_shares(code, before, shares)

    async def _read_account(self) -> tuple[dict[str, accounts.Lot], list[db.Row]]:
        """전략의 몫과, 아직 VM에 알리지 않은 일이 있는 주문. 계좌를 잠그고 읽어 둘이 같은 때의 것이다."""
        account_id = self._row["account_id"]
        async with self._db.begin() as conn:
            await accounts.lock(conn, account_id)
            held = await db.many(
                conn, "SELECT * FROM strategy_holdings WHERE account_id = %s AND strategy_id = %s", (account_id, self.strategy_id)
            )
            waiting = [order_id for order_id, asked in self._asked.items() if not asked.is_over]
            rows = await db.many(
                conn,
                "SELECT *, (SELECT count(*) FROM order_fills WHERE order_id = orders.id) AS fill_count FROM orders"
                " WHERE live_id = %s AND live_epoch = %s AND vm_order_id = ANY(%s) ORDER BY id",
                (self.id, self.epoch, waiting),
            )
        news = [
            row for row in rows
            if row["fill_count"] > self._asked[row["vm_order_id"]].told_fills or row["status"] not in OPEN_STATUSES
        ]  # fmt: skip
        return {row["code"]: accounts.lot_of(row) for row in held}, news

    async def _alert_fewer_shares(self, code: str, before: int, shares: int) -> None:
        name = self._row["names"].get(code, code)
        left = f"남은 {shares:,}주만 전략이 팔아요." if shares else "이제 전략이 가진 것은 없어요."
        async with self._db.begin() as conn:
            await alerts.add(
                conn, self._row["user_id"], "strategy", f"{self._row['name']} 전략의 보유가 줄었어요",
                f"전략이 산 {name} {before:,}주 가운데 {before - shares:,}주를 직접 팔아서, {left}", link="/my",
            )

    # --- 시세가 오는지 ---

    async def check_silence(self) -> None:
        """새 봉이 오래 오지 않으면 언제부터인지 남기고 한 번 알린다(FE-RUN-09)."""
        since = self._find_silence()
        if (since is None) == (self._silent_since is None):
            return
        self._silent_since = since
        async with self._db.begin() as conn:
            row = await db.one(
                conn,
                "UPDATE live_runs SET no_data_since = %s WHERE id = %s AND epoch = %s AND state = 'on' RETURNING *",
                (since, self.id, self.epoch),
            )
            if row is None:
                return
            await events.publish(conn, "live", user=row["user_id"], id=self.id)
            if since is not None:
                await alerts.add(
                    conn, row["user_id"], "strategy", f"{row['name']} 전략에 시세가 오지 않아요",
                    f"{clock_text(since)}부터 새 봉이 오지 않아서 판단하지 못하고 있어요. 다시 오면 이어서 판단해요.",
                    link=f"/strategies/{row['strategy_id']}", once=f"silent:{self.id}:{int(since)}",
                )

    def _find_silence(self) -> float | None:
        """시세가 끊긴 때. 끊기지 않았으면 None."""
        now, limit = clock.now(), config.NO_DATA_SECONDS
        if market_calendar.session_at(now) == "closed":
            return None
        begin, end = (clock.at(clock.today(), *time_of_day) for time_of_day in _REGULAR)
        last_bar = max(self._last_t, self._started, begin)
        if min(now, end) - last_bar > limit:
            return last_bar
        heard = max(self._tools.feed.heard_at(self._codes), self._started)
        return heard if now - heard > limit else None


def _make_up_id(code: str, ordered_at: int) -> str:
    """VM이 번호를 알려 주지 않는 주문의 번호. 같은 봉의 것이면 다시 만들어도 같다."""
    return f"{code}@{ordered_at}"


def _is_made_up(vm_order_id: str) -> bool:
    return "@" in vm_order_id


async def _patiently[T](ask: Callable[[], Awaitable[T]]) -> T:
    """시세 서버가 다시 답할 때까지 기다린다. 그동안 시세가 오지 않는다는 알림은 check_silence가 한다."""
    while True:
        try:
            return await ask()
        except MarketUnavailable:
            await asyncio.sleep(_MARKET_RETRY_SECONDS)
