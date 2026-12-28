from pathlib import Path

import pytest

from knowledge_graph.supply import alias_file
from knowledge_graph.supply.alias_file import read_aliases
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


def test_real_alias_file_can_be_read():
    path = Path(alias_file.__file__).parent / "company_aliases.tsv"
    assert read_aliases(path)
