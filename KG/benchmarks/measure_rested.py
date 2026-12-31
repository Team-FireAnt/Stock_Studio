"""쉬었다가 시켰을 때의 시간 (검증 20).

`measure_all.py`는 일을 이어서 시킨다. 진짜 서버는 물음이나 새 줄이 올 때까지
쉬고 있다. 쉬는 동안 CPU는 느려지고 캐시는 식어서, 같은 일도 더 오래 걸린다.
`KG/`에서 `.venv/bin/python benchmarks/measure_rested.py`로 돌린다. DB와 바깥
서버는 쓰지 않는다. 1분 반쯤 걸린다.
"""

import gc
import time

from made_changes import ChangeMaker
from made_market import create_market
from measure_all import create_random, measure_targets
from measure_loading import load_graph
from timing import (
    RESTED,
    describe_load,
    describe_machine,
    format_table,
    list_verdicts,
)


def main() -> None:
    started_at = time.monotonic()
    print(f"{describe_machine()}. {describe_load()}")
    market = create_market()
    loaded = load_graph(market.rows, market.now)
    maker = ChangeMaker(create_random(), loaded.graph, market.pool)
    # 서버처럼 읽은 줄을 버리고 잰다. 남아 있으면 파이썬이 자꾸 훑는다.
    del market
    gc.collect()
    timings = measure_targets(loaded, maker, RESTED)
    print(f"한 번마다 {RESTED.rest * 1000:g}ms를 쉬고 시켰다\n")
    print(*format_table(timings), sep="\n")
    print("\n명세 11.4의 목표", *list_verdicts(timings), sep="\n- ")
    print(f"\n{time.monotonic() - started_at:.0f}초 걸렸다. {describe_load()}")


if __name__ == "__main__":
    main()
