from datetime import date, timedelta

import pytest

from knowledge_graph.co_movement.link_score import LinkParameters
from knowledge_graph.co_movement.parameter_history import (
    PARAMETER_HISTORY,
    ParameterRecord,
    find_record,
)
from knowledge_graph.price_reaction.errors import PriceError


def create_record(number, effective_on, window=120, decided_on=None):
    return ParameterRecord(
        number, LinkParameters(window, 0.3),
        effective_on - timedelta(days=1), effective_on,
        decided_on or effective_on,
    )


OLD = create_record(1, date(2026, 12, 29))
NEW = create_record(2, date(2027, 7, 1), window=180)


def test_v31_uses_value_of_that_day():
    history = (OLD, NEW)
    assert find_record(history, date(2027, 6, 30)) is OLD
    assert find_record(history, date(2027, 7, 1)) is NEW


def test_v31_day_before_first_value_is_an_error():
    with pytest.raises(PriceError, match="2017-12-31"):
        find_record(PARAMETER_HISTORY, date(2017, 12, 31))


def test_v31_each_year_uses_value_chosen_before_it():
    for year in range(2018, 2026):
        record = find_record(PARAMETER_HISTORY, date(year, 1, 1))
        assert record.chosen_until == date(year - 1, 12, 31)
        assert record.parameters == LinkParameters(120, 0.3)


def test_v31_records_are_in_order_and_chosen_before_use():
    numbers = [record.number for record in PARAMETER_HISTORY]
    starts = [record.effective_on for record in PARAMETER_HISTORY]
    assert numbers == list(range(1, len(numbers) + 1))
    assert starts == sorted(set(starts))
    for record in PARAMETER_HISTORY:
        assert record.chosen_until < record.effective_on
        assert record.chosen_until < record.decided_on
