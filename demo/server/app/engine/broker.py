"""가상 주문의 일생: 시장에 도착 → 그 순간의 호가를 소진 → 남은 수량은 걸어 둠 → 취소하거나 알림.

실제 주문이 아니다. 저장된 호가와 체결로 "그때 냈다면 얼마에 됐을까"를 계산한다. 우리 주문이 시장 가격을 움직이는 효과는 없다.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import IntEnum
from functools import partial
from typing import Literal, NamedTuple, Protocol

from ..contracts import MICRO, IfUnfilled, Side
from ..market import rules
from .account import Account, Holding, Trade
from .tape import US, DayTape

LATENCY_US = 300_000  # 주문을 내고 시장에 닿을 때까지
# 아래 둘은 사람이 가격을 정해 걸어 둔 주문(Order.waits)에는 쓰지 않는다
BUY_TTL_US = 30 * US  # 매수 주문이 남아 있는 시간
SELL_ALERT_US = 30 * US  # 매도가 이 안에 다 안 팔리면 알린다
DEFAULT_SLIP_MICRO = 10_000  # 1%. 팔 때와 손으로 낸 시장가 주문이 이만큼 불리한 가격까지 체결된다

Origin = Literal["strategy", "take_profit", "stop_loss", "max_hold", "manual"]
Status = Literal["open", "filled", "partial", "cancelled", "rejected"]


class Turn(IntEnum):
    """같은 시각에 겹친 일의 순서. 파는 일이 사는 일보다 먼저다."""

    BELL = 0  # 장이 열리고 닫힘
    SELL = 1
    EXIT = 2
    TRIGGER = 3  # 조건주문의 조건이 맞음
    DECIDE = 4
    BUY = 5


class Event(NamedTuple):
    t: int
    turn: Turn
    number: int  # 같은 차례 안에서의 순서. 먼저 낸 주문이 먼저다
    step: int
    run: Callable[[], None]

    @property
    def key(self) -> tuple[int, int, int, int]:
        return self[:4]


Basis = Literal["book", "trade", "limit"]  # 값을 정한 것: 그 순간의 호가, 호가가 없어서 직전 체결가, 걸어 둔 가격


@dataclass(frozen=True, slots=True)
class Fill:
    t: int
    price: int
    quantity: int
    basis: Basis


@dataclass(frozen=True, slots=True)
class Trigger:
    """조건주문의 조건. 체결 가격이 price 까지 오르거나(above) 내리면(below) 주문을 낸다."""

    price: int
    when: Literal["above", "below"]
    t: int | None = None  # 조건이 맞은 시각. 아직 기다리면 None

    def met(self, price: int) -> bool:
        return price >= self.price if self.when == "above" else price <= self.price


@dataclass(slots=True)
class Order:
    """시각은 마이크로초, 금액은 원."""

    id: int
    run_id: int | None
    symbol: str
    side: Side
    origin: Origin
    quantity: int
    limit: int  # 조건을 기다리는 시장가 주문은 조건 가격에서 셈한 값이고, 조건이 맞으면 그때의 가격으로 다시 정한다
    signal_price: int  # 살 때는 신호가 난 봉의 종가, 팔 때는 판단한 순간의 가격, 조건주문은 조건에 닿은 가격
    t: int
    note: str
    line: int | None = None
    if_unfilled: IfUnfilled = "alert"
    waits: bool = False  # 사람이 가격을 정해 걸어 둔 주문. 취소하거나 정규장이 끝날 때까지 기다린다
    trigger: Trigger | None = None  # 손으로 낸 조건주문에만 있다
    maybe_met: bool = False  # 조건을 정한 순간(seen)에 이미 맞아 있을 수 있다. 맞았으면 다음 체결을 기다리지 않고 바로 낸다
    status: Status = "open"
    arrives: int = 0
    arrived: bool = False
    deadline: int | None = None  # 매수는 취소할 시각, 매도는 알릴 시각
    seen: int = 0  # 이 시각까지의 체결은 이 주문에 이미 썼다. 조건을 기다리는 동안에는 조건을 이미 견준 시각이다
    warned: bool = False  # 안 팔린다고 알렸다
    fills: list[Fill] = field(default_factory=list)
    filled: int = 0
    amount: int = 0
    fee: int = 0
    tax: int = 0
    cost: int = 0  # 판 주식의 매입 원가
    pnl: int | None = None

    def __post_init__(self) -> None:
        self.arrives = self.arrives or self.t + LATENCY_US

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled

    @property
    def armed(self) -> bool:
        """조건이 맞기를 기다리는(기다리다가 끝난) 조건주문인지. 한 번도 시장에 나가지 않았다."""
        return self.trigger is not None and self.trigger.t is None

    @property
    def avg_price(self) -> float | None:
        return self.amount / self.filled if self.filled else None


class Desk(Protocol):
    """주문에 일어난 일을 받아 적는 쪽. 세션이 구현한다."""

    clock: int

    def name(self, symbol: str) -> str: ...
    def log(self, order: Order, kind: Literal["order", "fill", "cancel", "alert"], text: str, level: str) -> None: ...
    def open_trade(self, order: Order) -> Trade: ...
    def close_trade(self, order: Order, holding: Holding) -> None: ...
    def filled(self, order: Order) -> None: ...


class Broker:
    def __init__(self, account: Account, desk: Desk):
        self.open: list[Order] = []  # 시장에 나가 있는 주문, 낸 순서
        self.armed: list[Order] = []  # 조건을 기다리는 주문. 아직 시장에 없으므로 돈도 주식도 묶지 않는다
        self.day: DayTape | None = None
        self._account = account
        self._desk = desk

    def submit(self, order: Order) -> None:
        (self.armed if order.armed else self.open).append(order)

    def remove(self, order: Order) -> None:
        self.open = [o for o in self.open if o is not order]
        self.armed = [o for o in self.armed if o is not order]

    def swap(self, old: Order, new: Order) -> None:
        """고친 주문으로 바꾼다. 목록에서의 자리는 그대로다."""
        self.open = [new if o is old else o for o in self.open]
        self.armed = [new if o is old else o for o in self.armed]

    @property
    def unfinished(self) -> list[Order]:
        """아직 끝나지 않은 모든 주문."""
        return [*self.open, *self.armed]

    # ---- 다음에 일어날 일 ------------------------------------------------------

    def scheduled(self) -> Iterator[Event]:
        """시각이 정해진 일: 주문의 도착과 기한."""
        for o in self.open:
            if not o.arrived:
                yield Event(o.arrives, _turn(o), o.id, 0, partial(self._arrive, o))
            elif o.deadline is not None:
                yield Event(o.deadline, _turn(o), o.id, 2, partial(self._expire, o))

    def from_market(self, until: int) -> Iterator[Event]:
        """시세가 부르는 일: 걸어 둔 주문의 가격을 지나간 체결."""
        assert self.day is not None
        for o in self.open:
            if o.arrived and (hit := self.day.passing(o.symbol, o.seen, until, o.side, o.limit)):
                yield Event(hit[0], _turn(o), o.id, 1, partial(self._match, o, hit[1]))

    # ---- 묶어 둔 돈과 주식 -------------------------------------------------------

    def buying(self, which: Callable[[Order], bool] = lambda _o: True) -> int:
        """아직 체결되지 않은 매수 주문의 금액(한도 가격 기준)."""
        return sum(o.limit * o.remaining for o in self.open if o.side == "buy" and which(o))

    def reserved(self, which: Callable[[Order], bool] = lambda _o: True) -> int:
        """매수 주문이 다 체결되면 나갈 돈. 이만큼은 다른 주문이 쓸 수 없다."""
        return sum(o.limit * o.remaining + self.fee_left(o) for o in self.open if o.side == "buy" and which(o))

    def fee_left(self, o: Order) -> int:
        """남은 수량이 한도 가격에 모두 체결되면 더 낼 수수료."""
        return self._account.costs.fee(o.amount + o.limit * o.remaining) - o.fee

    def selling(self, run_id: int | None, symbol: str) -> int:
        """팔려고 내놓은 수량."""
        return sum(o.remaining for o in self.sells(run_id, symbol))

    def sells(self, run_id: int | None, symbol: str) -> list[Order]:
        """이 실행이 이 종목을 팔려고 내놓은 주문."""
        return [o for o in self.open if o.side == "sell" and o.run_id == run_id and o.symbol == symbol]

    def has_open(self, run_id: int | None, symbol: str) -> bool:
        return any(o.run_id == run_id and o.symbol == symbol for o in self.open)

    # ---- 주문에 일어나는 일 ------------------------------------------------------

    def _arrive(self, o: Order) -> None:
        """시장에 닿았다. 그 순간의 호가를 1호가부터 한도 가격까지 차례로 소진한다."""
        assert self.day is not None
        now, basis = self._desk.clock, "book"
        if book := self.day.book(o.symbol, now):  # 조회에 실패하면 다음에 다시 할 수 있게, 모두 읽은 다음에 고친다
            offers = book["asks" if o.side == "buy" else "bids"]
        else:
            offers, basis = self._guess(o, now), "trade"
        o.arrived, o.seen = True, now
        o.deadline = None if o.waits else now + (BUY_TTL_US if o.side == "buy" else SELL_ALERT_US)
        before = o.filled
        for price, volume in offers:
            if not o.remaining or not _within(o, price):
                break
            self._fill(o, price, min(o.remaining, volume), basis)
        self._report(o, o.filled - before)

    def _guess(self, o: Order, now: int) -> list[tuple[int, int]]:
        """호가를 모를 때: 직전 체결가에서 한 호가 불리한 가격에 직전 1분 거래량까지. 상한가와 하한가를 넘지 않는다."""
        assert self.day is not None
        last, volume = self.day.last_price(o.symbol, now), self.day.recent_volume(o.symbol, now)
        if not last or not volume:
            return []
        price = rules.next_tick(last, 1 if o.side == "buy" else -1)
        if limits := self.day.price_limits(o.symbol):
            price = min(max(price, limits[0]), limits[1])
        return [(price, volume)]

    def _match(self, o: Order, volume: int) -> None:
        """걸어 둔 가격보다 불리한 가격에 거래된 만큼은 우리 주문이 먼저 체결됐을 것이다. 값은 걸어 둔 가격이다."""
        o.seen = self._desk.clock
        before = o.filled
        self._fill(o, o.limit, min(o.remaining, volume), "limit")
        self._report(o, o.filled - before)

    def _expire(self, o: Order) -> None:
        if o.side == "buy":
            self.cancel(o, "30초 안에 체결되지 않아 취소했어요.")
            return
        if o.if_unfilled == "reprice":
            self._reprice(o)
        if not o.warned:
            self._desk.log(o, "alert", f"{self._desk.name(o.symbol)} {o.remaining:,}주가 30초 동안 팔리지 않았어요.", "warn")
        o.warned, o.deadline = True, None

    def _reprice(self, o: Order) -> None:
        """최우선 매수 호가로 가격을 고쳐 다시 낸다."""
        assert self.day is not None
        now = self._desk.clock
        book = self.day.book(o.symbol, now)
        last = self.day.last_price(o.symbol, now)
        price = book["bids"][0][0] if book and book["bids"] else rules.next_tick(last, -1) if last else o.limit
        if limits := self.day.price_limits(o.symbol):
            price = max(price, limits[0])
        o.arrives, o.arrived = now + LATENCY_US, False
        if price != o.limit:
            o.limit = price
            text = f"{self._desk.name(o.symbol)} {o.remaining:,}주의 매도 가격을 {price:,}원으로 고쳐 다시 냈어요."
            self._desk.log(o, "order", text, "info")

    def cancel(self, o: Order, why: str, level: str = "warn") -> None:
        """남은 수량을 거둔다. 사용자가 시킨 일이면 level 을 info 로 한다."""
        done = {"buy": "샀어요", "sell": "팔았어요"}[o.side]
        name, left, kind = self._desk.name(o.symbol), o.remaining, "조건주문" if o.armed else "주문"
        some = f" {o.filled:,}/{o.quantity:,}주만 {done}." if o.filled else ""
        status, o.note = withdrawn(o, why)
        self._finish(o, status)
        if o.side == "sell" and (h := self._account.holdings.get((o.run_id, o.symbol))):
            h.seen = self._desk.clock  # 내놓은 동안에는 익절을 보지 않았다. 옛 가격으로 판단하지 않게 지금부터 다시 본다
        self._desk.log(o, "cancel", f"{name} {left:,}주 {'매수' if o.side == 'buy' else '매도'} {kind}: {why}{some}", level)

    # ---- 체결 ---------------------------------------------------------------

    def _fill(self, o: Order, price: int, quantity: int, basis: Basis) -> None:
        """수수료와 세금은 주문 전체 금액에서 한 번만 버림하도록, 늘어난 만큼만 더 뗀다."""
        account, now = self._account, self._desk.clock
        if o.side == "sell":
            quantity = min(quantity, sum(h.quantity for h in account.sellable(o.run_id, o.symbol)))
        if not quantity:
            return
        o.amount += price * quantity
        fee = account.costs.fee(o.amount) - o.fee
        o.fee += fee
        if o.side == "buy":
            holding = account.holdings.get((o.run_id, o.symbol))
            if holding is None:
                holding = Holding(o.run_id, o.symbol, self._desk.open_trade(o))
            account.buy(holding, price, quantity, fee)
            holding.seen = now  # 평균 매입가가 바뀌었으니 익절·손절은 이제부터 새로 본다
        else:
            assert self.day is not None
            tax = account.costs.tax(o.amount, self.day.day) - o.tax
            o.tax += tax
            self._sell(o, price, quantity, fee + tax)
        o.fills.append(Fill(now, price, quantity, basis))
        o.filled += quantity

    def _sell(self, o: Order, price: int, quantity: int, costs: int) -> None:
        for holding in self._account.sellable(o.run_id, o.symbol):
            part = min(quantity, holding.quantity)
            share = costs * part // quantity  # 마지막 보유분이 남은 비용을 모두 낸다
            cost, pnl = self._account.sell(holding, price, part, share)
            o.cost += cost
            o.pnl = (o.pnl or 0) + pnl
            if not holding.quantity:
                self._desk.close_trade(o, holding)
            quantity, costs = quantity - part, costs - share
            if not quantity:
                return

    def _report(self, o: Order, quantity: int) -> None:
        """이번에 체결된 것을 적고, 다 채웠으면 끝낸다."""
        name = self._desk.name(o.symbol)
        if quantity:
            now = [f for f in o.fills if f.t == self._desk.clock]
            price = sum(f.price * f.quantity for f in now) / quantity
            part = "" if quantity == o.quantity else f"({o.filled:,}/{o.quantity:,}주)"
            what = f"{name} {quantity:,}주를 {_won(price)}에"
            if o.side == "buy":
                self._desk.log(o, "fill", f"{what} 샀어요{part}.", "info")
            else:
                self._desk.log(o, "fill", f"{what} 팔았어요{part}.", "good" if (o.pnl or 0) >= 0 else "info")
        if not o.remaining:
            self._finish(o, "filled")
        if quantity and o.side == "sell":  # 같은 주식을 내놓은 다른 주문도 있을 수 있다. 남겨 두면 나중에 산 주식을 판다
            for other in [x for x in self.unfinished if x.side == "sell" and x.symbol == o.symbol]:
                if not self._account.sellable(other.run_id, other.symbol):
                    self.cancel(other, "팔 주식이 남아 있지 않아 거뒀어요.")
        if quantity:
            self._desk.filled(o)

    def _finish(self, o: Order, status: Status) -> None:
        o.status = status
        self.remove(o)


def withdrawn(o: Order, why: str) -> tuple[Status, str]:
    """남은 수량을 거둔 뒤의 (상태, 주문에 적을 말)."""
    return ("partial", f"{o.filled:,}/{o.quantity:,}주만 체결. {why}") if o.filled else ("cancelled", why)


def _turn(o: Order) -> Turn:
    return Turn.BUY if o.side == "buy" else Turn.SELL


def _within(o: Order, price: int) -> bool:
    return price <= o.limit if o.side == "buy" else price >= o.limit


def _won(price: float) -> str:
    """평균 가격. 딱 떨어지지 않으면 "평균"을 붙인다."""
    return f"{price:,.0f}원" if price == int(price) else f"평균 {price:,.1f}원"


def slip_limit(side: Side, price: int, slip_micro: int, limits: tuple[int, int] | None) -> int:
    """price 에서 slip 만큼 불리한 가격까지 허용하는 한도 가격. 하한가와 상한가를 넘지 않는다."""
    if side == "buy":
        limit = rules.floor_tick(price * (MICRO + slip_micro) // MICRO)
        return min(limit, limits[1]) if limits else limit
    limit = rules.ceil_tick(-(-price * (MICRO - slip_micro) // MICRO))
    return max(limit, limits[0]) if limits else limit
