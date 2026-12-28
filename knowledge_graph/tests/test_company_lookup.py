import pytest

from knowledge_graph.supply.company_lookup import (
    Company,
    UnmatchedReason,
    create_company_index,
    find_company,
)
from knowledge_graph.supply.errors import SupplyError


def test_v5_korean_and_english_names_find_same_company(index):
    korean = find_company(index, "에스케이하이닉스 주식회사")
    english = find_company(index, "SK hynix Inc.")
    assert korean == english
    assert korean.stock_code == "000660"


def test_v5_same_korean_and_english_name_is_one_candidate():
    company = Company("C1", "NAVER", "NAVER Corp.", "035420")
    index = create_company_index([company], {})
    assert find_company(index, "NAVER") == company


def test_v5_unlisted_company_with_same_name_blocks_choice(index):
    assert find_company(index, "가나다전자") is UnmatchedReason.AMBIGUOUS


def test_v5_alias_settles_ambiguous_name(companies):
    index = create_company_index(companies, {"가나다전자": "900101"})
    assert find_company(index, "가나다전자(주)").stock_code == "900101"


def test_alias_to_missing_stock_code_is_an_error(companies):
    with pytest.raises(SupplyError, match="999999"):
        create_company_index(companies, {"없는회사": "999999"})


def test_two_aliases_that_clean_to_same_name_must_agree(companies):
    aliases = {"네이버": "035420", "네이버(주)": "000660"}
    with pytest.raises(SupplyError, match="got two"):
        create_company_index(companies, aliases)
