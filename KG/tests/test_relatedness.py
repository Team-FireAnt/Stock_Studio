"""연관 점수 (검증 11, 12, 13, 14, 24)."""

import math
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import pytest
from made_graph import MadeLine, create_graph, create_rows

from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.kind_history import KindRow
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.kinds import (
    CO_MOVEMENT,
    KIND_FAILED,
    OWNERSHIP,
    SAME_CUSTOMER,
    SUPPLY,
    THEME,
)
from knowledge_graph.scores.relatedness import (
    EventStart,
    RelatedCompany,
    calculate_related,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def test_v11_scores_match_examples_of_spec() -> None:
    lines = [
        MadeLine(SUPPLY, start=1, end=0, strength=0.0, back=0.6),
        MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.5),
        MadeLine(THEME, start=0, end=0, strength=0.8),
        MadeLine(THEME, start=2, end=0, strength=0.5),
        MadeLine(SUPPLY, start=3, end=1, strength=0.0, back=0.6),
    ]
    related = _calculate(create_graph(lines), EventStart((0,)))
    assert related[0].score == 1.0
    assert related[1].score == pytest.approx(0.80)
    assert related[2].score == pytest.approx(0.40)
    assert related[3].score == pytest.approx(0.18)


def test_v11_combines_paths_of_two_subjects() -> None:
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=2, strength=0.5),
        MadeLine(CO_MOVEMENT, start=1, end=2, strength=0.4),
    ]
    related = _calculate(create_graph(lines), EventStart((0, 1)))
    assert related[2].score == pytest.approx(1 - 0.5 * 0.6)


def test_v11_mention_is_one_more_path() -> None:
    lines = [MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.4)]
    start = EventStart(subjects=(0,), mentioned=(1, 2))
    related = _calculate(create_graph(lines), start)
    assert related[1].score == pytest.approx(1 - 0.6 * 0.5)
    assert related[2].score == pytest.approx(0.5)


def test_v11_event_of_theme_starts_from_its_companies() -> None:
    lines = [
        MadeLine(THEME, start=0, end=0, strength=0.8),
        MadeLine(THEME, start=1, end=0, strength=0.3),
        MadeLine(CO_MOVEMENT, start=0, end=2, strength=0.5),
    ]
    start = EventStart(subjects=(), themes=(0,))
    related = _calculate(create_graph(lines), start)
    assert related[0].score == pytest.approx(0.8)
    assert related[1].score == pytest.approx(0.3)
    assert related[2].score == pytest.approx(0.8 * 0.5 * 0.5)


def test_v12_leaves_out_same_customer() -> None:
    lines = [MadeLine(SAME_CUSTOMER, start=0, end=1, strength=1.0)]
    assert set(_calculate(create_graph(lines), EventStart((0,)))) == {0}


def test_v12_leaves_out_failed_kind_from_its_day() -> None:
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.5),
        MadeLine(OWNERSHIP, start=0, end=2, strength=0.5),
    ]
    graph = create_graph(lines)
    number = graph.relation_kinds.find_number(CO_MOVEMENT)
    graph.relation_kinds.add(
        [KindRow(number, 9_999, CO_MOVEMENT, KIND_FAILED, starts_at=100)]
    )
    assert set(_calculate(graph, EventStart((0,)), at=99)) == {0, 1, 2}
    assert set(_calculate(graph, EventStart((0,)), at=100)) == {0, 2}


def test_v12_marks_kind_still_being_checked() -> None:
    lines = [MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.5)]
    related = _calculate(create_graph(lines), EventStart((0,)))
    steps = related[1].reasons[0]["steps"]
    assert [step["status"] for step in steps] == ["확인 중"]


def test_v13_counts_only_best_of_shared_themes() -> None:
    lines = [
        MadeLine(THEME, start=company, end=theme, strength=math.sqrt(0.4))
        for company in (0, 1)
        for theme in range(3)
    ]
    related = _calculate(create_graph(lines), EventStart((0,)))
    assert related[1].score == pytest.approx(0.40)


def test_v14_near_table_equals_search_from_scratch() -> None:
    random = np.random.default_rng(14)
    graph = create_graph(_create_random_lines(random, 60), 20, 4)
    view = LiveView(graph, 1)
    view.prepare_all()
    for company in range(20):
        _check_near_table(graph, view, company)


def test_v14_near_table_follows_changes() -> None:
    """관계가 하나씩 생기고 끊기는 동안 내내 처음부터 찾은 것과 같다."""
    random = np.random.default_rng(41)
    lines = [
        replace(line, ends_at=int(random.integers(2, 40)))
        for line in _create_random_lines(random, 60)
    ]
    graph = create_graph(lines, 20, 4)
    view = LiveView(graph, 1)
    view.prepare_all()
    for at in range(2, 32):
        lines = _create_random_lines(random, 1, known_at=at)
        added = graph.apply(create_rows(lines, graph.last_change + 1))
        view.accept(added, at)
        view.prepare_all()
        fresh = LiveView(graph, at)
        fresh.prepare_all()
        assert view.is_same(fresh)
        _check_near_table(graph, view, at % 20)


def test_v14_near_table_forgets_expired_relation() -> None:
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.5, ends_at=100),
        MadeLine(CO_MOVEMENT, start=1, end=2, strength=0.5),
    ]
    graph = create_graph(lines)
    view = LiveView(graph, 1)
    assert [near.company for near in view.near.find(0)] == [1, 2]
    view.advance(99)
    assert [near.company for near in view.near.find(0)] == [1, 2]
    view.advance(100)
    assert view.near.find(0) == []


def test_v24_small_supplier_news_does_not_rank_big_customer_first() -> None:
    """납품사에게는 큰 계약이지만 고객사에게는 아주 작은 계약이다."""
    lines = [
        MadeLine(SUPPLY, start=0, end=1, strength=0.001, back=0.9),
        MadeLine(CO_MOVEMENT, start=0, end=2, strength=0.4),
        MadeLine(THEME, start=0, end=0, strength=0.5),
        MadeLine(THEME, start=3, end=0, strength=0.5),
    ]
    graph = create_graph(lines)
    related = _calculate(graph, EventStart((0,)))
    assert [related[company].rank for company in (0, 2, 3)] == [1, 2, 3]
    assert 1 not in related
    from_customer = _calculate(graph, EventStart((1,)))
    assert from_customer[0].rank_without_subject == 1


def test_ranks_equal_scores_by_traded_value_of_day_before() -> None:
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.5),
        MadeLine(CO_MOVEMENT, start=0, end=2, strength=0.5),
    ]
    graph = create_graph(lines)
    view = LiveView(graph, 1)
    traded_values = {1: 10.0, 2: 99.0}
    found = calculate_related(graph, view, EventStart((0,)), traded_values)
    assert [item.company for item in found] == [0, 2, 1]
    assert [item.rank_without_subject for item in found] == [None, 1, 2]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _calculate(
    graph: Graph, start: EventStart, at: int = 1
) -> dict[int, RelatedCompany]:
    found = calculate_related(graph, LiveView(graph, at), start, {})
    return {item.company: item for item in found}


def _create_random_lines(
    random: np.random.Generator, count: int, known_at: int = 0
) -> list[MadeLine]:
    lines = []
    for _ in range(count):
        kind = [SUPPLY, OWNERSHIP, THEME, CO_MOVEMENT][random.integers(4)]
        start = int(random.integers(20))
        end = int(random.integers(4 if kind == THEME else 19))
        if kind != THEME and end >= start:
            end += 1
        strength, back = random.uniform(0.05, 0.95, 2).tolist()
        lines.append(MadeLine(kind, start, end, strength, back, known_at))
    return lines


def _check_near_table(graph: Graph, view: LiveView, company: int) -> None:
    expected = _search_slowly(graph, company, view.at)
    found = {near.company: near.score for near in view.near.find(company)}
    assert set(found) == set(expected)
    for target, score in expected.items():
        assert found[target] == pytest.approx(score)


@dataclass(frozen=True)
class _SlowLine:
    target: int
    kind: str
    value: float


def _search_slowly(graph: Graph, start: int, at: int) -> dict[int, float]:
    """명세 8.1을 글자 그대로 따라간다. 표를 만드는 코드를 쓰지 않는다."""
    parameters = graph.parameters.find(at)
    remains: dict[int, float] = {}
    for target, value in (
        *_list_one_hop_paths(graph, start, at),
        *_list_two_hop_paths(graph, start, at),
    ):
        if value >= parameters.min_path_score:
            remains[target] = remains.get(target, 1.0) * (1 - value)
    return {target: 1 - remain for target, remain in remains.items()}


def _list_one_hop_paths(
    graph: Graph, start: int, at: int
) -> list[tuple[int, float]]:
    return [
        (line.target, line.value) for line in _list_lines(graph, start, at)
    ]


def _list_two_hop_paths(
    graph: Graph, start: int, at: int
) -> Iterator[tuple[int, float]]:
    """지나가는 회사까지는 가장 강한 선 하나로만 간다."""
    first_lines = _list_lines(graph, start, at)
    partners = {line.target for line in first_lines if line.kind == THEME}
    middles = {line.target: line for line in reversed(first_lines)}
    decay = graph.parameters.find(at).hop_decay
    pairs = [
        (middle, line)
        for middle in middles.values()
        for line in _list_lines(graph, middle.target, at)
    ]
    for middle, line in pairs:
        is_theme_only = middle.kind == THEME and line.kind == THEME
        is_repeated = is_theme_only and line.target in partners
        if line.target != start and not is_repeated:
            yield line.target, middle.value * line.value * decay


def _list_lines(graph: Graph, company: int, at: int) -> list[_SlowLine]:
    """강한 것부터. 공급은 계약을 더하고, 나머지는 가장 큰 것을 쓴다."""
    values: dict[tuple[int, str], list[float]] = {}
    for target, kind, value in _list_steps(graph, company, at):
        values.setdefault((target, kind), []).append(value)
    lines = [
        _SlowLine(target, kind, _combine(kind, found))
        for (target, kind), found in values.items()
    ]
    return sorted(lines, key=lambda line: -line.value)


def _combine(kind: str, values: list[float]) -> float:
    return min(1.0, sum(values)) if kind == SUPPLY else max(values)


def _list_steps(
    graph: Graph, company: int, at: int
) -> Iterator[tuple[int, str, float]]:
    """그 회사에서 나가는 한 칸. 테마는 회사에서 회사로 가는 한 칸이다."""
    rows = [
        row for row in _list_rows(graph) if row["from"] <= at < row["until"]
    ]
    own_themes = {
        row["theme"]: row["strength"]
        for row in rows
        if row["seller"] == company and row["theme"] >= 0
    }
    for row in rows:
        if row["theme"] in own_themes and row["seller"] != company:
            value = own_themes[row["theme"]] * row["strength"]
            yield row["seller"], THEME, value
        elif row["theme"] < 0 and row["seller"] == company:
            yield row["buyer"], row["kind"], row["strength"]
        elif row["theme"] < 0 and row["buyer"] == company:
            yield row["seller"], row["kind"], row["back"]


def _list_rows(graph: Graph) -> list[dict[str, Any]]:
    names = {
        "from": "valid_from",
        "until": "valid_until",
        "seller": "from_company",
        "buyer": "to_company",
        "theme": "to_theme",
        "strength": "strength",
        "back": "strength_back",
        "kind": "kind",
    }
    columns = [graph.relations[column].tolist() for column in names.values()]
    rows = [
        dict(zip(names, row, strict=True))
        for row in zip(*columns, strict=True)
    ]
    kinds = graph.relation_kinds.names
    return [{**row, "kind": kinds[row["kind"]]} for row in rows]
