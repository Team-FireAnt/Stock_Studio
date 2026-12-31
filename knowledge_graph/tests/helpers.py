"""처리한 결과를 시험에서 보기 쉽게 꺼낸다."""

from datetime import datetime

from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.relation_view import find_visible_relations

HYNIX = [("042700", "000660")]


def get_lines(results):
    return [
        line for result in _unpack(results) for line in result.relations
    ]


def get_reasons(results):
    return [
        issue.reason for result in _unpack(results)
        for issue in result.issues
    ]


def find_pairs(results, *day):
    at = datetime(*day, tzinfo=KOREA_TIME)
    visible = find_visible_relations(get_lines(results), at)
    return sorted((line.from_id, line.to_id) for line in visible)


def _unpack(results):
    # process_disclosures는 (공시, 결과)를, 하나씩 처리하면 결과만 준다.
    return [
        item[1] if isinstance(item, tuple) else item for item in results
    ]


def create_disclosure_row(**changes):
    """ClickHouse에서 꺼낸 공시 한 줄. 실제 공시 20260114800028이다."""
    return {
        "rcept_dt": "2026-01-14", "rcept_no": "20260114800028",
        "corp_code": "C03", "corp_name": "한미반도체",
        "stock_code": "042700",
        "report_nm": "단일판매ㆍ공급계약체결(자율공시)",
        "kind": "signed", "status": "ok", "subsidiary": "",
        "counterparty": "SK하이닉스(SK Hynix Inc.)",
        "item": "기타 판매ㆍ공급계약",
        "detail": "HBM 제조용 'TC BONDER' 장비 수주",
        "end_dt": "2026-04-01", "signed_dt": "2026-01-14",
        "origin_dt": None, "related": "", "received_at": None,
    } | changes
