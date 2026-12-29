"""한 회사와 이어진 회사들을 공시의 키워드로 묶어 보여 준다. (검증 37)

실행: python -m knowledge_graph.supply.keyword_groups 관계파일 종목코드
"""

import argparse
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.keyword_finder import (
    KEYWORD_PATH,
    KeywordRule,
    find_keywords,
    read_keyword_rules,
)
from knowledge_graph.supply.relation import Relation
from knowledge_graph.supply.relation_lines import find_content
from knowledge_graph.supply.relation_store import read_relations
from knowledge_graph.supply.relation_view import find_visible_relations

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KeywordGroups:
    """groups는 키워드 → 그 말이 적힌 계약이다. 한 계약이 여럿에 들 수 있다.

    unmatched는 목록에 없는 말만 적힌 계약과 내용이 빈 계약이다.
    """

    groups: dict[str, list[Relation]]
    unmatched: list[Relation]


def group_by_keyword(
    relations: Iterable[Relation],
    stock_code: str,
    at: datetime,
    rules: Iterable[KeywordRule],
) -> KeywordGroups:
    """at에 stock_code가 사거나 파는 계약만 본다."""
    rules = tuple(rules)
    groups: dict[str, list[Relation]] = {}
    unmatched = []
    for relation in find_visible_relations(relations, at):
        if stock_code not in (relation.from_id, relation.to_id):
            continue
        keywords = find_keywords(find_content(relation) or "", rules)
        for keyword in keywords:
            groups.setdefault(keyword, []).append(relation)
        if not keywords:
            unmatched.append(relation)
    return KeywordGroups(groups, unmatched)


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    try:
        result = group_by_keyword(
            read_relations(options.relations), options.stock_code,
            datetime.now(KOREA_TIME), read_keyword_rules(KEYWORD_PATH),
        )
    except SupplyError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for keyword, relations in result.groups.items():
        _print_group(keyword, relations)
    _print_group("키워드 없음", result.unmatched)
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m knowledge_graph.supply.keyword_groups"
    )
    parser.add_argument("relations", type=Path)
    parser.add_argument("stock_code")
    return parser.parse_args(arguments)


def _print_group(title: str, relations: list[Relation]) -> None:
    print(f"== {title}: 계약 {len(relations)}건")
    for relation in relations:
        content = find_content(relation) or "내용 없음"
        print(f"  {relation.from_id} → {relation.to_id}  {content}")


if __name__ == "__main__":
    sys.exit(main())
