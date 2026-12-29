"""공시가 나온 시각으로, 그 공시가 들어간 하루를 찾는다. (검증 42)"""

from bisect import bisect_right
from collections.abc import Sequence
from datetime import date, time
from pathlib import Path

from knowledge_graph.price_reaction.errors import PriceError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def read_disclosure_times(path: Path) -> dict[str, time]:
    """공시 번호 → 나온 시각. 분까지만 안다."""
    if not path.exists():
        raise PriceError(f"expected time file but not found: {path.name}")
    times: dict[str, time] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        try:
            disclosure_id, text = line.split("\t")
            times[disclosure_id] = time.fromisoformat(text)
        except ValueError as error:
            raise PriceError(
                f"{path.name}:{number}: expected an id and a time"
                f" but got {line!r}"
            ) from error
    return times


def find_closing_time(day: date) -> time:
    """그날 정규장이 끝난 시각."""
    if day in _LATE_CLOSES:
        return _LATE_CLOSES[day]
    return time(15, 30) if day >= _LONGER_DAY_START else time(15, 0)


def find_move_position(
    trading_days: Sequence[date], disclosed_on: date, disclosed_time: time
) -> int | None:
    """공시가 들어간 움직임의 자리. 앞선 거래일이 없으면 None.

    자리 i는 i번째 거래일 종가에서 다음 거래일 종가까지다. 장이 끝나기 전에
    나온 공시는 전날 종가에서, 끝난 뒤에 나온 공시는 그날 종가에서 시작한다.
    """
    position = bisect_right(trading_days, disclosed_on) - 1
    if position < 0:
        return None
    is_trading_day = trading_days[position] == disclosed_on
    if is_trading_day and disclosed_time < find_closing_time(disclosed_on):
        position -= 1
    return position if position >= 0 else None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 이날부터 정규장이 30분 길어졌다.
_LONGER_DAY_START = date(2016, 8, 1)

# 수능일에는 한 시간 늦게 열고 한 시간 늦게 끝난다.
_LATE_CLOSES = {date(2015, 11, 12): time(16, 0)} | {
    day: time(16, 30) for day in (
        date(2016, 11, 17), date(2017, 11, 23), date(2018, 11, 15),
        date(2019, 11, 14), date(2020, 12, 3), date(2021, 11, 18),
        date(2022, 11, 17), date(2023, 11, 16), date(2024, 11, 14),
        date(2025, 11, 13), date(2026, 11, 19),
    )
}
