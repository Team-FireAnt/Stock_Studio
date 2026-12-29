from datetime import time

import pytest

from knowledge_graph.price_reaction.contract_facts import (
    ContractFacts,
    combine_facts,
    read_contract_facts,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.price_reaction.event_features import (
    count_past_events,
    find_usual_value,
    sum_past_excess,
)
from knowledge_graph.price_reaction.excess_return import MissingReason
from knowledge_graph.price_reaction.price_files import DailyBar
from knowledge_graph.tests.price_helpers import create_days, create_moves

DAYS = create_days(600)


def test_v46_past_count_ignores_same_day_and_later():
    # 1년은 거래일로 261일쯤이라 200, 350, 399만 앞선 1년 안에 있다.
    positions = [10, 200, 350, 399, 400, 401, 500]
    assert count_past_events(DAYS, positions, 400) == 3


def test_v48_past_count_is_unknown_without_a_year_of_data():
    assert count_past_events(DAYS, [10], 100) is None


def test_v46_past_excess_stops_at_the_start_price():
    # 자리 10이 공시가 들어간 하루다. 자리 9는 그 시작 가격에서 끝난다.
    moves = create_moves([0.5] * 5 + [0.01] * 5 + [0.5] * 5)
    assert sum_past_excess(moves, 10) == pytest.approx(0.05)


def test_v48_past_excess_is_unknown_with_a_missing_day():
    moves = create_moves([0.01] * 20)
    moves[6] = MissingReason.NO_PRICE
    assert sum_past_excess(moves, 10) is None
    assert sum_past_excess(moves, 4) is None


def test_v46_usual_value_is_median_of_twenty_days_before():
    bars = {
        day: DailyBar(1, 1, i) for i, day in enumerate(DAYS[:40])
    }
    assert find_usual_value(bars, DAYS, 30) == 19.5
    assert find_usual_value(bars, DAYS, 19) is None
    del bars[DAYS[25]]
    assert find_usual_value(bars, DAYS, 30) is None


def test_v48_reads_contract_and_keeps_unknown_apart(tmp_path):
    path = tmp_path / "contracts.tsv"
    path.write_text(
        "1\t12.5\t2026-01-01\t2026-01-31\n2\t\t\t2026-01-31\n"
        "3\t0\t2026-01-31\t2026-01-01\n", encoding="utf-8",
    )
    assert read_contract_facts(path, {"1": time(16, 40)}) == {
        "1": ContractFacts(12.5, 30, time(16, 40)),
        "2": ContractFacts(), "3": ContractFacts(),
    }


def test_v48_missing_contract_file_is_an_error(tmp_path):
    with pytest.raises(PriceError, match="contracts.tsv"):
        read_contract_facts(tmp_path / "contracts.tsv", {})


def test_v45_same_day_contracts_are_combined():
    facts = {
        "1": ContractFacts(10.0, 30, time(16, 40)),
        "2": ContractFacts(5.0, 90, time(9, 10)),
        "3": ContractFacts(None, 10, None),
    }
    assert combine_facts(facts, ["1", "2"]) == ContractFacts(
        15.0, 90, time(9, 10)
    )
    assert combine_facts(facts, ["1", "3"]) == ContractFacts(None, 30, None)
    assert combine_facts(facts, ["없는 번호"]) == ContractFacts()
