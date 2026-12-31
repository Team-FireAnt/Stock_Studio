"""자료를 아는지 모르는지가 바뀐 것을 전략에 준다 (검증 9, 25).

화면은 끊겼던 때를 나중에 안 것까지 반영해 답하지만, 전략에는 그때 알던
대로 준다. 그래야 백테스트가 실시간과 같아진다.
"""

from collections.abc import Callable, Iterator

from knowledge_graph.graph.coverage import CoverageRow, CoverageTable
from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.moments import FOREVER
from knowledge_graph.strategies.changes import CoverageChange

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_coverage_changes(
    graph: Graph, is_wanted: Callable[[CoverageRow], bool]
) -> Iterator[CoverageChange]:
    """고른 줄마다. 전체의 기간이 바뀌면 회사의 것도 다시 알린다."""
    table = CoverageTable()
    for row in _sort_rows(graph):
        table.add([row])
        if is_wanted(row):
            yield from _create_changes(table, row)


def create_coverage_state(graph: Graph, at: int) -> list[CoverageChange]:
    """`at`까지 안 것으로 본, 자료와 회사마다의 마지막 모습."""
    latest = {
        (change.data, change.company): change
        for change in create_coverage_changes(
            graph, lambda row: row.known_at <= at
        )
    }
    return list(latest.values())


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _sort_rows(graph: Graph) -> list[CoverageRow]:
    return sorted(
        graph.coverage.history, key=lambda row: (row.known_at, row.seq)
    )


def _create_changes(
    table: CoverageTable, row: CoverageRow
) -> Iterator[CoverageChange]:
    for data, company in table.targets:
        if data == row.data and row.company in (company, NOTHING):
            yield _create_change(table, row, company)


def _create_change(
    table: CoverageTable, row: CoverageRow, company: int
) -> CoverageChange:
    at = row.known_at
    opened = table.find_open_row(row.data, at, company)
    return CoverageChange(
        no=row.seq,
        at=at,
        data=row.data,
        company=None if company == NOTHING else company,
        is_known=opened is not None,
        since=(
            _find_closed_at(table, row.data, at, company)
            if opened is None
            else opened.starts_at
        ),
    )


def _find_closed_at(
    table: CoverageTable, data: str, at: int, company: int
) -> int:
    """마지막으로 끊긴 시각. 아직 시작한 적이 없으면 그 줄을 안 때다."""
    ends = [
        period.ends_at
        for period in table.find_periods(data, at, company)
        if period.ends_at < FOREVER
    ]
    return max(ends, default=at)
