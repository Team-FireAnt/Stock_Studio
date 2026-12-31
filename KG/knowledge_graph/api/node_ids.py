"""화면에 주는 `id`와 안에서 쓰는 점을 서로 바꾼다(명세 4절, 10.2)."""

import re

from knowledge_graph.errors import GraphError
from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    THEME_NODE,
    Node,
)
from knowledge_graph.graph.graph import Graph

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def format_node_id(graph: Graph, node: Node) -> str:
    """상장사는 `company:종목코드`, 아니면 `company:x번호`다."""
    if node.type == COMPANY:
        company = graph.companies[node.number]
        return f"company:{company.code or f'x{company.number}'}"
    if node.type == THEME_NODE:
        return f"theme:{graph.themes[node.number].code}"
    return f"{node.type}:{node.number}"


def parse_node_id(graph: Graph, text: str) -> Node | None:
    """목록에 없는 회사나 테마면 None. 읽을 수 없는 글자면 에러다."""
    kind, _, name = text.partition(":")
    if kind == COMPANY and name:
        return _create_node(COMPANY, _find_company(graph, name))
    if kind == THEME_NODE and name:
        return _create_node(THEME_NODE, graph.themes.find_by_code(name))
    if kind in (EVENT, ISSUE) and _NUMBER.fullmatch(name):
        return Node(kind, int(name))
    raise GraphError(
        "id: expected company:<code>, event:<number>, issue:<number> or "
        f"theme:<code> but got {text!r}"
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_NUMBER = re.compile(r"[0-9]{1,9}")
_UNLISTED = re.compile(r"x([0-9]{1,9})")


def _create_node(kind: str, place: int | None) -> Node | None:
    return None if place is None else Node(kind, place)


def _find_company(graph: Graph, name: str) -> int | None:
    unlisted = _UNLISTED.fullmatch(name)
    if unlisted is None:
        return graph.companies.find_by_code(name)
    return graph.companies.find_by_number(int(unlisted[1]))
