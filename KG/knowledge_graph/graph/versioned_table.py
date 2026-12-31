"""같은 것의 줄이 여러 번 쌓이는 표 (검증 1, 2).

정정, 해지, 떼기는 새 줄로 온다. 줄마다 "그 줄이 답인 기간"을 미리 셈해 두면
어느 시각으로 물어도 견주기만 하면 된다.
"""

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from knowledge_graph.graph.column_table import ColumnTable
from knowledge_graph.graph.row_groups import RowGroups

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class VersionedTable:
    """`valid_from`부터 `valid_until` 전까지가 그 줄이 답인 기간이다.

    넣는 줄에는 seq, known_at, starts_at, ends_at, is_active가 있어야 한다.
    is_active가 거짓인 줄(떼기, 끝남)은 답인 기간이 없다.
    key가 모두 같은 줄이 같은 것의 줄이다. 묶음(groups)의 첫 번째는 같은 것을
    찾을 때도 쓰므로, 그 묶음의 첫 칸이 같은 줄들 안에 같은 것이 다 있어야
    한다.
    """

    def __init__(
        self,
        columns: Mapping[str, str],
        key: Sequence[str],
        groups: Mapping[str, Sequence[str]],
    ) -> None:
        self._key = tuple(key)
        self._group_columns = {
            name: tuple(names) for name, names in groups.items()
        }
        self._groups = {name: RowGroups() for name in groups}
        self.table = ColumnTable({**_TIME_COLUMNS, **columns})

    def __len__(self) -> int:
        return len(self.table)

    def __getitem__(self, name: str) -> np.ndarray:
        return self.table[name]

    @property
    def byte_count(self) -> int:
        groups = sum(group.byte_count for group in self._groups.values())
        return self.table.byte_count + groups

    def is_same(self, other: "VersionedTable") -> bool:
        return self.table.is_same(other.table) and all(
            group.is_same(other._groups[name])
            for name, group in self._groups.items()
        )

    def load(self, columns: Mapping[str, np.ndarray]) -> None:
        """처음 한 번 통째로 채운다. 줄은 seq 순서여야 한다."""
        valid_from = np.maximum(columns["known_at"], columns["starts_at"])
        next_known = _find_next_known(columns, self._key)
        valid_until = np.where(
            columns["is_active"],
            np.minimum(columns["ends_at"], next_known),
            valid_from,
        )
        self.table.load(
            {**columns, "valid_from": valid_from, "valid_until": valid_until}
        )
        for name, group in self._groups.items():
            names = self._group_columns[name]
            group.load([self.table[column] for column in names])

    def add(self, row: Mapping[str, Any]) -> int:
        """새 줄을 더하고, 같은 것의 앞 줄이 답인 기간을 거기서 끝낸다."""
        versions = self._find_versions(row)
        later_known = self._cut_earlier_versions(versions, row)
        valid_from = max(row["known_at"], row["starts_at"])
        valid_until = (
            min(row["ends_at"], later_known)
            if row["is_active"]
            else valid_from
        )
        number = self.table.append(
            {**row, "valid_from": valid_from, "valid_until": valid_until}
        )
        for name, group in self._groups.items():
            for column in self._group_columns[name]:
                group.add(int(row[column]), number)
        return number

    def find_all_rows(self, group: str, key: int) -> np.ndarray:
        """시각을 가리지 않은 줄 전부."""
        return self._groups[group].find(key)

    def find_rows(self, group: str, key: int, at: int) -> np.ndarray:
        """그 시각의 답인 줄만."""
        return self.keep_valid(self.find_all_rows(group, key), at)

    def find_many_rows(
        self, group: str, keys: np.ndarray, at: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """열쇠 여럿을 한 번에. 하나씩 찾아 이어 붙인 것과 같다.

        첫 배열은 줄마다 몇 번째 열쇠의 것인지, 둘째 배열은 줄 번호다.
        """
        owners, rows = self.find_many_all_rows(group, keys)
        is_valid = self.is_valid(rows, at)
        return owners[is_valid], rows[is_valid]

    def find_many_all_rows(
        self, group: str, keys: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """`find_many_rows`와 같지만 시각을 가리지 않는다."""
        return self._groups[group].find_many(keys)

    def keep_valid(self, rows: np.ndarray, at: int) -> np.ndarray:
        return rows[self.is_valid(rows, at)]

    def is_valid(self, rows: np.ndarray, at: int) -> np.ndarray:
        """줄마다 그 시각의 답인지."""
        is_known = self["valid_from"][rows] <= at
        return is_known & (at < self["valid_until"][rows])

    def _find_versions(self, row: Mapping[str, Any]) -> np.ndarray:
        name, columns = next(iter(self._group_columns.items()))
        rows = self._groups[name].find(int(row[columns[0]]))
        for column in self._key:
            rows = rows[self[column][rows] == row[column]]
        return rows

    def _cut_earlier_versions(
        self, versions: np.ndarray, row: Mapping[str, Any]
    ) -> int:
        """새 줄보다 나중에 안 줄이 이미 있으면 그 시각을 돌려준다.

        나중에 계산한 옛날 달처럼 순서가 거꾸로 들어올 수 있다.
        """
        known_at = self["known_at"][versions]
        is_earlier = known_at <= row["known_at"]
        earlier = versions[is_earlier]
        until = self["valid_until"]
        until[earlier] = np.minimum(until[earlier], row["known_at"])
        later = known_at[~is_earlier]
        return int(later.min()) if len(later) else _FOREVER


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_FOREVER = np.iinfo(np.int64).max
_TIME_COLUMNS = {
    "seq": "i4",
    "known_at": "i8",
    "valid_from": "i8",
    "valid_until": "i8",
}


def _find_next_known(
    columns: Mapping[str, np.ndarray], key: Sequence[str]
) -> np.ndarray:
    """줄마다, 같은 것의 다음 줄을 안 시각. 없으면 아주 먼 때."""
    count = len(columns["seq"])
    next_known = np.full(count, _FOREVER, np.int64)
    if count < 2:
        return next_known
    sort_columns = [columns[name] for name in reversed(key)]
    order = np.lexsort((columns["seq"], columns["known_at"], *sort_columns))
    is_same = np.ones(count - 1, bool)
    for name in key:
        column = columns[name][order]
        is_same &= column[1:] == column[:-1]
    known_at = columns["known_at"][order]
    next_known[order[:-1][is_same]] = known_at[1:][is_same]
    return next_known
