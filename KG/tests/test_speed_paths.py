"""빠른 길로 가도 답이 같다 (검증 10, 14, 16, 20).

여럿을 한 번에 찾기, 바뀐 것만 다시 만들기, 바뀔 수 있는 때만 보기는 하나씩
처음부터 찾은 것과 답이 같아야 한다. 얼마나 빠른지는 `benchmarks/`가 잰다.
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from busy_day import run_busy_day
from kit import OPENED_AT, BuildKit
from known_answers import list_known_moments, list_nodes
from made_graph import MadeLine, create_graph, create_rows

from knowledge_graph.errors import GraphError
from knowledge_graph.graph import graph as graph_module
from knowledge_graph.graph import live_rows
from knowledge_graph.graph.column_table import ColumnTable
from knowledge_graph.graph.company_edges import RELATION_DATA
from knowledge_graph.graph.coverage import DISCLOSURE, CoverageRow
from knowledge_graph.graph.event_lookup import (
    find_first_known,
    find_many_first_known,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.kind_history import KindRow
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.graph.relation_lookup import (
    find_customers,
    find_suppliers,
    find_supply_history,
)
from knowledge_graph.graph.surrounding_changes import (
    Change,
    ChangeLog,
    Snapshot,
    find_change_log,
    find_snapshot,
)
from knowledge_graph.kinds import CO_MOVEMENT, OWNERSHIP, SUPPLY, THEME
from knowledge_graph.moments import FOREVER
from knowledge_graph.parameters import ParameterValue
from knowledge_graph.storage.graph_rows import GraphRows, TableRows
from knowledge_graph.storage.kind_rows import KIND_CONFIRMED

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("max_hops", [1, 2, 3])
def test_v20_view_follows_every_change(
    max_hops: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """표를 좁혀서, 순위가 밀리고 새로 들어오는 일이 자주 생기게 한다."""
    monkeypatch.setattr(live_rows, "_MIN_COUNT", 0)
    random = np.random.default_rng(max_hops)
    graph = _create_narrow_graph(random, max_hops=max_hops)
    view = LiveView(graph, 1)
    view.prepare_all()
    for at in range(2, 200):
        added = graph.apply(_create_random_change(random, graph, at))
        view.accept(added, at)
        view.prepare_all()
        fresh = LiveView(graph, at)
        fresh.prepare_all()
        assert view.is_same(fresh)
        company = at % _COMPANY_COUNT
        assert view.near.find(company) == fresh.near.find(company)


def test_v20_renews_only_tables_that_can_change() -> None:
    """많은 회사와 이어진 회사의 약한 선 하나로 모두를 다시 만들지 않는다."""
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=end, strength=0.9 - end / 100)
        for end in range(1, 20)
    ]
    weak_line = MadeLine(CO_MOVEMENT, start=0, end=20, strength=0.15)
    graph = create_graph([*lines, weak_line], company_count=21)
    _set_parameters(graph, near_table_size=3)
    view = LiveView(graph, 1)
    view.prepare_all()
    number = len(graph.relations) - 1
    assert _change_strength(graph, view, number, 0.2) == [0, 20]
    assert _change_strength(graph, view, number, 0.95) == list(range(21))


@pytest.mark.parametrize(
    ("max_hops", "renewed"), [(2, [1, 2]), (3, [0, 1, 2])]
)
def test_v20_follows_only_counted_theme_paths(
    max_hops: int, renewed: list[int]
) -> None:
    """같은 테마에 있는 회사로 가는, 테마만 밟는 다른 길은 세지 않는다.

    0과 1, 1과 2가 같은 테마라서 0은 1을 지나 2에 닿는다. 점수를 모르는
    2가 0의 다른 테마에 들어오면 선은 없어도 그 길을 더는 세지 않는다.
    그 뒤로 그 길만 바뀌면, 두 칸까지 볼 때는 0의 표를 다시 만들지 않는다.
    """
    unknown = float("nan")
    lines = [
        MadeLine(THEME, start=0, end=0, strength=0.9),
        MadeLine(THEME, start=1, end=0, strength=0.9),
        MadeLine(THEME, start=1, end=1, strength=0.9),
        MadeLine(THEME, start=2, end=1, strength=0.5),
        MadeLine(THEME, start=0, end=2, strength=unknown),
    ]
    graph = create_graph(lines)
    _set_parameters(graph, max_hops=max_hops)
    view = LiveView(graph, 1)
    view.prepare_all()
    assert _change_strength(graph, view, 3, 0.8) == [0, 1, 2]
    newcomer = MadeLine(THEME, start=2, end=2, strength=unknown)
    rows = create_rows([newcomer], graph.last_change + 1)
    assert _list_renewed(graph, view, rows) == [0, 2]
    assert [near.company for near in view.near.find(0)] == [1]
    assert _change_strength(graph, view, 3, 0.9) == renewed


def test_v20_unknown_theme_score_renews_no_table() -> None:
    """점수를 모르는 회사가 큰 테마에 들어와도 선이 없어서 그대로다."""
    lines = [
        MadeLine(THEME, start=start, end=0, strength=0.9)
        for start in range(20)
    ]
    graph = create_graph(lines, company_count=21)
    view = LiveView(graph, 1)
    view.prepare_all()
    newcomer = MadeLine(THEME, start=20, end=0, strength=float("nan"))
    rows = create_rows([newcomer], graph.last_change + 1)
    assert _list_renewed(graph, view, rows) == []
    assert _change_strength(graph, view, 20, 0.5) == list(range(21))


def test_v20_stored_path_survives_new_order() -> None:
    """지나가는 회사에 더 강한 선이 생겨도 적어 둔 길은 같은 선을 가리킨다."""
    lines = [
        MadeLine(CO_MOVEMENT, start=0, end=2, strength=0.9),
        MadeLine(CO_MOVEMENT, start=0, end=1, strength=0.5),
        MadeLine(CO_MOVEMENT, start=1, end=2, strength=0.3),
    ]
    graph = create_graph(lines)
    _set_parameters(graph, near_table_size=1)
    view = LiveView(graph, 1)
    before = view.near.find(0)
    assert [len(path.steps) for path in before[0].paths] == [1, 2]
    stronger = [MadeLine(CO_MOVEMENT, start=1, end=3, strength=0.4)]
    added = graph.apply(create_rows(stronger, graph.last_change + 1))
    view.accept(added, 2)
    assert view.near.find(0) == before == LiveView(graph, 2).near.find(0)


def test_v20_lines_match_rules_followed_one_by_one() -> None:
    """값, 순서, 지나는 테마, 어디서 자르는지까지 같다."""
    random = np.random.default_rng(4)
    kinds = (SUPPLY, OWNERSHIP, THEME, CO_MOVEMENT)
    values = dict(zip(kinds, (0.5, 1.0, 1.0, 0.0), strict=True))
    graph = _create_narrow_graph(random, relation_kind_value=values)
    companies = np.arange(_COMPANY_COUNT)
    for at in range(2, 120):
        graph.apply(_create_random_change(random, graph, at))
        lines = LineTable(graph, at)
        lines.prepare(companies)
        company = at % _COMPANY_COUNT
        expected = _follow_line_rules(graph, company, at)[: lines.width]
        names = ("values", "targets", "kinds", "strengths", "themes")
        columns = [getattr(lines, name)[company].tolist() for name in names]
        found = list(zip(*columns, strict=True))
        assert found[: len(expected)] == expected
        assert {line[1] for line in found[len(expected) :]} <= {-1}


@pytest.mark.parametrize("themes", [(1, 2), (2, 1)])
def test_v20_equal_themes_choose_first_one(themes: tuple[int, int]) -> None:
    """굵기가 같은 테마가 둘이면, 들어온 순서와 상관없이 앞자리 테마다."""
    lines = [
        MadeLine(THEME, start, theme, strength=0.5)
        for theme in themes
        for start in (0, 1)
    ]
    view = LiveView(create_graph(lines), 1)
    paths = view.near.find(0)[0].paths
    assert [step.theme for path in paths for step in path.steps] == [1]


def test_v20_tells_exactly_which_lines_changed() -> None:
    random = np.random.default_rng(5)
    graph = _create_narrow_graph(random)
    lines = LineTable(graph, 1)
    companies = np.arange(_COMPANY_COUNT)
    lines.prepare(companies)
    for at in range(2, 60):
        before = _list_lines(lines)
        added = graph.apply(_create_random_change(random, graph, at))
        lines.at = at
        lines.add_rows(added.find("relations"))
        changes = lines.renew(companies, _NO_COMPANIES)
        names = ("sources", "targets", "kinds", "before", "after")
        columns = [getattr(changes, name).tolist() for name in names]
        found = list(zip(*columns, strict=True))
        assert found == _compare_lines(before, _list_lines(lines))


def test_v20_finds_many_rows_like_one_by_one() -> None:
    """처음에 올린 줄, 나중에 온 줄, 없는 회사, 두 번 물은 회사까지 같다."""
    random = np.random.default_rng(6)
    graph = _create_narrow_graph(random)
    for at in range(2, 60):
        graph.apply(_create_random_change(random, graph, at))
    relations = graph.relations
    companies = np.array([3, 1, 3, 7_777, *range(_COMPANY_COUNT)])
    for at in range(1, 80):
        owners, rows = relations.find_many_rows("company", companies, at)
        for place, company in enumerate(companies.tolist()):
            expected = relations.find_rows("company", company, at)
            assert rows[owners == place].tolist() == expected.tolist()


def test_v20_supply_history_misses_no_moment() -> None:
    """공급 관계가 바뀐 때만 봐도, 때마다 표 전체를 훑은 답과 같다."""
    random = np.random.default_rng(7)
    graph = _create_narrow_graph(random)
    _open_coverage(graph)
    for at in range(2, 120):
        graph.apply(_create_random_change(random, graph, at))
    for company in range(_COMPANY_COUNT):
        history = find_supply_history(graph, company, 1, 130)
        for at in range(1, 131):
            expected = _scan_partners(graph, company, at)
            finders = (find_suppliers, find_customers)
            assert [find(graph, company, at) for find in finders] == expected
            latest = [item for item in history if item.known_at <= at][-1]
            sides = (latest.suppliers, latest.customers)
            assert [_thaw(side) for side in sides] == expected


def test_v20_finds_first_known_of_many_events(kit: BuildKit) -> None:
    list(run_busy_day(kit))
    events = np.unique(kit.graph.events["event"])[::-1]
    found = find_many_first_known(kit.graph, events).tolist()
    assert found == [
        find_first_known(kit.graph, event) for event in events.tolist()
    ]


def test_v20_change_log_misses_no_moment() -> None:
    """바뀔 수 있다고 고르지 않은 때에도, 처음부터 찾은 모습과 같다.

    관계와 사건이 한 번에 하나씩 바뀐다. 그래야 때를 하나라도 빠뜨리면
    드러난다.
    """
    random = np.random.default_rng(16)
    # 소식이 나타났다 사라지고, 순서가 바뀌면 잘리는 것도 달라지게 한다
    easy = {"news_min_score": 0.6, "news_full_article_count": 3}
    graph = _create_narrow_graph(random, near_table_size=1, **easy)
    _open_coverage(graph)
    _add_events(graph)
    for at in range(2, 240):
        create = (_create_random_change, _create_event_change)[at % 2]
        graph.apply(create(random, graph, at))
    _check_change_logs(graph, 1, range(1, 280))


def test_v20_change_log_sees_article_change_order() -> None:
    """이은 회사는 그대로이고 글만 붙어도, 잘리던 사건이 앞으로 온다."""
    graph = _create_narrow_graph(np.random.default_rng(17), near_table_size=1)
    _open_coverage(graph)
    _add_events(graph)
    for event, at in ((0, 2), (1, 3)):
        values = {"event": event, "company": 1, **_LINK_VALUES}
        graph.apply(_create_event_row(graph, "event_links", at, True, values))
    article = {"event": 0, **_choose_source(np.random.default_rng(17))}
    graph.apply(_create_event_row(graph, "event_sources", 4, True, article))
    _check_change_logs(graph, 1, range(1, 6))


def test_v20_change_log_misses_no_moment_on_busy_day(kit: BuildKit) -> None:
    """사건을 합치고 점수를 다시 계산하는 날에도 같다."""
    list(run_busy_day(kit))
    moments = list_known_moments(kit.graph)
    first = moments.index(min(at for at in moments if at >= OPENED_AT))
    _check_change_logs(kit.graph, moments[first], moments[first:])


def test_v20_next_row_does_not_move_table() -> None:
    """처음에 빈자리를 두어서, 줄 하나 때문에 표를 통째로 베끼지 않는다."""
    table = ColumnTable({"seq": "i4"})
    table.load({"seq": np.arange(1_000)})
    before = table["seq"]
    assert table.append({"seq": 1_000}) == 1_000
    assert np.shares_memory(before, table["seq"])
    assert table["seq"].tolist() == list(range(1_001))


def test_v20_refuses_more_companies_than_fit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """회사의 자리를 두 바이트로 적어서, 넘치면 조용히 틀리지 않고 멈춘다."""
    monkeypatch.setattr(graph_module, "_MAX_PLACES", 2)
    names = ("number", "name", "name_en", "code", "market", "country")
    companies = [
        (number, f"가상회사{number}", None, None, None, "KR")
        for number in (1, 2, 3)
    ]
    rows = GraphRows(3, {"companies": TableRows(names, companies)})
    with pytest.raises(GraphError, match="companies: expected at most 2"):
        Graph().load(rows)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_COMPANY_COUNT = 24
_THEME_COUNT = 4
_LINE_COUNT = 90
_EVENT_COUNT = 8
_ISSUE_COUNT = 3
_NEWS_COMPANY_COUNT = 4
# 표마다, 자주 바뀌지 않는 칸에 적는 값
_EVENT_VALUES = {
    "kind": 1,
    "stage": 0,
    "is_checked": True,
    "checked_by": 0,
    "merged_into": -1,
    "is_live": True,
    "is_unsure": False,
}
_LINK_VALUES = {
    "theme": -1,
    "role": 0,
    "source": 1,
    "is_article": True,
    "published_at": 0,
    "site": 0,
}
_NO_COMPANIES = np.empty(0, np.int64)
type _Line = tuple[int, int, int]


def _create_narrow_graph(
    random: np.random.Generator, **values: Any
) -> Graph:
    """선이 표의 자리보다 많은 그래프."""
    lines = [_create_random_line(random, 0) for _ in range(_LINE_COUNT)]
    graph = create_graph(lines, _COMPANY_COUNT, _THEME_COUNT)
    narrow = {"expand_width": 6, "near_table_size": 5, "min_path_score": 0.02}
    _set_parameters(graph, **{**narrow, **values})
    return graph


def _create_random_line(random: np.random.Generator, at: int) -> MadeLine:
    kinds = (SUPPLY, OWNERSHIP, THEME, THEME, CO_MOVEMENT)
    kind = kinds[random.integers(len(kinds))]
    start = int(random.integers(_COMPANY_COUNT))
    step = int(random.integers(1, _COMPANY_COUNT))
    end = (start + step) % _COMPANY_COUNT
    if kind == THEME:
        end = int(random.integers(_THEME_COUNT))
    strength, back = _create_strength(random), _create_strength(random)
    ends_at = at + int(random.integers(1, 90))
    return MadeLine(kind, start, end, strength, back, at, ends_at)


def _create_strength(random: np.random.Generator) -> float:
    """넷에 하나는 모르거나 0 이하라서, 이어져 있어도 선이 되지 않는다.

    한 자리까지만 써서 값이 같은 선이 자주 나오게 한다.
    """
    strength = round(float(random.uniform(0.05, 0.95)), 1)
    if random.random() < 0.25:
        return float(random.choice([np.nan, 0.0, -strength]))
    return strength


def _set_parameters(graph: Graph, **values: Any) -> None:
    graph.parameters = graph.parameters.add(
        [
            ParameterValue(seq, name, value, 0)
            for seq, (name, value) in enumerate(values.items(), 1)
        ]
    )


def _create_random_change(
    random: np.random.Generator, graph: Graph, at: int
) -> GraphRows:
    """새로 맺기, 나중에 시작하기, 굵기 바꾸기, 끝내기 가운데 하나."""
    choice = int(random.integers(4))
    if choice < 2:
        line = _create_random_line(random, at)
        rows = create_rows([line], graph.last_change + 1)
        starts_at = at + choice * int(random.integers(1, 20))
        return _fill_rows(rows, starts_at=starts_at)
    row = int(random.integers(len(graph.relations)))
    strength, back = _create_strength(random), _create_strength(random)
    return _create_version(graph, row, at, strength, back, choice == 2)


def _fill_rows(rows: GraphRows, **values: Any) -> GraphRows:
    """관계의 줄에서 몇 칸만 바꾼다."""
    table = rows.tables["relations"]
    records = [
        {**dict(zip(table.names, row, strict=True)), **values}
        for row in table.rows
    ]
    filled = [tuple(record.values()) for record in records]
    tables = {**rows.tables, "relations": TableRows(table.names, filled)}
    return replace(rows, tables=tables)


def _create_version(
    graph: Graph,
    row: int,
    at: int,
    strength: float,
    back: float,
    is_active: bool = True,
) -> GraphRows:
    """그 줄과 같은 관계의 새 줄."""
    relations = graph.relations
    kind = graph.relation_kinds.names[relations["kind"][row]]
    end = "to_theme" if kind == THEME else "to_company"
    line = MadeLine(
        kind,
        int(relations["from_company"][row]),
        int(relations[end][row]),
        strength,
        back,
        at,
        int(relations["ends_at"][row]),
    )
    rows = create_rows([line], graph.last_change + 1, is_active)
    return _fill_rows(rows, relation=int(relations["relation"][row]))


def _change_strength(
    graph: Graph, view: LiveView, row: int, strength: float
) -> list[int]:
    """그 줄의 굵기를 바꿨을 때 표를 다시 만들 회사."""
    at = view.at + 1
    rows = _create_version(graph, row, at, strength, strength)
    return _list_renewed(graph, view, rows)


def _list_renewed(graph: Graph, view: LiveView, rows: GraphRows) -> list[int]:
    """그 줄을 더했을 때 표를 다시 만들 회사. 다시 만들어 둔다."""
    view.accept(graph.apply(rows), view.at + 1)
    waiting = view.near.waiting.tolist()
    view.prepare_all()
    return waiting


def _follow_line_rules(
    graph: Graph, company: int, at: int
) -> list[tuple[float, int, int, float, int]]:
    """명세 8.1을 글자 그대로 따라간다. 선 표를 만드는 코드를 쓰지 않는다.

    선의 값, 상대, 종류, 굵기, 테마다. 강한 것부터이고, 값이 같으면 상대와
    종류의 순서다.
    """
    parameters = graph.parameters.find(at)
    names = graph.relation_kinds.names
    grouped: dict[tuple[int, int], list[tuple[float, int]]] = {}
    for other, kind, strength, theme in _list_steps(graph, company, at):
        grouped.setdefault((other, kind), []).append((strength, theme))
    found = []
    for (other, kind), steps in grouped.items():
        known = [step for step in steps if not np.isnan(step[0])]
        # 가장 굵은 것. 굵기가 같으면 자리가 앞선 테마다.
        strength, theme = max(known, key=_prefer_step, default=(0.0, -1))
        if names[kind] == SUPPLY:
            unknown = parameters.supply_unknown_strength
            total = min(1.0, sum(step[0] for step in known))
            strength = total if known else unknown
        value = parameters.relation_kind_value[names[kind]] * strength
        if value > 0:
            found.append((value, other, kind, strength, theme))
    return sorted(found, key=lambda line: (-line[0], *line[1:]))


def _prefer_step(step: tuple[float, int]) -> tuple[float, int]:
    return step[0], -step[1]


def _list_steps(
    graph: Graph, company: int, at: int
) -> Iterator[tuple[int, int, float, int]]:
    """그 회사에서 나가는 한 칸. 상대, 종류, 굵기, 테마다."""
    relations = graph.relations
    names = ("from_company", "to_company", "to_theme", "kind")
    names = (*names, "strength", "strength_back")
    rows = relations.keep_valid(np.arange(len(relations)), at)
    columns = [relations[name][rows].tolist() for name in names]
    records = list(zip(*columns, strict=True))
    own_scores: dict[int, list[float]] = {}
    for start, _, theme, _, score, _ in records:
        if start == company and theme >= 0 and score > 0:
            own_scores.setdefault(theme, []).append(score)
    for start, end, theme, kind, strength, back in records:
        if theme < 0 and start == company:
            yield end, kind, strength, -1
        elif theme < 0 and end == company:
            yield start, kind, back, -1
        elif start != company and strength > 0:
            for own_score in own_scores.get(theme, ()):
                yield start, kind, own_score * strength, theme


def _list_lines(lines: LineTable) -> dict[_Line, float]:
    """(회사, 상대, 종류)마다 선의 값."""
    sources, orders = np.nonzero(lines.targets >= 0)
    places = sources, orders
    columns = (sources, lines.targets[places], lines.kinds[places])
    keys = zip(*(column.tolist() for column in columns), strict=True)
    return dict(zip(keys, lines.values[places].tolist(), strict=True))


def _compare_lines(
    before: dict[_Line, float], after: dict[_Line, float]
) -> list[tuple[int, int, int, float, float]]:
    """값이 달라진 선. 없던 선의 값은 0이다."""
    found = []
    for line in before.keys() | after.keys():
        values = before.get(line, 0.0), after.get(line, 0.0)
        if values[0] != values[1]:
            found.append((*line, *values))
    return sorted(found)


def _scan_partners(
    graph: Graph, company: int, at: int
) -> list[list[int] | None]:
    """납품사와 고객사. 묶어 둔 것을 쓰지 않고 모든 줄을 본다."""
    if not graph.coverage.is_known(DISCLOSURE, at):
        return [None, None]
    relations = graph.relations
    is_supply = relations["kind"] == graph.relation_kinds.find_place(SUPPLY)
    is_started = relations["valid_from"] <= at
    is_valid = is_supply & is_started & (at < relations["valid_until"])
    ends = [("to_company", "from_company"), ("from_company", "to_company")]
    return [
        np.unique(
            relations[other][is_valid & (relations[own] == company)]
        ).tolist()
        for own, other in ends
    ]


def _thaw(places: tuple[int, ...] | None) -> list[int] | None:
    return None if places is None else list(places)


def _open_coverage(graph: Graph) -> None:
    """중간에 한 번 끊긴 자료까지 있다. 끊긴 동안은 "모름"이다."""
    periods = [(0, 70), (75, FOREVER)]
    data = sorted(set(RELATION_DATA.values()))
    graph.coverage.add(
        [
            CoverageRow(number, number, 0, -1, -1, name, "sample", *ends, True)
            for number, (name, ends) in enumerate(
                ((name, ends) for name in data for ends in periods), 1
            )
        ]
    )


def _add_events(graph: Graph) -> None:
    """이은 회사와 이슈가 아직 없는 사건들."""
    graph.event_kinds.add([KindRow(1, 1, "공급계약", KIND_CONFIRMED, 0)])
    for event in range(_EVENT_COUNT):
        values = {"event": event, **_EVENT_VALUES}
        graph.apply(_create_event_row(graph, "events", 1, True, values))


def _create_event_row(
    graph: Graph, table: str, at: int, is_active: bool, values: dict[str, Any]
) -> GraphRows:
    seq = graph.last_change + 1
    record = {"seq": seq, "known_at": at, "is_active": is_active, **values}
    rows = TableRows(tuple(record), [tuple(record.values())])
    return GraphRows(seq, {table: rows})


def _create_event_change(
    random: np.random.Generator, graph: Graph, at: int
) -> GraphRows:
    """사건, 이은 회사, 이슈, 붙은 글, 연관 점수 가운데 하나가 바뀐다."""
    event = int(random.integers(_EVENT_COUNT))
    # 몇 곳에 몰아야 한 회사에 소식이 여럿 생겨 순서를 다툰다
    company = int(random.integers(1, _NEWS_COMPANY_COUNT + 1))
    issue = int(random.integers(_ISSUE_COUNT))
    choices = {
        "events": _EVENT_VALUES,
        "event_links": {"company": company, **_LINK_VALUES},
        "issues": {"issue": issue, "order": event},
        "event_sources": _choose_source(random),
        "event_scores": {
            "company": company,
            "score": float(random.random()),
            "rank": 1,
            "rank_without_subject": 1,
            "hops": 1,
        },
    }
    table = list(choices)[random.integers(len(choices))]
    values = {"event": event, **choices[table]}
    is_active = bool(random.random() < 0.7)
    return _create_event_row(graph, table, at, is_active, values)


def _choose_source(random: np.random.Generator) -> dict[str, Any]:
    """셋 가운데 하나는 공시다. 기사는 베낀 것일 수 있다."""
    source = int(random.integers(1, 30))
    return {
        "source": source,
        "origin": int(random.integers(1, source + 1)),
        "is_article": bool(random.random() < 0.67),
        "published_at": 1,
        "site": 0,
    }


def _check_change_logs(
    graph: Graph, first: int, moments: Iterable[int]
) -> None:
    """바뀐 것을 `moments`까지 적용한 모습이 늘 그때 찾은 모습과 같다."""
    moments = list(moments)
    limit = graph.parameters.find(moments[-1]).near_table_size
    for center in list_nodes(graph):
        log = find_change_log(graph, center, first, moments[-1])
        pictures = _replay(log, moments)
        for at, picture in zip(moments, pictures, strict=True):
            expected = find_snapshot(graph, center, at, limit)
            assert picture == _take_picture(expected), (center, at)


def _replay(
    log: ChangeLog, moments: Sequence[int]
) -> Iterator[tuple[dict, dict]]:
    nodes, edges = _take_picture(log.start)
    waiting = list(log.changes)
    for at in moments:
        while waiting and waiting[0].at <= at:
            _apply_change(nodes, edges, waiting.pop(0))
        yield nodes, edges


def _apply_change(nodes: dict, edges: dict, change: Change) -> None:
    if change.edge is not None:
        edge = change.edge
        items, key = edges, (edge.start, edge.end, edge.kind)
        value: Any = edge.strength
    else:
        assert change.node is not None
        items, key, value = nodes, change.node.node, change.node
    if change.action == "remove":
        del items[key]
    else:
        assert (key in items) == (change.action == "update")
        items[key] = value


def _take_picture(snapshot: Snapshot) -> tuple[dict, dict]:
    """화면에서 달라 보이는 것. 선은 굵기만 본다."""
    edges = {key: edge.strength for key, edge in snapshot.edges.items()}
    return dict(snapshot.nodes), edges
