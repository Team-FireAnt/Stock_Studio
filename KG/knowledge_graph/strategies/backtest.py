"""백테스트에 줄 것 한 벌(명세 9.4) (검증 8, 15, 25)."""

from collections.abc import Iterable
from dataclasses import dataclass

from knowledge_graph.graph.coverage import NEWS
from knowledge_graph.graph.graph import Graph
from knowledge_graph.strategies.changes import Change, EventChange
from knowledge_graph.strategies.feed import create_state, find_period_changes

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class UnknownPeriod:
    """자료가 없던 때. 결과에 함께 알려야 한다."""

    data: str
    starts_at: int
    ends_at: int


@dataclass(frozen=True)
class Backtest:
    """`state`를 넣은 복사본에 `changes`를 시각에 맞춰 차례로 넣는다."""

    state: tuple[Change, ...]
    changes: tuple[Change, ...]
    unknown_periods: tuple[UnknownPeriod, ...]
    has_summary_only: bool


def create_backtest(
    graph: Graph, first: int, last: int, datas: Iterable[str] = (NEWS,)
) -> Backtest:
    """`datas`는 전략이 조건으로 쓰는 자료다. 없던 때를 찾아 알린다."""
    state = create_state(graph, first, is_backtest=True).changes
    changes = find_period_changes(graph, first, last).changes
    periods = [
        period
        for data in datas
        for period in find_unknown_periods(graph, data, first, last)
    ]
    return Backtest(
        state=state,
        changes=changes,
        unknown_periods=tuple(periods),
        has_summary_only=any(map(_is_summary_only, (*state, *changes))),
    )


def find_unknown_periods(
    graph: Graph, data: str, first: int, last: int
) -> list[UnknownPeriod]:
    """나중에 알게 된 끊긴 때까지 넣는다. 그때는 몰랐어도 알려야 한다."""
    periods = graph.coverage.find_periods(data, last)
    unknown, end = [], first
    for row in sorted(periods, key=lambda row: row.starts_at):
        if row.starts_at > end:
            stop = min(row.starts_at, last)
            unknown.append(UnknownPeriod(data, end, stop))
        end = max(end, row.ends_at)
        if end >= last:
            return unknown
    return [*unknown, UnknownPeriod(data, end, last)]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _is_summary_only(change: Change) -> bool:
    return isinstance(change, EventChange) and change.checked_by == "summary"
