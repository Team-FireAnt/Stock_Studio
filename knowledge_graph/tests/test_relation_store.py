import pytest

from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation_store import (
    read_relations,
    write_relations,
)


@pytest.fixture
def relations(builder, make_disclosure):
    disclosure = make_disclosure(
        "20260114800028", counterparty="삼성전자, SK하이닉스"
    )
    return list(builder.process_disclosure(disclosure).relations)


def test_saved_relations_are_read_back_as_is(tmp_path, relations):
    path = tmp_path / "relations.jsonl"
    write_relations(path, relations)
    assert read_relations(path) == relations
    assert "한미반도체" in path.read_text(encoding="utf-8")


def test_failed_write_keeps_the_old_file(tmp_path, relations):
    path = tmp_path / "relations.jsonl"
    write_relations(path, relations)
    with pytest.raises(SupplyError, match="twice"):
        write_relations(path, relations + relations[:1])
    assert read_relations(path) == relations
