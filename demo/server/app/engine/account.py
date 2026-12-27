"""모의 계좌. 현금과 보유 종목을 원 단위 정수로 셈한다.

언제나 `처음 현금 + 확정 손익 = 지금 현금 + 보유 종목의 매입 원가`다. 돈이 움직이는 길은 `buy`와 `sell` 둘뿐이라 1원도 새지 않는다.
평가 금액은 "지금 이 가격에 팔면 받을 돈", 곧 수수료와 세금을 뺀 값이다. 그래야 평가 손익과 실제로 판 뒤의 손익이 이어진다.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from ..contracts import MICRO
from ..market import rules

PriceOf = Callable[[str], int]
BaseOf = Callable[[str], int | None]  # 전일 종가. 모르면 None


@dataclass(frozen=True, slots=True)
class Costs:
    """사고팔 때 드는 비용. 원 미만은 버린다."""

    fee_micro: int = round(rules.DEFAULT_FEE_RATE * MICRO)

    def fee(self, amount: int) -> int:
        return amount * self.fee_micro // MICRO

    def tax(self, amount: int, day: date) -> int:
        return amount * round(rules.sell_tax_rate(day) * MICRO) // MICRO


@dataclass(slots=True)
class Trade:
    """샀다가 판 한 번. 처음 사서 모두 팔 때까지를 하나로 센다. 시각은 마이크로초."""

    no: int
    symbol: str
    signal_price: int  # 신호가 난 봉의 종가
    buy_t: int
    prev_close: int | None = None  # 산 날의 전일 종가
    market_buy: int | None = None  # 살 때 이 종목이 속한 시장의 등락률(MICRO 배)
    bought: int = 0
    paid: int = 0  # 산 금액
    buy_costs: int = 0  # 살 때 낸 수수료
    sold: int = 0
    received: int = 0  # 판 금액
    sell_costs: int = 0  # 팔 때 낸 수수료와 세금
    sell_t: int | None = None
    exit: str = "open"
    market_sell: int | None = None

    @property
    def costs(self) -> int:
        return self.buy_costs + self.sell_costs

    @property
    def pnl(self) -> int:
        """모두 팔았을 때의 확정 손익."""
        return self.received - self.paid - self.costs


@dataclass(slots=True)
class Holding:
    """실행 하나가 가진 종목 하나. 같은 종목이라도 다른 전략이 산 것은 따로 센다."""

    run_id: int | None  # 손으로 산 것은 None
    symbol: str
    trade: Trade
    quantity: int = 0
    amount_micro: int = 0  # 남은 수량을 산 금액(수수료 제외, MICRO 배). 나누어 팔아도 평균 매입가가 변하지 않게 잘게 센다
    cost: int = 0  # 남은 수량의 매입 원가(수수료 포함)
    seen: int = 0  # 이 시각까지 도착한 체결은 익절·손절을 이미 판단했다

    @property
    def avg_micro(self) -> int:
        return self.amount_micro // self.quantity


@dataclass(slots=True)
class Today:
    """실행 하나의 오늘. 전략의 guard 는 그 전략의 것만 보므로 나누어 센다."""

    opening: int = 0  # 어제에서 넘어온 종목을 어제 종가로 팔았다면 받았을 돈
    flow: int = 0  # 오늘 판 돈에서 산 돈을 뺀 것(비용 포함)
    bought: int = 0  # 오늘 산 금액
    halted: bool = False  # 전략에 적은 하루 손실 한도에 닿았다


@dataclass(slots=True)
class Account:
    initial: int
    cash: int
    costs: Costs = field(default_factory=Costs)
    day: date | None = None
    halted: bool = False  # 오늘 손실 한도에 닿았다. 다음 거래일에 풀린다
    holdings: dict[tuple[int | None, str], Holding] = field(default_factory=dict)
    today: dict[int | None, Today] = field(default_factory=dict)
    last_buys: dict[tuple[int | None, str], int] = field(default_factory=dict)  # 마지막으로 매수 주문을 낸 시각
    guessed: dict[str, int] = field(default_factory=dict)  # 전일 종가를 몰라 다른 가격으로 오늘을 시작한 종목과 그 가격

    @classmethod
    def new(cls, cash: int, costs: Costs | None = None) -> Account:
        return cls(cash, cash, costs or Costs())

    def start_day(self, day: date, prev_close: BaseOf, instead: PriceOf) -> None:
        """새 거래일. 오늘의 손익은 어제 종가에서부터 센다. 어제 종가를 모르는 종목은 instead 의 가격으로 시작하고 나중에 고친다."""
        if self.day == day:  # 장중에 서버를 다시 켰다. 오늘 센 것을 이어 간다
            return
        held = {h.symbol for h in self.holdings.values()}
        known = {s: price for s in held if (price := prev_close(s))}  # 읽다가 실패하면 아무것도 바꾸지 않는다
        guessed = {s: instead(s) for s in held - known.keys()}
        self.day, self.halted, self.today, self.guessed = day, False, {}, guessed
        for h in self.holdings.values():
            self.of(h.run_id).opening += self.value(h, (known | guessed)[h.symbol])

    def correct_opening(self, prev_close: BaseOf) -> None:
        """모르고 시작한 어제 종가를 알게 됐다. 어제의 손익이 오늘 손익에 섞이지 않게 고친다.

        어제 종가는 그 종목의 오늘 첫 체결과 함께 알게 된다. 그 전에는 사고팔 수 없으므로 수량은 시작할 때 그대로다.
        """
        for symbol, price in [(s, price) for s in self.guessed if (price := prev_close(s))]:
            before = self.guessed.pop(symbol)
            for h in [h for h in self.holdings.values() if h.symbol == symbol]:
                self.of(h.run_id).opening += self.value(h, price) - self.value(h, before)

    def of(self, run_id: int | None) -> Today:
        return self.today.setdefault(run_id, Today())

    def bought_today(self, run_id: int | None) -> int:
        return self.today[run_id].bought if run_id in self.today else 0

    def halted_today(self, run_id: int | None) -> bool:
        return run_id in self.today and self.today[run_id].halted

    # ---- 사고팔기 ------------------------------------------------------------

    def buy(self, holding: Holding, price: int, quantity: int, fee: int) -> None:
        amount = price * quantity
        self.holdings[holding.run_id, holding.symbol] = holding
        holding.quantity += quantity
        holding.amount_micro += amount * MICRO
        holding.cost += amount + fee
        holding.trade.bought += quantity
        holding.trade.paid += amount
        holding.trade.buy_costs += fee
        self.cash -= amount + fee
        today = self.of(holding.run_id)
        today.flow -= amount + fee
        today.bought += amount

    def sell(self, holding: Holding, price: int, quantity: int, costs: int) -> tuple[int, int]:
        """판 주식의 (매입 원가, 확정 손익). costs 는 이번 체결의 수수료와 세금이다."""
        received = price * quantity - costs
        cost = holding.cost * quantity // holding.quantity  # 모두 팔면 나머지 없이 다 빠진다
        holding.amount_micro -= holding.amount_micro * quantity // holding.quantity
        holding.cost -= cost
        holding.quantity -= quantity
        holding.trade.sold += quantity
        holding.trade.received += price * quantity
        holding.trade.sell_costs += costs
        self.cash += received
        self.of(holding.run_id).flow += received
        if not holding.quantity:
            del self.holdings[holding.run_id, holding.symbol]
        return cost, received - cost

    def sellable(self, run_id: int | None, symbol: str) -> list[Holding]:
        """이 주문이 팔 수 있는 보유분. 손으로 판 주문은 손으로 산 것부터, 그다음 먼저 산 것부터 판다."""
        if run_id is not None:
            return [h] if (h := self.holdings.get((run_id, symbol))) else []
        found = [h for h in self.holdings.values() if h.symbol == symbol]
        return sorted(found, key=lambda h: (h.run_id is not None, h.trade.buy_t))

    def hand_over(self, old: int, new: int, keeps: Callable[[str], bool],
                  price_of: PriceOf) -> tuple[list[Holding], list[Holding]]:
        """같은 전략을 다시 실행하면 지난 실행의 보유 종목과 오늘 쓴 한도를 이어받는다. 껐다 켜서 한도를 피할 수 없다.

        새 코드가 익절·손절을 지키는(keeps) 종목만 옮긴다. (옮긴 것, 지난 실행에 남긴 것)을 준다.
        """
        mine = [h for h in self.holdings.values() if h.run_id == old]
        moved = [h for h in mine if keeps(h.symbol) and (new, h.symbol) not in self.holdings]
        left = [h for h in mine if h not in moved]
        for h in moved:
            del self.holdings[old, h.symbol]
            h.run_id = new
            self.holdings[new, h.symbol] = h
        if was := self.today.pop(old, None):
            now = self.of(new)
            now.opening, now.flow, now.bought = now.opening + was.opening, now.flow + was.flow, now.bought + was.bought
            now.halted |= was.halted
            if left:  # 지금까지의 손익은 새 실행이 이어받고, 남은 종목은 지금 가격에 넘긴 것으로 친다. 그래야 오늘 손익의 합이 그대로다
                worth = sum(self.value(h, price_of(h.symbol)) for h in left)
                now.flow += worth
                self.of(old).opening = worth
        self.last_buys = {(new if run == old else run, symbol): at for (run, symbol), at in self.last_buys.items()}
        return moved, left

    def start_over(self) -> Account:
        """처음 현금으로 다시 시작하는 계좌. 오늘 산 금액과 손실 한도에 닿은 일은 남는다. 새로 시작해서 한도를 피할 수 없다."""
        today = {run: Today(bought=t.bought, halted=t.halted) for run, t in self.today.items()}
        return Account(self.initial, self.initial, self.costs, self.day, self.halted, {}, today, dict(self.last_buys))

    def runs(self) -> set[int]:
        """이 계좌에 흔적이 남은 실행의 번호."""
        found = {run for run, _ in [*self.holdings, *self.last_buys]} | set(self.today)
        return {run for run in found if run is not None}

    # ---- 평가 ---------------------------------------------------------------

    def exit_costs(self, amount: int) -> int:
        """이 금액어치를 지금 팔 때 드는 수수료와 세금."""
        assert self.day is not None
        return self.costs.fee(amount) + self.costs.tax(amount, self.day)

    def value(self, holding: Holding, price: int) -> int:
        amount = price * holding.quantity
        return amount - self.exit_costs(amount)

    def equity(self, price_of: PriceOf) -> int:
        return self.cash + sum(self.value(h, price_of(h.symbol)) for h in self.holdings.values())

    def day_pnl(self, price_of: PriceOf) -> int:
        """오늘 확정한 손익과 보유 종목의 오늘 평가 손익."""
        return sum(self.run_day_pnl(run, price_of) for run in self.today)

    def run_day_pnl(self, run_id: int | None, price_of: PriceOf) -> int:
        today = self.today.get(run_id, Today())
        now = sum(self.value(h, price_of(h.symbol)) for h in self.holdings.values() if h.run_id == run_id)
        return today.flow + now - today.opening

    # ---- 저장 ---------------------------------------------------------------

    def dump(self) -> dict[str, Any]:
        return {
            "initial": self.initial, "cash": self.cash, "fee_micro": self.costs.fee_micro,
            "day": str(self.day) if self.day else None, "halted": self.halted,
            "holdings": [asdict(h) for h in self.holdings.values()],
            "today": [[run, asdict(t)] for run, t in self.today.items()],
            "last_buys": [[run, symbol, at] for (run, symbol), at in self.last_buys.items()], "guessed": self.guessed,
        }

    @classmethod
    def restore(cls, saved: dict[str, Any]) -> Account:
        holdings = [Holding(**(h | {"trade": Trade(**h["trade"])})) for h in saved["holdings"]]
        return cls(saved["initial"], saved["cash"], Costs(saved["fee_micro"]),
                   date.fromisoformat(saved["day"]) if saved["day"] else None, saved["halted"],
                   {(h.run_id, h.symbol): h for h in holdings}, {run: Today(**t) for run, t in saved["today"]},
                   {(run, symbol): at for run, symbol, at in saved["last_buys"]}, saved.get("guessed", {}))
