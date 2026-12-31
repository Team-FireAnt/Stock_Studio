from pathlib import Path

import pytest

from knowledge_graph.supply import alias_file
from knowledge_graph.supply.alias_file import read_aliases
from knowledge_graph.supply.company_lookup import (
    Company,
    create_company_index,
    find_company,
)
from knowledge_graph.supply.errors import SupplyError


def _write(tmp_path: Path, text: str, encoding: str = "utf-8") -> Path:
    path = tmp_path / "aliases.tsv"
    path.write_text(text, encoding=encoding)
    return path


def test_reads_aliases_and_skips_comments(tmp_path):
    path = _write(tmp_path, "# 설명\n\n네이버\t035420\n", "utf-8-sig")
    assert read_aliases(path) == {"네이버": "035420"}


def test_line_without_tab_is_an_error(tmp_path):
    path = _write(tmp_path, "네이버 035420\n")
    with pytest.raises(SupplyError, match="aliases.tsv:1"):
        read_aliases(path)


def test_alias_with_two_stock_codes_is_an_error(tmp_path):
    path = _write(tmp_path, "네이버\t035420\n네이버\t000660\n")
    with pytest.raises(SupplyError, match="got two"):
        read_aliases(path)


@pytest.mark.parametrize("written, stock_code", [
    ("엘아이지넥스원(주)", "079550"),
    ("에이치디씨현대산업개발 주식회사", "294870"),
    ("㈜케이티", "030200"),
    ("지에스건설(주)", "006360"),
    ("삼성물산 주식회사", "028260"),
])
def test_v5_real_aliases_find_names_written_in_disclosures(
    written, stock_code
):
    path = Path(alias_file.__file__).with_name("company_aliases.tsv")
    aliases = read_aliases(path)
    companies = [
        Company(code, f"회사{code}", "", code)
        for code in set(aliases.values())
    ]
    index = create_company_index(companies, aliases)
    assert find_company(index, written).stock_code == stock_code
