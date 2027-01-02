"""화면과 디버거에 주는 점과 선. 아직 바깥 모양으로 바꾸기 전이다."""

from collections.abc import Mapping
from dataclasses import dataclass

COMPANY = "company"
THEME_NODE = "theme"
EVENT = "event"
ISSUE = "issue"

SUBJECT_EDGE = "subject"
MENTIONED_EDGE = "mentioned"
NEXT_EDGE = "next"
RELATED_EDGE = "related"
PART_OF_EDGE = "part_of"
ISSUE_EDGE = "issue"


@dataclass(frozen=True, order=True)
class Node:
    """`number`는 회사와 테마면 자리, 사건과 이슈면 번호다."""

    type: str
    number: int


@dataclass(frozen=True)
class Edge:
    """`strength`는 가운데 있는 것의 소식이 상대에게 가는 방향의 굵기다.

    `latest_at`은 사건이나 이슈로 가는 선이면 거기서 가장 최근 소식을 안
    시각이다. `relation_rows`와 `link_rows`로 DB에서 글자를 찾는다. `shared`는
    둘 사이에 있는 회사(같은 고객사)다. `news_score`는 회사나 테마의 둘레에
    있는 소식을 늘어놓는 점수다. 바깥에는 주지 않는다.
    """

    start: Node
    end: Node
    kind: str
    strength: float | None = None
    known_at: int | None = None
    latest_at: int | None = None
    relation_rows: tuple[int, ...] = ()
    link_rows: tuple[int, ...] = ()
    shared: tuple[Node, ...] = ()
    news_score: float | None = None

    def find_other(self, center: Node) -> Node:
        """가운데가 아닌 쪽. 둘 다 가운데가 아니면 뒤쪽이다."""
        return self.start if self.end == center else self.end


@dataclass(frozen=True)
class Surroundings:
    """종류마다 강한 것부터 늘어놓은 선 전부.

    `unknown_kinds`는 자료가 없어 모두 몇 개인지 모르는 종류다. 그때도 아는
    사건은 들어 있다.
    """

    center: Node
    edges: Mapping[str, tuple[Edge, ...]]
    unknown_kinds: frozenset[str]

    def count(self, kind: str) -> int | None:
        return None if kind in self.unknown_kinds else len(self.edges[kind])
