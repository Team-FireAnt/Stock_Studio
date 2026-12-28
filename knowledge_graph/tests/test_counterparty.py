import csv
from pathlib import Path

import pytest

from knowledge_graph.supply.counterparty import find_buyers


def _read_cases() -> list[dict[str, str]]:
    path = Path(__file__).parent / "data" / "confusing_names.tsv"
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t"))


def test_v5_has_at_least_thirty_confusing_names():
    assert len(_read_cases()) >= 30


@pytest.mark.parametrize(
    "case", _read_cases(), ids=lambda case: case["counterparty"] or "빈 값"
)
def test_v5_confusing_name(index, case):
    result = find_buyers(index, case["counterparty"])
    stock_codes = [buyer.company.stock_code for buyer in result.buyers]
    reasons = [name.reason.value for name in result.unmatched]
    assert ",".join(stock_codes) == case["stock_codes"]
    assert ",".join(reasons) == case["reasons"]


def test_v5_written_name_is_kept_as_is(index):
    result = find_buyers(index, "에스케이하이닉스 주식회사, ABC Inc.")
    assert result.buyers[0].written_name == "에스케이하이닉스 주식회사"
    assert result.unmatched[0].written_name == "ABC Inc."


def test_v5_same_company_written_twice_is_one_buyer(index):
    result = find_buyers(index, "SK하이닉스 / SK hynix Inc.")
    assert len(result.buyers) == 1


def test_v5_short_name_after_company_word_can_split(index):
    # SK하이닉스에 장비를 파는 회사들의 실제 공시에 22번 나온 표기다.
    result = find_buyers(
        index, "SK하이닉스, SK hynix Semiconductor (China) Ltd.(SKHYCL)"
    )
    assert [buyer.company.stock_code for buyer in result.buyers] == ["000660"]


@pytest.mark.parametrize("counterparty", [
    "삼성전자, Vietnam(SEV)", "삼성전자, 베트남 법인(ABC Co., Ltd.)",
])
def test_v5_short_name_alone_is_not_a_company(index, counterparty):
    assert find_buyers(index, counterparty).buyers == ()


def test_v5_untrusted_split_keeps_whole_text(index):
    result = find_buyers(index, "삼성전자, Vietnam")
    assert result.unmatched[0].written_name == "삼성전자, Vietnam"
