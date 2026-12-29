"""공시 파일을 읽어 관계를 뽑고 PostgreSQL에 저장한다.

실행: python -m knowledge_graph.supply 공시파일 회사파일
"""

import argparse
import os
import sys
from collections.abc import Callable, Mapping
from datetime import datetime
from functools import partial
from pathlib import Path

from knowledge_graph.supply import alias_file
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import (
    read_companies,
    read_disclosures,
)
from knowledge_graph.supply.summary import create_summary
from knowledge_graph.supply.supply_graph import (
    SupplyGraph,
    create_supply_graph,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    try:
        file = read_disclosures(options.disclosures)
        create_graph = partial(
            create_supply_graph,
            file.disclosures,
            read_companies(options.companies),
            alias_file.read_aliases(alias_file.ALIAS_PATH),
        )
        if options.dry_run:
            graph = create_graph()
        else:
            graph = _save_graph(create_graph)
    except SupplyError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    now = datetime.now(KOREA_TIME)
    print("\n".join(create_summary(graph, options.check, now)))
    print(f"\n== 읽지 못한 줄: {len(file.failures)}건 ==")
    print("\n".join(file.failures[:20]))
    print("저장하지 않음" if options.dry_run else "PostgreSQL에 저장함")
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DATABASE_VARIABLE = "GRAPH_DATABASE_URL"


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m knowledge_graph.supply")
    parser.add_argument("disclosures", type=Path)
    parser.add_argument("companies", type=Path)
    parser.add_argument("--check", default="000660", metavar="STOCK_CODE")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(arguments)


def _save_graph(create_graph: Callable[..., SupplyGraph]) -> SupplyGraph:
    # 저장하지 않고 볼 때는 psycopg가 없어도 되게 여기서 가져온다.
    import psycopg

    from knowledge_graph.supply.postgres_store import (
        lock_graph,
        read_saved_times,
        replace_graph,
    )

    url = os.environ.get(_DATABASE_VARIABLE)
    if not url:
        raise SupplyError(f"expected {_DATABASE_VARIABLE} but it is not set")
    try:
        with psycopg.connect(url) as connection:
            # watch가 읽고 저장하는 사이에 끼어들면 새 공시가 지워진다.
            lock_graph(connection)
            saved_times = read_saved_times(connection)
            graph = create_graph(saved_times)
            _check_nothing_is_lost(graph, saved_times)
            replace_graph(connection, graph, saved_times)
            return graph
    except psycopg.Error as error:
        raise SupplyError(f"postgres: {error}") from error


def _check_nothing_is_lost(
    graph: SupplyGraph, saved_times: Mapping[str, datetime | None]
) -> None:
    found = {item.disclosure_id for item, _ in graph.results}
    lost = [
        disclosure_id for disclosure_id, saved_at in saved_times.items()
        if saved_at is not None and disclosure_id not in found
    ]
    if lost:
        raise SupplyError(
            f"expected {len(lost)} newer disclosures such as {min(lost)}"
            " in the file: run export.sh again"
        )


if __name__ == "__main__":
    sys.exit(main())
