"""받아 둔 가격 파일에서 거래일과 종목의 움직임을 읽는다. (검증 57)"""

from datetime import date
from pathlib import Path

from knowledge_graph.co_movement.stock_moves import (
    StockMoves,
    create_returns,
    create_stock_moves,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.price_reaction.price_files import (
    read_indices,
    read_markets,
    read_prices,
)
from knowledge_graph.price_reaction.regular_close import (
    create_regular_closes,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def read_trading_days(
    prices: Path, first_day: date, last_day: date, window: int
) -> list[date]:
    """첫 달의 선을 그을 만큼 앞선 날부터 last_day까지."""
    index = read_indices(prices / "index_daily.tsv").get("KOSPI", {})
    days = sorted(day for day in index if day <= last_day)
    month_start = first_day.replace(day=1)
    start = next((i for i, day in enumerate(days) if day >= month_start), None)
    if start is None:
        raise PriceError(
            f"expected trading days from {month_start} to {last_day}"
            " but got none"
        )
    # 첫날의 등락률을 구하려면 그 앞 종가가 하루 더 있어야 한다.
    return days[max(0, start - window - 1):]


def read_moves(prices: Path, trading_days: list[date]) -> dict[str, StockMoves]:
    markets = read_markets(prices / "markets.tsv")
    returns = {
        raw.stock_code: create_returns(
            create_regular_closes(raw), trading_days
        )
        for raw in read_prices(prices, markets.keys())
    }
    return create_stock_moves(returns, markets)
