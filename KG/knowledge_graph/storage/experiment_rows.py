"""해 본 것과 그 결과(`지식.experiments`). 떨어진 것도 남긴다.

바뀐 것의 번호를 붙이지 않는 기록이라 `builder`가 켜져 있어도 적을 수 있다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.types.json import Jsonb

from knowledge_graph.errors import GraphError
from knowledge_graph.moments import convert_datetime, convert_moment

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Experiment:
    """`period`는 연습, 모의고사, 진짜 시험 가운데 하나다.

    `values`에는 어떤 자료로 어떤 값을 해 봤는지, `count`에는 몇 번 셌는지
    적는다. 아직 저장하지 않았으면 `number`와 `ran_at`이 0이다.
    """

    what: str
    period: str
    values: Mapping[str, Any]
    result: Mapping[str, Any]
    count: int
    number: int = 0
    ran_at: int = 0


def save_experiments(
    connection: Connection, experiments: Sequence[Experiment], ran_at: int
) -> list[int]:
    """한 묶음으로 넣고, 준 순서대로 번호를 돌려준다."""
    with connection.transaction():
        method_no = _find_method_no(connection, ran_at)
        return [
            _insert(connection, experiment, ran_at, method_no)
            for experiment in experiments
        ]


def read_experiments(connection: Connection, what: str) -> list[Experiment]:
    """먼저 한 것부터."""
    rows = connection.execute(
        "SELECT what, period, values, result, count, id, ran_at "
        "FROM 지식.experiments WHERE what = %s ORDER BY id",
        [what],
    ).fetchall()
    return [
        Experiment(*columns, ran_at=convert_datetime(ran_at))
        for *columns, ran_at in rows
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_method_no(connection: Connection, at: int) -> int:
    """그때 점수를 계산하던 방법."""
    row = connection.execute(
        "SELECT method_no FROM 지식.methods WHERE starts_at <= %s "
        "ORDER BY starts_at DESC, method_no DESC LIMIT 1",
        [convert_moment(at)],
    ).fetchone()
    if row is None:
        raise GraphError(
            "지식.methods: expected a method but it is empty. "
            "build the graph first"
        )
    return row[0]


def _insert(
    connection: Connection, experiment: Experiment, ran_at: int, method_no: int
) -> int:
    row = connection.execute(
        "INSERT INTO 지식.experiments "
        "(ran_at, what, period, values, method_no, result, count) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        [
            convert_moment(ran_at),
            experiment.what,
            experiment.period,
            Jsonb(experiment.values),
            method_no,
            Jsonb(experiment.result),
            experiment.count,
        ],
    ).fetchone()
    return row[0]
