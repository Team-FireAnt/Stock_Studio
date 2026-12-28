import pytest

from knowledge_graph.supply.name_cleaning import clean_name


@pytest.mark.parametrize("name", [
    "SK하이닉스", "SK하이닉스(주)", "㈜ SK하이닉스", "( 주 )SK 하이닉스",
    "에스케이하이닉스 주식회사", "주식회사 에스케이하이닉스",
])
def test_v5_same_company_gets_same_name(name):
    assert clean_name(name) == "에스케이하이닉스"


@pytest.mark.parametrize("name", [
    "SK hynix Inc.", "SK HYNIX INC", "SK hynix Co., Ltd.",
    "SK hynix Co.,Ltd", "SK hynix Corporation",
])
def test_v5_english_company_words_are_removed(name):
    assert clean_name(name) == clean_name("SK hynix")


def test_v5_company_word_inside_a_name_is_kept():
    assert clean_name("Coinc") != clean_name("Co")
    assert clean_name("SK하이닉스 유한회사") != clean_name("SK하이닉스")


@pytest.mark.parametrize("name", ["", "  ", "-", "(주)", "주식회사"])
def test_v5_name_without_letters_is_empty(name):
    assert clean_name(name) == ""
