"""공시 전체를 처리해 저장할 내용을 만든다."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from knowledge_graph.supply.build_result import BuildResult
from knowledge_graph.supply.company_lookup import (
    Company,
    create_company_index,
)
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.disclosure_batch import process_disclosures
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation import Relation
from knowledge_graph.supply.relation_builder import RelationBuilder


@dataclass(frozen=True)
class SupplyGraph:
    """companies는 종목코드가 있는 회사다. results는 처리한 순서다.

    companies에 있는 종목만 data_start부터 공급사가 "없음"이라고 말할 수
    있다. 나머지는 "모름"이다.
    """

    data_start: date
    companies: tuple[Company, ...]
    results: tuple[tuple[Disclosure, BuildResult], ...]

    @property
    def relations(self) -> list[Relation]:
        return [
            relation for _, result in self.results
            for relation in result.relations
        ]


def create_supply_graph(
    disclosures: Iterable[Disclosure],
    companies: Iterable[Company],
    aliases: Mapping[str, str],
    saved_times: Mapping[str, datetime | None] | None = None,
) -> SupplyGraph:
    """saved_times는 공시 번호 → 저장된 시각이다. 있으면 그때부터 안다."""
    disclosures = list(disclosures)
    companies = list(companies)
    if not disclosures:
        raise SupplyError("supply graph: expected disclosures but got none")
    data_start = min(item.disclosed_on for item in disclosures)
    index = create_company_index(companies, aliases)
    results = process_disclosures(
        RelationBuilder(index, data_start), disclosures, saved_times
    )
    listed = tuple(item for item in companies if item.stock_code)
    return SupplyGraph(data_start, listed, tuple(results))
