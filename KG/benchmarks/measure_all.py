"""명세 11.4의 목표를 100배 자료로 한 번에 재고 표를 찍는다 (검증 20).

`KG/`에서 `.venv/bin/python benchmarks/measure_all.py`로 돌린다. DB와 바깥
서버는 쓰지 않는다. 1분쯤 걸린다. 여기서는 일을 쉬지 않고 이어서 시킨다.
쉬었다가 시킨 것은 `measure_rested.py`, DB까지 넣은 것은
`measure_database.py`가 잰다.
"""

import gc
import time

import numpy as np
from made_changes import ChangeMaker
from made_market import Market, create_market
from measure_answers import (
    measure_long_answers,
    measure_lookups,
    measure_past_graphs,
)
from measure_changes import (
    compare_changes,
    measure_big_changes,
    measure_changes,
)
from measure_loading import (
    MEMORY_LIMIT,
    Memory,
    measure_loading,
    measure_memory,
)
from measure_scores import (
    MethodComparison,
    compare_scores,
    measure_scores,
)
from timing import (
    BUSY,
    Pace,
    Timing,
    describe_load,
    describe_machine,
    format_table,
    format_value,
    list_verdicts,
)

from knowledge_graph.graph.follower import LoadedGraph

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main() -> None:
    started_at = time.monotonic()
    print(f"{describe_machine()}. {describe_load()}")
    market = create_market()
    print(*_describe_market(market), sep="\n")
    memory = measure_memory(market)
    loading, loaded = measure_loading(market.rows, market.now)
    maker = ChangeMaker(create_random(), loaded.graph, market.pool)
    # 서버처럼 읽은 줄을 버리고 잰다. 남아 있으면 파이썬이 자꾸 훑는다.
    del market
    gc.collect()
    timings, checks = _measure_everything(loaded, maker)
    print("", *format_table([*timings, *loading]), sep="\n")
    print("", *_describe_memory(memory), sep="\n")
    verdicts = [*list_verdicts(timings), _judge_memory(memory)]
    print("\n명세 11.4의 목표", *verdicts, sep="\n- ")
    print("\n답이 맞는지", *checks, sep="\n- ")
    print(f"\n{time.monotonic() - started_at:.0f}초 걸렸다. {describe_load()}")


def create_random() -> np.random.Generator:
    """늘 같은 것을 고른다."""
    return np.random.default_rng(20)


def measure_targets(
    loaded: LoadedGraph, maker: ChangeMaker, pace: Pace
) -> list[Timing]:
    """시간의 목표가 있는 네 가지. 그래프를 바꾸지 않는 것부터 잰다."""
    graph, now, random = loaded.graph, loaded.view.at, create_random()
    lookups = measure_lookups(graph, now, random, pace)
    scores = measure_scores(loaded, random, pace)
    past_graphs = measure_past_graphs(graph, now, random, pace)
    changes = measure_changes(loaded, maker, pace)
    return [*lookups, *changes, *scores, *past_graphs]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _describe_market(market: Market) -> list[str]:
    counts = {
        name: len(table.rows) for name, table in market.rows.tables.items()
    }
    return [
        f"관계 {counts['relations']:,}줄, 회사 {counts['companies']:,}곳, "
        f"테마 {counts['themes']:,}개",
        f"사건 {counts['events']:,}줄, 근거 {counts['event_sources']:,}줄, "
        f"이은 회사 {counts['event_links']:,}줄, "
        f"점수 {counts['event_scores']:,}줄",
    ]


def _measure_everything(
    loaded: LoadedGraph, maker: ChangeMaker
) -> tuple[list[Timing], list[str]]:
    """그래프를 바꾸지 않는 것부터 잰다. 둘째 값은 답을 견준 결과다."""
    random = create_random()
    long_answers = measure_long_answers(loaded.graph, loaded.view.at, random)
    comparison = compare_scores(loaded, random)
    targets = measure_targets(loaded, maker, BUSY)
    big_changes = measure_big_changes(loaded, maker)
    compared_changes, is_same = compare_changes(loaded, maker)
    checks = _describe_checks(comparison, is_same)
    timings = [
        *targets,
        *comparison.timings,
        *compared_changes,
        *long_answers,
        *big_changes,
    ]
    return timings, checks


def _describe_checks(
    comparison: MethodComparison, is_same: bool
) -> list[str]:
    result = "같다" if is_same else "다르다. 고친 것 가운데 틀린 것이 있다"
    return [
        f"두 방식의 점수가 다른 회사: {comparison.company_count:,}곳 "
        f"가운데 {comparison.different_count:,}곳",
        f"하나씩 고친 표와 처음부터 만든 표: {result}",
    ]


def _describe_memory(memory: Memory) -> list[str]:
    return [
        "메모리 (MB는 백만 바이트)",
        f"  그래프와 표 {memory.total:.1f}MB: 그래프 {memory.graph:.1f}, "
        f"선 {memory.lines:.1f}, 가까운 종목 표 {memory.near_tables:.1f}",
        f"  켜 둔 채로 뉴스가 {memory.news_to_limit:,}개 더 들어오면 "
        f"{MEMORY_LIMIT:g}MB를 넘는다",
        f"  서버 프로그램 전체 {memory.process_loaded:.0f}MB: 켜자마자 "
        f"{memory.process_empty:.0f}MB, 올리는 동안 가장 많을 때 "
        f"{memory.process_peak:.0f}MB",
    ]


def _judge_memory(memory: Memory) -> str:
    answer = "안쪽이다" if memory.total <= MEMORY_LIMIT else "넘는다"
    return (
        f"메모리 {MEMORY_LIMIT:g}MB: {answer}. 그래프와 표가 "
        f"{format_value(memory.total)}MB다"
    )


if __name__ == "__main__":
    main()
