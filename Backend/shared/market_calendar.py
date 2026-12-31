"""거래일과 장 구분. 시세 서버와 서비스 서버가 같은 답을 쓰게 한곳에 둔다."""

from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from shared import clock

OPEN_HOUR = 8  # NXT 장 시작 전 거래가 시작하는 때
CLOSE_HOUR = 20  # NXT 장 마감 뒤 거래가 끝나는 때
REGULAR_START = (9, 0)
REGULAR_END = (15, 40)  # 종가 거래가 15:30에서 늦게 찍히기도 해서 15:40까지 정규장으로 본다


@lru_cache(maxsize=1)
def _holidays() -> dict[date, str]:
    path = Path(__file__).with_name("holidays.json")
    days = json.loads(path.read_text(encoding="utf-8"))["days"]
    return {date.fromisoformat(day): name for day, name in days.items()}


def holiday_name(day: date) -> str | None:
    """쉬는 날이면 까닭, 거래일이면 None."""
    if day.weekday() >= 5:
        return "주말"
    if day in _holidays():
        return _holidays()[day] or "휴장일"
    return None


def is_trading_day(day: date) -> bool:
    return holiday_name(day) is None


def previous_trading_day(day: date) -> date:
    day -= timedelta(days=1)
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day


def next_trading_day(day: date) -> date:
    day += timedelta(days=1)
    while not is_trading_day(day):
        day += timedelta(days=1)
    return day


def latest_trading_day(seconds: float) -> date:
    """그 시각에 보여 줄 거래일. 거래일이라도 08:00 전이면 앞 거래일이다."""
    moment = clock.to_kst(seconds)
    day = moment.date()
    if is_trading_day(day) and moment.hour >= OPEN_HOUR:
        return day
    return previous_trading_day(day)


def trading_days(first: date, last: date) -> list[date]:
    days = []
    day = first
    while day <= last:
        if is_trading_day(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def session_at(seconds: float) -> str:
    """"pre" "regular" "after" "closed". 봉의 장 구분은 봉이 시작한 시각으로 정한다."""
    moment = clock.to_kst(seconds)
    if not is_trading_day(moment.date()):
        return "closed"
    clock_time = (moment.hour, moment.minute)
    if clock_time < (OPEN_HOUR, 0) or clock_time >= (CLOSE_HOUR, 0):
        return "closed"
    if clock_time < REGULAR_START:
        return "pre"
    if clock_time < REGULAR_END:
        return "regular"
    return "after"


def next_open(seconds: float) -> int:
    """닫혀 있을 때 다음에 열리는 시각."""
    moment = clock.to_kst(seconds)
    day = moment.date()
    if is_trading_day(day) and moment.hour < OPEN_HOUR:
        return clock.at(day, OPEN_HOUR)
    return clock.at(next_trading_day(day), OPEN_HOUR)
