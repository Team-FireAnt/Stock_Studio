"""수집기가 모아 둔 진짜 공시를 `원본`에 넣고 그래프를 짓는다.

`python -m knowledge_graph.load_collected 폴더`

폴더는 `deploy/export_collected.sh`로 꺼낸다. 여러 번 돌려도 같은 공시는 한
줄이다. `builder`를 먼저 꺼야 한다.
"""

import argparse
import logging
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

from psycopg import Connection

from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    close_coverage,
)
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.graph.coverage import DISCLOSURE
from knowledge_graph.moments import find_day, find_day_start
from knowledge_graph.overseas import read_overseas_companies
from knowledge_graph.parameters import START_VALUES_BEGIN
from knowledge_graph.prices.clickhouse_prices import ClickhousePrices
from knowledge_graph.prices.daily_prices import (
    FixedPrices,
    PriceSource,
    read_known_prices,
)
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.reader_choice import choose_reader
from knowledge_graph.settings import (
    VAR_FOLDER,
    load_environment,
    read_clickhouse_settings,
    read_database_url,
)
from knowledge_graph.source_rows import ListedCompany
from knowledge_graph.sources.collected_folder import (
    COLLECTED_SOURCE,
    CollectedData,
    read_collected_folder,
)
from knowledge_graph.sources.source_store import save_disclosures
from knowledge_graph.storage.change_writer import read_last_change
from knowledge_graph.storage.company_rows import read_listed_companies
from knowledge_graph.storage.database import connect_database, create_tables
from knowledge_graph.storage.parameter_rows import read_parameters
from knowledge_graph.storage.source_reader import find_other_source

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

UNLISTED_FILE = VAR_FOLDER / "unlisted_names.txt"


def load_collected(
    connection: Connection,
    data: CollectedData,
    prices: PriceSource,
    unlisted_file: Path = UNLISTED_FILE,
) -> int:
    """새로 들어간 공시의 수. 지어낸 자료가 든 DB에는 넣지 않는다."""
    if not data.disclosures:
        raise GraphError("collected folder: expected disclosures but got none")
    create_tables(connection)
    _check_collected_only(connection)
    # 그래프를 지을 때 이름이 같은 비상장사를 가려내는 데 쓴다
    unlisted_file.parent.mkdir(parents=True, exist_ok=True)
    unlisted_file.write_text("\n".join(data.unlisted_names), encoding="utf-8")
    count = save_disclosures(connection, data.disclosures)
    _build(connection, data, prices)
    return count


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    options = _parse_options()
    load_environment()
    prices = (
        FixedPrices()
        if options.without_prices
        else ClickhousePrices(read_clickhouse_settings())
    )
    try:
        data = read_collected_folder(options.folder)
        with connect_database(read_database_url()) as connection:
            count = load_collected(connection, data, prices)
            last_change = read_last_change(connection)
    except GraphError as error:
        raise SystemExit(f"load_collected: {error}") from error
    logging.info("%d disclosures added, last change %d", count, last_change)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _check_collected_only(connection: Connection) -> None:
    other = find_other_source(connection, COLLECTED_SOURCE)
    if other is not None:
        raise GraphError(
            f"원본: expected only {COLLECTED_SOURCE!r} rows but got {other!r}. "
            "real data must not be mixed with the sample"
        )


def _build(
    connection: Connection, data: CollectedData, prices: PriceSource
) -> None:
    """꺼낸 때까지만 안다. 그 뒤는 "없음"이 아니라 "모름"이다."""
    moment = now()
    first = min(item.published_at for item in data.disclosures)
    # 공급계약만 들어 있어서 빠짐없는 자료가 아니다
    coverage = CoverageStart(
        DISCLOSURE,
        COLLECTED_SOURCE,
        find_day_start(find_day(first)),
        is_complete=False,
    )
    days = find_day(START_VALUES_BEGIN), find_day(moment)
    plan = BuildPlan(
        companies=_merge_companies(connection, data.companies),
        coverage=[coverage],
        prices=read_known_prices(prices, *days),
        now=moment,
        overseas=read_overseas_companies(),
    )
    parameters = read_parameters(connection, moment)
    reader = choose_reader(False, False, parameters)
    give_up_count = parameters.reader_give_up_count
    desk = QuestionDesk(connection, reader, give_up_count)
    rebuild_graph(connection, plan, desk)
    with (
        closing(Workspace(connection, moment)) as workspace,
        workspace.open_batch(moment) as batch,
    ):
        close_coverage(workspace, batch, coverage, data.taken_at, moment)


def _merge_companies(
    connection: Connection, companies: Sequence[ListedCompany]
) -> list[ListedCompany]:
    """앞에 넣은 회사 가운데 새 목록에 없는 것도 남긴다."""
    known = (*read_listed_companies(connection), *companies)
    return list({company.code: company for company in known}.values())


def _parse_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="꺼낸 파일이 든 폴더")
    parser.add_argument(
        "--without-prices",
        action="store_true",
        help="주가를 읽지 않는다. 주가로 계산하는 것은 모름이 된다",
    )
    return parser.parse_args()


if __name__ == "__main__":
    main()
