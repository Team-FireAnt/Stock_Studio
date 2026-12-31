"""지어낸 시험 자료로 표를 만들고 그래프를 짓는다. 여러 번 돌려도 같다.

`python -m knowledge_graph.load_sample`
"""

import logging

from psycopg import Connection

from knowledge_graph.building.coverage_builder import CoverageStart
from knowledge_graph.building.price_builder import (
    find_price_months,
    read_price_months,
)
from knowledge_graph.building.rebuild import BuildPlan, rebuild_graph
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.graph.coverage import DISCLOSURE, NEWS, THEME_DATA
from knowledge_graph.moments import find_day, find_day_start
from knowledge_graph.parameters import START_VALUES_BEGIN, Parameters
from knowledge_graph.prices.clickhouse_prices import ClickhousePrices
from knowledge_graph.prices.daily_prices import (
    PriceSource,
    read_known_prices,
)
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.reader_choice import create_sample_reader
from knowledge_graph.settings import (
    load_environment,
    read_clickhouse_settings,
    read_database_url,
)
from knowledge_graph.sources.sample_source import SampleData, read_sample
from knowledge_graph.sources.source_store import (
    save_articles,
    save_disclosures,
    save_theme_members,
)
from knowledge_graph.storage.change_writer import read_last_change
from knowledge_graph.storage.database import connect_database, create_tables
from knowledge_graph.storage.parameter_rows import read_parameters
from knowledge_graph.storage.source_reader import find_other_source

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def load_sample(
    connection: Connection, sample: SampleData, prices: PriceSource
) -> bool:
    """새로 들어온 것이 있거나 그래프가 비었을 때만 다시 짓는다."""
    create_tables(connection)
    _check_sample_only(connection)
    new_count = _save_sources(connection, sample)
    plan = create_sample_plan(sample, prices, now())
    parameters = read_parameters(connection, plan.now)
    if new_count == 0 and _is_up_to_date(connection, plan, parameters):
        return False
    desk = QuestionDesk(
        connection,
        create_sample_reader(sample),
        parameters.reader_give_up_count,
    )
    rebuild_graph(connection, plan, desk)
    return True


def create_sample_plan(
    sample: SampleData, prices: PriceSource, moment: int
) -> BuildPlan:
    """시험 자료가 시작되는 날부터 자료가 있는 것으로 본다."""
    disclosures = [item.published_at for item in sample.disclosures]
    articles = [item.published_at for item in sample.articles]
    themes = [item.received_at for item in sample.theme_members]
    starts = {
        DISCLOSURE: disclosures,
        NEWS: articles,
        THEME_DATA: themes,
    }
    coverage = [
        CoverageStart(data, _SOURCE, find_day_start(find_day(min(moments))))
        for data, moments in starts.items()
        if moments
    ]
    first, today = find_day(START_VALUES_BEGIN), find_day(moment)
    return BuildPlan(
        companies=sample.companies,
        coverage=coverage,
        prices=read_known_prices(prices, first, today),
        now=moment,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    load_environment()
    prices = ClickhousePrices(read_clickhouse_settings())
    with connect_database(read_database_url()) as connection:
        is_built = load_sample(connection, read_sample(), prices)
        last_change = read_last_change(connection)
    result = "built" if is_built else "already up to date"
    logging.info("knowledge graph %s, last change %d", result, last_change)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_SOURCE = "sample"


def _check_sample_only(connection: Connection) -> None:
    """진짜 자료가 든 DB에 지어낸 자료를 섞지 않는다."""
    other = find_other_source(connection, _SOURCE)
    if other is not None:
        raise GraphError(
            f"원본: expected only {_SOURCE!r} rows but got {other!r}. "
            "the sample must not be mixed with real data"
        )


def _save_sources(connection: Connection, sample: SampleData) -> int:
    return (
        save_disclosures(connection, sample.disclosures)
        + save_articles(connection, sample.articles)
        + save_theme_members(connection, sample.theme_members)
    )


def _is_up_to_date(
    connection: Connection, plan: BuildPlan, parameters: Parameters
) -> bool:
    """그래프가 있고, 주가가 새로 채워진 달이 없다."""
    day_count = parameters.co_movement_days
    today = find_day(plan.now)
    months = find_price_months(plan.prices.days, today, day_count)
    computed = read_price_months(connection)
    return read_last_change(connection) > 0 and set(months) <= computed


if __name__ == "__main__":
    main()
