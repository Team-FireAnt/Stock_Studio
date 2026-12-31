"""회사를 점으로 넣는다 (검증 29)."""

from collections.abc import Sequence

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.overseas import OverseasCompany
from knowledge_graph.source_rows import ListedCompany


def save_listed_companies(
    workspace: Workspace, companies: Sequence[ListedCompany], known_at: int
) -> None:
    """이미 있는 종목코드는 건드리지 않는다."""
    known = workspace.graph.companies
    new = [
        company
        for company in companies
        if known.find_by_code(company.code) is None
    ]
    with workspace.open_batch(known_at) as batch:
        for company in new:
            values = {
                "name": company.name,
                "name_en": company.name_en,
                "code": company.code,
                "market": company.market,
                "country": "KR",
            }
            batch.create("companies", values)


def save_overseas_companies(
    workspace: Workspace, companies: Sequence[OverseasCompany], known_at: int
) -> None:
    """명단에 있는 해외 회사만 넣는다. 종목코드는 비운다."""
    known = {
        company.name
        for company in workspace.graph.companies.nodes
        if company.code is None
    }
    new = [company for company in companies if company.name not in known]
    with workspace.open_batch(known_at) as batch:
        for company in new:
            values = {"name": company.name, "country": company.country}
            batch.create("companies", values)
