"""DB에서 읽는 시간까지 잰다 (검증 10, 20).

다른 스크립트는 메모리에서 하는 일만 잰다. 여기서는 같은 자료를 DB에 넣고,
처음 켤 때 모두 읽는 시간과, DB에 적힌 것 하나가 메모리에 닿기까지를 잰다.
**적어 준 DB를 통째로 비우고 쓴다.** 끝나면 다시 비운다. `KG/`에서
`KG_TEST_DATABASE=이름 .venv/bin/python benchmarks/measure_database.py`로
돌린다. 이름은 `_test`로 끝나야 한다. 1분 반쯤 걸린다.
"""

import gc
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager

from made_changes import ChangeMaker
from made_database import (
    empty_database,
    fill_database,
    read_test_url,
    write_change,
)
from made_market import Market, create_market
from measure_all import create_random
from measure_changes import apply_rows, is_same_as_fresh, time_changes
from measure_loading import load_graph
from timing import (
    CHANGE,
    OTHER,
    RESTED,
    Timing,
    describe_load,
    describe_machine,
    format_table,
    list_verdicts,
    time_call,
)

from knowledge_graph.graph.follower import GraphFollower, LoadedGraph
from knowledge_graph.storage.database import connect_database
from knowledge_graph.storage.graph_rows import GraphRows, read_graph_rows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main() -> None:
    started_at = time.monotonic()
    print(f"{describe_machine()}. {describe_load()}")
    url, market = read_test_url(), create_market()
    with (
        _open_filled(url, market.rows),
        closing(GraphFollower(url)) as follower,
    ):
        loading, loaded = measure_first_loading(url, follower, market.now)
        has_same_rows = _is_same_as_made(loaded, market)
        gc.collect()
        changes = measure_followed_changes(url, follower, loaded, market)
    timings = [*changes, *loading]
    print(f"한 번마다 {RESTED.rest * 1000:g}ms를 쉬고 시켰다\n")
    print(*format_table(timings), sep="\n")
    print("\n명세 11.4의 목표", *list_verdicts(timings), sep="\n- ")
    print("\n답이 맞는지")
    print(f"- DB에 넣은 것과 읽은 것: {_describe_same(has_same_rows)}")
    is_same = is_same_as_fresh(loaded.graph, loaded.view)
    print(f"- 하나씩 고친 표와 처음부터 만든 표: {_describe_same(is_same)}")
    print(f"\n{time.monotonic() - started_at:.0f}초 걸렸다. {describe_load()}")


def measure_first_loading(
    url: str, follower: GraphFollower, at: int
) -> tuple[list[Timing], LoadedGraph]:
    """둘째 값은 DB에서 읽어 올린 그래프다."""
    with connect_database(url) as connection:
        reads = [time_call(read_graph_rows, connection)[0] for _ in range(2)]
    elapsed, loaded = time_call(follower.load, at)
    timings = [
        Timing(OTHER, "처음 켤 때 하는 일 전부", [elapsed]),
        Timing(OTHER, "그 가운데 DB에서 모두 읽기", reads),
    ]
    return timings, loaded


def measure_followed_changes(
    url: str, follower: GraphFollower, loaded: LoadedGraph, market: Market
) -> list[Timing]:
    """적은 쪽이 끝낸 때부터, 신호를 받고 새 줄을 읽어 표를 고칠 때까지."""
    maker = ChangeMaker(create_random(), loaded.graph, market.pool)
    with connect_database(url) as connection:

        def follow(rows: GraphRows, at: int) -> tuple[float, float]:
            write_change(connection, rows)
            read_time, found = time_call(follower.wait_rows, loaded, 1.0)
            return read_time, time_call(apply_rows, loaded, found, at)[0]

        values = time_changes(
            follow, maker, market.now, None, RESTED.limit, RESTED
        )
    return [
        Timing(CHANGE, f"{kind}, DB에서 읽는 것까지", [sum(t) for t in times])
        for kind, times in values.items()
    ] + [
        Timing(OTHER, f"{kind}, DB에서 읽기만", [read for read, _ in times])
        for kind, times in values.items()
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@contextmanager
def _open_filled(url: str, rows: GraphRows) -> Iterator[None]:
    """재는 동안만 자료가 들어 있다. 실패해도 비운다."""
    with connect_database(url) as connection:
        empty_database(connection)
        try:
            fill_database(connection, rows)
            yield
        finally:
            empty_database(connection)


def _is_same_as_made(loaded: LoadedGraph, market: Market) -> bool:
    """관계와, 그것으로 만든 선과 표가 DB를 거치지 않은 것과 같은가."""
    made = load_graph(market.rows, market.now)
    made.view.prepare_all()
    loaded.view.prepare_all()
    has_same_relations = loaded.graph.relations.is_same(made.graph.relations)
    return has_same_relations and loaded.view.is_same(made.view)


def _describe_same(is_same: bool) -> str:
    return "같다" if is_same else "다르다"


if __name__ == "__main__":
    main()
