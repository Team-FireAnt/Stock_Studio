"""여러 테스트가 같이 쓰는 가짜 회사 목록."""

import csv
from pathlib import Path

import pytest

from knowledge_graph.supply.company_lookup import (
    Company,
    CompanyIndex,
    create_company_index,
)

DATA_DIRECTORY = Path(__file__).parent / "data"


@pytest.fixture
def companies() -> list[Company]:
    path = DATA_DIRECTORY / "companies.tsv"
    with path.open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(file, delimiter="\t")
        return [Company(**row) for row in rows]


@pytest.fixture
def index(companies: list[Company]) -> CompanyIndex:
    return create_company_index(companies, {"네이버": "035420"})
