"""바뀐 것 하나를 서버의 메모리에 넣는 시간 (검증 10, 14, 20).

DB에서 읽은 줄을 표에 더하고, 선이 바뀐 회사를 찾아 화면에 알릴 신호를
만드는 데까지다. 새 줄을 DB에서 읽는 시간은 들어 있지 않다.
"""

from collections.abc import Callable, Iterator
from functools import partial

from made_changes import ChangeMaker
from measure_answers import find_busiest_company
from measure_scores import create_prepared_view, create_searching_view
from timing import BUSY, CHANGE, METHOD, OTHER, Pace, Timing, time_call

from knowledge_graph.api.signals import create_signal
from knowledge_graph.graph.follower import AppliedRows, LoadedGraph
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.moments import DAY, SECOND, find_day, find_day_start
from knowledge_graph.storage.graph_rows import GraphRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def measure_changes(
    loaded: LoadedGraph, maker: ChangeMaker, pace: Pace
) -> list[Timing]:
    busiest = find_busiest_company(loaded.graph, loaded.view.at)
    measure = partial(_time_apply, partial(apply_rows, loaded))
    timings = []
    for owner, center, rounds in (
        ("아무 회사", None, 200),
        ("선이 가장 많은 회사", busiest, 100),
    ):
        values = time_changes(
            measure, maker, loaded.view.at, center, rounds, pace
        )
        timings += [
            Timing(CHANGE, f"{kind}, {owner}", times)
            for kind, times in values.items()
        ]
    return timings


def measure_big_changes(
    loaded: LoadedGraph, maker: ChangeMaker
) -> list[Timing]:
    """한꺼번에 많이 바뀌는 때. 넣는 동안 서버는 다른 답을 하지 못한다."""
    nights, months, count = [], [], 0
    midnight = find_day_start(find_day(loaded.view.at)) + DAY
    for i in range(30):
        rows = GraphRows(loaded.graph.last_change, {})
        at = midnight + i * DAY
        nights.append(time_call(apply_rows, loaded, rows, at)[0])
    for _ in range(3):
        at = loaded.view.at + SECOND
        rows = maker.create_month(at)
        count = len(rows.tables["relations"].rows)
        months.append(time_call(apply_rows, loaded, rows, at)[0])
    return [
        Timing(OTHER, "자정에 기간이 끝난 계약들을 반영", nights),
        Timing(OTHER, f"달마다 새로 셈한 관계 {count:,}줄을 한 번에", months),
    ]


def is_same_as_fresh(graph: Graph, view: LiveView) -> bool:
    """하나씩 고친 선과 표가, 지금 처음부터 만든 것과 같은가."""
    view.prepare_all()
    return view.is_same(create_prepared_view(graph, view.at))


def compare_changes(
    loaded: LoadedGraph, maker: ChangeMaker
) -> tuple[list[Timing], bool]:
    """두 방식으로 관계를 하나씩 바꾼다. 뉴스마다 찾는 방식은 선만 고친다.

    둘째 값은 미리 찾아 둔 표가 처음부터 만든 것과 같은지다. 맨 마지막에
    부른다. 여기서 넣은 줄은 `loaded`의 `view`가 모른다.
    """
    graph, at, timings, is_same = loaded.graph, loaded.view.at, [], True
    for method, create_view, apply in (
        ("미리 찾아 둠", create_prepared_view, _apply_prepared),
        ("뉴스마다 찾음", create_searching_view, _apply_lines),
    ):
        view = create_view(graph, at)
        measure = partial(_time_apply, partial(apply, graph, view))
        values = time_changes(measure, maker, at, None, 60, BUSY)
        at = view.at
        is_same &= is_same_as_fresh(graph, view)
        for name, kinds in _COMPARED_KINDS.items():
            times = [value for kind in kinds for value in values[kind]]
            timings.append(Timing(METHOD, f"{name}, {method}", times))
    return sorted(timings, key=lambda timing: timing.name), is_same


def time_changes[Elapsed](
    measure: Callable[[GraphRows, int], Elapsed],
    maker: ChangeMaker,
    at: int,
    center: int | None,
    rounds: int,
    pace: Pace,
) -> dict[str, list[Elapsed]]:
    """일의 종류마다 `measure`가 준 시간. 진짜처럼 종류를 번갈아 넣는다.

    `measure`는 받은 줄을 곧바로 넣어야 한다. 그래야 다음 것을 만들 수 있다.
    만드는 시간과, 넣은 것을 되돌리는 시간은 들어 있지 않다.
    """
    values: dict[str, list[Elapsed]] = {}
    count = min(rounds, pace.limit)
    for kind, rows, moment in _list_changes(maker, at, center, count):
        if kind != _UNDOING:
            pace.wait()
        values.setdefault(kind, []).append(measure(rows, moment))
    del values[_UNDOING]
    return values


def apply_rows(loaded: LoadedGraph, rows: GraphRows, at: int) -> None:
    """`GraphService`가 새 줄을 받을 때마다 하는 일."""
    applied = loaded.apply(rows, at)
    create_signal(loaded.graph, applied, at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 맺거나 끝낸 관계가 없어서 되돌릴 것도 없다
_NOT_UNDONE = ("뉴스", "계약 정정")
_UNDOING = "되돌림"
_COMPARED_KINDS = {
    "계약, 지분, 언급이 바뀜": (
        "뉴스와 함께 언급",
        "새 계약",
        "계약 정정",
        "계약 해지",
        "지분",
    ),
    "테마의 회사가 바뀜": ("테마에 들어옴", "테마에서 빠짐"),
}


def _list_changes(
    maker: ChangeMaker, at: int, center: int | None, rounds: int
) -> Iterator[tuple[str, GraphRows, int]]:
    """맺거나 끝낸 관계는 곧바로 되돌린다.

    그래야 한 회사에 수백 번 넣어도 선이 진짜보다 많아지지 않는다.
    """
    for _ in range(rounds):
        for kind, create in maker.kinds.items():
            at += SECOND
            yield kind, create(at, center), at
            if kind not in _NOT_UNDONE:
                at += SECOND
                yield _UNDOING, maker.create_undoing(at), at


def _time_apply(
    apply: Callable[[GraphRows, int], None], rows: GraphRows, at: int
) -> float:
    return time_call(apply, rows, at)[0]


def _apply_prepared(
    graph: Graph, view: LiveView, rows: GraphRows, at: int
) -> None:
    """선을 고치고, 가까운 종목 표까지 다시 만든다."""
    added = graph.apply(rows)
    companies = view.accept(added, at)
    view.prepare_all()
    create_signal(graph, AppliedRows(added, frozenset(companies)), at)


def _apply_lines(
    graph: Graph, view: LiveView, rows: GraphRows, at: int
) -> None:
    """선만 고친다."""
    added = graph.apply(rows)
    applied = AppliedRows(added, frozenset(view.accept(added, at)))
    create_signal(graph, applied, at)
