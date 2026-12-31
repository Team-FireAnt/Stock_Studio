"""종류, 계산법, 파라미터의 시작값을 한 번 넣는다."""

from dataclasses import asdict, fields
from typing import Any

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.kinds import (
    EVENT_KINDS,
    KIND_CHECKING,
    RELATION_KINDS,
)
from knowledge_graph.parameters import START_VALUES_BEGIN, Parameters
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.kind_rows import (
    KIND_CONFIRMED,
    KindValues,
    create_event_kind,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

METHOD_NO = 1


def save_start_values(workspace: Workspace) -> None:
    """이미 있는 것은 건드리지 않는다. 새로 생긴 이름만 넣는다."""
    with workspace.open_batch(START_VALUES_BEGIN) as batch:
        _save_event_kinds(workspace, batch)
        _save_relation_kinds(workspace, batch)
        _save_method(workspace, batch)
        _save_parameters(workspace, batch)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_REASON = "명세 13절의 시작값"
_APPROVED_BY = "명세"


def _save_event_kinds(workspace: Workspace, batch: ChangeBatch) -> None:
    known = set(workspace.graph.event_kinds.names)
    for kind in EVENT_KINDS:
        if kind.name not in known:
            values = KindValues(
                name=kind.name,
                meaning=kind.meaning,
                status=KIND_CONFIRMED,
                starts_at=START_VALUES_BEGIN,
            )
            create_event_kind(batch, values)


def _save_relation_kinds(workspace: Workspace, batch: ChangeBatch) -> None:
    """아직 하나도 재지 않아서 모두 "확인 중"으로 시작한다(명세 7.7)."""
    known = set(workspace.graph.relation_kinds.names)
    for kind in RELATION_KINDS:
        if kind.name not in known:
            values = {
                "name": kind.name,
                "status": KIND_CHECKING,
                "starts_at": START_VALUES_BEGIN,
            }
            batch.create("relation_kinds", values)


def _save_method(workspace: Workspace, batch: ChangeBatch) -> None:
    known = {method.method_no for method in workspace.graph.methods}
    if METHOD_NO in known:
        return
    values = {
        "method_no": METHOD_NO,
        "what": "연관 점수(명세 8.1)",
        "starts_at": START_VALUES_BEGIN,
        "reason": "처음 만든 방법",
    }
    batch.append("methods", METHOD_NO, values)


def _save_parameters(workspace: Workspace, batch: ChangeBatch) -> None:
    known = workspace.graph.parameters.names
    start_values: dict[str, Any] = asdict(Parameters())
    for item in fields(Parameters):
        if item.name not in known:
            values = {
                "name": item.name,
                "value": start_values[item.name],
                "starts_at": START_VALUES_BEGIN,
                "reason": f"{_REASON}. {item.metadata['meaning']}",
                "approved_by": _APPROVED_BY,
            }
            batch.create("parameters", values)
