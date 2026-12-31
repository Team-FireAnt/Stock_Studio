"""아직 끝나지 않은 관계의 줄만 모은 것 (검증 10, 20).

관계의 줄은 대부분 옛 줄이라, 지금의 선을 만들 때마다 모두 훑으면 느리다.
그래서 지금 살아 있는 선과 지난 선을 따로 둔다(명세 11.2).
"""

from collections.abc import Iterable

import numpy as np

from knowledge_graph.graph.row_groups import RowGroups
from knowledge_graph.graph.versioned_table import VersionedTable

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class LiveRows:
    """`at`은 뒤로 가지 않는다. 모은 뒤에 끝난 줄은 찾을 때 걸러 낸다."""

    def __init__(self, relations: VersionedTable, at: int) -> None:
        self._relations = relations
        self._collect(at)

    @property
    def byte_count(self) -> int:
        return self._companies.byte_count + self._themes.byte_count

    def add(self, rows: Iterable[int], at: int) -> None:
        """새로 온 줄. 처음에 모은 것보다 많이 쌓이면 다시 모은다."""
        relations = self._relations
        for row in rows:
            for name in ("from_company", "to_company"):
                self._companies.add(int(relations[name][row]), row)
            self._themes.add(int(relations["to_theme"][row]), row)
            self._added_count += 1
        if self._added_count > max(self._count, _MIN_COUNT):
            self._collect(at)

    def find_by_company(
        self, companies: np.ndarray, at: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """`VersionedTable.find_many_rows`와 답이 같다."""
        return self._keep_valid(*self._companies.find_many(companies), at)

    def find_by_theme(
        self, themes: np.ndarray, at: int
    ) -> tuple[np.ndarray, np.ndarray]:
        return self._keep_valid(*self._themes.find_many(themes), at)

    def _collect(self, at: int) -> None:
        """나중에 시작할 줄도 넣는다."""
        relations = self._relations
        rows = np.flatnonzero(relations["valid_until"] > at)
        self._companies, self._themes = RowGroups(), RowGroups()
        sides = ("from_company", "to_company")
        self._companies.load([relations[name][rows] for name in sides], rows)
        self._themes.load([relations["to_theme"][rows]], rows)
        self._count, self._added_count = len(rows), 0

    def _keep_valid(
        self, owners: np.ndarray, rows: np.ndarray, at: int
    ) -> tuple[np.ndarray, np.ndarray]:
        is_valid = self._relations.is_valid(rows, at)
        return owners[is_valid], rows[is_valid]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 이보다 적게 쌓였으면 다시 모으지 않는다
_MIN_COUNT = 4_096
