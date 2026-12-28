"""처리한 결과를 시험에서 보기 쉽게 꺼낸다."""

from datetime import datetime

from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.relation_view import find_visible_relations

HYNIX = [("042700", "000660")]


def get_lines(results):
    return [line for result in results for line in result.relations]


def get_reasons(results):
    return [issue.reason for result in results for issue in result.issues]


def find_pairs(results, *day):
    at = datetime(*day, tzinfo=KOREA_TIME)
    visible = find_visible_relations(get_lines(results), at)
    return sorted((line.from_id, line.to_id) for line in visible)
