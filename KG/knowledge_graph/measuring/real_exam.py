"""진짜 시험. 2025~2026년으로 한 번만 본다(명세 8.2).

보고 나면 고치지 않는다. 떨어지면 새로 쌓인 자료로 다시 시험한다.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from knowledge_graph.errors import GraphError
from knowledge_graph.measuring.contest import ContestResult
from knowledge_graph.measuring.contest_runner import (
    LEARNED_NAMES,
    OutsideContest,
    compete,
    compete_outside,
)
from knowledge_graph.measuring.kind_result import PeriodResult, measure_kinds
from knowledge_graph.measuring.materials import Materials
from knowledge_graph.measuring.periods import REAL_PERIOD, UNSEEN_KINDS
from knowledge_graph.measuring.study_records import (
    create_contest_experiments,
    create_kind_experiments,
    describe_conditions,
)
from knowledge_graph.storage.experiment_rows import Experiment

# 이 구간에만 있는 한계
EXAM_LIMITS = (
    "이 구간의 다른 숫자를 이미 봤다. 공시한 회사 자신의 움직임은 합격선을 "
    "정할 때, 2026년 공급계약 공시 뒤 고객사의 움직임(1분~3거래일, 314건)은 "
    "파급력의 기간을 정할 때 봤다. 2027년 자료가 쌓이면 한 번 더 확인한다",
    "2025-03-04부터 2025-03-31까지의 날이 걸린 사건은 세지 않았다. 저녁 거래가 "
    "종가에 든 종목이 그사이에 차츰 늘었는데, 종목마다 언제부터인지 모른다",
    "2025-04-01부터는 그 종목들이 모두 들어 있다고 보았다. 더 늦게 들어간 "
    "종목은 그 전까지 15:30 뒤에 낸 공시를 하루 일찍 세었다",
)


@dataclass(frozen=True)
class RealExam:
    """`learned`는 시험에 쓴 값이다. 마지막 제안을 승인하면 쓰게 될 것이다."""

    results: Mapping[str, PeriodResult]
    learned: Mapping[str, Any]
    contest: ContestResult
    outside: OutsideContest | None


def take_real_exam(materials: Materials, proposal: Experiment) -> RealExam:
    """보기 전에 제안까지 끝나 있어야 한다. 보고 나서 고르면 시험이 아니다."""
    if materials.is_made_up:
        raise GraphError("real exam: expected real data but got made-up data")
    if not materials.evening_codes:
        raise GraphError(
            "real exam: expected stocks that traded before 09:00 in "
            "candles_minute but found none. without them the day of evening "
            "news is unknown"
        )
    parameters = materials.parameters
    now = {name: getattr(parameters, name) for name in LEARNED_NAMES}
    learned = {**now, **proposal.values["values"]}
    results = measure_kinds(
        materials.records,
        materials.old_records,
        REAL_PERIOD,
        UNSEEN_KINDS,
        parameters.confidence_width,
    )
    rules = materials, REAL_PERIOD, learned, proposal.result["judged"]
    return RealExam(
        results=results,
        learned=learned,
        contest=compete(*rules),
        outside=compete_outside(*rules),
    )


def create_exam_experiments(
    materials: Materials, exam: RealExam
) -> list[Experiment]:
    conditions = describe_conditions(materials)
    limits = [*conditions["limits"], *EXAM_LIMITS]
    conditions = {**conditions, "limits": limits}
    return [
        *create_kind_experiments(
            conditions,
            {kind: (part,) for kind, part in exam.results.items()},
        ),
        *create_contest_experiments(
            conditions, REAL_PERIOD, exam.learned, exam.contest, exam.outside
        ),
    ]
