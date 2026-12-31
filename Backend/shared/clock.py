"""서버의 시각. 모든 프로그램은 여기의 now()만 쓴다.

시험할 때는 CLOCK_OFFSET_SECONDS로 장이 열린 날의 시각을 흉내 낸다. 운영에서는 0이다.
"""

from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9), "KST")


def offset_seconds() -> float:
    return float(os.environ.get("CLOCK_OFFSET_SECONDS") or 0)


def now() -> float:
    """지금(Unix 초)."""
    return time.time() + offset_seconds()


def now_kst() -> datetime:
    return datetime.fromtimestamp(now(), KST)


def today() -> date:
    return now_kst().date()


def to_kst(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, KST)


def day_start(day: date) -> int:
    """그날 한국 시각 0시(Unix 초)."""
    return int(datetime(day.year, day.month, day.day, tzinfo=KST).timestamp())


def at(day: date, hour: int, minute: int = 0, second: int = 0) -> int:
    """그날 한국 시각 hour:minute:second(Unix 초)."""
    return day_start(day) + hour * 3600 + minute * 60 + second
