"""그 시각에 알려진 사건, 이은 회사, 근거, 점수를 찾는다 (검증 1, 2, 23)."""

from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.graph import (
    MENTIONED,
    NOTHING,
    SUBJECT,
    Graph,
)
from knowledge_graph.graph.news_scores import can_be_shown
from knowledge_graph.kinds import STAGES
from knowledge_graph.moments import FOREVER
from knowledge_graph.storage.graph_rows import CHECKED_BY

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EventState:
    """`seq`로 DB에서 요약과 금액 같은 글자를 찾는다."""

    event: int
    seq: int
    known_at: int
    kind: int
    stage: str
    checked_by: str | None
    is_live: bool
    is_unsure: bool

    @property
    def is_checked(self) -> bool:
        return self.checked_by is not None


@dataclass(frozen=True)
class EventScore:
    """`company`는 회사의 자리다. 주인공이면 `rank_without_subject`가 None."""

    company: int
    score: float
    rank: int
    rank_without_subject: int | None
    hops: int


def find_event(graph: Graph, event: int, at: int) -> EventState | None:
    """아직 모르거나 떼어 낸 사건이면 None."""
    rows = graph.events.find_rows("event", event, at)
    if not len(rows):
        return None
    events, row = graph.events, int(rows[-1])
    checked_by = int(events["checked_by"][row])
    return EventState(
        event=event,
        seq=int(events["seq"][row]),
        known_at=int(events["known_at"][row]),
        kind=int(events["kind"][row]),
        stage=STAGES[events["stage"][row]],
        checked_by=CHECKED_BY[checked_by] if checked_by >= 0 else None,
        is_live=bool(events["is_live"][row]),
        is_unsure=bool(events["is_unsure"][row]),
    )


def find_subjects(graph: Graph, event: int, at: int) -> list[int]:
    """주인공 회사의 자리."""
    return _find_linked(graph, event, at, "company", SUBJECT)


def find_mentioned(graph: Graph, event: int, at: int) -> list[int]:
    """이름만 나온 회사. 다른 기사에서 주인공이면 넣지 않는다."""
    subjects = set(find_subjects(graph, event, at))
    companies = _find_linked(graph, event, at, "company", MENTIONED)
    return [company for company in companies if company not in subjects]


def find_event_themes(graph: Graph, event: int, at: int) -> list[int]:
    return _find_linked(graph, event, at, "theme", SUBJECT)


def find_first_known(graph: Graph, event: int) -> int:
    """그 사건을 처음 안 시각."""
    rows = graph.events.find_all_rows("event", event)
    return int(graph.events["known_at"][rows].min())


def find_many_first_known(graph: Graph, events: np.ndarray) -> np.ndarray:
    """사건마다 처음 안 시각. 모두 있는 사건이어야 한다."""
    owners, rows = graph.events.find_many_all_rows("event", events)
    first_known = np.full(len(events), FOREVER)
    np.minimum.at(first_known, owners, graph.events["known_at"][rows])
    return first_known


def find_last_published(graph: Graph, event: int, at: int) -> int | None:
    """붙어 있는 기사와 공시 가운데 가장 나중에 나온 것의 시각."""
    sources = graph.event_sources
    rows = sources.find_rows("event", event, at)
    return int(sources["published_at"][rows].max()) if len(rows) else None


def find_subject_events(graph: Graph, company: int, at: int) -> list[int]:
    """그 회사가 주인공인 사건."""
    links = graph.event_links
    rows = links.find_rows("company", company, at)
    rows = rows[links["role"][rows] == SUBJECT]
    return np.unique(links["event"][rows]).tolist()


def find_events_without_subject(
    graph: Graph, first: int, last: int, at: int
) -> list[int]:
    """주인공 회사가 없고, `first`와 `last` 사이에 나온 글이 붙은 사건."""
    sources, links = graph.event_sources, graph.event_links
    published_at = sources["published_at"]
    rows = np.flatnonzero((first <= published_at) & (published_at <= last))
    found = np.unique(sources["event"][sources.keep_valid(rows, at)])
    rows = np.flatnonzero(np.isin(links["event"], found))
    rows = links.keep_valid(rows, at)
    has_company = (links["role"][rows] == SUBJECT) & (
        links["company"][rows] != NOTHING
    )
    return np.setdiff1d(found, links["event"][rows[has_company]]).tolist()


def find_scores(graph: Graph, event: int, at: int) -> list[EventScore]:
    """순위 순서. 이은 회사가 바뀐 뒤 아직 다시 계산하지 않았으면 없다."""
    batches = graph.score_batches
    batch = _find_current_batch(graph, event, at)
    if batch is None:
        return []
    first, count = int(batches["first"][batch]), int(batches["count"][batch])
    return [
        _create_score(graph, entry) for entry in range(first, first + count)
    ]


def find_related_events(
    graph: Graph, company: int, at: int
) -> tuple[np.ndarray, np.ndarray]:
    """주인공이 아닌데 연관 점수가 있는 사건과 그 점수. 사건 번호 순서다.

    연관 점수가 너무 낮아 화면에 보일 수 없는 것은 뺀다. 낡은 점수는 들어
    있으니, 쓸 것만 추린 뒤에 `has_current_scores`로 본다.
    """
    entries, rows = find_company_scores(graph, company)
    relatedness = graph.scores["score"][entries]
    is_enough = can_be_shown(graph.parameters.find(at), relatedness)
    entries, rows = entries[is_enough], rows[is_enough]
    is_valid = graph.score_batches.is_valid(rows, at)
    events = graph.score_batches["event"][rows[is_valid]].astype(np.int64)
    known, _ = graph.events.find_many_rows("event", events, at)
    known = np.unique(known)
    known = known[np.argsort(events[known])]
    scores = graph.scores["score"][entries[is_valid]]
    return events[known], scores[known]


def find_company_scores(
    graph: Graph, company: int
) -> tuple[np.ndarray, np.ndarray]:
    """주인공이 아닌 그 회사의 점수와, 그것을 셈한 묶음의 줄. 시각은 모두다.

    점수는 묶음의 순서대로 이어져 있어서 따로 찾는 표를 두지 않는다.
    """
    scores = graph.scores
    entries = np.flatnonzero(scores["company"] == company)
    entries = entries[scores["rank_without_subject"][entries] > 0]
    firsts = graph.score_batches["first"]
    return entries, np.searchsorted(firsts, entries, side="right") - 1


def has_current_scores(graph: Graph, event: int, at: int) -> bool:
    """점수를 아는지. 이은 것이 없는 사건은 계산할 것이 없으니 안다."""
    if _find_current_batch(graph, event, at) is not None:
        return True
    return not len(graph.event_links.find_rows("event", event, at))


def find_merged_event(graph: Graph, event: int, at: int) -> int:
    """다른 사건과 합쳤으면 남은 사건의 번호. 아니면 그대로다."""
    events = graph.events
    rows = events.find_all_rows("event", event)
    rows = rows[events["known_at"][rows] <= at]
    merged_into = int(events["merged_into"][rows[-1]]) if len(rows) else -1
    if merged_into < 0:
        return event
    return find_merged_event(graph, merged_into, at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_TARGET_COLUMNS = ("role", "company", "theme")


def _find_linked(
    graph: Graph, event: int, at: int, column: str, role: int
) -> list[int]:
    links = graph.event_links
    rows = links.find_rows("event", event, at)
    rows = rows[(links["role"][rows] == role) & (links[column][rows] >= 0)]
    return np.unique(links[column][rows]).tolist()


def _find_current_batch(graph: Graph, event: int, at: int) -> int | None:
    """마지막으로 계산한 점수의 줄. 낡았으면 None."""
    rows = graph.score_batches.find_rows("event", event, at)
    if not len(rows) or _is_outdated(graph, event, at, int(rows[-1])):
        return None
    return int(rows[-1])


def _is_outdated(graph: Graph, event: int, at: int, batch: int) -> bool:
    """점수를 낸 뒤에 이은 회사가 바뀌었는지. 글만 는 것은 아니다."""
    links, batches = graph.event_links, graph.score_batches
    rows = links.find_all_rows("event", event)
    is_later = links["seq"][rows] > batches["seq"][batch]
    if not (is_later & (links["known_at"][rows] <= at)).any():
        return False
    scored_at = int(batches["known_at"][batch])
    return _find_targets(graph, event, at) != _find_targets(
        graph, event, scored_at
    )


def _find_targets(
    graph: Graph, event: int, at: int
) -> set[tuple[int, int, int]]:
    links = graph.event_links
    rows = links.find_rows("event", event, at)
    columns = (links[name][rows].tolist() for name in _TARGET_COLUMNS)
    return set(zip(*columns, strict=True))


def _create_score(graph: Graph, entry: int) -> EventScore:
    scores = graph.scores
    rank_without_subject = int(scores["rank_without_subject"][entry])
    return EventScore(
        company=int(scores["company"][entry]),
        score=float(scores["score"][entry]),
        rank=int(scores["rank"][entry]),
        rank_without_subject=(
            rank_without_subject if rank_without_subject > 0 else None
        ),
        hops=int(scores["hops"][entry]),
    )
