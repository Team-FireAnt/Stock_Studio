"""export_prices.sh와 LS증권에서 받은 가격 파일을 읽는다. (검증 43, 48)

파일은 모두 탭으로 나뉘고 종목코드, 날짜 순서로 정렬돼 있다. 일봉이 수백만
줄이라 한 종목씩 읽고 넘긴다.
"""

from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from itertools import groupby
from pathlib import Path

from knowledge_graph.price_reaction.errors import PriceError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DailyBar:
    """close는 그날 마지막 가격이다. 저녁 거래가 있으면 저녁 8시 가격이다."""

    close: int
    volume: int
    traded_value: int


@dataclass(frozen=True)
class MinuteClose:
    """둘 다 주식 수가 바뀌어도 고쳐지지 않은, 그때 그대로의 가격이다."""

    regular_close: int
    last_close: int


@dataclass(frozen=True)
class RawPrices:
    """한 종목의 가격. krx_closes는 KRX에서만 거래된 가격의 종가다."""

    stock_code: str
    daily_bars: dict[date, DailyBar]
    krx_closes: dict[date, int]
    minute_closes: dict[date, MinuteClose]


def read_indices(path: Path) -> dict[str, dict[date, float]]:
    """시장 이름(KOSPI, KOSDAQ) → 날짜 → 지수."""
    indices: dict[str, dict[date, float]] = {}
    for market, day, value in _read_rows(path, 3):
        indices.setdefault(market, {})[parse_day(day)] = float(value)
    return indices


def read_markets(path: Path) -> dict[str, str]:
    """종목코드 → 지금 속한 시장."""
    return {code: market for code, market in _read_rows(path, 2)}


def read_prices(
    directory: Path, stock_codes: Collection[str]
) -> Iterator[RawPrices]:
    """stock_codes에 있고 일봉도 있는 종목만 종목코드 순서로 준다."""
    krx = _StockRows(directory / "krx_daily.tsv", 4)
    minute = _StockRows(directory / "minute_close.tsv", 4)
    daily_rows = _read_rows(directory / "daily.tsv", 5)
    for stock_code, rows in groupby(daily_rows, key=lambda row: row[0]):
        if stock_code not in stock_codes:
            continue
        yield RawPrices(
            stock_code,
            {
                parse_day(day): DailyBar(int(close), int(volume), int(value))
                for _, day, close, volume, value in rows
            },
            {
                parse_day(day): int(close)
                for _, day, close, volume in krx.take(stock_code)
                if int(volume) > 0
            },
            {
                parse_day(day): MinuteClose(int(regular), int(last))
                for _, day, regular, last in minute.take(stock_code)
            },
        )


@lru_cache(maxsize=None)
def parse_day(text: str) -> date:
    """같은 날짜가 종목 수만큼 나와서 한 번 바꾼 것을 기억한다."""
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise PriceError(f"expected a date but got {text!r}") from error


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_rows(path: Path, cell_count: int) -> Iterator[list[str]]:
    if not path.exists():
        raise PriceError(f"expected price file but not found: {path.name}")
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            cells = line.rstrip("\n").split("\t")
            if len(cells) != cell_count:
                raise PriceError(
                    f"{path.name}:{number}: expected {cell_count} cells"
                    f" but got {len(cells)}"
                )
            yield cells


class _StockRows:
    """정렬된 파일을 앞에서부터 읽으며 한 종목의 줄만 꺼낸다."""

    def __init__(self, path: Path, cell_count: int) -> None:
        rows = _read_rows(path, cell_count)
        self._groups = groupby(rows, key=lambda row: row[0])
        self._current = next(self._groups, None)

    def take(self, stock_code: str) -> list[list[str]]:
        while self._current is not None and self._current[0] < stock_code:
            self._current = next(self._groups, None)
        if self._current is None or self._current[0] != stock_code:
            return []
        return list(self._current[1])
