"""기다리는 모의 주문을 시장 체결로 채운다(FE-ACCT-08). 직접 낸 주문과 매매 전략의 주문을 가르지 않는다.

주문의 상태는 늘 DB의 것이 맞다. 여기 있는 것은 체결마다 DB에 묻지 않으려고 적어 둔 사본이다.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque

from app import db, orders
from app.accounts import OPEN_STATUSES
from app.clients.market import MarketClient
from app.live.market_queue import RecentTrades
from app.matching import MarketTrade

log = logging.getLogger(__name__)


class PaperFills:
    def __init__(self, database: db.Database, market: MarketClient, recent: RecentTrades, group: asyncio.TaskGroup) -> None:
        self._db = database
        self._market = market
        self._recent = recent
        self._group = group
        self._orders: dict[str, dict[int, db.Row]] = {}  # 종목 → 주문 번호 → 주문. 먼저 낸 것이 앞이다
        self._work: dict[int, deque[tuple[int, MarketTrade]]] = {}  # 계좌 → 차례로 할 일
        self._firing: set[int] = set()  # 조건에 닿아 내는 중인 주문

    async def load(self) -> None:
        """기다리는 주문을 모두 다시 읽는다."""
        async with self._db.begin() as conn:
            rows = await db.many(conn, "SELECT * FROM orders WHERE status IN ('armed', 'waiting', 'partial') ORDER BY id")
        before, self._orders = self._orders, {}
        for row in rows:
            self._put(row, before.get(row["code"], {}).get(row["id"]))

    async def refresh(self, order_id: int, code: str) -> None:
        """바뀐 주문 하나를 다시 읽는다."""
        async with self._db.begin() as conn:
            row = await db.one(conn, "SELECT * FROM orders WHERE id = %s", (order_id,))
        known = self._orders.get(code, {})
        if row is not None and row["status"] in OPEN_STATUSES:
            self._put(row, known.get(order_id))
        elif known.pop(order_id, None) is not None and not known:
            del self._orders[code]

    def take(self, trade: MarketTrade) -> None:
        for order in self._orders.get(trade.code, {}).values():
            self._try(order, trade)

    def _put(self, row: db.Row, before: db.Row | None) -> None:
        self._orders.setdefault(row["code"], {})[row["id"]] = row
        if before is None or before["waiting_since"] != row["waiting_since"]:
            for trade in self._recent.of(row["code"]):  # 주문을 낸 뒤 그 소식이 오기까지 난 체결
                self._try(row, trade)

    def _try(self, order: db.Row, trade: MarketTrade) -> None:
        if order["id"] in self._firing or not orders.is_moved_by(order, trade):
            return
        if order["status"] == "armed":
            self._firing.add(order["id"])
        account_id = order["account_id"]
        if account_id in self._work:
            self._work[account_id].append((order["id"], trade))
        else:
            self._work[account_id] = deque([(order["id"], trade)])
            self._group.create_task(self._move_orders(account_id))

    async def _move_orders(self, account_id: int) -> None:
        """한 계좌의 주문을 차례로 고친다. 계좌마다 따로 돌아서, 한 사람의 것이 늦거나 잘못돼도 다른 사람은 그대로다."""
        work = self._work[account_id]
        while work:
            order_id, trade = work.popleft()
            try:
                await self._move(order_id, trade)
            except db.UNAVAILABLE:
                raise
            except Exception:
                log.exception("cannot move order %s", order_id)
        del self._work[account_id]

    async def _move(self, order_id: int, trade: MarketTrade) -> None:
        if order_id in self._firing:
            try:
                await orders.fire_trigger(self._db, self._market, order_id, trade)
            finally:
                self._firing.discard(order_id)
        elif await orders.fill_from_trade(self._db, order_id, trade) == 0:
            return
        await self.refresh(order_id, trade.code)
