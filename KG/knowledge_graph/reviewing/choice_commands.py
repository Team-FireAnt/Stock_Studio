"""사람이 고르는 명령. 고른 때부터만 달라진다 (검증 2, 17).

`지식`에 쓰는 프로그램은 하나뿐이라 builder를 먼저 꺼야 한다.
"""

import json
from collections.abc import Callable, Sequence
from contextlib import closing
from typing import Any

from psycopg import Connection

from knowledge_graph.building.people_choices import (
    Choice,
    add_event_kind,
    drop_event_kind,
    merge_event_kind,
    save_approved,
)
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.measuring.history import find_real_exam_day
from knowledge_graph.moments import find_day
from knowledge_graph.parameters import MEASURING_NAMES
from knowledge_graph.reviewing.proposals import choose_names, read_proposed
from knowledge_graph.storage.review_rows import resolve_item

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def add_kind(
    connection: Connection, name: str, meaning: str | None, choice: Choice
) -> list[str]:
    _change(connection, lambda it: add_event_kind(it, name, choice, meaning))
    return [f"{name}: 넣었다. {_describe_start(choice)} 전략 조건에 쓴다."]


def merge_kind(
    connection: Connection, name: str, target: str, choice: Choice
) -> list[str]:
    _change(connection, lambda it: merge_event_kind(it, name, target, choice))
    return [
        f"{name}: {target}에 합쳤다. {_describe_start(choice)} 전략에는 "
        f"{target}으로 주고, 화면에는 처음 붙은 이름이 남는다."
    ]


def drop_kind(connection: Connection, name: str, choice: Choice) -> list[str]:
    _change(connection, lambda it: drop_event_kind(it, name, choice))
    return [f"{name}: 버렸다. 이 종류의 사건은 화면에만 보인다."]


def resolve(connection: Connection, numbers: Sequence[int]) -> list[str]:
    """하나라도 없는 번호면 아무것도 적지 않는다."""
    with connection.transaction():
        counts = [
            resolve_item(connection, number, now()) for number in numbers
        ]
    return [
        f"{number}번: 같은 것 {count}줄을 확인한 것으로 적었다."
        for number, count in zip(numbers, counts, strict=True)
    ]


def approve(
    connection: Connection, number: int, names: Sequence[str], choice: Choice
) -> list[str]:
    """제안을 승인한다. 이름을 주면 그것만이다."""
    with closing(Workspace(connection, now())) as workspace:
        proposed = read_proposed(connection, workspace.graph, number)
        statuses, values = choose_names(proposed, names)
        save_approved(workspace, statuses, values, choice)
    approved = [*(status.name for status in statuses), *values]
    lines = [
        f"제안 {number}번에서 {', '.join(approved)}를 승인했다. "
        f"{_describe_start(choice)} 쓴다."
    ]
    if find_real_exam_day(connection) is None:
        lines.append("진짜 시험(2025~2026년)은 아직 보지 않았다.")
    return lines


def set_parameter(
    connection: Connection, name: str, text: str, choice: Choice
) -> list[str]:
    """제안 없이 사람이 값을 정한다."""
    value = _parse_value(text)
    _change(
        connection, lambda it: save_approved(it, (), {name: value}, choice)
    )
    lines = [f"{name}: {_describe_start(choice)} {value}를 쓴다."]
    if name in MEASURING_NAMES:
        lines.append(
            "주의: 재는 기준을 바꿨다. 앞에 잰 결과는 이제 쓰지 못하고 모두 "
            "처음부터 다시 재야 한다."
        )
    return lines


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _change(
    connection: Connection, run: Callable[[Workspace], None]
) -> None:
    """번호를 붙이는 자리를 잠깐 빌려 쓴다."""
    with closing(Workspace(connection, now())) as workspace:
        run(workspace)


def _describe_start(choice: Choice) -> str:
    if choice.starts_at is None:
        return "지금부터"
    return f"{find_day(choice.starts_at)}부터"


def _parse_value(text: str) -> Any:
    """숫자, 목록, 이름과 숫자의 짝을 JSON으로 적는다."""
    try:
        return json.loads(text)
    except ValueError as error:
        raise GraphError(
            f"value: expected JSON like 0.3 or [0.1, 0.2] but got {text!r}"
        ) from error
