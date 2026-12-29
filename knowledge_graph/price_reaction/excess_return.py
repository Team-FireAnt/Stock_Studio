"""종목 등락률에서 시장 지수의 등락률을 뺀다. (검증 13, 14, 16)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class MissingReason(Enum):
    NO_NEXT_DAY = "다음 거래일 가격이 아직 없음"
    NO_PRICE = "거래 정지 등으로 가격이 없음"
    BEFORE_START = "하루 가격 제한폭이 30%가 되기 전"
    OVER_LIMIT = "하루 가격 제한폭을 넘어 믿을 수 없음"


@dataclass(frozen=True)
class DayMove:
    """어느 거래일 종가에서 다음 거래일 종가까지. 0.03이 3%다."""

    stock_return: float
    index_return: float

    @property
    def excess(self) -> float:
        return self.stock_return - self.index_return


def create_day_moves(
    closes: Mapping[date, float],
    index: Mapping[date, float],
    trading_days: Sequence[date],
) -> list[DayMove | MissingReason]:
    """i번째 값은 i번째 거래일에서 다음 거래일까지의 움직임이다."""
    last_day = max(closes, default=date.min)
    moves = [
        _create_move(closes, index, day, next_day, last_day)
        for day, next_day in zip(trading_days, trading_days[1:])
    ]
    return [*moves, MissingReason.NO_NEXT_DAY]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 하루에 오르내릴 수 있는 폭은 30%다. 넘으면 새로 상장한 날이거나 주식 수가
# 바뀐 것이 가격에 반영되지 않은 날이다.
_DAILY_LIMIT = 0.301
# 이날 가격 제한폭이 15%에서 30%로 바뀌었다. 앞선 날과는 섞어 세지 않는다.
_LIMIT_START = date(2015, 6, 15)


def _create_move(
    closes: Mapping[date, float],
    index: Mapping[date, float],
    day: date,
    next_day: date,
    last_day: date,
) -> DayMove | MissingReason:
    if next_day > last_day:
        return MissingReason.NO_NEXT_DAY
    if next_day < _LIMIT_START:
        return MissingReason.BEFORE_START
    if day not in closes or next_day not in closes:
        return MissingReason.NO_PRICE
    stock_return = closes[next_day] / closes[day] - 1
    if abs(stock_return) > _DAILY_LIMIT:
        return MissingReason.OVER_LIMIT
    return DayMove(stock_return, index[next_day] / index[day] - 1)
