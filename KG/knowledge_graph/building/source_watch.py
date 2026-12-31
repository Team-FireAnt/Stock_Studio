"""수집이 끊기거나 읽기가 밀리면 그 자료의 기간을 닫는다 (검증 9, 25).

닫힌 동안의 답은 "소식 없음"이 아니라 "모름"이다. 다시 붙고 밀린 것을 다
읽으면 그때부터 새 기간을 연다.
"""

from collections.abc import Mapping, Sequence

from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    close_coverage,
    has_open_coverage,
    open_coverage,
)
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.coverage import NEWS
from knowledge_graph.moments import convert_seconds
from knowledge_graph.sources.collector_runner import SourceStatus
from knowledge_graph.storage.waiting_rows import find_last_received


class SourceWatch:
    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    def close_all(self, statuses: Sequence[SourceStatus], at: int) -> None:
        """켤 때와 끌 때 부른다. 꺼져 있는 동안은 받은 것이 없어 모른다."""
        for status in statuses:
            last = status.last_good_at or find_last_received(
                self._workspace.connection, status.source
            )
            for data in status.data:
                self._close(data, status.source, at if last is None else last)

    def check(
        self,
        statuses: Sequence[SourceStatus],
        unread: Mapping[str, int],
        at: int,
    ) -> None:
        """`unread`는 곳마다, 못 읽은 기사 가운데 가장 먼저 온 때다."""
        parameters = self._workspace.graph.parameters.find(at)
        silence = convert_seconds(parameters.source_silence_seconds)
        lag = convert_seconds(parameters.news_lag_unknown_seconds)
        late = {
            source: received_at
            for source, received_at in unread.items()
            if at - received_at > lag
        }
        for status in statuses:
            self._check_source(status, late.get(status.source), silence, at)
        for source in self._find_other_sources(statuses):
            self._check_lag(source, late.get(source), at)

    def _check_source(
        self,
        status: SourceStatus,
        late_from: int | None,
        silence: int,
        at: int,
    ) -> None:
        last_good = status.last_good_at
        if last_good is None:
            return
        for data in status.data:
            breaks = [last_good] if at - last_good > silence else []
            if data == NEWS and late_from is not None:
                breaks.append(late_from)
            if breaks:
                self._close(data, status.source, min(breaks))
            else:
                self._open(data, status.source, at)

    def _find_other_sources(
        self, statuses: Sequence[SourceStatus]
    ) -> list[str]:
        """뉴스를 다른 프로그램이 넣어 주는 곳. 기간이 적힌 적이 있어야 한다."""
        rows = self._workspace.graph.coverage.find_rows(NEWS)
        own = {status.source for status in statuses}
        return sorted({row.source for row in rows} - own)

    def _check_lag(self, source: str, late_from: int | None, at: int) -> None:
        """끊겼는지는 넣어 주는 프로그램만 안다. 여기서는 밀린 것만 본다."""
        if late_from is None:
            self._open(NEWS, source, at)
        else:
            self._close(NEWS, source, late_from)

    def _close(self, data: str, source: str, ends_at: int) -> None:
        """이미 닫혀 있으면 그대로 둔다."""
        workspace = self._workspace
        start = CoverageStart(data, source, ends_at)
        if not has_open_coverage(workspace, start):
            return
        known_at = max(ends_at, workspace.view.at)
        with workspace.open_batch(known_at) as batch:
            close_coverage(workspace, batch, start, ends_at, known_at)

    def _open(self, data: str, source: str, at: int) -> None:
        workspace = self._workspace
        start = CoverageStart(data, source, at)
        if not has_open_coverage(workspace, start):
            with workspace.open_batch(at) as batch:
                open_coverage(workspace, batch, start, at)
