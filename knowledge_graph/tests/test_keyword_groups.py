from datetime import date, datetime

import pytest

from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.keyword_finder import (
    KEYWORD_PATH,
    read_keyword_rules,
)
from knowledge_graph.supply.keyword_groups import group_by_keyword, main
from knowledge_graph.supply.relation import (
    Relation,
    RelationStatus,
    RelationType,
)
from knowledge_graph.supply.relation_lines import find_content
from knowledge_graph.supply.relation_store import write_relations

RULES = read_keyword_rules(KEYWORD_PATH)
KNOWN = datetime(2026, 1, 15, 9, 1, tzinfo=KOREA_TIME)
START = "2026-01-15 공시, 파는 회사: 가, 사는 회사: 나"


def create_relation(number, seller, buyer, content, **changes):
    values = {
        "relation_id": number, "relation_type": RelationType.SUPPLY,
        "from_id": seller, "to_id": buyer, "contract_id": number,
        "status": RelationStatus.ACTIVE, "known_at": KNOWN,
        "valid_until": date(2099, 1, 1),
        "evidence": f"{START}, 내용: {content}" if content else START,
        "source_url": "https://dart.fss.or.kr",
    }
    return Relation(**(values | changes))


RELATIONS = [
    create_relation("1", "센서뷰", "한화", "MSAM MFR 안테나"),
    create_relation("2", "한화", "LIG", "다기능레이더 분야 양산"),
    create_relation("3", "한화", "로템", "기타 판매ㆍ공급계약"),
    create_relation("4", "한화", "오션", ""),
    create_relation("5", "남", "다른남", "다기능레이다"),
]


def find_numbers(relations):
    return [relation.relation_id for relation in relations]


def test_v37_groups_both_sides_of_center():
    result = group_by_keyword(RELATIONS, "한화", KNOWN, RULES)
    groups = {
        keyword: find_numbers(relations)
        for keyword, relations in result.groups.items()
    }
    assert groups == {"다기능레이다": ["1", "2"], "유도무기": ["1"]}
    assert find_numbers(result.unmatched) == ["3", "4"]


def test_v37_uses_only_contracts_visible_at_that_time():
    before = datetime(2026, 1, 15, 9, 0, tzinfo=KOREA_TIME)
    result = group_by_keyword(RELATIONS, "한화", before, RULES)
    assert not result.groups and not result.unmatched


@pytest.mark.parametrize("evidence, expected", [
    (START, None),
    (f"{START}, 내용: A, B", "A, B"),
    (f"{START}, 내용: A, 자회사 다의 계약", "A"),
    (f"{START}, 내용: A, 자회사 다 제품", "A, 자회사 다 제품"),
    (f"{START}, 자회사 다의 계약", None),
])
def test_v37_reads_content_from_evidence(evidence, expected):
    relation = create_relation("1", "가", "나", "", evidence=evidence)
    assert find_content(relation) == expected


def test_v37_program_prints_groups(tmp_path, capsys):
    path = tmp_path / "relations.jsonl"
    write_relations(path, RELATIONS)
    assert main([str(path), "한화"]) == 0
    output = capsys.readouterr().out
    assert "== 다기능레이다: 계약 2건" in output
    assert "== 키워드 없음: 계약 2건" in output
    assert "한화 → 오션  내용 없음" in output
