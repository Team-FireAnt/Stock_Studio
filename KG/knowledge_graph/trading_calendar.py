"""거래일. 쉬는 날은 `Backend/shared/holidays.json`에서 읽는다."""

import json
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.settings import HOLIDAY_FILE

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class TradingCalendar:
    def __init__(self, holidays: Mapping[date, str]) -> None:
        self._holidays = dict(holidays)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < _SATURDAY and day not in self._holidays

    def find_next_day(self, day: date) -> date:
        """그날은 넣지 않은 다음 거래일."""
        return self._find_from(day + timedelta(days=1), 1)

    def find_previous_day(self, day: date) -> date:
        """그날은 넣지 않은 앞 거래일."""
        return self._find_from(day - timedelta(days=1), -1)

    def find_month_start(self, day: date) -> date:
        """그달의 첫 거래일."""
        return self._find_from(day.replace(day=1), 1)

    def find_days(self, first: date, last: date) -> list[date]:
        """양끝을 넣은 거래일."""
        count = (last - first).days + 1
        days = [first + timedelta(days=i) for i in range(max(0, count))]
        return [day for day in days if self.is_trading_day(day)]

    def _find_from(self, day: date, step: int) -> date:
        while not self.is_trading_day(day):
            day += timedelta(days=step)
        return day


def read_trading_calendar(path: Path = HOLIDAY_FILE) -> TradingCalendar:
    listed = json.loads(path.read_text(encoding="utf-8"))["days"]
    return TradingCalendar(
        {date.fromisoformat(day): name for day, name in listed.items()}
    )


def find_day_close(day: date) -> int:
    """하루 봉에 저녁 거래까지 든 종목의 종가가 정해지는 시각.

    그렇지 않은 종목은 `find_regular_close`다.
    """
    if day < _FIRST_EVENING_DAY:
        return find_regular_close(day)
    return find_day_start(day) + _EVENING_CLOSE


def find_regular_close(day: date) -> int:
    """정규장이 끝나는 시각."""
    return find_day_start(day) + _REGULAR_CLOSE


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SATURDAY = 5
_REGULAR_CLOSE = 15 * HOUR + HOUR // 2
_EVENING_CLOSE = 20 * HOUR
# 하루 봉의 종가가 KRX의 종가와 달라진 첫날. 넥스트레이드가 문을 연 날이다.
_FIRST_EVENING_DAY = date(2025, 3, 4)
