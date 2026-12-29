"""관계를 언제부터 언제까지 보여 줄지 계산한다. (검증 4, 8, 9)"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 서버의 시간대가 달라도 결과가 같도록 한국 시간으로 고정한다.
KOREA_TIME = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class ContractPeriod:
    """known_at부터 valid_until 날이 끝날 때까지 보인다."""

    known_at: datetime
    valid_until: date


def calculate_known_at(
    disclosed_on: date,
    disclosed_time: time | None = None,
    received_at: datetime | None = None,
) -> datetime:
    """받은 시각, 나온 시각 순서로 쓴다. 둘 다 모르면 다음 날 0시다."""
    if received_at is not None:
        moment = received_at
    elif disclosed_time is not None:
        moment = datetime.combine(disclosed_on, disclosed_time, KOREA_TIME)
    else:
        return _find_next_midnight(disclosed_on)
    # 분까지만 알아서 14:33:59에 나왔을 수도 있다. 미리 알지 않게 미룬다.
    return moment + timedelta(minutes=1)


def create_contract_period(
    known_at: datetime, contract_end: date | None
) -> ContractPeriod | None:
    """공시에 계약 종료일이 없으면 None. 기간을 짐작하지 않는다."""
    if contract_end is None:
        return None
    return ContractPeriod(known_at, contract_end)


def calculate_hidden_at(period: ContractPeriod) -> datetime:
    """이 시각부터 보이지 않는다."""
    return _find_next_midnight(period.valid_until)


def is_visible(period: ContractPeriod, at: datetime) -> bool:
    """at에는 시간대가 있어야 한다. 없으면 TypeError."""
    return period.known_at <= at < calculate_hidden_at(period)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_next_midnight(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time(), KOREA_TIME)
