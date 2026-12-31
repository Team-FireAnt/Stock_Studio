"""선을 따라가며 길을 찾고 연관 점수로 겹친다 (검증 11, 12, 13, 14, 20).

길의 값   = 선의 값을 모두 곱함 × hop_decay ^ (칸 수 − 1)
연관 점수 = 1 − (1 − 길1) × (1 − 길2) × …

길이 서로 다른 것으로 치는 기준:
- 마지막 칸의 선이 여럿이면(공급이면서 같이 움직임) 길도 여럿이다.
- 지나가는 회사까지는 가장 강한 선 하나로만 간다. 지나온 회사로 되돌아가지
  않는다.
- 두 회사가 테마를 함께 가지면 테마만 밟는 다른 길은 세지 않는다. 비슷한
  테마가 여럿 있다고 점수가 부풀지 않게 하려는 것이다.
"""

from dataclasses import dataclass, fields

import numpy as np

from knowledge_graph.graph.graph import NOTHING
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SearchRules:
    max_hops: int
    hop_decay: float
    min_path_score: float
    table_size: int


@dataclass(frozen=True)
class Paths:
    """길마다 한 칸.

    `steps`는 칸마다 어느 선으로 갔는지다. 몇 번째 선인지가 아니라 상대와
    종류(`LineTable.find_keys`)로 적는다. 다른 선이 바뀌어 차례가 밀려도
    같은 선을 가리킨다.
    """

    starts: np.ndarray
    targets: np.ndarray
    values: np.ndarray
    hops: np.ndarray
    steps: np.ndarray


@dataclass(frozen=True)
class NearRows:
    """출발한 회사마다 가까운 회사. 빈자리는 -1이다."""

    targets: np.ndarray
    scores: np.ndarray
    hops: np.ndarray


def create_rules(parameters: Parameters) -> SearchRules:
    return SearchRules(
        max_hops=parameters.max_hops,
        hop_decay=parameters.hop_decay,
        min_path_score=parameters.min_path_score,
        table_size=parameters.near_table_size,
    )


def search_paths(
    lines: LineTable, companies: np.ndarray, rules: SearchRules
) -> Paths:
    """여러 회사에서 한꺼번에 출발한다. `starts`는 그 가운데 몇 번째인지다."""
    lines.prepare(companies)
    owners, partners = lines.find_many_partners(companies)
    is_partner = np.zeros((len(companies), len(lines.targets)), bool)
    is_partner[owners, partners] = True
    frontier = _create_frontier(companies, rules.max_hops)
    return _join_paths(_walk(lines, frontier, is_partner, 1, rules))


def search_theme_paths(
    lines: LineTable, theme: int, rules: SearchRules
) -> Paths:
    """테마에서 출발한다. 테마에 속한 회사까지가 한 칸이다.

    그 칸의 `steps`는 `LineTable.find_theme_values`의 몇 번째 회사인지다.
    """
    members, values = lines.find_theme_values(theme)
    is_partner = np.zeros((1, len(lines.targets)), bool)
    is_partner[0, members] = True
    count = min(lines.width, int((values >= rules.min_path_score).sum()))
    members, values = members[:count], values[:count]
    starts = np.zeros(count, np.int64)
    steps = np.full((count, rules.max_hops), NOTHING, np.int32)
    steps[:, 0] = np.arange(count)
    first = Paths(starts, members, values, np.ones(count, np.int8), steps)
    frontier = _Frontier(
        paths=first,
        visited=members[:, None],
        is_theme_only=np.ones(count, bool),
    )
    return _join_paths([first, *_walk(lines, frontier, is_partner, 2, rules)])


def combine_paths(
    paths: Paths, start_count: int, company_count: int, rules: SearchRules
) -> tuple[NearRows, np.ndarray]:
    """회사마다 길을 겹쳐 점수를 내고, 높은 것부터 정해진 수만 남긴다.

    둘째 값은 표에 남은 회사로 간 길이 몇 번째 길들인지다.
    """
    cell_count = start_count * company_count
    cells = paths.starts * company_count + paths.targets
    with np.errstate(divide="ignore"):
        remains = np.log1p(-paths.values)
    totals = np.bincount(cells, remains, cell_count)
    hops = np.zeros(cell_count, np.int8)
    # 칸 수가 적은 길이 앞에 있으므로 거꾸로 적으면 가장 짧은 것이 남는다
    hops[cells[::-1]] = paths.hops[::-1]
    # 대부분의 회사로는 길이 없다. 닿은 곳만 점수로 바꾸고 늘어놓는다.
    reached = np.flatnonzero(totals < 0)
    scores = -np.expm1(totals[reached])
    size = min(rules.table_size, company_count)
    chosen, ranks = _choose_highest(
        scores, reached // company_count, start_count, size
    )
    kept = reached[chosen]
    places = kept // company_count, ranks
    near = _create_empty_rows(start_count, size)
    near.targets[places] = kept % company_count
    near.scores[places] = scores[chosen]
    near.hops[places] = hops[kept]
    is_kept = np.zeros(cell_count, bool)
    is_kept[kept] = True
    return near, np.flatnonzero(is_kept[cells])


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_PATH_NAMES = tuple(field.name for field in fields(Paths))
# 셈하는 순서 때문에 생기는 아주 작은 차이를 같은 점수로 본다
_SCORE_UNITS = 10**10


@dataclass(frozen=True)
class _Frontier:
    """더 갈 길. `visited`는 지나온 회사다."""

    paths: Paths
    visited: np.ndarray
    is_theme_only: np.ndarray


@dataclass(frozen=True)
class _Step:
    """한 칸 더 간 길.

    `parents`는 어느 길에서 왔는지, `cells`는 선 표를 한 줄로 펼쳤을 때
    몇 번째 칸의 선으로 왔는지다.
    """

    paths: Paths
    parents: np.ndarray
    cells: np.ndarray
    is_theme_only: np.ndarray


def _create_frontier(companies: np.ndarray, max_hops: int) -> _Frontier:
    count = len(companies)
    return _Frontier(
        paths=Paths(
            starts=np.arange(count),
            targets=companies,
            values=np.ones(count),
            hops=np.zeros(count, np.int8),
            steps=np.full((count, max_hops), NOTHING, np.int32),
        ),
        visited=companies[:, None],
        is_theme_only=np.ones(count, bool),
    )


def _walk(
    lines: LineTable,
    frontier: _Frontier,
    is_partner: np.ndarray,
    first_hop: int,
    rules: SearchRules,
) -> list[Paths]:
    """한 칸씩 가며, 칸마다 새로 찾은 길을 모은다."""
    found = []
    for hop in range(first_hop, rules.max_hops + 1):
        lines.prepare(np.unique(frontier.paths.targets))
        step = _go_further(lines, frontier, is_partner, hop, rules)
        found.append(step.paths)
        if hop < rules.max_hops:
            frontier = _keep_strongest(lines, frontier, step)
    return found


def _go_further(
    lines: LineTable,
    frontier: _Frontier,
    is_partner: np.ndarray,
    hop: int,
    rules: SearchRules,
) -> _Step:
    """참거짓 배열로 여러 번 고르면 느려서, 고를 번호를 한 번만 만든다."""
    parents, cells, values = _find_strong_lines(lines, frontier, hop, rules)
    starts = frontier.paths.starts[parents]
    targets = lines.targets.ravel()[cells]
    is_theme = lines.kinds.ravel()[cells] == lines.theme_kind
    is_theme_only = is_theme & frontier.is_theme_only[parents]
    is_new = targets != NOTHING
    for visited in frontier.visited.T:
        is_new &= targets != visited[parents]
    if hop > 1:
        # 바로 이어진 한 칸은 두고, 테마만 밟아 돌아온 길을 뺀다
        pairs = starts * is_partner.shape[1] + targets
        is_new &= ~(is_theme_only & is_partner.ravel()[pairs])
    chosen = np.flatnonzero(is_new)
    parents, cells = parents[chosen], cells[chosen]
    steps = frontier.paths.steps.take(parents, axis=0)
    steps[:, hop - 1] = lines.find_keys(cells)
    paths = Paths(
        starts=starts[chosen],
        targets=targets[chosen].astype(np.int64),
        values=values[chosen],
        hops=np.full(len(chosen), hop, np.int8),
        steps=steps,
    )
    return _Step(paths, parents, cells, is_theme_only[chosen])


def _find_strong_lines(
    lines: LineTable, frontier: _Frontier, hop: int, rules: SearchRules
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """값이 `min_path_score`에 닿는 길. 어느 길에서 어느 선으로 가는지와 값."""
    decay = 1.0 if hop == 1 else rules.hop_decay
    nodes, own_values = frontier.paths.targets, frontier.paths.values
    # 가장 강한 선으로도 모자라는 길은 나머지 선을 볼 것이 없다
    strongest = lines.values[nodes, 0] * own_values * decay
    parents = np.flatnonzero(strongest >= rules.min_path_score)
    nodes = nodes[parents]
    values = lines.values.take(nodes, axis=0)
    values *= own_values[parents, None]
    values *= decay
    hits = np.flatnonzero(values >= rules.min_path_score)
    rows = hits // lines.width
    shifts = (nodes - np.arange(len(nodes))) * lines.width
    return parents[rows], hits + shifts[rows], values.ravel()[hits]


def _keep_strongest(
    lines: LineTable, frontier: _Frontier, step: _Step
) -> _Frontier:
    """다음 칸은 그 회사까지 가장 강한 선으로 온 길에서만 간다."""
    kept = np.flatnonzero(lines.is_first.ravel()[step.cells])
    paths = Paths(
        *(getattr(step.paths, name)[kept] for name in _PATH_NAMES)
    )
    visited = frontier.visited[step.parents[kept]]
    return _Frontier(
        paths=paths,
        visited=np.column_stack((visited, paths.targets)),
        is_theme_only=step.is_theme_only[kept],
    )


def _join_paths(found: list[Paths]) -> Paths:
    return Paths(
        *(
            np.concatenate([getattr(paths, name) for paths in found])
            for name in _PATH_NAMES
        )
    )


def _create_empty_rows(start_count: int, size: int) -> NearRows:
    shape = start_count, size
    return NearRows(
        targets=np.full(shape, NOTHING, np.int32),
        scores=np.zeros(shape),
        hops=np.zeros(shape, np.int8),
    )


def _choose_highest(
    scores: np.ndarray, starts: np.ndarray, start_count: int, size: int
) -> tuple[np.ndarray, np.ndarray]:
    """출발한 회사마다 점수가 높은 것부터 `size`개와, 몇 번째인지.

    점수가 같으면 회사의 자리가 앞선 쪽이다. 늘 같은 순서가 나온다.
    """
    count = len(scores)
    behind = _SCORE_UNITS - np.rint(scores * _SCORE_UNITS).astype(np.int64)
    # 셋을 한 숫자로 묶어 한 번만 늘어놓는다. 64곳씩이면 회사가 3만 곳이어도
    # 8바이트에 들어간다.
    keys = (starts * (2 * _SCORE_UNITS) + behind) * count + np.arange(count)
    order = np.sort(keys) % max(count, 1)
    firsts = np.searchsorted(starts, np.arange(start_count))
    ranks = np.arange(count) - firsts[starts]
    is_kept = ranks < size
    return order[is_kept], ranks[is_kept]
