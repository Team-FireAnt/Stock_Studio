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
    "2025~2026년의 다른 숫자(공시한 회사 자신의 움직임)는 합격선을 정할 때 "
    "이미 봤다. 이어진 회사의 숫자는 보지 않았다. 2027년 자료가 쌓이면 한 번 "
    "더 확인한다",
    "2025년 3월부터 하루 봉의 종가는 20:00의 값인데 하루를 15:30에서 갈랐다. "
    "15:30 뒤의 공시로 그날 저녁에 움직인 것은 세지 못했다",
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
    parameters = materials.parameters
    now = {name: getattr(parameters, name) for name in LEARNED_NAMES}
    learned = {**now, **proposal.values["values"]}
    results = measure_kinds(
        materials.records,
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
