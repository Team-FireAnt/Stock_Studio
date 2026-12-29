"""종목마다 하루 등락률과, 시장 평균을 뺀 등락률을 만든다. (검증 26)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StockMoves:
    """i번째 값은 앞 거래일 종가에서 i번째 거래일 종가까지다. 0.03이 3%다.

    거래가 없던 날과 그다음 날, 믿을 수 없는 날은 None이다. excesses는 같은
    시장 종목들의 평균 등락률을 뺀 값이다.
    """

    returns: list[float | None]
    excesses: list[float | None]


def create_returns(
    closes: Mapping[date, float], trading_days: Sequence[date]
) -> list[float | None]:
    """첫날은 앞날 종가를 몰라서 None이다."""
    values = [closes.get(day) for day in trading_days]
    pairs = zip(values, values[1:])
    return [None, *(_calculate_return(before, now) for before, now in pairs)]


def create_stock_moves(
    returns: Mapping[str, list[float | None]], markets: Mapping[str, str]
) -> dict[str, StockMoves]:
    """소속 시장을 모르는 종목은 뺀다."""
    known = {code: row for code, row in returns.items() if code in markets}
    averages = {
        market: _calculate_averages(
            [row for code, row in known.items() if markets[code] == market]
        )
        for market in {markets[code] for code in known}
    }
    return {
        code: StockMoves(row, _subtract(row, averages[markets[code]]))
        for code, row in known.items()
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 하루에 오르내릴 수 있는 폭은 30%다. 넘으면 새로 상장했거나 주식 수가 바뀐
# 날이다.
_DAILY_LIMIT = 0.301


def _calculate_return(
    before: float | None, now: float | None
) -> float | None:
    if before is None or now is None:
        return None
    change = now / before - 1
    return change if abs(change) <= _DAILY_LIMIT else None


def _calculate_averages(
    rows: Sequence[Sequence[float | None]],
) -> list[float | None]:
    # 지수는 큰 회사 한두 곳이 거의 정한다. 종목마다 똑같이 세야 큰 회사와
    # 상관없는 종목이 반대로 움직인 것처럼 보이지 않는다.
    averages = []
    for column in zip(*rows):
        values = [value for value in column if value is not None]
        averages.append(fmean(values) if values else None)
    return averages


def _subtract(
    row: Sequence[float | None], averages: Sequence[float | None]
) -> list[float | None]:
    return [
        None if value is None or average is None else value - average
        for value, average in zip(row, averages)
    ]
