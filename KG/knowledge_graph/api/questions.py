"""주소에 적힌 물음을 읽는다. 읽을 수 없으면 QuestionError다."""

from collections.abc import Mapping

from knowledge_graph.api.node_ids import parse_node_id
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError, QuestionError
from knowledge_graph.graph.edges import (
    ISSUE_EDGE,
    MENTIONED_EDGE,
    NEXT_EDGE,
    PART_OF_EDGE,
    RELATED_EDGE,
    SUBJECT_EDGE,
    Node,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import RELATION_KINDS
from knowledge_graph.moments import parse_moment

# 답에 적어 주는 머리말의 이름. 화면은 받은 그대로 다음 물음에 적는다
GRAPH_NUMBER = "Graph-Number"
# DB의 번호는 bigint라 열아홉 자리를 넘지 않는다
MAX_NUMBER_LENGTH = 19
EDGE_KINDS = (
    *(kind.name for kind in RELATION_KINDS),
    SUBJECT_EDGE,
    MENTIONED_EDGE,
    NEXT_EDGE,
    RELATED_EDGE,
    PART_OF_EDGE,
    ISSUE_EDGE,
)


def read_moment(values: Mapping[str, str], name: str) -> int:
    """`2026-05-20T15:30:00+09:00`이나 Unix 초."""
    try:
        return parse_moment(values.get(name, ""))
    except GraphError as error:
        raise QuestionError(name, str(error)) from error


def read_period(values: Mapping[str, str]) -> tuple[int, int]:
    """`from`과 `to`. `from`은 파이썬의 예약어라 인자로 받을 수 없다."""
    first, last = read_moment(values, "from"), read_moment(values, "to")
    if first > last:
        raise QuestionError("from", "expected a time that is not after to")
    return first, last


def read_moment_or_now(values: Mapping[str, str], name: str) -> int:
    return read_moment(values, name) if name in values else now()


def read_node(graph: Graph, values: Mapping[str, str]) -> Node | None:
    """목록에 없는 회사나 테마면 None."""
    try:
        return parse_node_id(graph, values.get("id", ""))
    except GraphError as error:
        raise QuestionError("id", str(error)) from error


def read_kind(values: Mapping[str, str]) -> str | None:
    """없는 종류에 빈 목록으로 답하면 "관계가 없음"으로 읽힌다."""
    kind = values.get("kind")
    if kind is not None and kind not in EDGE_KINDS:
        raise QuestionError("kind", f"expected {EDGE_KINDS} but got {kind!r}")
    return kind


def read_limit(values: Mapping[str, str]) -> int | None:
    text = values.get("limit")
    if text is None:
        return None
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise QuestionError("limit", f"expected 1 or more but got {text!r}")
    return int(text)


def read_graph_number(values: Mapping[str, str]) -> int:
    """머리말에 적힌, 물은 쪽이 이미 본 번호. 적지 않았으면 0이다."""
    text = values.get(GRAPH_NUMBER, "0")
    is_number = text.isascii() and text.isdigit()
    if not is_number or len(text) > MAX_NUMBER_LENGTH:
        raise QuestionError(GRAPH_NUMBER, "expected the number we gave")
    return int(text)
