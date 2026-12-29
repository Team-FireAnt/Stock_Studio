"""같이 움직임에 쓴 값의 기록. 값을 바꾸면 줄을 더한다. (검증 31)

고른 방법과 시험 결과는 decisions/parameter.md의 1부에 있다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from knowledge_graph.co_movement.link_score import LinkParameters
from knowledge_graph.price_reaction.errors import PriceError


@dataclass(frozen=True)
class ParameterRecord:
    """effective_on부터 쓴다.

    chosen_until은 값을 고를 때 본 자료의 마지막 날이고 effective_on보다
    앞서야 한다. decided_on은 이 줄을 실제로 적은 날이다. 그보다 앞선 달의
    선은 그때 자료로 고른 값이라도 계산은 나중에 한 것이다.
    """

    number: int
    parameters: LinkParameters
    chosen_until: date
    effective_on: date
    decided_on: date


# 있던 줄은 고치지 않는다. 옛날에 그은 선이 어떤 값으로 그었는지 남아야 한다.
# 기간은 해마다 그 전해까지의 자료만으로 choose.py가 고른 것이고, 기준값은
# 사람이 정했다. 2017년까지는 고를 자료가 모자라 값이 없다.
PARAMETER_HISTORY = (
    ParameterRecord(
        1, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2017, 12, 31), effective_on=date(2018, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        2, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2018, 12, 31), effective_on=date(2019, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        3, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2019, 12, 31), effective_on=date(2020, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        4, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2020, 12, 31), effective_on=date(2021, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        5, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2021, 12, 31), effective_on=date(2022, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        6, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2022, 12, 31), effective_on=date(2023, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        7, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2023, 12, 31), effective_on=date(2024, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
    ParameterRecord(
        8, LinkParameters(window=120, threshold=0.3),
        chosen_until=date(2024, 12, 31), effective_on=date(2025, 1, 1),
        decided_on=date(2026, 12, 29),
    ),
)


def find_record(
    history: Sequence[ParameterRecord], day: date
) -> ParameterRecord:
    """그날 쓰던 값. 첫 값보다 앞선 날이면 PriceError."""
    used = [record for record in history if record.effective_on <= day]
    if not used:
        raise PriceError(f"expected a parameter for {day} but got none")
    return max(used, key=lambda record: record.effective_on)
