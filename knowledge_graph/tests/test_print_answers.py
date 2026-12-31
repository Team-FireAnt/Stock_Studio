from datetime import date

from knowledge_graph.supply.print_answers import create_answer_lines
from knowledge_graph.supply.supply_graph import create_supply_graph

KNOWN_AT = 1768402800  # 2026-01-15 0시(한국 시간)


def test_answers_are_written_for_every_stock(companies, make_disclosure):
    disclosure = make_disclosure(
        "20260114800028", contract_end=date(2026, 4, 1)
    )
    graph = create_supply_graph([disclosure], companies, {})
    lines = list(create_answer_lines(graph, [KNOWN_AT, 0]))
    assert len(lines) == 2 * len(graph.companies)
    assert f"{KNOWN_AT}\t000660\t042700\t" in lines
    assert f"{KNOWN_AT}\t042700\t\t000660" in lines
    assert "0\t000660\tnull\tnull" in lines
