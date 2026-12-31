"""`원본`을 시간 순서대로 다시 읽어 `지식`을 처음부터 만든다 (검증 1, 15).

그때 알 수 있던 것만으로 하나씩 만들기 때문에, 실시간으로 하나씩 받은 것과
같은 결과가 나온다.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.building.builders import create_builders
from knowledge_graph.building.company_builder import (
    save_listed_companies,
    save_overseas_companies,
)
from knowledge_graph.building.contract_book import ContractBook
from knowledge_graph.building.coverage_builder import CoverageStart
from knowledge_graph.building.start_values import save_start_values
from knowledge_graph.building.timeline import PastRecords, Timeline
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.overseas import OverseasCompany
from knowledge_graph.parameters import START_VALUES_BEGIN
from knowledge_graph.prices.daily_prices import DailyPrices
from knowledge_graph.prices.market_moves import create_market_moves
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.source_rows import ListedCompany
from knowledge_graph.storage.coverage_rows import read_coverage_versions
from knowledge_graph.storage.database import clear_graph
from knowledge_graph.storage.known_times import read_known_times
from knowledge_graph.storage.review_rows import (
    read_resolved_items,
    restore_resolved_items,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BuildPlan:
    """`원본`에 없어서 따로 알려 줘야 하는 것.

    주가가 없으면 주가로 계산하는 것은 모두 "모름"이 된다. `now`까지의 일만
    만든다.
    """

    companies: Sequence[ListedCompany]
    coverage: Sequence[CoverageStart]
    prices: DailyPrices
    now: int
    overseas: Sequence[OverseasCompany] = ()


def rebuild_graph(
    connection: Connection, plan: BuildPlan, desk: QuestionDesk
) -> None:
    """한 묶음이다. 실패하면 앞의 `지식`이 그대로 남는다."""
    workspace = Workspace(connection, START_VALUES_BEGIN)
    try:
        with connection.transaction():
            past = PastRecords(
                known_times=read_known_times(connection),
                coverage=read_coverage_versions(connection),
            )
            resolved = read_resolved_items(connection)
            clear_graph(connection)
            workspace.reload(START_VALUES_BEGIN)
            save_start_values(workspace)
            save_listed_companies(
                workspace, plan.companies, START_VALUES_BEGIN
            )
            save_overseas_companies(
                workspace, plan.overseas, START_VALUES_BEGIN
            )
            _replay(workspace, plan, desk, past)
            restore_resolved_items(connection, resolved)
    finally:
        workspace.close()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _replay(
    workspace: Workspace,
    plan: BuildPlan,
    desk: QuestionDesk,
    past: PastRecords,
) -> None:
    companies = workspace.graph.companies.nodes
    timeline = Timeline(
        workspace=workspace,
        builders=create_builders(workspace, ContractBook(), desk),
        moves=create_market_moves(plan.prices, companies),
        now=plan.now,
    )
    for item in timeline.create_items(plan.coverage, past):
        item.run()
