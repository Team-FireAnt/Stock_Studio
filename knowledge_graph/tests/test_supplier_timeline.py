"""목록이 바뀌는 시각에만 줄이 생기는지 본다."""

from datetime import date, datetime

import pytest

from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.disclosure import DisclosureKind
from knowledge_graph.supply.disclosure_batch import process_disclosures
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.supplier_timeline import create_supplier_timeline
from knowledge_graph.tests.helpers import get_lines

DATA_START = date(2025, 1, 1)
FIRST = "20260114800028"


def _create_rows(relations, stock_codes=("000660", "042700")):
    timeline = create_supplier_timeline(relations, stock_codes, DATA_START)
    return [
        (item.leader, item.known_at.strftime("%Y-%m-%d %H:%M:%S"),
         item.suppliers)
        for item in timeline
    ]


def test_v3_hynix_has_hanmi_and_hanmi_has_nobody(builder, make_disclosure):
    results = process_disclosures(builder, [make_disclosure(FIRST)])
    assert _create_rows(get_lines(results)) == [
        ("000660", "2025-01-01 00:00:00", ()),
        ("000660", "2026-01-15 00:00:00", ("042700",)),
        ("000660", "2026-04-02 00:00:00", ()),
        ("042700", "2025-01-01 00:00:00", ()),
    ]


def test_v9_extended_contract_leaves_no_gap(builder, make_disclosure):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure("20260302800011", corrected_on=date(2026, 1, 14),
                        contract_end=date(2026, 6, 30)),
    ])
    assert _create_rows(get_lines(results), ["000660"]) == [
        ("000660", "2025-01-01 00:00:00", ()),
        ("000660", "2026-01-15 00:00:00", ("042700",)),
        ("000660", "2026-07-01 00:00:00", ()),
    ]


def test_v9_supplier_with_two_contracts_is_listed_once(
    builder, make_disclosure
):
    results = process_disclosures(builder, [
        make_disclosure(FIRST),
        make_disclosure("20260201800001", signed_on=date(2026, 2, 1),
                        contract_end=date(2026, 5, 1)),
        make_disclosure("20260310800045", kind=DisclosureKind.CANCELLED,
                        related_on=(date(2026, 1, 14),)),
    ])
    assert _create_rows(get_lines(results), ["000660"]) == [
        ("000660", "2025-01-01 00:00:00", ()),
        ("000660", "2026-01-15 00:00:00", ("042700",)),
        ("000660", "2026-05-02 00:00:00", ()),
    ]


def test_v9_contract_already_ended_changes_nothing(builder, make_disclosure):
    disclosure = make_disclosure(FIRST, contract_end=date(2026, 1, 10))
    results = process_disclosures(builder, [disclosure])
    assert len(_create_rows(get_lines(results), ["000660"])) == 1


def test_v8_fraction_of_a_second_is_rounded_up(builder, make_disclosure):
    saved_at = datetime(2026, 1, 14, 10, 30, 0, 1, tzinfo=KOREA_TIME)
    result = builder.process_disclosure(make_disclosure(FIRST), saved_at)
    rows = _create_rows(result.relations, ["000660"])
    assert rows[1][1] == "2026-01-14 10:30:01"


def test_buyer_outside_the_company_list_is_an_error(builder, make_disclosure):
    result = builder.process_disclosure(make_disclosure(FIRST))
    with pytest.raises(SupplyError, match="000660"):
        _create_rows(result.relations, ["042700"])
