"""DB 없이 메모리에만 그래프를 만든다. 회사는 모두 지어낸 것이다."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.kind_history import KindRow
from knowledge_graph.graph.nodes import Company, Theme
from knowledge_graph.kinds import KIND_CHECKING, RELATION_KINDS, THEME
from knowledge_graph.moments import FOREVER
from knowledge_graph.storage.graph_rows import GraphRows, TableRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

KIND_NAMES = tuple(kind.name for kind in RELATION_KINDS)


@dataclass(frozen=True)
class MadeLine:
    """`start`와 `end`는 회사의 자리다. 테마면 `end`가 테마의 자리다.

    `back`은 거꾸로 가는 굵기이고, 주지 않으면 `strength`와 같다.
    """

    kind: str
    start: int
    end: int
    strength: float
    back: float | None = None
    known_at: int = 0
    ends_at: int = FOREVER


def create_graph(
    lines: Sequence[MadeLine], company_count: int = 8, theme_count: int = 4
) -> Graph:
    graph = Graph()
    graph.companies.add(
        [
            Company(i + 1, f"가상회사{i}", None, f"99{i:04d}", "KOSPI", "KR")
            for i in range(company_count)
        ]
    )
    graph.themes.add(
        [
            Theme(_FIRST_THEME + i, f"T{i}", f"가상테마{i}", "sample")
            for i in range(theme_count)
        ]
    )
    graph.relation_kinds.add(
        [
            KindRow(_FIRST_KIND + i, _FIRST_KIND + i, name, KIND_CHECKING, 0)
            for i, name in enumerate(KIND_NAMES)
        ]
    )
    graph.load(create_rows(lines, first_seq=_FIRST_LINE))
    return graph


def create_rows(
    lines: Sequence[MadeLine], first_seq: int, is_active: bool = True
) -> GraphRows:
    """관계의 번호는 그 줄의 seq와 같다."""
    records = [
        _create_record(line, first_seq + i, is_active)
        for i, line in enumerate(lines)
    ]
    rows = [tuple(record.values()) for record in records]
    names = tuple(records[0]) if records else ()
    tables = {"relations": TableRows(names, rows)} if records else {}
    return GraphRows(first_seq + len(lines), tables)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_FIRST_THEME = 1_001
_FIRST_KIND = 2_001
_FIRST_LINE = 10_001


def _create_record(
    line: MadeLine, seq: int, is_active: bool
) -> Mapping[str, Any]:
    is_theme = line.kind == THEME
    back = line.strength if line.back is None else line.back
    return {
        "seq": seq,
        "relation": seq,
        "known_at": line.known_at,
        "kind": _FIRST_KIND + KIND_NAMES.index(line.kind),
        "from_company": line.start + 1,
        "to_company": -1 if is_theme else line.end + 1,
        "to_theme": _FIRST_THEME + line.end if is_theme else -1,
        "starts_at": line.known_at,
        "ends_at": line.ends_at,
        "is_active": is_active,
        "strength": line.strength,
        "strength_back": back,
    }
