"""관계가 바뀌면 누구의 가까운 종목 표를 다시 만들지 고른다 (검증 20).

선 하나를 지나는 길을 가진 회사는 수백 곳일 수 있다. 하지만 표에는 가까운
것부터 정해진 수만 남으므로 대부분은 표가 그대로다. 표를 다시 만드는 것보다
그대로인지 살피는 것이 훨씬 빠르다. 조금 더 고를 수는 있어도 빠뜨리지는
않는다.
"""

from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.line_changes import LineChanges, PartnerChanges
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.path_search import NearRows, SearchRules

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_affected(
    lines: LineTable, near: NearRows, changes: LineChanges, rules: SearchRules
) -> np.ndarray:
    """표를 다시 만들어야 하는 회사. `near`는 바뀌기 전의 표다."""
    is_affected = np.zeros(len(lines.targets), bool)
    is_affected[changes.sources] = True
    if rules.max_hops > 2:
        is_affected[changes.partners.companies] = True
        is_affected |= _find_reached(lines, changes, rules)
    elif rules.max_hops == 2:
        for pairs in (
            _find_partner_pairs(changes.partners, is_affected),
            _find_pairs(lines, changes, rules, is_affected),
        ):
            has_new_order = _has_new_order(lines, near, pairs, rules)
            is_affected[pairs.starts[has_new_order]] = True
    return np.flatnonzero(is_affected)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 곱하는 순서가 달라 생기는 아주 작은 차이로 빠뜨리지 않게 조금 넉넉히 본다
_MARGIN = 1e-9


@dataclass(frozen=True)
class _Pairs:
    """달라진 길의 양 끝. `is_raised`는 그 길이 세졌거나 생겼는지다."""

    starts: np.ndarray
    targets: np.ndarray
    is_raised: np.ndarray


def _find_reached(
    lines: LineTable, changes: LineChanges, rules: SearchRules
) -> np.ndarray:
    """달라진 선을 지나는 길의 값이 `min_path_score`에 닿을 수 있는 회사.

    세 칸부터는 바뀐 선 뒤로도 길이 이어져서 표를 미리 살피지 못한다.
    """
    is_reached = np.zeros(len(lines.targets), bool)
    # 없음(-1)은 맨 뒤 칸을 보게 되므로 한 칸을 더 둔다
    largest = np.zeros(len(lines.targets) + 1)
    values = np.maximum(changes.before, changes.after)
    np.maximum.at(largest, changes.sources, values)
    for _ in range(rules.max_hops - 1):
        values = lines.values * largest[lines.targets] * rules.hop_decay
        reached = values.max(axis=1)
        is_reached |= reached >= rules.min_path_score - _MARGIN
        largest[:-1] = np.maximum(largest[:-1], reached)
    return is_reached


def _find_partner_pairs(
    partners: PartnerChanges, is_affected: np.ndarray
) -> _Pairs:
    """같은 테마에 있게 되면 테마만 밟는 다른 길을 세지 않는다.

    아니게 되면 다시 센다. 이미 고른 회사는 뺀다.
    """
    chosen = ~is_affected[partners.companies]
    return _Pairs(
        starts=partners.companies[chosen],
        targets=partners.partners[chosen],
        is_raised=~partners.is_added[chosen],
    )


def _find_pairs(
    lines: LineTable,
    changes: LineChanges,
    rules: SearchRules,
    is_affected: np.ndarray,
) -> _Pairs:
    """바뀐 선을 두 번째 칸으로 지나는 길. 이미 고른 회사는 뺀다."""
    counts = np.bincount(changes.sources, minlength=len(lines.targets) + 1)
    # 바뀐 회사까지는 가장 강한 선으로만 간다
    is_followed = (counts > 0)[lines.targets] & lines.is_first
    is_followed[is_affected] = False
    cells = np.flatnonzero(is_followed)
    starts, nodes = cells // lines.width, lines.targets.ravel()[cells]
    # 그 회사의 바뀐 선 전부와 짝지운다. `changes`는 회사 순서로 놓여 있다.
    repeats = counts[nodes]
    skipped = np.cumsum(repeats) - repeats
    firsts = np.searchsorted(changes.sources, nodes) - skipped
    rows = np.arange(repeats.sum()) + np.repeat(firsts, repeats)
    reach = lines.values.ravel()[cells] * rules.hop_decay
    before = np.repeat(reach, repeats) * changes.before[rows]
    after = np.repeat(reach, repeats) * changes.after[rows]
    is_theme = lines.kinds.ravel()[cells] == lines.theme_kind
    is_theme_only = np.repeat(is_theme, repeats)
    is_theme_only &= changes.kinds[rows] == lines.theme_kind
    starts, targets = np.repeat(starts, repeats), changes.targets[rows]
    chosen = np.maximum(before, after) >= rules.min_path_score - _MARGIN
    # 같은 테마에 있는 회사로 가는, 테마만 밟는 다른 길은 세지 않는다
    unsure = np.flatnonzero(chosen & is_theme_only)
    chosen[unsure] = ~lines.is_partner(starts[unsure], targets[unsure])
    return _Pairs(starts[chosen], targets[chosen], (after > before)[chosen])


def _has_new_order(
    lines: LineTable, near: NearRows, pairs: _Pairs, rules: SearchRules
) -> np.ndarray:
    """짝마다, 닿는 회사가 표에 있었거나 새로 들어올 수 있는지."""
    listed = near.targets[pairs.starts]
    is_listed = (listed == pairs.targets[:, None]).any(axis=1)
    # 표에 없던 회사로 가는 길이 약해지면 여전히 표에 없다
    waiting = np.flatnonzero(pairs.is_raised & ~is_listed)
    if not len(waiting):
        return is_listed
    scores = _find_highest_scores(
        lines, pairs.starts[waiting], pairs.targets[waiting], rules
    )
    # 표에 빈자리가 있으면 마지막 점수가 0이라서 늘 들어온다
    lowest = near.scores[pairs.starts[waiting], -1]
    is_listed[waiting] = scores >= lowest - _MARGIN
    return is_listed


def _find_highest_scores(
    lines: LineTable,
    starts: np.ndarray,
    targets: np.ndarray,
    rules: SearchRules,
) -> np.ndarray:
    """두 칸까지의 길을 모두 겹친 점수. 진짜 점수보다 낮지 않다.

    두 회사를 잇는 여러 종류의 선은 값을 더해 하나로 보고, 점수에서 빼는
    길(테마만 밟는 다른 길)도 센다. 둘 다 점수를 조금 높일 뿐이다.
    """
    count = len(lines.targets) + 1
    unique_targets, places = np.unique(targets, return_inverse=True)
    is_last = np.zeros(count, bool)
    is_last[unique_targets] = True
    cells = np.flatnonzero(is_last[lines.targets])
    ends = np.searchsorted(unique_targets, lines.targets.ravel()[cells])
    last_values = np.bincount(
        ends * count + cells // lines.width,
        lines.values.ravel()[cells],
        len(unique_targets) * count,
    ).reshape(-1, count)
    first_values = lines.values[starts] * lines.is_first[starts]
    second_values = last_values[places[:, None], lines.targets[starts]]
    values = first_values * second_values * rules.hop_decay
    values[values < rules.min_path_score - _MARGIN] = 0
    remains = np.prod(1 - np.minimum(values, 1), axis=1)
    direct = np.minimum(last_values[places, starts], 1)
    return 1 - remains * (1 - direct)
