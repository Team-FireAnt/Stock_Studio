"""자료가 있는 기간을 열고 닫는다 (검증 4, 9, 25)."""

from dataclasses import dataclass, replace

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.coverage import CoverageRow
from knowledge_graph.graph.graph import NOTHING
from knowledge_graph.moments import FOREVER
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.coverage_rows import CoverageVersion

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CoverageStart:
    """`company`는 회사의 번호다. None이면 그 자료 전체의 기간이다."""

    data: str
    source: str
    starts_at: int
    company: int | None = None
    is_complete: bool = True


def has_open_coverage(workspace: Workspace, start: CoverageStart) -> bool:
    """같은 자료를 같은 곳에서 받는 기간이 아직 열려 있는가."""
    return _find_open(workspace, start) is not None


def open_coverage(
    workspace: Workspace,
    batch: ChangeBatch,
    start: CoverageStart,
    known_at: int,
) -> None:
    """이미 열려 있으면 그대로 둔다."""
    if _find_open(workspace, start) is None:
        batch.create("coverage", _create_values(start, known_at, None))


def close_coverage(
    workspace: Workspace,
    batch: ChangeBatch,
    start: CoverageStart,
    ends_at: int,
    known_at: int,
) -> None:
    """수집이 끊긴 시각에 닫는다. 다시 붙으면 새로 연다."""
    row = _find_open(workspace, start)
    if row is None:
        return
    opened = replace(
        start, starts_at=row.starts_at, is_complete=row.is_complete
    )
    values = _create_values(opened, known_at, max(ends_at, row.starts_at))
    batch.append("coverage", row.number, values)


def restore_coverage(workspace: Workspace, version: CoverageVersion) -> None:
    """다시 지을 때 앞서 적어 둔 줄을 그대로 옮긴다."""
    company = None
    if version.code is not None:
        company = workspace.find_company_number(version.code)
        if company is None:
            return
    start = CoverageStart(
        data=version.data,
        source=version.source,
        starts_at=version.starts_at,
        company=company,
        is_complete=version.is_complete,
    )
    row = _find_open(workspace, start)
    values = _create_values(start, version.known_at, version.ends_at)
    with workspace.open_batch(version.known_at) as batch:
        if row is None:
            batch.create("coverage", values)
        else:
            batch.append("coverage", row.number, values)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_open(
    workspace: Workspace, start: CoverageStart
) -> CoverageRow | None:
    graph = workspace.graph
    place = NOTHING
    if start.company is not None:
        place = graph.companies.find_by_number(start.company)
    for row in graph.coverage.find_rows(start.data, place):
        if row.source == start.source and row.ends_at == FOREVER:
            return row
    return None


def _create_values(
    start: CoverageStart, known_at: int, ends_at: int | None
) -> dict[str, object]:
    return {
        "known_at": known_at,
        "company_id": start.company,
        "data": start.data,
        "source": start.source,
        "starts_at": start.starts_at,
        "ends_at": ends_at,
        "complete": start.is_complete,
    }
