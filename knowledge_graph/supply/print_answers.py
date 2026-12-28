"""모든 종목의 공급사와 고객사를 출력한다. 그래프 서버의 답과 비교한다.

실행: python -m knowledge_graph.supply.print_answers 공시파일 회사파일 시각...
시각은 Unix 초다. `graph-server --all 시각...`과 같은 모양으로 쓴다.
"""

import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import datetime, time
from pathlib import Path

from knowledge_graph.supply.alias_file import read_aliases
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.input_files import (
    read_companies,
    read_disclosures,
)
from knowledge_graph.supply.relation_view import find_visible_relations
from knowledge_graph.supply.supply_graph import (
    SupplyGraph,
    create_supply_graph,
)


def create_answer_lines(
    graph: SupplyGraph, moments: Iterable[int]
) -> Iterator[str]:
    start = datetime.combine(graph.data_start, time(), KOREA_TIME)
    stocks = sorted({company.stock_code for company in graph.companies})
    for moment in moments:
        at = datetime.fromtimestamp(moment, KOREA_TIME)
        suppliers, customers = defaultdict(set), defaultdict(set)
        for line in find_visible_relations(graph.relations, at):
            suppliers[line.to_id].add(line.from_id)
            customers[line.from_id].add(line.to_id)
        for stock in stocks:
            answers = (
                ",".join(sorted(side[stock])) if at >= start else "null"
                for side in (suppliers, customers)
            )
            yield "\t".join((str(moment), stock, *answers))


def main(arguments: list[str]) -> None:
    graph = create_supply_graph(
        read_disclosures(Path(arguments[0])).disclosures,
        read_companies(Path(arguments[1])),
        read_aliases(Path(__file__).with_name("company_aliases.tsv")),
    )
    for line in create_answer_lines(graph, map(int, arguments[2:])):
        print(line)


if __name__ == "__main__":
    main(sys.argv[1:])
