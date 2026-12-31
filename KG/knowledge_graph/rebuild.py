"""`원본`을 처음부터 다시 읽어 `지식`을 다시 짓는다.

`python -m knowledge_graph.rebuild`

규칙이나 계산법을 고친 뒤에 쓴다. 새로 받은 것을 읽는 프로그램(builder)을 먼저
꺼야 한다. 받아 둔 AI의 답만 쓰고 새로 묻지 않는다. 답이 없는 기사까지 물으려면
`--ask`를 붙인다. 물은 만큼 돈이 든다.
"""

import argparse
import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from psycopg import Connection

from knowledge_graph.building.read_ahead import read_ahead
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.moments import find_day
from knowledge_graph.overseas import read_overseas_companies
from knowledge_graph.parameters import START_VALUES_BEGIN, Parameters
from knowledge_graph.prices.clickhouse_prices import ClickhousePrices
from knowledge_graph.prices.daily_prices import (
    PriceSource,
    read_known_prices,
)
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.reader_choice import choose_reader
from knowledge_graph.settings import (
    load_environment,
    read_clickhouse_settings,
    read_database_url,
)
from knowledge_graph.source_rows import ListedCompany
from knowledge_graph.sources.company_file import read_company_file
from knowledge_graph.storage.change_writer import read_last_change
from knowledge_graph.storage.company_rows import read_listed_companies
from knowledge_graph.storage.database import connect_database, create_tables
from knowledge_graph.storage.kind_rows import read_confirmed_kinds
from knowledge_graph.storage.parameter_rows import read_parameters
from knowledge_graph.storage.source_reader import (
    has_only_sample,
    read_articles,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def rebuild(
    connection: Connection,
    prices: PriceSource,
    new_companies: Sequence[ListedCompany] = (),
    is_asking: bool = False,
) -> None:
    """`new_companies`는 새로 상장했거나 이름을 바꾼 회사다."""
    create_tables(connection)
    plan = _create_plan(connection, prices, new_companies)
    parameters = read_parameters(connection, plan.now)
    stored = _create_desk(connection, parameters)
    if not is_asking:
        rebuild_graph(connection, plan, stored)
        return
    if not read_confirmed_kinds(connection, plan.now):
        # 처음 짓는 것이면 AI에게 보여 줄 종류가 아직 없다
        rebuild_graph(connection, plan, stored)
    desk = _create_asking_desk(connection, parameters, plan.now)
    _ask_open_questions(connection, desk, parameters.reader_worker_count)
    rebuild_graph(connection, plan, desk)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    options = _parse_options()
    load_environment()
    try:
        last_change = _rebuild_as_asked(options)
    except GraphError as error:
        raise SystemExit(f"rebuild: {error}") from error
    logging.info("knowledge graph rebuilt, last change %d", last_change)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _rebuild_as_asked(options: argparse.Namespace) -> int:
    """마지막 번호를 돌려준다."""
    path = options.companies
    companies = () if path is None else read_company_file(path)
    prices = ClickhousePrices(read_clickhouse_settings())
    with connect_database(read_database_url()) as connection:
        rebuild(connection, prices, companies, options.ask)
        return read_last_change(connection)


def _create_plan(
    connection: Connection,
    prices: PriceSource,
    new_companies: Sequence[ListedCompany],
) -> BuildPlan:
    companies = {
        company.code: company
        for company in (*read_listed_companies(connection), *new_companies)
    }
    if not companies:
        raise GraphError(
            "지식.companies: expected listed companies but it is empty. "
            "give them with --companies"
        )
    moment, is_sample = now(), has_only_sample(connection)
    first, today = find_day(START_VALUES_BEGIN), find_day(moment)
    return BuildPlan(
        companies=list(companies.values()),
        coverage=(),
        prices=read_known_prices(prices, first, today),
        now=moment,
        overseas=() if is_sample else read_overseas_companies(),
    )


def _create_desk(
    connection: Connection, parameters: Parameters
) -> QuestionDesk:
    """받아 둔 답만 쓴다. 실시간에 포기한 기사는 이번에도 포기한다."""
    is_sample = has_only_sample(connection)
    reader = choose_reader(is_sample, False, parameters)
    return QuestionDesk(connection, reader, parameters.reader_give_up_count)


def _create_asking_desk(
    connection: Connection, parameters: Parameters, since: int
) -> QuestionDesk:
    """사람이 시켜서 다시 묻는 것이라, 앞에 실패한 것은 세지 않는다."""
    is_sample = has_only_sample(connection)
    reader = choose_reader(is_sample, True, parameters)
    count = parameters.reader_give_up_count
    return QuestionDesk(connection, reader, count, since)


def _ask_open_questions(
    connection: Connection, desk: QuestionDesk, worker_count: int
) -> None:
    """먼저 기사를 읽히고, 그 답으로 나온 같은 일인지의 질문을 묻는다."""
    articles = read_articles(connection)
    with (
        closing(Workspace(connection, now())) as workspace,
        ThreadPoolExecutor(worker_count, "reader") as pool,
    ):
        for _ in range(2):
            count = read_ahead(workspace, desk, articles, pool)
            logging.info("asked %d questions", count)


def _parse_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ask", action="store_true", help="답이 없는 기사를 Claude에게 묻는다"
    )
    parser.add_argument(
        "--companies", type=Path, help="더할 상장사가 적힌 JSON 파일"
    )
    return parser.parse_args()


if __name__ == "__main__":
    main()
