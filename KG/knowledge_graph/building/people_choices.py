"""사람이 고른 것을 새 줄로 더한다(명세 5.3, 7.7, 13절) (검증 2, 17).

옛 줄은 고치지 않고, 지난 시각부터 쓰게 하지도 않는다. 그래서 고르기 전
시각으로 물은 답은 그대로다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from knowledge_graph.building.contract_book import read_contract_book
from knowledge_graph.building.known_time import create_live_clock
from knowledge_graph.building.strength_updates import (
    SUPPLY_SCALE,
    update_supply_strengths,
)
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import EVENT_KINDS
from knowledge_graph.moments import FOREVER, format_moment
from knowledge_graph.parameters import check_value
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.kind_rows import (
    KIND_CONFIRMED,
    KIND_DROPPED,
    KIND_MERGED,
    NumberedKind,
    append_event_kind,
    read_event_kinds,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Choice:
    """누가 왜 골랐는지. `starts_at`이 None이면 지금부터 쓴다."""

    approved_by: str
    reason: str
    starts_at: int | None = None


@dataclass(frozen=True)
class RelationStatus:
    """관계 종류 하나의 판정. `gap`은 관계 점수(점), `count`는 사건 수다."""

    name: str
    status: str
    gap: float | None
    count: int


def add_event_kind(
    workspace: Workspace, name: str, choice: Choice, meaning: str | None = None
) -> None:
    """넣기. 이때부터 전략 조건에 쓰고, AI가 고를 수 있는 종류가 된다.

    뜻은 AI에게 그대로 보여 주므로 사람이 다듬어 줄 수 있다.
    """
    changes = {"status": KIND_CONFIRMED, "merged_into": None}
    if meaning is not None:
        changes["meaning"] = meaning
    _append_event_kind(workspace, name, choice, changes)


def merge_event_kind(
    workspace: Workspace, name: str, target: str, choice: Choice
) -> None:
    """합치기. 화면에는 처음 붙은 이름이 남고 전략에는 `target`으로 준다."""
    found = _find_event_kind(workspace, target)
    if name == target or found.values.status != KIND_CONFIRMED:
        raise GraphError(
            f"event kind {name}: expected another confirmed kind to merge "
            f"into but got {target} ({found.values.status})"
        )
    changes = {"status": KIND_MERGED, "merged_into": found.number}
    _append_event_kind(workspace, name, choice, changes)


def drop_event_kind(workspace: Workspace, name: str, choice: Choice) -> None:
    """버리기. 이 종류의 사건은 화면에만 보인다."""
    changes = {"status": KIND_DROPPED, "merged_into": None}
    _append_event_kind(workspace, name, choice, changes)


def save_approved(
    workspace: Workspace,
    statuses: Sequence[RelationStatus],
    values: Mapping[str, Any],
    choice: Choice,
) -> None:
    """관계 종류의 상태와 파라미터를 한 묶음으로 바꾼다."""
    known_at = create_live_clock(workspace)()
    starts_at = _find_start(choice, known_at)
    for status in statuses:
        _check_relation_status(workspace, status, starts_at)
    for name, value in values.items():
        _check_parameter(workspace, name, value, starts_at)
    if SUPPLY_SCALE in values and starts_at != known_at:
        raise GraphError(
            f"parameter {SUPPLY_SCALE}: expected to start now because the "
            "strength is written on every contract. run it on that day"
        )
    with workspace.open_batch(known_at) as batch:
        for status in statuses:
            _append_relation_status(workspace, batch, status, choice, starts_at)
        for name, value in values.items():
            _save_parameter(batch, name, value, choice, starts_at)
        if SUPPLY_SCALE in values:
            workspace.sync(known_at)
            book = read_contract_book(
                workspace.connection, workspace.directory
            )
            update_supply_strengths(workspace, batch, book, known_at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 처음의 열다섯 가지는 명세에서 정했다
_FIXED_KINDS = frozenset(kind.name for kind in EVENT_KINDS)
# 마지막 시험까지 봐서, 2027년 자료가 쌓이기 전에는 다시 고르지 않는다
# (명세 13.1)
_LOCKED_START = "co_movement"


def _append_event_kind(
    workspace: Workspace,
    name: str,
    choice: Choice,
    changes: Mapping[str, Any],
) -> None:
    known_at = create_live_clock(workspace)()
    starts_at = _find_start(choice, known_at)
    kind = _find_event_kind(workspace, name)
    if name in _FIXED_KINDS:
        raise GraphError(
            f"event kind {name}: expected a kind that came from articles. "
            "the first fifteen are fixed by the spec"
        )
    _check_order(f"event kind {name}", kind.values.starts_at, starts_at)
    values = replace(
        kind.values,
        starts_at=starts_at,
        reason=choice.reason,
        approved_by=choice.approved_by,
        **changes,
    )
    with workspace.open_batch(known_at) as batch:
        append_event_kind(batch, kind.number, values)


def _find_start(choice: Choice, known_at: int) -> int:
    if not choice.approved_by.strip() or not choice.reason.strip():
        raise GraphError("choice: expected who approved it and the reason")
    if choice.starts_at is None:
        return known_at
    if choice.starts_at < known_at:
        raise GraphError(
            "choice: expected a start after now but got "
            f"{format_moment(choice.starts_at)}. past answers must not change"
        )
    return choice.starts_at


def _find_event_kind(workspace: Workspace, name: str) -> NumberedKind:
    kinds = read_event_kinds(workspace.connection)
    known = {kind.values.name: kind for kind in kinds}
    if name not in known:
        raise GraphError(f"event kind {name}: expected a known name")
    return known[name]


def _check_order(what: str, last_start: int, starts_at: int) -> None:
    """앞서 정해 둔 날보다 먼저 시작하면 그날 앞의 것으로 되돌아간다."""
    if starts_at < last_start:
        raise GraphError(
            f"{what}: expected a start at or after "
            f"{format_moment(last_start)}, when the last choice starts"
        )


def _check_relation_status(
    workspace: Workspace, status: RelationStatus, starts_at: int
) -> None:
    kinds = workspace.graph.relation_kinds
    place = kinds.find_place(status.name)
    if place is None:
        raise GraphError(f"relation kind {status.name}: expected a known name")
    last = kinds.find_row(place, FOREVER)
    _check_order(f"relation kind {status.name}", last.starts_at, starts_at)


def _check_parameter(
    workspace: Workspace, name: str, value: Any, starts_at: int
) -> None:
    check_value(name, value)
    if name.startswith(_LOCKED_START):
        raise GraphError(
            f"parameter {name}: expected another name. its last exam is over "
            "and it must wait for the data of 2027"
        )
    starts = [
        item.starts_at
        for item in workspace.graph.parameters.values
        if item.name == name
    ]
    _check_order(f"parameter {name}", max(starts, default=0), starts_at)


def _append_relation_status(
    workspace: Workspace,
    batch: ChangeBatch,
    status: RelationStatus,
    choice: Choice,
    starts_at: int,
) -> None:
    number = workspace.find_relation_kind(status.name)
    values = {
        "name": status.name,
        "status": status.status,
        "gap": status.gap,
        "count": status.count,
        "starts_at": starts_at,
        "reason": choice.reason,
        "approved_by": choice.approved_by,
    }
    batch.append("relation_kinds", number, values)


def _save_parameter(
    batch: ChangeBatch, name: str, value: Any, choice: Choice, starts_at: int
) -> None:
    values = {
        "name": name,
        "value": value,
        "starts_at": starts_at,
        "reason": choice.reason,
        "approved_by": choice.approved_by,
    }
    batch.create("parameters", values)
