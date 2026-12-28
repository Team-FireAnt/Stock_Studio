"""파일을 VM처럼 읽은 답이 관계 줄에서 계산한 답과 같은지 본다."""

import json
import random
from datetime import date, datetime, timedelta

import pytest

from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.disclosure import DisclosureKind
from knowledge_graph.supply.disclosure_batch import process_disclosures
from knowledge_graph.supply.leader_file import write_leader_file
from knowledge_graph.supply.relation_view import find_visible_relations
from knowledge_graph.supply.supplier_timeline import create_supplier_timeline
from knowledge_graph.tests.helpers import get_lines

DATA_START = date(2025, 1, 1)
STOCK_CODES = ["000660", "005930", "009150", "035420", "042700"]
BUYERS = ["SK하이닉스", "삼성전자", "삼성전기", "네이버", "", "ABC Inc.",
          "삼성전자, SK하이닉스"]


def _write_and_read(path, relations):
    write_leader_file(path, create_supplier_timeline(
        relations, STOCK_CODES, DATA_START
    ))
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _read_like_vm(rows, leader, at):
    known = [row for row in rows
             if row["leader"] == leader and row["known_at"] <= at.timestamp()]
    return max(known, key=lambda row: row["known_at"])["suppliers"] \
        if known else None


def test_v10_file_has_the_agreed_shape(tmp_path, builder, make_disclosure):
    result = builder.process_disclosure(make_disclosure("20260114800028"))
    path = tmp_path / "relations.jsonl"
    rows = _write_and_read(path, result.relations)
    assert rows[1] == {
        "leader": "000660", "known_at": 1768402800,
        "suppliers": ["042700"], "competitors": None, "theme_peers": None,
        "co_movers": None, "holdings": None,
    }
    assert path.read_bytes().startswith(b'{"leader": "000660"')


def test_v10_empty_list_and_unknown_are_different(tmp_path):
    rows = _write_and_read(tmp_path / "relations.jsonl", [])
    start = datetime(2025, 1, 1, tzinfo=KOREA_TIME)
    before = start - timedelta(seconds=1)
    assert _read_like_vm(rows, "000660", start) == []
    assert _read_like_vm(rows, "000660", before) is None
    assert _read_like_vm(rows, "999999", start) is None


def _make_random_disclosures(make_disclosure, seed):
    chance = random.Random(seed)
    days = []
    for number in range(60):
        day = date(2025, 1, 1) + timedelta(chance.randrange(500))
        changes = {
            "seller_corp_code": f"S{number % 3}",
            "seller_stock_code": f"90010{number % 3}",
            "counterparty": chance.choice(BUYERS),
            "signed_on": day,
            "contract_end": chance.choice(
                [None, day + timedelta(chance.randrange(-5, 300))]
            ),
        }
        action = chance.random()
        if days and action < 0.3:
            changes["corrected_on"] = chance.choice(days)
        elif days and action < 0.5:
            changes["kind"] = DisclosureKind.CANCELLED
            changes["related_on"] = (chance.choice(days),)
        days.append(day)
        yield make_disclosure(f"{day:%Y%m%d}{number:06d}", **changes)


@pytest.mark.parametrize("seed", range(20))
def test_v10_file_answers_match_relations_at_every_change(
    tmp_path, builder, make_disclosure, seed
):
    disclosures = _make_random_disclosures(make_disclosure, seed)
    relations = get_lines(process_disclosures(builder, disclosures))
    rows = _write_and_read(tmp_path / "relations.jsonl", relations)
    assert relations
    # 바뀔 수 있는 시각은 모두 0시다. 매일 0시와 그 1초 전을 다 본다.
    midnight = datetime(2025, 1, 1, tzinfo=KOREA_TIME)
    for day in range(900):
        for seconds in (0, 86399):
            at = midnight + timedelta(day, seconds)
            visible = find_visible_relations(relations, at)
            for leader in STOCK_CODES:
                expected = sorted({
                    line.from_id for line in visible if line.to_id == leader
                })
                assert _read_like_vm(rows, leader, at) == expected
