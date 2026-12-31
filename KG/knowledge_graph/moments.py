"""시각을 바꾸는 함수.

안에서는 시각을 모두 1970년부터 센 마이크로초(정수)로 다룬다. DB의 시각과
똑같이 견줄 수 있고, 배열에 빽빽하게 담긴다.
"""

import math
from datetime import date, datetime, timedelta, timezone

from knowledge_graph.errors import GraphError

KST = timezone(timedelta(hours=9), "KST")
SECOND = 1_000_000
HOUR = 3_600 * SECOND
DAY = 24 * HOUR
FOREVER = 2**62


def convert_datetime(value: datetime) -> int:
    """시간대가 없는 시각은 어느 나라 시각인지 알 수 없어 받지 않는다."""
    if value.tzinfo is None:
        raise GraphError(f"time: expected a time zone but got {value}")
    elapsed = value - datetime.fromtimestamp(0, timezone.utc)
    return elapsed // timedelta(microseconds=1)


def convert_moment(moment: int) -> datetime:
    """한국 시각으로 돌려준다."""
    seconds, rest = divmod(moment, SECOND)
    whole = datetime.fromtimestamp(seconds, KST)
    return whole.replace(microsecond=rest)


def convert_seconds(seconds: float) -> int:
    return round(seconds * SECOND)


def count_seconds(moment: int) -> int:
    """Unix 초. 올림한다. 내림하면 알기 전의 시각이 되어 버린다."""
    return math.ceil(moment / SECOND)


def format_moment(moment: int) -> str:
    """`2026-05-20T10:00:08+09:00`. 위와 같은 까닭으로 초를 올림한다."""
    return convert_moment(count_seconds(moment) * SECOND).isoformat()


def parse_moment(text: str) -> int:
    """`2026-05-20T15:30:00+09:00`이나 Unix 초를 읽는다."""
    # 주소에 그대로 적은 +는 빈칸으로 바뀌어 온다
    cleaned = text.strip().replace(" ", "+")
    try:
        if cleaned.lstrip("-").isdigit():
            # 날짜로 적을 수 없는 큰 숫자는 여기서 걸린다
            return convert_datetime(convert_moment(int(cleaned) * SECOND))
        return convert_datetime(datetime.fromisoformat(cleaned))
    except (ValueError, OverflowError) as error:
        raise GraphError(
            f"time: expected ISO 8601 or Unix seconds but got {text!r}"
        ) from error


def find_day(moment: int) -> date:
    """그 시각의 한국 날짜."""
    return convert_moment(moment).date()


def find_day_start(day: date) -> int:
    """그날 한국 시각 0시."""
    return convert_datetime(datetime(day.year, day.month, day.day, tzinfo=KST))
