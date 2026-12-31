"""이름으로 회사를 찾는 규칙(명세 7.2) (검증 29). 회사는 모두 지어낸 것이다."""

import json
from pathlib import Path

import pytest

from knowledge_graph.company_names import (
    CompanyDirectory,
    NamedCompany,
    read_aliases,
)

DIRECTORY = CompanyDirectory(
    [
        NamedCompany(1, ("가상전자", "Gasang Electronics")),
        NamedCompany(2, ("가상소재",)),
        NamedCompany(3, ("가상물산",)),
        NamedCompany(4, ("가상물산",)),
        NamedCompany(5, ("가상부품유한회사",)),
    ]
)


@pytest.mark.parametrize(
    "text",
    [
        "가상전자",
        "(주)가상전자",
        "㈜ 가상전자",
        "가상전자 주식회사",
        "가상 전자",
        "Gasang Electronics Co., Ltd.",
        "GASANG ELECTRONICS CO.,LTD",
        "가상전자(Gasang Electronics Co., Ltd.)",
    ],
)
def test_same_name_is_found(text: str) -> None:
    assert DIRECTORY.find_all(text).companies == (1,)


@pytest.mark.parametrize(
    "text",
    [
        "가상전자(베트남)",
        "Gasang Electronics (Vietnam) Co., Ltd.",
        "가상전자유한회사",
        "Gasang Electronics LLC",
        "가상전자 베트남 법인, 가상소재",
        "가상부품",
        "가상전자서비스",
    ],
)
def test_v29_other_company_is_not_guessed(text: str) -> None:
    """자회사와 해외 법인을 본사로 잇지 않는다."""
    match = DIRECTORY.find_all(text)
    assert match.companies == ()
    assert match.reason


def test_same_name_of_two_companies_is_not_chosen() -> None:
    match = DIRECTORY.find_all("가상물산")
    assert match.companies == ()
    assert match.is_ambiguous


@pytest.mark.parametrize(
    "text",
    ["가상전자, 가상소재", "가상전자 및 (주)가상소재", "가상전자/가상소재"],
)
def test_several_names_are_split_when_all_are_known(text: str) -> None:
    assert DIRECTORY.find_all(text).companies == (1, 2)


def test_several_names_are_left_when_one_is_unknown() -> None:
    assert DIRECTORY.find_all("가상전자, 모르는상사").companies == ()


def test_alias_without_disclosure_is_not_used(tmp_path: Path) -> None:
    """별명은 회사가 낸 공시로 확인한 것만 쓴다."""
    aliases = [
        {"code": "990010", "name": "가소", "disclosure_id": "made-up-1"},
        {"code": "990010", "name": "소재왕", "disclosure_id": None},
    ]
    path = tmp_path / "aliases.json"
    path.write_text(json.dumps({"aliases": aliases}), encoding="utf-8")
    assert read_aliases(path) == {"990010": ["가소"]}
