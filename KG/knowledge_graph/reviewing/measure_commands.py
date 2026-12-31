"""재는 명령. 재고, 떨어진 것까지 모두 적고, 보여 준다 (검증 17).

아무것도 바꾸지 않는다. 쓰기 시작하려면 approve로 승인해야 한다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.measuring.contest_runner import (
    choose_events,
    create_equal_graph,
    list_events,
)
from knowledge_graph.measuring.history import (
    check_real_exam_is_new,
    create_split_experiment,
    plan_split,
    read_last_proposal,
    read_splits,
)
from knowledge_graph.measuring.materials import Materials, read_materials
from knowledge_graph.measuring.outside_answers import write_titles
from knowledge_graph.measuring.periods import MOCK_EXAM, Period
from knowledge_graph.measuring.real_exam import (
    create_exam_experiments,
    take_real_exam,
)
from knowledge_graph.measuring.study import run_study
from knowledge_graph.measuring.study_plan import (
    plan_made_up_study,
    plan_study,
)
from knowledge_graph.measuring.study_records import (
    REAL,
    WHAT_PROPOSAL,
    create_study_experiments,
    find_criteria,
)
from knowledge_graph.moments import find_day
from knowledge_graph.prices.daily_prices import StockSource
from knowledge_graph.reviewing.study_texts import (
    describe_exam,
    describe_split,
    describe_study,
)
from knowledge_graph.storage.experiment_rows import (
    read_experiments,
    save_experiments,
)
from knowledge_graph.storage.source_reader import has_only_sample

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MeasureDesk:
    """`folder`는 사람과 주고받는 파일이 있는 곳이다. 저장소에 올리지 않는다."""

    connection: Connection
    prices: StockSource
    folder: Path
    at: int


def split_kind(desk: MeasureDesk, kind: str, day: date | None) -> list[str]:
    """과거 자료가 없는 종류의 기간을, 재기 전에 앞뒤로 나눠 적는다."""
    if has_only_sample(desk.connection):
        raise GraphError(
            "split: expected real data. made-up data is always split in the "
            "middle by itself"
        )
    split = plan_split(desk.connection, kind, day, find_day(desk.at))
    save_experiments(
        desk.connection, [create_split_experiment(split)], desk.at
    )
    return describe_split(split)


def measure(desk: MeasureDesk) -> list[str]:
    materials = _read_materials(desk)
    today = find_day(desk.at)
    plan = (
        plan_made_up_study(materials.records, today)
        if materials.is_made_up
        else plan_study(
            materials.records, read_splits(desk.connection), today
        )
    )
    study = run_study(materials, plan)
    experiments = create_study_experiments(materials, study)
    numbers = save_experiments(desk.connection, experiments, desk.at)
    return [
        *_warn_about_data(desk, materials),
        *describe_study(study, materials.parameters),
        "",
        f"지식.experiments에 {len(numbers)}줄을 적었다. 제안은 {numbers[-1]}"
        "번이다. 바뀔 것은 list에서 본다.",
    ]


def measure_real_exam(desk: MeasureDesk) -> list[str]:
    """한 번만 볼 수 있다. 볼 수 없으면 주가를 읽기도 전에 에러다."""
    check_real_exam_is_new(desk.connection)
    proposal = read_last_proposal(desk.connection)
    if proposal is None or proposal.values["data"] != REAL:
        raise GraphError(
            "real exam: expected a proposal measured with real data. "
            "run measure first"
        )
    materials = _read_materials(desk)
    if proposal.values["criteria"] != find_criteria(materials.parameters):
        raise GraphError(
            f"real exam: expected the criteria of proposal {proposal.number} "
            "but they changed after it. run measure again"
        )
    exam = take_real_exam(materials, proposal)
    experiments = create_exam_experiments(materials, exam)
    numbers = save_experiments(desk.connection, experiments, desk.at)
    return [
        f"진짜 시험이다. 제안 {proposal.number}번의 값으로 봤다. 다시 볼 수 "
        "없고, 보고 나서 고치지 않는다.",
        *describe_exam(exam),
        "",
        f"지식.experiments에 {len(numbers)}줄을 적었다.",
    ]


def write_question_titles(desk: MeasureDesk) -> list[str]:
    """바깥 AI에게 사람이 물어볼 제목. 우리가 부르지 않는다."""
    materials = _read_materials(desk)
    days = materials.records.stock_days.days
    everything = Period(MOCK_EXAM, days[0], days[-1])
    events = choose_events(
        materials,
        create_equal_graph(materials, {}),
        list_events(materials, everything),
    )
    path = desk.folder / _TITLE_FILE
    pick_count = materials.parameters.benchmark_pick_count
    count = write_titles(desk.connection, events, pick_count, path)
    return [
        f"{path}에 제목 {count}개를 적었다. 바깥 AI에게 검색 없이 묻고, 답을 "
        f"{desk.folder / _ANSWER_FILE}에 두면 measure가 함께 겨룬다.",
        "LS와 네이버의 기사 제목은 AI에 넣어도 되는지 답을 받지 못해 뺐다.",
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TITLE_FILE = "gpt_titles.json"
_ANSWER_FILE = "gpt_answers.json"


def _read_materials(desk: MeasureDesk) -> Materials:
    return read_materials(
        desk.connection, desk.prices, desk.at, desk.folder / _ANSWER_FILE
    )


def _warn_about_data(desk: MeasureDesk, materials: Materials) -> Sequence[str]:
    """모의고사는 가끔만 본다(명세 8.2). 몇 번째인지 알려 준다."""
    if materials.is_made_up:
        return [
            "주의: 지어낸 자료로 쟀다. 진짜 결과가 아니라서 승인할 수 없다.",
            "",
        ]
    proposals = read_experiments(desk.connection, WHAT_PROPOSAL)
    count = sum(item.values["data"] == REAL for item in proposals)
    return [
        f"모의고사 구간을 {count}번째 봤다. 자주 보면 거기에만 맞는 값을 "
        "고르게 된다.",
        "",
    ]
