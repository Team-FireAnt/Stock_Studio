"""손으로 낸 주문, 조건주문, 정정, 취소를 아무렇게나 섞어 놓고, 엔진과 따로 만든 단순한 계산기가 끝까지 같은 말을 하는지 본다.

계산기는 docs/engine.md 의 규칙만 보고 썼다. 엔진의 코드를 쓰지 않고, 시세도 만들 때의 목록에서 바로 읽는다.
"""
from __future__ import annotations

import math
import random
import sqlite3
from collections import Counter
from dataclasses import dataclass, field

import pytest
from test_core import Disk
from test_engine_runs import SAMSUNG, World
from test_engine_tape import HANMI, HYNIX, HandMade, at

from app.engine.broker import Trigger
from app.engine.paper import Mismatched, Refused
from app.saved import Saved

US = 1_000_000
START, END = "10:00:00", "10:12:00"
BASE = {HANMI: 80_000, HYNIX: 200_000}
BAND = {HANMI: (56_000, 104_000), HYNIX: (140_000, 260_000)}  # 전일 종가의 ±30%
TIGHT = {"daily_buy_limit": 25_000_000, "daily_loss_limit": 900_000_000, "max_order_amount": 2_000_000,
         "max_weight_pct": 60.0, "repeat_window_min": 10}
LOOSE = TIGHT | {"daily_buy_limit": 900_000_000, "max_order_amount": 900_000_000, "max_weight_pct": 100.0}  # 현금만 막는다


def tick(price: int) -> int:
    return 100 if price < 200_000 else 500


def down(price: float) -> int:
    return int(price // tick(price)) * tick(price)


def up(price: float) -> int:
    return -int(-price // tick(price)) * tick(price)


class Prices:
    """아무렇게나 움직이는 시세와, 그것을 만든 목록."""

    def __init__(self, dice: random.Random):
        self.market = HandMade(BASE | {SAMSUNG: 70_000})
        self.trades: dict[str, list[tuple[int, int, int]]] = {s: [] for s in BASE}  # (도착, 가격, 수량)
        self.books: dict[str, list[tuple[int, list, list]]] = {s: [] for s in BASE}
        for second in range(0, 13 * 60, 2):
            self.market.trade(SAMSUNG, f"10:{second // 60:02}:{second % 60:02}", 70_000)
        for symbol, price in BASE.items():
            clock = 0.5
            quiet = dice.uniform(100, 500)  # 이때부터 1분 반 동안 호가가 오지 않는다
            while clock < 12 * 60:
                for _ in range(dice.choice([1, 1, 1, 2, 3])):  # 같은 순간에 여러 건이 도착하기도 한다
                    price = down(price + dice.choice([-3, -2, -1, -1, 0, 1, 1, 2, 3]) * tick(price))
                    volume = dice.randint(1, 3)
                    self.market.trade(symbol, f"10:{int(clock) // 60:02}:{clock % 60:06.3f}", price, volume)
                    self.trades[symbol].append((round((at(START) + clock + 0.05) * US), price, volume))
                if not quiet < clock < quiet + 90:
                    asks = [(price + (i + 1) * tick(price), dice.randint(1, 3)) for i in range(5)]
                    bids = [(price - i * tick(price - 1), dice.randint(1, 3)) for i in range(5)]
                    self.market.book(symbol, f"10:{int(clock) // 60:02}:{clock % 60:06.3f}", asks, bids)
                    self.books[symbol].append((round((at(START) + clock) * US), asks, bids))
                clock = round(clock + dice.uniform(0.4, 5), 3)

    def last(self, symbol: str, t: int) -> int:
        return next((p for recv, p, _ in reversed(self.trades[symbol]) if recv <= t), BASE[symbol])

    def book(self, symbol: str, t: int) -> tuple[list, list] | None:
        """1분 안에 온 마지막 (매도 호가, 매수 호가)."""
        recent = (b for b in reversed(self.books[symbol]) if t - 60 * US <= b[0] <= t)
        return next(((asks, bids) for _, asks, bids in recent), None)


@dataclass
class Mine:
    """계산기가 아는 주문 하나."""

    symbol: str
    side: str
    quantity: int
    limit: int
    market: bool
    line: tuple[int, str] | None = None  # 조건
    since: int = 0  # 이 뒤에 도착한 체결부터 본다
    fresh: bool = False  # 조건을 정한 순간(since)의 가격부터 견준다
    met: int | None = None
    state: str = "open"
    arrives: int | None = None  # 시장에 닿을 시각. 닿았으면 None
    deadline: int | None = None
    fills: list[tuple[int, int, int]] = field(default_factory=list)

    @property
    def filled(self) -> int:
        return sum(n for _, _, n in self.fills)

    @property
    def amount(self) -> int:
        return sum(p * n for _, p, n in self.fills)

    @property
    def left(self) -> int:
        return self.quantity - self.filled

    @property
    def armed(self) -> bool:
        return self.line is not None and self.met is None

    def bad(self, price: int) -> bool:
        """이 가격이 내 한도보다 나쁜지."""
        return price > self.limit if self.side == "buy" else price < self.limit

    def better(self, price: int) -> bool:
        return price < self.limit if self.side == "buy" else price > self.limit


class Calculator:
    def __init__(self, prices: Prices, law: dict[str, float]):
        self.law = law
        self.prices = prices
        self.orders: dict[int, Mine] = {}
        self.clock = 0
        self.spent_before = 0  # 계좌를 새로 시작하기 전에 오늘 산 금액
        self.alive: set[int] = set()  # 지금 계좌의 주문

    # ---- 계좌: 체결 목록에서 처음부터 다시 셈한다 ----

    def cash(self) -> int:
        total = 10_000_000
        for o in self._mine():
            fee, tax = o.amount * 15 // 100_000, o.amount * 2 // 1_000
            total += -o.amount - fee if o.side == "buy" else o.amount - fee - tax
        return total

    def shares(self, symbol: str) -> int:
        return sum(o.filled if o.side == "buy" else -o.filled for o in self._mine() if o.symbol == symbol)

    def reserved(self, but: Mine | None = None) -> int:
        return sum(o.limit * o.left + (o.amount + o.limit * o.left) * 15 // 100_000 - o.amount * 15 // 100_000
                   for o in self._out("buy") if o is not but)

    def _mine(self) -> list[Mine]:
        return [o for n, o in self.orders.items() if n in self.alive]

    def _out(self, side: str) -> list[Mine]:
        """시장에 나가 있는 주문."""
        return [o for o in self._mine() if o.state == "open" and not o.armed and o.side == side]

    # ---- 문 ----

    def refuses(self, o: Mine, instead_of: Mine | None = None) -> bool:
        low, high = BAND[o.symbol]
        if not low <= o.limit <= high or o.armed and not low <= o.line[0] <= high:
            return True
        if o.side == "sell":
            offered = sum(x.left for x in self._out("sell") if x.symbol == o.symbol and x is not instead_of)
            return o.left > self.shares(o.symbol) - offered
        buying = [x for x in self._out("buy") if x is not instead_of]
        cost = o.limit * o.left
        fee = (o.amount + cost) * 15 // 100_000 - o.amount * 15 // 100_000
        bought = self.spent_before + sum(x.amount for x in self._mine() if x.side == "buy")
        worth = {s: self.prices.last(s, self.clock) * self.shares(s) for s in BASE}
        equity = self.cash() + sum(w - w * 15 // 100_000 - w * 2 // 1_000 for w in worth.values())
        same = worth[o.symbol] + sum(x.limit * x.left for x in buying if x.symbol == o.symbol)
        return (o.amount + cost > self.law["max_order_amount"]
                or bought + sum(x.limit * x.left for x in buying) + cost > self.law["daily_buy_limit"]
                or (same + cost) * 100 > self.law["max_weight_pct"] * equity
                or cost + fee > self.cash() - self.reserved(instead_of))

    def aim(self, o: Mine, limit: int | None, price: int) -> None:
        """지금 보내는 주문의 가격과 때를 정한다."""
        o.market = limit is None
        base = o.line[0] if o.armed else price
        low, high = BAND[o.symbol]
        o.limit = limit or (min(down(base * 101 / 100), high) if o.side == "buy" else max(up(base * 99 / 100), low))
        o.arrives, o.deadline = None if o.armed else self.clock + 300_000, None

    def watch(self, o: Mine, asked: float) -> None:
        """조건은 사용자가 정한 순간부터 본다. 시계는 그보다 늦게 간다."""
        o.since, o.fresh = max(self.clock, int(asked * US)), True

    def _touch(self, o: Mine) -> tuple[int, int] | None:
        """조건이 맞는 첫 (시각, 가격)."""
        seen = [(o.since, self.prices.last(o.symbol, o.since))] if o.fresh else []
        seen += [(r, p) for r, p, _ in self.prices.trades[o.symbol] if r > o.since]
        return next((x for x in seen if self._meets(o, x[1])), None)

    @staticmethod
    def _meets(o: Mine, price: int) -> bool:
        return price >= o.line[0] if o.line[1] == "above" else price <= o.line[0]

    # ---- 시간 ----

    def go(self, until: int) -> None:
        if until - self.clock > 10 * US:  # 서버가 멈춰 있었다
            for o in self._mine():
                if o.armed and o.since < until:
                    o.since, o.fresh = until, False
        while (t := self._next(until)) is not None:
            self.clock = max(self.clock, t)
            self._instant(self.clock)
        self.clock = until

    def _events(self, o: Mine) -> list[int]:
        """이 주문에 다음으로 일이 생길 수 있는 때."""
        if o.state != "open":
            return []
        if o.armed:
            return [touch[0]] if (touch := self._touch(o)) else []
        if o.arrives is not None:
            return [o.arrives]
        passing = [r for r, p, _ in self.prices.trades[o.symbol] if r > o.since and o.better(p)][:1]
        return passing + ([o.deadline] if o.deadline is not None else [])

    def _next(self, until: int) -> int | None:
        return min((t for o in self._mine() for t in self._events(o) if t <= until), default=None)

    def _instant(self, t: int) -> None:
        """같은 순간에는 파는 주문, 조건, 사는 주문 순서다. 저마다 먼저 낸 것부터다."""
        def due(o: Mine) -> bool:
            return any(e <= t for e in self._events(o))

        for wanted in ("sell", "armed", "buy"):
            for number in sorted(self.alive):
                o = self.orders[number]
                if o.state == "open" and ("armed" if o.armed else o.side) == wanted and due(o):
                    self._trigger(o, t) if o.armed else self._market(o, t)

    def _trigger(self, o: Mine, t: int) -> None:
        _, price = self._touch(o)
        o.met = t
        self.aim(o, None if o.market else o.limit, price)
        if self.refuses(o, o):  # 이제 막 나가는 자신은 세지 않는다
            o.state = "rejected"

    def _market(self, o: Mine, t: int) -> None:
        if o.arrives is not None:
            offers = self._offers(o, t)
            o.arrives, o.since, o.deadline = None, t, t + 30 * US if o.market else None
            for price, volume in offers:
                if o.bad(price):
                    break
                self._fill(o, t, price, volume)
        else:
            volume = sum(n for r, p, n in self.prices.trades[o.symbol] if r == t and r > o.since and o.better(p))
            o.since = t
            self._fill(o, t, o.limit, volume)
            if o.deadline is not None and o.deadline <= t and o.state == "open":
                o.deadline = None
                if o.side == "buy":
                    o.state = "partial" if o.filled else "cancelled"

    def _offers(self, o: Mine, t: int) -> list[tuple[int, int]]:
        if book := self.prices.book(o.symbol, t):
            return book[0 if o.side == "buy" else 1]
        last = self.prices.last(o.symbol, t)
        volume = sum(n for r, _, n in self.prices.trades[o.symbol] if t - 60 * US < r <= t)
        worse = last + tick(last) if o.side == "buy" else last - tick(last - 1)
        return [(worse, volume)] if volume else []

    def _fill(self, o: Mine, t: int, price: int, volume: int) -> None:
        if quantity := min(volume, o.left):
            o.fills.append((t, price, quantity))
        if not o.left:
            o.state = "filled"
        if quantity and o.side == "sell" and not self.shares(o.symbol):
            for other in self._mine():
                if other.state == "open" and other.side == "sell" and other.symbol == o.symbol:
                    other.state = "partial" if other.filled else "cancelled"

    def withdraw(self, orders: list[Mine]) -> None:
        for o in orders:
            o.state = "partial" if o.filled else "cancelled"

    def unfinished(self) -> list[int]:
        return [n for n in sorted(self.alive) if self.orders[n].state == "open"]


def agree(world: World, sums: Calculator) -> None:
    """저장된 주문, 계좌, 묶어 둔 돈이 모두 계산기와 같다."""
    session = world.paper.session
    account = world.paper.account()
    assert account["cash"] == sums.cash() >= 0
    assert {p["symbol"]: p["quantity"] for p in account["positions"]} == {s: n for s in BASE if (n := sums.shares(s))}
    assert session.broker.reserved() == sums.reserved() <= sums.cash()
    shown = {o["id"]: o for o in world.paper.orders(500)}
    assert shown.keys() == sums.alive
    for number, o in shown.items():
        mine = sums.orders[number]
        limit = None if mine.market else mine.limit
        assert (o["status"], o["quantity"], o["filled"]) == (mine.state, mine.quantity, mine.filled), number
        assert o["limit_price"] == limit
        assert [(f["t"], f["price"], f["quantity"]) for f in o["fills"]] == [(t // US, p, n) for t, p, n in mine.fills]
        assert o["fee"] == mine.amount * 15 // 100_000
        met = None if mine.met is None else mine.met // US
        assert o["trigger"] == (mine.line and {"price": mine.line[0], "when": mine.line[1], "t": met})


def some_price(dice: random.Random, sums: Calculator, symbol: str) -> int:
    price = sums.prices.last(symbol, sums.clock)
    steps = dice.choice([-60, -8, -5, -3, -2, -1, 0, 1, 2, 3, 5, 8, 60]) * dice.choice([1, 1, 1, 5])
    return down(price + steps * tick(price))


@pytest.mark.parametrize("seed", range(12))
def test_any_mix_of_orders_changes_and_cancels_agrees_with_a_separate_calculator(seed):
    dice = random.Random(seed)
    prices = Prices(dice)
    saved = Saved(":memory:")
    law, most = (TIGHT, 2_100_000) if seed % 2 else (LOOSE, 9_000_000)
    saved.put("constitution", {"now": law, "next": {}, "from": None})
    world = World(prices.market, "10:00:20", saved=saved)
    disk, sums, tally = Disk(saved), Calculator(prices, law), Counter()
    sums.clock, asked = world.paper.session.clock, None

    def line() -> tuple[int, str]:
        """대개는 아직 맞지 않은 조건이다."""
        price = some_price(dice, sums, symbol)
        ahead = "above" if price > prices.last(symbol, sums.clock) else "below"
        return price, ahead if dice.random() < 0.8 else dice.choice(["above", "below"])

    while world.now < at(END) + 2:
        world.now += dice.choice([0, 0.5, 0.5, 1, 3, 8]) if dice.random() < 0.97 else dice.uniform(12, 40)
        disk.room = 0 if dice.random() < 0.08 else math.inf
        what = dice.choice(["tick"] * 3 + ["order"] * 4 + ["change"] * 3 + ["cancel", "again"])
        waiting = sums.unfinished()
        try:
            if what == "order":
                symbol, side = dice.choice([HANMI, HANMI, HYNIX]), dice.choice(["buy", "sell"])
                quantity = dice.randint(1, most // BASE[symbol]) if dice.random() < 0.6 else dice.randint(1, 5)
                if side == "sell" and sums.shares(symbol) and dice.random() < 0.6:  # 같은 주식에 여러 조건을 건다
                    quantity = sums.shares(symbol)
                limit = dice.choice([None, some_price(dice, sums, symbol)])
                trigger = dice.choice([None, line(), line()])
                if asked and asked[4] and dice.random() < 0.5:  # 한 번 더 낸다. 조건이 맞을 때 하나만 될 수도 있다
                    symbol, side, quantity, limit, trigger = asked
                asked = symbol, side, quantity, limit, trigger
                made = world.paper.order(side, symbol, quantity, limit, trigger and Trigger(*trigger))
                sums.go(world.paper.session.clock)
                mine = Mine(symbol, side, quantity, 0, limit is None, trigger)
                sums.aim(mine, limit, prices.last(symbol, sums.clock))
                if trigger:
                    sums.watch(mine, world.now)
                refused = sums.refuses(mine)
                mine.state = "rejected" if refused else "open"
                tally["refused"] += refused
                sums.orders[made["id"]] = mine
                sums.alive.add(made["id"])
            elif what == "change" and waiting:
                partly = [n for n in waiting if sums.orders[n].filled]
                number = dice.choice(partly if partly and dice.random() < 0.6 else waiting)
                old = sums.orders[number]
                symbol = old.symbol
                quantity = dice.choice([old.quantity, max(1, old.quantity - 1), old.quantity + 1, old.filled + 1,
                                        max(1, old.filled), dice.randint(1, most // BASE[symbol])])
                kept = None if old.market else old.limit
                limit = dice.choice([kept, kept, None, some_price(dice, sums, symbol)])
                trigger = dice.choice([old.line, line()]) if old.armed else None
                try:
                    world.paper.change(number, quantity, limit, trigger and Trigger(*trigger))
                    refused = False
                except (Refused, Mismatched):
                    refused = True
                sums.go(world.paper.session.clock)
                gone = old.state != "open" or trigger and not old.armed  # 고치러 가는 사이에 끝났거나 나갔다
                if gone or quantity <= old.filled:
                    assert refused
                elif (quantity, limit, trigger or old.line) == (old.quantity, kept, old.line):
                    assert not refused
                else:
                    new = Mine(**{**vars(old), "quantity": quantity, "line": trigger or old.line})
                    if limit != kept or quantity > old.quantity or old.armed:
                        sums.aim(new, limit, prices.last(symbol, sums.clock))
                    if new.line != old.line:
                        sums.watch(new, world.now)
                    assert refused == sums.refuses(new, old)
                    tally["changed"] += not refused
                    tally["changed_partly"] += not refused and old.filled > 0
                    tally["change_refused"] += refused
                    if not refused:
                        sums.orders[number] = new
            elif what == "cancel" and waiting:
                number = dice.choice(waiting)
                world.paper.cancel(number)
                sums.withdraw([sums.orders[number]])
            elif what == "again" and dice.random() < 0.15:
                disk.room = math.inf
                if dice.random() < 0.5:  # 서버를 껐다 켠다
                    seconds = world.now - 2 - at(START)
                    world = World(prices.market, f"10:{int(seconds) // 60:02}:{seconds % 60:09.6f}", saved=saved)
                else:
                    sums.spent_before += sum(o.amount for o in sums._mine() if o.side == "buy")
                    world.paper.reset()
                    sums.alive.clear()
                sums.withdraw([sums.orders[n] for n in waiting])
            else:
                what = "tick"
                world.paper.tick()
                sums.go(world.paper.session.clock)
        except sqlite3.Error:
            tally["full"] += 1
            disk.room = math.inf
            if what != "cancel":  # 시킨 일은 하지 않았지만 시계는 가던 중이었다. 거기서부터 이어 간다
                world.paper.tick()
                sums.go(world.paper.session.clock)
        disk.room = math.inf
        world.paper.locked(world.paper._save)
        agree(world, sums)
    tally["sent"] = sum(o.met is not None for o in sums.orders.values())
    tally["sent_refused"] = sum(o.met is not None and o.state == "rejected" for o in sums.orders.values())
    assert tally["changed"] and tally["full"] and tally["sent"], tally
