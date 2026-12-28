"""공시 파일을 읽어 관계를 뽑고 PostgreSQL에 저장한다.

실행: python -m knowledge_graph.supply 공시파일 회사파일
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from knowledge_graph.supply.alias_file import read_aliases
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
        graph = create_supply_graph(
            file.disclosures,
            read_companies(options.companies),
            read_aliases(_ALIAS_PATH),
        )
        if not options.dry_run:
            _save_graph(graph)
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

_ALIAS_PATH = Path(__file__).with_name("company_aliases.tsv")
_DATABASE_VARIABLE = "GRAPH_DATABASE_URL"


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m knowledge_graph.supply")
    parser.add_argument("disclosures", type=Path)
    parser.add_argument("companies", type=Path)
    parser.add_argument("--check", default="000660", metavar="STOCK_CODE")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(arguments)


def _save_graph(graph: SupplyGraph) -> None:
    # 저장하지 않고 볼 때는 psycopg가 없어도 되게 여기서 가져온다.
    import psycopg

    from knowledge_graph.supply.postgres_store import replace_graph

    url = os.environ.get(_DATABASE_VARIABLE)
    if not url:
        raise SupplyError(f"expected {_DATABASE_VARIABLE} but it is not set")
    try:
        with psycopg.connect(url) as connection:
            replace_graph(connection, graph)
    except psycopg.Error as error:
        raise SupplyError(f"postgres: {error}") from error


if __name__ == "__main__":
    sys.exit(main())
