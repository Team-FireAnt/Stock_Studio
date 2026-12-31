"""사건의 연관 점수를 계산해 사건에 붙인다 (검증 1, 14)."""

from collections.abc import Mapping

from knowledge_graph.building.start_values import METHOD_NO
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.event_lookup import (
    find_event_themes,
    find_mentioned,
    find_subjects,
)
from knowledge_graph.scores.relatedness import (
    EventStart,
    RelatedCompany,
    calculate_related,
)
from knowledge_graph.storage.change_writer import ChangeBatch

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def save_event_scores(
    workspace: Workspace,
    batch: ChangeBatch,
    event: int,
    known_at: int,
    traded_values: Mapping[int, float],
) -> None:
    """방금 넣은 사건과 관계까지 반영해 계산한다. 사건과 한 묶음에 넣는다."""
    workspace.sync(known_at)
    graph = workspace.graph
    start = EventStart(
        subjects=tuple(find_subjects(graph, event, known_at)),
        mentioned=tuple(find_mentioned(graph, event, known_at)),
        themes=tuple(find_event_themes(graph, event, known_at)),
    )
    related = calculate_related(graph, workspace.view, start, traded_values)
    rows = [_create_row(workspace, known_at, item) for item in related]
    batch.append_together("event_scores", event, rows)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_row(
    workspace: Workspace, known_at: int, related: RelatedCompany
) -> dict[str, object]:
    return {
        "known_at": known_at,
        "company_id": workspace.graph.companies[related.company].number,
        "score": related.score,
        "rank": related.rank,
        "rank_without_subject": related.rank_without_subject,
        "hops": related.hops,
        "reasons": list(related.reasons),
        "method_no": METHOD_NO,
    }
