"""시각을 거슬러 물어도 그때의 답이 나온다 (검증 1, 2, 17)."""

import numpy as np
from busy_day import run_busy_day
from kit import BuildKit
from known_answers import (
    collect_answers,
    cut_rows,
    list_known_moments,
)
from made_graph import MadeLine, create_graph

from knowledge_graph.building.start_values import METHOD_NO
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.graph.relation_lookup import (
    find_suppliers,
    find_supply_rows,
)
from knowledge_graph.kinds import CO_MOVEMENT
from knowledge_graph.parameters import ParameterValue
from knowledge_graph.storage.database import connect_database
from knowledge_graph.storage.graph_rows import GraphRows, read_graph_rows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def test_v1_later_rows_never_change_earlier_answers(kit: BuildKit) -> None:
    """나중에 안 줄을 모두 지우고 물은 답과 한 글자도 다르지 않다."""
    moments = list(run_busy_day(kit))
    rows = read_graph_rows(kit.connection)
    for moment in moments:
        for at in (moment - 1, moment):
            _check_answers(rows, at)


def test_v1_sample_answers_ignore_later_rows(sample_url: str) -> None:
    with connect_database(sample_url) as connection:
        rows = read_graph_rows(connection)
    moments = list_known_moments(_load_graph(rows))
    chosen = np.random.default_rng(1).choice(moments, 12, replace=False)
    for moment in chosen.tolist():
        _check_answers(rows, moment - 1)


def test_v2_answers_stay_after_correction_termination_merge(
    kit: BuildKit,
) -> None:
    """그때 받은 답을 적어 두고, 하루가 끝난 뒤 같은 시각으로 다시 묻는다."""
    asked = {
        at: collect_answers(kit.graph, at) for at in run_busy_day(kit)
    }
    final = _load_graph(read_graph_rows(kit.connection))
    for at, answers in asked.items():
        assert collect_answers(final, at) == answers


def test_v2_supply_relation_through_its_life(kit: BuildKit) -> None:
    moments = list(run_busy_day(kit))
    contracted, corrected, terminated = moments[1], moments[9], moments[-1]
    graph = kit.graph
    seller, buyer = kit.find_place("가상소재"), kit.find_place("가상전자")
    assert find_suppliers(graph, buyer, contracted - 1) == []
    assert find_suppliers(graph, buyer, contracted) == [seller]
    first = find_supply_rows(graph, buyer, corrected - 1)[0]
    second = find_supply_rows(graph, buyer, corrected)[0]
    assert first.relation == second.relation
    assert first.seq < second.seq
    assert find_suppliers(graph, buyer, terminated - 1) == [seller]
    assert find_suppliers(graph, buyer, terminated) == []


def test_v17_new_parameter_changes_only_later_answers(kit: BuildKit) -> None:
    moments = list(run_busy_day(kit))
    asked = {at: collect_answers(kit.graph, at) for at in moments}
    changed_at = moments[-1] + 1
    with kit.workspace.open_batch(changed_at) as batch:
        for name, value in (("hop_decay", 0.9), ("mentioned_score", 0.1)):
            batch.create(
                "parameters",
                {
                    "name": name,
                    "value": value,
                    "starts_at": changed_at,
                    "reason": "시험",
                    "approved_by": "시험",
                },
            )
    for at, answers in asked.items():
        assert collect_answers(kit.graph, at) == answers
    assert kit.graph.parameters.find(changed_at).hop_decay == 0.9


def test_v17_score_uses_value_of_its_day() -> None:
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.8),
        MadeLine(CO_MOVEMENT, start=1, end=2, strength=0.8),
    ]
    graph = create_graph(lines)
    graph.parameters = graph.parameters.add(
        [ParameterValue(seq=9_999, name="hop_decay", value=1.0, starts_at=50)]
    )
    before = LiveView(graph, 49).near.find(0)
    after = LiveView(graph, 50).near.find(0)
    assert [round(near.score, 4) for near in before] == [0.8, 0.32]
    assert [round(near.score, 4) for near in after] == [0.8, 0.64]


def test_v17_scores_keep_their_method_number(kit: BuildKit) -> None:
    """계산법을 바꿔도 앞에 매긴 점수가 무엇으로 매긴 것인지 안다."""
    list(run_busy_day(kit))
    rows = kit.fetch_rows("SELECT DISTINCT method_no FROM 지식.event_scores")
    assert rows == [(METHOD_NO,)]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _load_graph(rows: GraphRows) -> Graph:
    graph = Graph()
    graph.load(rows)
    return graph


def _check_answers(rows: GraphRows, at: int) -> None:
    full = collect_answers(_load_graph(rows), at)
    known = collect_answers(_load_graph(cut_rows(rows, at)), at)
    for name, answer in full.items():
        assert known[name] == answer, name
