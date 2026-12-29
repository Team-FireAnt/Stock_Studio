from collections import Counter
from datetime import date

import pytest

from knowledge_graph.price_reaction.disclosure_days import Role
from knowledge_graph.price_reaction.event_builder import (
    MIXED_DAY,
    create_stock_result,
)
from knowledge_graph.price_reaction.event_file import write_events
from knowledge_graph.price_reaction.excess_return import MissingReason
from knowledge_graph.price_reaction.usual_range import MoveSize
from knowledge_graph.tests.price_helpers import (
    create_days,
    create_prices,
    create_stock_disclosures,
)

DAYS = create_days(300)
INDEX = {day: 100.0 for day in DAYS}


def _create_closes(jumps=None):
    """하루는 1% 오르고 하루는 그만큼 내린다. jumps는 자리 → 가격이다."""
    closes = {day: 1000 + 10 * (i % 2) for i, day in enumerate(DAYS)}
    return closes | {DAYS[i]: price for i, price in (jumps or {}).items()}


def _create(disclosures, closes=None):
    return create_stock_result(
        create_prices(closes or _create_closes()), "KOSPI", INDEX,
        disclosures, {},
    )


def test_v41_event_goes_from_its_day_to_the_next():
    result = _create(
        create_stock_disclosures(supplier=[250]), _create_closes({251: 1100})
    )
    (event,) = result.events
    assert (event.start_day, event.end_day) == (DAYS[250], DAYS[251])
    assert (event.start_close, event.end_close) == (1000, 1100)
    assert event.move.excess == pytest.approx(0.1)
    assert event.size is MoveSize.BIG_UP


def test_v45_correction_day_is_neither_event_nor_quiet():
    result = _create(create_stock_disclosures(
        supplier=[100, 250], customer=[250], other=[100, 150]
    ))
    assert [event.role for event in result.events] == [
        Role.SUPPLIER, Role.CUSTOMER
    ]
    assert result.skipped == Counter({(Role.SUPPLIER, MIXED_DAY): 1})
    # 움직임 299개에서 공시가 들어간 세 날을 뺀다.
    assert result.quiet_days == 299 - 3


def test_v42_event_without_price_is_skipped_with_reason():
    closes = _create_closes()
    del closes[DAYS[251]]
    result = _create(
        create_stock_disclosures(supplier=[250, 299]), closes
    )
    assert result.events == ()
    assert result.skipped == Counter({
        (Role.SUPPLIER, MissingReason.NO_PRICE.value): 1,
        (Role.SUPPLIER, MissingReason.NO_NEXT_DAY.value): 1,
    })


def test_v41_counts_quiet_days_above_market():
    result = _create(create_stock_disclosures())
    assert (result.quiet_days, result.quiet_ups) == (299, 150)


def test_v47_same_rule_is_used_on_quiet_days():
    # 앞선 날이 120일보다 적은 처음 120일은 모름이다.
    closes = _create_closes()
    sizes = _create(create_stock_disclosures(), closes).quiet_sizes
    assert sizes[MoveSize.UNKNOWN] == 120
    assert sizes.total() == 299


def test_v46_event_does_not_change_with_later_prices():
    disclosures = create_stock_disclosures(supplier=[250])
    early, = _create(disclosures).events
    late, = _create(
        disclosures, _create_closes({i: 1200 for i in range(252, 300)})
    ).events
    assert (early.usual, early.features) == (late.usual, late.features)


def test_v48_saved_line_says_unknown_instead_of_zero(tmp_path):
    path = tmp_path / "events.tsv"
    write_events(
        _create(create_stock_disclosures(supplier=[50])).events, path
    )
    header, line = path.read_text(encoding="utf-8").splitlines()
    row = dict(zip(header.split("\t"), line.split("\t"), strict=True))
    assert row["role"] == "공급사"
    assert row["start_day"] == str(DAYS[50])
    assert row["size"] == "모름"
    for name in ("usual_low", "sales_ratio", "past_count", "disclosed_time"):
        assert row[name] == "모름"
    assert date.fromisoformat(row["end_day"]) == DAYS[51]
