"""`지식.parameters`만 읽는다. 그래프를 올리기 전에 쓴다 (검증 17)."""

from psycopg import Connection

from knowledge_graph.moments import convert_datetime
from knowledge_graph.parameters import (
    ParameterHistory,
    Parameters,
    ParameterValue,
)


def read_parameters(connection: Connection, at: int) -> Parameters:
    """그때 쓰는 값. 아직 아무것도 짓지 않았으면 시작값이다."""
    rows = connection.execute(
        "SELECT seq, name, value, starts_at FROM 지식.parameters"
    ).fetchall()
    history = ParameterHistory(
        [
            ParameterValue(seq, name, value, convert_datetime(starts_at))
            for seq, name, value, starts_at in rows
        ]
    )
    return history.find(at)
