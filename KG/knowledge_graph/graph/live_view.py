"""지금 살아 있는 선과 가까운 종목 표 (검증 10, 14).

지난 선은 Graph에 모두 있고, 여기에는 지금 살아 있는 것만 따로 둔다. 관계가
바뀌거나 계약 기간이 끝나면 그 회사와 몇 칸 안의 회사만 다시 만든다.
"""

from collections.abc import Sequence

import numpy as np

from knowledge_graph.graph.graph import AddedRows, Graph
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.near_tables import NearTables
from knowledge_graph.graph.path_search import create_rules
from knowledge_graph.moments import FOREVER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class LiveView:
    def __init__(self, graph: Graph, at: int) -> None:
        self._graph = graph
        self.at = at
        self._create_tables()

    @property
    def byte_count(self) -> int:
        return self.lines.byte_count + self.near.byte_count

    def is_same(self, other: "LiveView") -> bool:
        """같은 시각의 것끼리, prepare_all을 부른 뒤에만 견준다."""
        return self.lines.is_same(other.lines) and self.near.is_same(
            other.near
        )

    def accept(self, added: AddedRows, at: int) -> set[int]:
        """더한 줄을 반영하고, 선이 바뀐 회사를 돌려준다."""
        if self._has_new_shape(added, at):
            self.at = max(self.at, at)
            self._create_tables()
            return set(range(len(self._graph.companies)))
        rows = list(added.find("relations"))
        expired = self._find_crossed_rows(at)
        self.at = max(self.at, at)
        self.lines.at = self.at
        self.lines.add_rows(rows)
        self._next_change = self._find_next_change(rows)
        return self._refresh([*rows, *expired])

    def advance(self, at: int) -> set[int]:
        """시간이 흘러 새로 시작하거나 끝난 관계만 반영한다."""
        if at < self._next_change:
            self.at = max(self.at, at)
            self.lines.at = self.at
            return set()
        return self.accept(AddedRows(), at)

    def prepare_all(self) -> None:
        self.near.prepare_all()

    def _create_tables(self) -> None:
        parameters = self._graph.parameters.find(self.at)
        self.lines = LineTable(self._graph, self.at)
        self.near = NearTables(self.lines, create_rules(parameters))
        self._company_count = len(self._graph.companies)
        self._next_rule = self._find_next_rule()
        self._next_change = self._find_first_change()

    def _has_new_shape(self, added: AddedRows, at: int) -> bool:
        """회사가 늘거나 규칙이 바뀌면 처음부터 다시 만든다."""
        has_new_company = self._company_count != len(self._graph.companies)
        has_new_rule = added.has_new_rules or self._next_rule <= at
        return has_new_rule or has_new_company

    def _find_crossed_rows(self, at: int) -> Sequence[int]:
        """앞에 본 때와 지금 사이에 시작하거나 끝난 줄."""
        if at < self._next_change:
            return ()
        relations = self._graph.relations
        is_crossed = np.zeros(len(relations), bool)
        for name in ("valid_from", "valid_until"):
            moments = relations[name]
            is_crossed |= (self.at < moments) & (moments <= at)
        return np.flatnonzero(is_crossed).tolist()

    def _refresh(self, rows: list[int]) -> set[int]:
        """줄에 적힌 회사와, 테마의 줄이면 그 테마의 회사 전부를 준다."""
        if not rows:
            return set()
        companies, members = self._find_companies(rows)
        self.near.accept(self.lines.renew(companies, members))
        return {*companies.tolist(), *members.tolist()}

    def _find_companies(
        self, rows: list[int]
    ) -> tuple[np.ndarray, np.ndarray]:
        """줄에 적힌 회사와, 그 테마에 지금 속한 다른 회사."""
        relations = self._graph.relations
        ends = [relations[name][rows] for name in _END_COLUMNS]
        companies = np.unique(np.concatenate(ends)).astype(np.int64)
        themes = np.unique(relations["to_theme"][rows])
        members = self.lines.find_theme_rows(themes[themes >= 0])
        others = np.setdiff1d(relations["from_company"][members], companies)
        return companies[companies >= 0], others.astype(np.int64)

    def _find_next_rule(self) -> int:
        """승인된 새 값이 쓰이기 시작하는 시각."""
        return min(
            self._graph.parameters.find_next_start(self.at),
            self._graph.relation_kinds.find_next_start(self.at),
        )

    def _find_next_change(self, rows: list[int]) -> int:
        """이 시각 전까지는 시간만 흘러서는 답이 달라지지 않는다.

        새 줄이 앞의 줄을 일찍 끝내면 실제보다 이른 시각이 남을 수 있다.
        그때는 달라진 것이 없는지 한 번 더 볼 뿐이다.
        """
        if self.at >= self._next_change:
            return self._find_first_change()
        relations = self._graph.relations
        moments = [relations[name][rows] for name in _MOMENT_COLUMNS]
        return min(self._next_change, _find_first_after(self.at, *moments))

    def _find_first_change(self) -> int:
        """관계의 줄을 모두 훑는다. 줄이 많아 자주 부르기에는 느리다."""
        relations = self._graph.relations
        moments = [relations[name] for name in _MOMENT_COLUMNS]
        return min(self._next_rule, _find_first_after(self.at, *moments))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 줄이 답이 되거나 끝나는 시각. 같은 것의 앞 줄은 `known_at`에 끝난다.
_MOMENT_COLUMNS = ("known_at", "valid_from", "valid_until")
_END_COLUMNS = ("from_company", "to_company")


def _find_first_after(at: int, *columns: np.ndarray) -> int:
    """`at`보다 뒤인 가장 이른 시각. 없으면 FOREVER다."""
    return min(
        int(moments[moments > at].min(initial=FOREVER)) for moments in columns
    )
