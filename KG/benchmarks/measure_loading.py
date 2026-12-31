"""처음 켤 때 모두 올리는 시간과, 올린 것이 차지하는 메모리 (검증 20).

DB에서 읽은 줄이 파이썬의 값으로 손에 있을 때부터 잰다. DB에서 읽는 시간은
들어 있지 않다.
"""

import gc
import json
import pickle
import subprocess
import sys
import tempfile
import tracemalloc
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from made_changes import ChangeMaker
from made_market import Market
from measure_changes import apply_rows
from timing import OTHER, Timing, time_call

from knowledge_graph.graph.follower import LoadedGraph
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.moments import SECOND
from knowledge_graph.storage.graph_rows import GraphRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

MEMORY_LIMIT = 100.0


@dataclass(frozen=True)
class Memory:
    """단위는 MB(백만 바이트)다.

    앞의 셋은 처음 올린 그래프가 차지하는 것이고, 뒤의 셋은 서버 프로그램
    하나를 따로 띄워 운영체제에 물은 것이다(파이썬과 꾸러미까지).
    `news_to_limit`는 켜 둔 채로 뉴스가 몇 개 더 들어오면 목표를 넘는지다.
    """

    graph: float
    lines: float
    near_tables: float
    news_to_limit: int
    process_empty: float
    process_loaded: float
    process_peak: float

    @property
    def total(self) -> float:
        return self.graph + self.lines + self.near_tables


def measure_loading(
    rows: GraphRows, at: int
) -> tuple[list[Timing], LoadedGraph]:
    """세 번 올리고, 마지막에 올린 것을 돌려준다."""
    graph_times, view_times = [], []
    for _ in range(3):
        graph = Graph()
        graph_times.append(time_call(graph.load, rows)[0])
        elapsed, view = time_call(_create_view, graph, at)
        view_times.append(elapsed)
    timings = [
        Timing(OTHER, "처음 켤 때, 읽은 줄을 표에 올리기", graph_times),
        Timing(OTHER, "처음 켤 때, 선과 가까운 종목 표 만들기", view_times),
    ]
    return timings, LoadedGraph(graph, view, generation=1)


def load_graph(rows: GraphRows, at: int) -> LoadedGraph:
    """재지 않고 한 번 올린다."""
    graph = Graph()
    graph.load(rows)
    return LoadedGraph(graph, _create_view(graph, at), generation=1)


def measure_memory(market: Market) -> Memory:
    tracemalloc.start()
    try:
        marks = [_count_traced()]
        graph = Graph()
        graph.load(market.rows)
        marks.append(_count_traced())
        view = _create_view(graph, market.now)
        marks.append(_count_traced())
        near_tables = view.near.byte_count / _MEGABYTE
        loaded = LoadedGraph(graph, view, generation=1)
        news_count = _add_news(loaded, market, marks[0] + MEMORY_LIMIT)
    finally:
        tracemalloc.stop()
    return Memory(
        graph=marks[1] - marks[0],
        lines=marks[2] - marks[1] - near_tables,
        near_tables=near_tables,
        news_to_limit=news_count,
        **_measure_process(market.rows, market.now),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SEED = 20
_MEGABYTE = 1_000_000
_PROCESS_FILE = Path(__file__).with_name("measure_process.py")


def _create_view(graph: Graph, at: int) -> LiveView:
    view = LiveView(graph, at)
    view.prepare_all()
    return view


def _count_traced() -> float:
    """파이썬과 numpy가 지금 붙들고 있는 것."""
    gc.collect()
    return tracemalloc.get_traced_memory()[0] / _MEGABYTE


def _add_news(loaded: LoadedGraph, market: Market, limit: float) -> int:
    """`limit`를 넘을 때까지 백 개씩 넣고, 넣은 수를 돌려준다."""
    random = np.random.default_rng(_SEED)
    maker = ChangeMaker(random, loaded.graph, market.pool)
    count = 0
    while _count_traced() <= limit:
        for _ in range(100):
            count += 1
            at = market.now + count * SECOND
            apply_rows(loaded, maker.create_news(at), at)
    return count


def _measure_process(rows: GraphRows, at: int) -> dict[str, float]:
    """여기서 자료를 지어내느라 쓴 메모리가 섞이지 않게 따로 띄운다."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "rows.pickle")
        with path.open("wb") as file:
            pickle.dump((rows, at), file, pickle.HIGHEST_PROTOCOL)
        finished = subprocess.run(
            [sys.executable, str(_PROCESS_FILE), str(path)],
            capture_output=True,
            check=True,
        )
    found = json.loads(finished.stdout)
    return {
        f"process_{name}": count / _MEGABYTE for name, count in found.items()
    }
