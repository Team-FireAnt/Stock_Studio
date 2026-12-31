"""앞에 잰 것을 보고 정하는 것. 나누는 날, 진짜 시험, 마지막 제안.

재고 나서 유리하게 고르는 일을 막는다(명세 7.7, 8.2).
"""

from datetime import date

from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.measuring.periods import (
    PRACTICE,
    REAL_EXAM,
    SPLIT_KINDS,
)
from knowledge_graph.measuring.study_plan import Split, find_middle_day
from knowledge_graph.measuring.study_records import (
    REAL,
    WHAT_KIND,
    WHAT_PROPOSAL,
    WHAT_SPLIT,
)
from knowledge_graph.moments import convert_datetime, find_day
from knowledge_graph.storage.experiment_rows import (
    Experiment,
    read_experiments,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def plan_split(
    connection: Connection, kind: str, split_day: date | None, today: date
) -> Split:
    """날을 주지 않으면 모은 기간의 한가운데다. 앞으로 올 날이어도 된다."""
    if kind not in SPLIT_KINDS:
        raise GraphError(
            f"relation kind {kind}: expected one of {SPLIT_KINDS}. the others "
            "use the periods written in the spec"
        )
    first = _find_first_day(connection, kind)
    if first is None:
        raise GraphError(f"relation kind {kind}: expected relations to split")
    chosen = find_middle_day(first, today) if split_day is None else split_day
    if chosen <= first:
        raise GraphError(
            f"split day: expected a day after {first}, when {kind} starts, "
            f"but got {chosen}"
        )
    is_measured = any(
        item.values["kind"] == kind and item.values["data"] == REAL
        for item in read_experiments(connection, WHAT_KIND)
    )
    return Split(kind, first, chosen, is_late=is_measured)


def create_split_experiment(split: Split) -> Experiment:
    """재기 전에 적어 두는 줄이라 결과가 없다."""
    return Experiment(
        what=WHAT_SPLIT,
        period=PRACTICE,
        values={
            "data": REAL,
            "kind": split.kind,
            "first_day": split.first_day.isoformat(),
            "split_day": split.split_day.isoformat(),
            "is_late": split.is_late,
        },
        result={},
        count=0,
    )


def read_splits(connection: Connection) -> dict[str, Split]:
    """종류마다 마지막으로 정한 것."""
    return {
        item.values["kind"]: Split(
            kind=item.values["kind"],
            first_day=date.fromisoformat(item.values["first_day"]),
            split_day=date.fromisoformat(item.values["split_day"]),
            is_late=item.values["is_late"],
        )
        for item in read_experiments(connection, WHAT_SPLIT)
    }


def check_real_exam_is_new(connection: Connection) -> None:
    """진짜 시험은 한 번만 본다. 이미 봤으면 에러다."""
    taken = find_real_exam_day(connection)
    if taken is not None:
        raise GraphError(
            f"real exam: expected to see it only once but it was taken on "
            f"{taken}. test again with the data that piles up from 2027"
        )


def find_real_exam_day(connection: Connection) -> date | None:
    """아직 보지 않았으면 None이다."""
    for item in read_experiments(connection, WHAT_KIND):
        if item.period == REAL_EXAM and item.values["data"] == REAL:
            return find_day(item.ran_at)
    return None


def read_last_proposal(connection: Connection) -> Experiment | None:
    proposals = read_experiments(connection, WHAT_PROPOSAL)
    return proposals[-1] if proposals else None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_first_day(connection: Connection, kind: str) -> date | None:
    """그 종류를 처음 안 날."""
    row = connection.execute(
        "SELECT min(r.known_at) FROM 지식.relations r "
        "JOIN 지식.relation_kinds k ON k.id = r.kind_id AND k.seq = k.id "
        "WHERE k.name = %s",
        [kind],
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return find_day(convert_datetime(row[0]))
