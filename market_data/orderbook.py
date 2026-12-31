"""서버에 쌓인 호가에서 종목마다 가장 최근 것을 읽는다. 화면에는 live.py가 움직이는 봉에 실어 보낸다."""

import asyncio
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

from candles import query

# 호가는 거래소 시각보다 1~2초 늦게 저장된다. 지난번에 읽은 때보다 조금 앞에서부터 읽어야 놓치지 않는다.
OVERLAP = timedelta(seconds=10)

# 잔량은 KRX와 NXT를 합친 값이다. 비어 있는 호가 단계는 가격이 0으로 와서 뺀다.
QUERY = """
SELECT
    symbol AS code,
    formatDateTime(ts, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time,
    arrayFilter(level -> level.1 > 0, arrayZip(ask_prices, ask_volumes)) AS asks,
    arrayFilter(level -> level.1 > 0, arrayZip(bid_prices, bid_volumes)) AS bids,
    total_ask_volume AS total_ask,
    total_bid_volume AS total_bid
FROM ticks_orderbook
WHERE (symbol, ts, recv_ts) IN (
    SELECT symbol, max((ts, recv_ts)).1, max((ts, recv_ts)).2
    FROM ticks_orderbook
    WHERE symbol IN {codes:Array(String)} AND ts >= toDateTime({since:Int64}) AND ts < toDateTime({until:Int64})
    GROUP BY symbol
)
LIMIT 1 BY symbol
SETTINGS output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""


def read_orderbooks(since: datetime, codes: list[str], until: datetime | None = None) -> Iterator[dict]:
    """since부터 until 앞까지 온 호가 가운데 종목마다 가장 최근 것 하나. 온 것이 없으면 그 종목은 빠진다."""
    until = until or since + timedelta(days=1)
    return query(QUERY, codes, param_since=int(since.timestamp()), param_until=int(until.timestamp()))


class Orderbooks:
    """종목마다 오늘의 가장 최근 호가를 기억해 둔다."""

    def __init__(self, load: Callable[[datetime, list[str]], list[dict]], now: Callable[[], datetime]):
        self.load = load
        self.now = now
        self.books: dict[str, dict | None] = {}  # 종목 코드 -> 호가. 오늘 온 호가가 없으면 None
        self.read_at = now()

    async def update(self, codes: list[str]) -> None:
        """새로 온 호가만 읽어 바꾼다. 처음 보는 종목은 오늘의 마지막 호가를 찾는다."""
        started = self.now()
        is_same_day = started.date() == self.read_at.date()
        books = {code: self.books[code] for code in codes if is_same_day and code in self.books}
        midnight = started.replace(hour=0, minute=0, second=0, microsecond=0)
        for since, group in ((self.read_at - OVERLAP, list(books)), (midnight, [code for code in codes if code not in books])):
            if group:
                books |= dict.fromkeys(set(group) - books.keys())
                for book in await asyncio.to_thread(self.load, since, group):
                    books[book.pop("code")] = book
        self.books, self.read_at = books, started
