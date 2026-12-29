"""가격 시험에서 쓰는 지어낸 거래일과 가격."""

from datetime import date, timedelta

from knowledge_graph.price_reaction.disclosure_days import (
    Role,
    StockDisclosures,
)
from knowledge_graph.price_reaction.excess_return import DayMove
from knowledge_graph.price_reaction.price_files import DailyBar, RawPrices


def create_days(count, start=date(2020, 1, 1)):
    """주말을 뺀 날짜."""
    days, day = [], start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def create_prices(closes, stock_code="042700"):
    bars = {
        day: DailyBar(close, 100, 1000) for day, close in closes.items()
    }
    return RawPrices(stock_code, bars, {}, {})


def create_moves(excesses):
    return [DayMove(excess, 0.0) for excess in excesses]


def create_stock_disclosures(supplier=(), customer=(), other=()):
    """자리만 주면 공시 번호는 자리와 같은 글자로 만든다."""
    return StockDisclosures(
        {
            Role.SUPPLIER: {i: [str(i)] for i in supplier},
            Role.CUSTOMER: {i: [str(i)] for i in customer},
        },
        set(other),
    )
