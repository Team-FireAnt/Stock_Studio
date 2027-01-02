"""이름으로 회사를 찾는 규칙(명세 7.2) (검증 29). 회사는 모두 지어낸 것이다."""

import json
from pathlib import Path

import pytest

from knowledge_graph.company_names import (
    CompanyDirectory,
    NamedCompany,
    read_aliases,
    read_unlisted_keys,
    simplify_name,
)

DIRECTORY = CompanyDirectory(
    [
        NamedCompany(1, ("가상전자", "Gasang Electronics")),
        NamedCompany(2, ("가상소재",)),
        NamedCompany(3, ("가상물산",)),
        NamedCompany(4, ("가상물산",)),
        NamedCompany(5, ("가상부품유한회사",)),
        NamedCompany(6, ("GS가상", "GS Gasang Corporation")),
        NamedCompany(7, ("가상중공업",), ("옛가상중공업", "가상상사")),
    ],
    unlisted_keys=frozenset({"가상물류", "가상상사", "가상운송"}),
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
        "가상전자(주)(Gasang Electronics Co., Ltd.)",
        "가상전자（Gasang Electronics）",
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


@pytest.mark.parametrize(
    "text", ["가상전자, 모르는상사", "가상전자, Vietnam", "가상전자 외 공장"]
)
def test_several_names_are_left_when_one_is_unknown(text: str) -> None:
    """회사라는 표시가 없으면 앞 회사의 지사일 수 있다."""
    assert DIRECTORY.find_all(text).companies == ()


@pytest.mark.parametrize(
    "text",
    [
        "가상전자 외 2곳",
        "가상전자 외 다수",
        "가상전자, (주)모르는상사",
        "가상전자, Unknown Trading GmbH",
        "가상전자, Unknown Semiconductor (China) Ltd.(UNKN)",
        "가상전자, 가상운송",
    ],
)
def test_known_company_is_found_beside_other_companies(text: str) -> None:
    match = DIRECTORY.find_all(text)
    assert match.companies == (1,)
    assert match.has_others


def test_only_company_has_no_others() -> None:
    assert not DIRECTORY.find_all("가상전자").has_others
    assert not DIRECTORY.find_all("가상전자, 가상소재").has_others


@pytest.mark.parametrize(
    "text", ["GS가상", "지에스가상(주)", "주식회사 지에스 가상", "gs 가상"]
)
def test_letters_written_in_korean_are_same(text: str) -> None:
    assert DIRECTORY.find_all(text).companies == (6,)


def test_listed_company_sharing_name_with_unlisted_is_not_chosen() -> None:
    directory = CompanyDirectory(
        [NamedCompany(1, ("(주)가상물류",))], frozenset({"가상물류"})
    )
    assert directory.find_all("가상물류").is_ambiguous


@pytest.mark.parametrize("text", ["(주)옛가상중공업", "가상상사"])
def test_confirmed_alias_wins(text: str) -> None:
    """이름이 같은 비상장사가 있어도 확인한 별명이면 그 회사다."""
    assert DIRECTORY.find_all(text).companies == (7,)


@pytest.mark.parametrize("text", ["", "-", "***"])
def test_empty_name_is_not_a_company(text: str) -> None:
    assert DIRECTORY.find_all(text).companies == ()
    assert DIRECTORY.find_key(text) == frozenset()


def test_same_company_written_differently_has_same_key() -> None:
    key = DIRECTORY.find_key("지에스가상(주)")
    assert key == DIRECTORY.find_key("GS Gasang Corp.")
    unknown = DIRECTORY.find_key("(주)모르는 상사")
    assert unknown == DIRECTORY.find_key("모르는상사") != key


def test_every_confirmed_alias_points_to_one_company() -> None:
    names = [name for names in read_aliases().values() for name in names]
    assert names
    assert len(names) == len(set(map(simplify_name, names)))


def test_unlisted_names_are_empty_until_received(tmp_path: Path) -> None:
    path = tmp_path / "unlisted_names.txt"
    assert read_unlisted_keys(path) == frozenset()
    path.write_text("(주)가상물류\nGS운송\n", encoding="utf-8")
    assert read_unlisted_keys(path) == {"가상물류", "지에스운송"}


def test_alias_without_disclosure_is_not_used(tmp_path: Path) -> None:
    """별명은 회사가 낸 공시로 확인한 것만 쓴다."""
    aliases = [
        {"code": "990010", "name": "가소", "disclosure_id": "made-up-1"},
        {"code": "990010", "name": "소재왕", "disclosure_id": None},
    ]
    path = tmp_path / "aliases.json"
    path.write_text(json.dumps({"aliases": aliases}), encoding="utf-8")
    assert read_aliases(path) == {"990010": ["가소"]}
