"""재는 데 쓰는 것을 한 번에 읽는다. `지식`과 `원본`에 쓰지 않는다."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.graph.graph import Graph
from knowledge_graph.measuring.news_days import create_news_days
from knowledge_graph.measuring.outside_answers import (
    OutsidePicks,
    read_outside_picks,
)
from knowledge_graph.measuring.relation_gap import Records
from knowledge_graph.measuring.stock_days import (
    calculate_market_caps,
    create_stock_days,
)
from knowledge_graph.measuring.supply_scale import (
    SupplyLine,
    read_supply_lines,
)
from knowledge_graph.moments import find_day, find_day_start
from knowledge_graph.parameters import Parameters
from knowledge_graph.prices.daily_prices import StockSource
from knowledge_graph.prices.market_moves import (
    MarketMoves,
    create_market_moves,
)
from knowledge_graph.storage.graph_rows import GraphRows, read_graph_rows
from knowledge_graph.storage.source_reader import (
    has_only_sample,
    read_filed_times,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Materials:
    """`at`에 읽은 그대로다. `is_made_up`이면 지어낸 시험 자료뿐이다.

    `outside`는 사람이 받아 둔 바깥 AI의 답이다. 파일이 없으면 None이다.
    """

    records: Records
    moves: MarketMoves
    rows: GraphRows
    supply_lines: Mapping[int, SupplyLine]
    parameters: Parameters
    at: int
    is_made_up: bool
    outside: OutsidePicks | None = None

    @property
    def graph(self) -> Graph:
        return self.records.graph


def read_materials(
    connection: Connection, source: StockSource, at: int, answer_file: Path
) -> Materials:
    """주가가 하나도 없으면 잴 수 없어 에러다."""
    rows = read_graph_rows(connection)
    graph = Graph()
    graph.load(rows)
    companies, parameters = graph.companies.nodes, graph.parameters.find(at)
    prices = source.read_daily(_FIRST_PRICE_DAY, find_day(at))
    if not companies or not prices.days:
        raise GraphError(
            "measuring: expected companies in 지식 and daily prices in "
            f"ClickHouse but got {len(companies)} and {len(prices.days)}"
        )
    moves = create_market_moves(prices, companies)
    shares = source.read_listed_shares()
    market_caps = calculate_market_caps(prices, shares, companies)
    filed_times = read_filed_times(connection, find_day_start(prices.days[0]))
    return Materials(
        records=Records(
            graph=graph,
            stock_days=create_stock_days(
                moves, market_caps, companies, parameters
            ),
            news_days=create_news_days(graph, prices.days, filed_times, at),
        ),
        moves=moves,
        rows=rows,
        supply_lines=read_supply_lines(connection),
        parameters=parameters,
        at=at,
        is_made_up=has_only_sample(connection),
        outside=read_outside_picks(connection, graph, answer_file),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 연습 구간의 첫날에도 앞선 1년이 넘는 주가가 있어야 한다
_FIRST_PRICE_DAY = date(2013, 1, 1)
