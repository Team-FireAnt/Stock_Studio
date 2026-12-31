"""회사마다 가까운 종목 표 (검증 14, 20).

관계가 바뀔 때 미리 만들어 둔다. 뉴스가 오면 길을 찾지 않고 꺼내 쓴다.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.affected_tables import find_affected
from knowledge_graph.graph.graph import NOTHING
from knowledge_graph.graph.line_changes import LineChanges
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.path_search import (
    NearRows,
    SearchRules,
    combine_paths,
    search_paths,
    search_theme_paths,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PathStep:
    """길의 한 칸. `kind`는 관계 종류의 자리, `theme`은 테마의 자리다."""

    company: int
    kind: int
    strength: float
    theme: int


@dataclass(frozen=True)
class NearPath:
    value: float
    steps: tuple[PathStep, ...]


@dataclass(frozen=True)
class NearCompany:
    company: int
    score: float
    hops: int
    paths: tuple[NearPath, ...]


class NearTables:
    def __init__(self, lines: LineTable, rules: SearchRules) -> None:
        self._lines = lines
        self._rules = rules
        count = len(lines.targets)
        shape = (count, min(rules.table_size, count))
        self.targets = np.full(shape, NOTHING, np.int32)
        self.scores = np.zeros(shape)
        self.hops = np.zeros(shape, np.int8)
        self._paths: list[np.ndarray] = [_NO_PATHS] * count
        self._is_ready = np.zeros(count, bool)

    @property
    def byte_count(self) -> int:
        paths = sum(paths.nbytes for paths in self._paths)
        columns = (self.targets, self.scores, self.hops, self._is_ready)
        return paths + sum(column.nbytes for column in columns)

    @property
    def waiting(self) -> np.ndarray:
        """표를 아직 만들지 않은 회사."""
        return np.flatnonzero(~self._is_ready)

    def is_same(self, other: "NearTables") -> bool:
        """두 표 모두 prepare_all을 부른 뒤에만 부른다."""
        columns = ("targets", "scores", "hops")
        return all(
            np.array_equal(getattr(self, name), getattr(other, name))
            for name in columns
        ) and all(map(np.array_equal, self._paths, other._paths))

    def accept(self, changes: LineChanges) -> None:
        """선이 바뀌었다. 표가 달라질 수 있는 회사만 다시 만들 것으로 둔다."""
        near = NearRows(self.targets, self.scores, self.hops)
        affected = find_affected(self._lines, near, changes, self._rules)
        self._is_ready[affected] = False

    def prepare_all(self) -> None:
        """아직 만들지 않은 회사의 표를 모두 만든다."""
        waiting = self.waiting
        for first in range(0, len(waiting), _BATCH_SIZE):
            self._fill(waiting[first : first + _BATCH_SIZE])

    def find(self, company: int) -> list[NearCompany]:
        """점수가 높은 것부터."""
        if not self._is_ready[company]:
            self._fill(np.array([company]))
        near = NearRows(
            self.targets[company], self.scores[company], self.hops[company]
        )
        steps = self._paths[company]
        starts, values = np.full(len(steps), company), np.ones(len(steps))
        return _create_companies(near, self._follow(starts, values, steps, 0))

    def find_from_theme(self, theme: int) -> list[NearCompany]:
        """테마에서 출발한 것. 드물어서 미리 만들지 않고 그때 찾는다."""
        lines = self._lines
        found = search_theme_paths(lines, theme, self._rules)
        near, kept = combine_paths(found, 1, len(lines.targets), self._rules)
        steps = found.steps[kept]
        members, values = lines.find_theme_values(theme)
        firsts, first_values = members[steps[:, 0]], values[steps[:, 0]]
        first_steps = [
            PathStep(member, lines.theme_kind, value, theme)
            for member, value in zip(
                firsts.tolist(), first_values.tolist(), strict=True
            )
        ]
        rest = self._follow(firsts, first_values, steps, 1)
        paths = [
            NearPath(path.value, (first, *path.steps))
            for first, path in zip(first_steps, rest, strict=True)
        ]
        only = NearRows(near.targets[0], near.scores[0], near.hops[0])
        return _create_companies(only, paths)

    def _fill(self, companies: np.ndarray) -> None:
        paths = search_paths(self._lines, companies, self._rules)
        near, kept = combine_paths(
            paths, len(companies), len(self._lines.targets), self._rules
        )
        self.targets[companies] = near.targets
        self.scores[companies] = near.scores
        self.hops[companies] = near.hops
        found = _split_steps(
            paths.starts[kept], paths.steps.take(kept, axis=0), len(companies)
        )
        for company, steps in zip(companies.tolist(), found, strict=True):
            self._paths[company] = steps
        self._is_ready[companies] = True

    def _follow(
        self,
        nodes: np.ndarray,
        values: np.ndarray,
        steps: np.ndarray,
        first: int,
    ) -> list[NearPath]:
        """길마다 `nodes`의 회사에서, 적어 둔 선을 `first`번째 칸부터 간다."""
        lines, nodes, values = self._lines, nodes.copy(), values.copy()
        found: list[list[PathStep]] = [[] for _ in range(len(steps))]
        for hop in range(first, steps.shape[1]):
            places = np.flatnonzero(steps[:, hop] != NOTHING)
            if not len(places):
                break
            starts, keys = nodes[places], steps[places, hop]
            orders = lines.find_orders(starts, keys)
            decay = self._rules.hop_decay if hop else 1.0
            values[places] *= lines.values[starts, orders] * decay
            nodes[places] = lines.targets[starts, orders]
            items = map(
                PathStep,
                nodes[places].tolist(),
                lines.kinds[starts, orders].tolist(),
                lines.strengths[starts, orders].tolist(),
                lines.themes[starts, orders].tolist(),
            )
            for place, item in zip(places.tolist(), items, strict=True):
                found[place].append(item)
        return [
            NearPath(value, tuple(items))
            for value, items in zip(values.tolist(), found, strict=True)
        ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_NO_PATHS = np.empty((0, 1), np.int32)
# 한꺼번에 찾을 회사 수. 크면 빠르지만 잠깐 쓰는 메모리가 늘어난다.
_BATCH_SIZE = 64


def _create_companies(
    near: NearRows, paths: Sequence[NearPath]
) -> list[NearCompany]:
    """표에 있는 회사마다, 거기서 끝나는 길. 센 길이 앞에 온다."""
    count = int((near.targets >= 0).sum())
    grouped: dict[int, list[NearPath]] = {}
    for path in paths:
        grouped.setdefault(path.steps[-1].company, []).append(path)
    return [
        NearCompany(
            company=company,
            score=score,
            hops=hops,
            paths=tuple(
                sorted(grouped[company], key=lambda path: -path.value)
            ),
        )
        for company, score, hops in zip(
            near.targets[:count].tolist(),
            near.scores[:count].tolist(),
            near.hops[:count].tolist(),
            strict=True,
        )
    ]


def _split_steps(
    starts: np.ndarray, steps: np.ndarray, start_count: int
) -> list[np.ndarray]:
    """출발한 회사마다 나눈다. 찾은 순서는 그대로 둔다."""
    order = np.argsort(starts, kind="stable")
    bounds = np.searchsorted(starts[order], np.arange(1, start_count))
    # 나눈 조각이 큰 배열을 붙들고 있지 않게 베낀다
    parts = np.split(steps.take(order, axis=0), bounds)
    return [part.copy() for part in parts]
