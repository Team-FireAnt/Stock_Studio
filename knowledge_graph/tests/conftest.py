"""여러 테스트가 같이 쓰는 가짜 회사 목록, 입력 파일, 데이터베이스."""

import csv
import json
import os
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pytest

from knowledge_graph.supply import alias_file
from knowledge_graph.supply.company_lookup import (
    Company,
    CompanyIndex,
    create_company_index,
)
from knowledge_graph.supply.contract_history import ContractEntry
from knowledge_graph.supply.disclosure import Disclosure, DisclosureKind
from knowledge_graph.supply.input_files import TIME_FILE_NAME
from knowledge_graph.supply.relation_builder import RelationBuilder

DATA_DIRECTORY = Path(__file__).parent / "data"


@pytest.fixture(autouse=True)
def use_test_aliases(monkeypatch: pytest.MonkeyPatch) -> None:
    """진짜 별명의 종목은 가짜 회사 목록에 없어서 시험용 파일을 쓴다."""
    path = DATA_DIRECTORY / "aliases.tsv"
    monkeypatch.setattr(alias_file, "ALIAS_PATH", path)


@pytest.fixture(autouse=True)
def create_empty_time_file(tmp_path: Path) -> None:
    """공시 시각 파일이 없으면 오류라서 빈 파일을 둔다."""
    (tmp_path / TIME_FILE_NAME).touch()


@pytest.fixture
def companies() -> list[Company]:
    path = DATA_DIRECTORY / "companies.tsv"
    with path.open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(file, delimiter="\t")
        return [Company(**row) for row in rows]


@pytest.fixture
def index(companies: list[Company]) -> CompanyIndex:
    return create_company_index(companies, {"네이버": "035420"})


@pytest.fixture
def builder(index: CompanyIndex) -> RelationBuilder:
    return RelationBuilder(index, data_start=date(2025, 1, 1))


@pytest.fixture
def make_disclosure() -> Callable[..., Disclosure]:
    """한미반도체 → SK하이닉스 공시에서 필요한 칸만 바꿔 만든다."""

    def _make(disclosure_id: str, **changes: object) -> Disclosure:
        day = f"{disclosure_id[:4]}-{disclosure_id[4:6]}-{disclosure_id[6:8]}"
        values = {
            "disclosure_id": disclosure_id,
            "disclosed_on": date.fromisoformat(day),
            "report_name": "단일판매ㆍ공급계약체결",
            "kind": DisclosureKind.SIGNED,
            "is_readable": True,
            "seller_corp_code": "C03",
            "seller_name": "한미반도체",
            "seller_stock_code": "042700",
            "counterparty": "SK하이닉스(SK Hynix Inc.)",
            "subsidiary": "",
            "item": "기타 판매ㆍ공급계약",
            "detail": "TC BONDER 장비 수주",
            "signed_on": date(2026, 1, 14),
            "contract_end": date(2026, 4, 1),
            "corrected_on": None,
            "related_on": (),
        }
        return Disclosure(**(values | changes))

    return _make


@pytest.fixture
def make_entry(
    make_disclosure: Callable[..., Disclosure],
) -> Callable[..., ContractEntry]:
    """사는 회사를 안 주면 SK하이닉스다."""

    def _make(
        disclosure_id: str,
        buyer_key: frozenset[str] = frozenset({"C02"}),
        contract_id: str | None = None,
        **changes: object,
    ) -> ContractEntry:
        disclosure = make_disclosure(disclosure_id, **changes)
        return ContractEntry(
            contract_id or disclosure_id, disclosure, buyer_key
        )

    return _make


@pytest.fixture
def input_files(tmp_path, companies):
    company_path = tmp_path / "companies.jsonl"
    company_path.write_text("\n".join(
        json.dumps({
            "corp_eng_name": row.pop("english_name"), **row
        }, ensure_ascii=False)
        for row in map(asdict, companies)
    ), encoding="utf-8")

    def _write(*rows):
        path = tmp_path / "disclosures.jsonl"
        path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        return [str(path), str(company_path)]

    return _write


@pytest.fixture
def database(monkeypatch):
    """시험마다 스키마를 새로 만들고 지워서 다른 표를 건드리지 않는다."""
    import psycopg

    url = os.environ["TEST_DATABASE_URL"]
    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
        connection.execute(f"SET search_path TO {schema}")
        monkeypatch.setenv(
            "GRAPH_DATABASE_URL",
            f"{url}?options=-csearch_path%3D{schema}",
        )
        yield connection
        connection.execute(f"DROP SCHEMA {schema} CASCADE")
