"""사람을 기다리는 것을 한데 모아 읽는다(명세 4절, 5.3, 7.7). 쓰지 않는다."""

from collections import Counter
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.disclosures.titles import normalize_title, parse_title
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.kind_history import KindRow
from knowledge_graph.reviewing.proposals import Proposed, read_proposed
from knowledge_graph.storage.graph_rows import read_graph_rows
from knowledge_graph.storage.kind_rows import KIND_NEW, read_event_kinds
from knowledge_graph.storage.review_rows import OpenItem, read_open_items

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KindCandidate:
    """기사에서 나온 새 종류. `count`는 이 종류로 남아 있는 사건 수다.

    `is_due`면 정해 둔 횟수만큼 나와서 사람이 골라야 한다. `reason`은 있던
    종류가 맞지 않는 까닭이다.
    """

    name: str
    meaning: str
    reason: str | None
    count: int
    is_due: bool


@dataclass(frozen=True)
class UnknownTitle:
    """표에 없어서 사건으로 만들지 않은 공시의 제목과 몇 건인지."""

    title: str
    count: int


@dataclass(frozen=True)
class Waiting:
    """모두 많이 나온 것부터다. `relations`는 지금 관계 종류의 상태다."""

    kinds: tuple[KindCandidate, ...]
    items: tuple[OpenItem, ...]
    titles: tuple[UnknownTitle, ...]
    relations: tuple[KindRow, ...]
    proposed: Proposed | None


def read_waiting(connection: Connection, at: int) -> Waiting:
    graph = Graph()
    graph.load(read_graph_rows(connection))
    review_count = graph.parameters.find(at).new_kind_review_count
    kinds = graph.relation_kinds
    return Waiting(
        kinds=_read_candidates(connection, review_count),
        items=tuple(read_open_items(connection)),
        titles=_read_unknown_titles(connection),
        relations=tuple(
            kinds.find_row(place, at) for place in range(len(kinds))
        ),
        proposed=read_proposed(connection, graph),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _read_candidates(
    connection: Connection, review_count: int
) -> tuple[KindCandidate, ...]:
    rows = connection.execute(
        "SELECT kind_id, count(*) FROM ("
        "  SELECT DISTINCT ON (event_id) * FROM 지식.events"
        "  ORDER BY event_id, seq DESC"
        ") AS latest WHERE status = 'active' GROUP BY kind_id"
    ).fetchall()
    counts = dict(rows)
    found = [
        KindCandidate(
            name=kind.values.name,
            meaning=kind.values.meaning,
            reason=kind.values.reason,
            count=counts.get(kind.number, 0),
            is_due=counts.get(kind.number, 0) >= review_count,
        )
        for kind in read_event_kinds(connection)
        if kind.values.status == KIND_NEW
    ]
    return tuple(sorted(found, key=lambda kind: -kind.count))


def _read_unknown_titles(connection: Connection) -> tuple[UnknownTitle, ...]:
    """띄어쓰기만 다른 제목은 하나로 센다."""
    rows = connection.execute(
        "SELECT title, count(*) FROM 원본.disclosures GROUP BY title"
    ).fetchall()
    counts: Counter[str] = Counter()
    for title, count in rows:
        if parse_title(title) is None:
            counts[normalize_title(title)] += count
    return tuple(UnknownTitle(*item) for item in counts.most_common())
