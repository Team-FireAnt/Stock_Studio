"""셈: 산 가격과 견준 지금 가격, 몇 주가 얼마인지. 앞으로 그렇게 된다는 말은 하지 않는다."""
from __future__ import annotations

from datetime import date, time

from ..market.quotes import pct
from .facts_base import Line, Span
from .facts_hours import Hours
from .facts_words import PRICES, beside, clock_of, day_name, day_names, spoken

_COSTS = "수수료와 세금은 넣지 않았어요."
_EVE = "전날 종가"


class Sums(Hours):

    def against_paid(self, symbol: str, paid: int, shares: int = 1) -> Line:
        """산 가격과 견준 지금 가격. shares 는 산 주식 수다."""
        when, price = self._now(symbol)
        many = f" {shares:,}주면 {abs(price - paid) * shares:,}원이에요." if shares > 1 and price != paid else ""
        return Line(f"{when} {price:,}원은 {paid:,}원{beside(price, paid, '한 주에 ')}.{many} {_COSTS}")

    def worth(self, symbol: str, shares: int, held: bool = False) -> Line:
        """그만큼의 주식이 얼마인지. held 면 갖고 있는 것이라서 전날과 얼마나 달라졌는지도 말한다."""
        (when, price), before = self._now(symbol), self._market.quote(symbol)["prev_close"]
        change = (price - before) * shares if held and before else 0
        apart = f" 전날보다 {abs(change):,}원 {'많아요' if change > 0 else '적어요'}." if change else ""
        return Line(f"{when} {price:,}원으로 세면 {shares:,}주는 {price * shares:,}원이에요.{apart} {_COSTS}")

    def since_bought(self, symbol: str, bought: date, until: date, shares: int, money: int = 0) -> Line | None:
        """bought 의 종가로 산 그만큼의 주식(shares)이나 돈(money)이 until 에 얼마가 되었는지.

        그날의 종가를 모르면 저장된 첫날의 종가로 센다. 그 뒤로 지난 날이 없으면 셀 것이 없어서 None 이다.
        """
        rows, eve = self._rows(symbol, Span(date.min, until)), self.eve(symbol)  # 최신부터다
        closes = [(row["day"], row["close"]) for row in rows] + ([(eve[0].isoformat(), eve[1])] if eve else [])
        known = [each for each in closes if each[0] <= bought.isoformat()]
        first, paid = known[0] if known else closes[len(rows) - 1] if rows else ("", 0)
        if until >= self.day:
            last, (when, price) = self.day.isoformat(), self._now(symbol)
        else:
            (last, price), when = closes[0], ""
        if not paid or first >= last or when == _EVE:
            return None
        names = day_names(first, last)
        return _grown(f"{names[0]} 종가로", paid, f"{names[1]}{when.removeprefix(day_name(self.day))}", price, shares, money)

    def price_at(self, symbol: str, day: date, at: str | time) -> tuple[str, int] | None:
        """그날의 시가(open)나 고가(high), 저가(low), 또는 그날 그 시각의 가격과 그것을 부르는 말. 모르면 None."""
        rows = self._rows(symbol, Span.of(day))
        found = None if not rows else (PRICES[at][0], rows[0][at]) if isinstance(at, str) else self._at(symbol, day, at)
        return found if found and found[1] else None

    def bought_at(self, symbol: str, day: date, bought: tuple[str, int], sold: tuple[str, int] | None, shares: int, money: int = 0) -> Line:
        """그날 그 가격(bought)에 산 그만큼이 지금 얼마가 되었는지. 판 가격(sold)도 주면 그 값에 팔았을 때 얼마인지다. 둘 다 price_at 이 준 것이다."""
        paid = f"{day_name(day)} {bought[0]} {bought[1]:,}원에"
        if sold:
            return _grown(paid, bought[1], f"{sold[0]} {sold[1]:,}원에 팔았으면", sold[1], shares, money)
        when = self._now(symbol)[0] if self.unopened(symbol) else "종가로" if self.closed else "지금"
        return _grown(paid, bought[1], when, self._now(symbol)[1], shares, money)

    def if_moved(self, symbol: str, change: float) -> Line:
        """지금 가격에서 그만큼(%) 오르거나 내린 값."""
        (when, price), way = self._now(symbol), "높은" if change > 0 else "낮은"
        then = round(price * (1 + change / 100))
        return Line(f"{when} {price:,}원보다 {abs(change):g}% {way} 값은 {then:,}원이에요.")

    def to_price(self, symbol: str, amount: int) -> Line:
        """그 가격이 지금 가격과 얼마나 떨어져 있는지."""
        when, price = self._now(symbol)
        return Line(f"{amount:,}원은 {when} {price:,}원{beside(amount, price)}.")

    def buyable(self, symbol: str, money: int) -> Line:
        """그 돈으로 몇 주까지인지."""
        when, price = self._now(symbol)
        shares = money // price
        many = f"으로는 {shares:,}주까지이고, {shares:,}주는 {price * shares:,}원이에요" if shares else "은 한 주가 되지 않아요"
        return Line(f"{when} {price:,}원으로 세면 {money:,}원{many}. {_COSTS}")

    def _now(self, symbol: str) -> tuple[str, int]:
        """셈에 쓰는 가격과 그때를 부르는 말. 저장된 첫날의 정규장이 열리기 전이면 그 앞에서 마지막으로 체결된 가격이고, 그것도 없으면 전날 종가다."""
        when, price = day_name(self.day), self._market.quote(symbol)["price"]
        if not self.unopened(symbol):
            return when, price
        last = self._market.pages.detail(symbol)["off_hours"]
        return (f"{when} {spoken(clock_of(last['t']))}", last["price"]) if last else (_EVE, price)


def _grown(bought: str, paid: int, until: str, price: int, shares: int, money: int) -> Line:
    """한 주에 paid 원을 주고 산 그만큼의 주식(shares)이나 돈(money)이 price 원일 때 얼마인지. bought 와 until 은 언제인지다."""
    cost, sold = paid * shares or money, until.endswith("팔았으면")
    now = round(cost * price / paid)
    what = f"{shares:,}주는 {cost:,}원{'이고,' if sold else '에서'}" if shares else f"{money:,}원어치는"
    size = f"{abs(now - cost):,}원({abs(pct(price, paid)):.1f}%)"
    moved = f"{'늘' if now > cost else '줄'}{'어요' if sold else '었어요'}"
    apart = f"{size} {moved}" if now != cost else "그대로예요"
    return Line(f"{bought} 산 {what} {until} {now:,}원이 {'돼요' if sold else '되었어요'}. {apart}. {_COSTS}")
