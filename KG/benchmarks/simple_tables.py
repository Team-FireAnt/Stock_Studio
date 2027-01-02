"""미리 만들어 둔 것 없이, 물을 때마다 표를 훑는 그래프 (검증 20).

지금 서버의 표와 견줄 상대다. 답하는 코드는 서버의 것을 그대로 쓰고 밑의 표만
바꾼다. 둘 다 numpy로 훑으므로 차이는 미리 만들어 둔 것에서만 나온다.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np

from knowledge_graph.graph.column_table import ColumnTable
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.line_table import LineTable
from knowledge_graph.graph.live_rows import LiveRows
from knowledge_graph.graph.versioned_table import VersionedTable

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ScanTable(VersionedTable):
    """줄이 답인 기간은 미리 셈해 두지만 색인이 없다."""

    def __init__(
        self,
        columns: Mapping[str, str],
        key: Sequence[str],
        groups: Mapping[str, Sequence[str]],
    ) -> None:
        super().__init__(columns, key, groups)
        self._groups = {}

    def find_all_rows(self, group: str, key: int) -> np.ndarray:
        if key < 0:
            return np.empty(0, np.int64)
        first, *others = self._group_columns[group]
        is_found = self[first] == key
        for name in others:
            is_found |= self[name] == key
        return np.flatnonzero(is_found)

    def find_many_all_rows(
        self, group: str, keys: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """열쇠가 많아도 칸마다 한 번만 훑는다. 열쇠는 한 번씩만 준다."""
        order = np.argsort(keys)
        ordered = np.asarray(keys, np.int64)[order]
        if (ordered[1:] == ordered[:-1]).any():
            raise ValueError(f"{group}: expected unique keys but got {keys}")
        wanted = ordered[ordered >= 0]
        owners, rows = [], []
        for name in self._group_columns[group]:
            found = np.flatnonzero(_is_in(self[name], wanted))
            places = np.searchsorted(ordered, self[name][found])
            owners.append(order[places])
            rows.append(found)
        all_owners, all_rows = np.concatenate(owners), np.concatenate(rows)
        by_owner = np.lexsort((all_rows, all_owners))
        return all_owners[by_owner], all_rows[by_owner]

    def _find_versions(self, row: Mapping[str, Any]) -> np.ndarray:
        is_same = self[self._key[0]] == row[self._key[0]]
        for name in self._key[1:]:
            is_same &= self[name] == row[name]
        return np.flatnonzero(is_same)


class SimpleTable(ScanTable):
    """DB에서 읽은 칸만 둔다. 줄이 답인 기간도 물을 때마다 셈한다."""

    def __init__(
        self,
        columns: Mapping[str, str],
        key: Sequence[str],
        groups: Mapping[str, Sequence[str]],
    ) -> None:
        super().__init__(columns, key, groups)
        self.table = ColumnTable({**_RAW_COLUMNS, **columns})

    def __getitem__(self, name: str) -> Any:
        """답인 기간의 칸은 `[줄 번호들]`로 물은 줄만 셈한다."""
        if name == "valid_from":
            return _LazyColumn(self._find_valid_from)
        if name == "valid_until":
            return _LazyColumn(self._find_valid_until)
        return self.table[name]

    def load(self, columns: Mapping[str, np.ndarray]) -> None:
        self.table.load(columns)

    def add(self, row: Mapping[str, Any]) -> int:
        return self.table.append(row)

    def _find_valid_from(self, rows: np.ndarray) -> np.ndarray:
        return np.maximum(self["known_at"][rows], self["starts_at"][rows])

    def _find_valid_until(self, rows: np.ndarray) -> np.ndarray:
        """같은 것의 줄을 한 번에 모아, 서버의 규칙으로 기간을 셈한다."""
        first = self[self._key[0]]
        versions = np.flatnonzero(_is_in(first, np.unique(first[rows])))
        own = VersionedTable({}, self._key, {})
        own.load(
            {name: self[name][versions] for name in (*_RAW_COLUMNS, *self._key)}
        )
        return own["valid_until"][np.searchsorted(versions, rows)]


class ScanGraph(Graph):
    table_type = ScanTable


class SimpleGraph(Graph):
    table_type = SimpleTable


class ScanRows(LiveRows):
    """살아 있는 줄을 따로 모으지 않고 관계의 표에 그때그때 묻는다."""

    def __init__(self, relations: VersionedTable, at: int) -> None:
        self._relations = relations

    @property
    def byte_count(self) -> int:
        return 0

    def add(self, rows: Iterable[int], at: int) -> None:
        """표에 이미 들어 있어서 할 일이 없다."""

    def find_by_company(
        self, companies: np.ndarray, at: int
    ) -> tuple[np.ndarray, np.ndarray]:
        return self._relations.find_many_rows("company", companies, at)

    def find_by_theme(
        self, themes: np.ndarray, at: int
    ) -> tuple[np.ndarray, np.ndarray]:
        return self._relations.find_many_rows("theme", themes, at)


class ScanLines(LineTable):
    live_rows_type = ScanRows


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_RAW_COLUMNS = {
    "seq": "i4",
    "known_at": "i8",
    "starts_at": "i8",
    "ends_at": "i8",
    "is_active": "?",
}


class _LazyColumn:
    """`[줄 번호들]`로 물은 줄의 값만 그때 셈한다."""

    def __init__(
        self, calculate: Callable[[np.ndarray], np.ndarray]
    ) -> None:
        self._calculate = calculate

    def __getitem__(self, rows: np.ndarray) -> np.ndarray:
        return self._calculate(rows)


def _is_in(column: np.ndarray, keys: np.ndarray) -> np.ndarray:
    """하나만 찾을 때는 그냥 견주는 것이 몇 배 빠르다."""
    if len(keys) == 1:
        return column == keys[0]
    return np.isin(column, keys)
