"""어떤 회사나 사건의 줄이 몇 번째에 있는지.

처음에 올린 줄은 배열 하나에 이어 붙이고, 나중에 온 줄만 따로 모은다.
"""

from collections.abc import Sequence

import numpy as np


class RowGroups:
    """열쇠마다 줄 번호를 모은다. 0보다 작은 열쇠는 없음이다."""

    def __init__(self) -> None:
        self._keys = np.empty(0, np.int64)
        self._starts = np.zeros(1, np.int32)
        self._rows = np.empty(0, np.int32)
        self._added: dict[int, list[int]] = {}

    @property
    def byte_count(self) -> int:
        return self._keys.nbytes + self._starts.nbytes + self._rows.nbytes

    def is_same(self, other: "RowGroups") -> bool:
        """처음에 올렸는지 나중에 더했는지는 따지지 않는다."""
        return np.array_equal(self._list_pairs(), other._list_pairs())

    def load(
        self,
        key_columns: Sequence[np.ndarray],
        numbers: np.ndarray | None = None,
    ) -> None:
        """줄 하나가 여러 열쇠에 들어갈 수 있다(관계의 양쪽 회사).

        표의 일부만 모을 때는 그 줄의 번호를 `numbers`로 준다.
        """
        if numbers is None:
            numbers = np.arange(len(key_columns[0]))
        keys = np.concatenate(key_columns)
        rows = np.tile(numbers.astype(np.int32), len(key_columns))
        is_known = keys >= 0
        keys, rows = keys[is_known], rows[is_known]
        order = np.lexsort((rows, keys))
        found, starts = np.unique(keys[order], return_index=True)
        # 찾는 숫자와 자료형이 다르면 찾을 때마다 배열을 통째로 베낀다
        self._keys = found.astype(np.int64)
        self._starts = np.append(starts, len(rows)).astype(np.int32)
        self._rows = rows[order]
        self._added = {}

    def add(self, key: int, row: int) -> None:
        if key >= 0:
            self._added.setdefault(key, []).append(row)

    def find(self, key: int) -> np.ndarray:
        """들어온 순서대로."""
        loaded = self._find_loaded(key)
        added = self._added.get(key)
        if added is None:
            return loaded
        return np.concatenate((loaded, np.array(added, np.int32)))

    def find_many(self, keys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """열쇠를 하나씩 찾아 이어 붙인 것과 같다.

        첫 배열은 줄마다 몇 번째 열쇠의 것인지, 둘째 배열은 줄 번호다.
        """
        starts, counts = self._find_bounds(keys)
        owners = np.repeat(np.arange(len(keys)), counts)
        firsts = np.cumsum(counts) - counts
        places = np.arange(len(owners)) + (starts - firsts)[owners]
        rows = self._rows[places]
        added = [
            (owner, row)
            for owner, key in enumerate(keys.tolist() if self._added else ())
            for row in self._added.get(key, ())
        ]
        if not added:
            return owners, rows
        added_owners, added_rows = np.array(added, np.int64).T
        owners = np.concatenate((owners, added_owners))
        order = np.argsort(owners, kind="stable")
        return owners[order], np.concatenate((rows, added_rows))[order]

    def _list_pairs(self) -> np.ndarray:
        """(열쇠, 줄 번호)를 늘 같은 순서로."""
        keys = np.repeat(self._keys, np.diff(self._starts))
        parts = [np.column_stack((keys, self._rows))]
        for key, rows in self._added.items():
            parts.append(np.column_stack((np.full(len(rows), key), rows)))
        pairs = np.concatenate(parts)
        return pairs[np.lexsort((pairs[:, 1], pairs[:, 0]))]

    def _find_loaded(self, key: int) -> np.ndarray:
        place = int(self._keys.searchsorted(key))
        if place == len(self._keys) or self._keys[place] != key:
            return self._rows[:0]
        return self._rows[self._starts[place] : self._starts[place + 1]]

    def _find_bounds(self, keys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """열쇠마다 처음에 올린 줄이 어디서 시작해 몇 줄인지."""
        places = self._keys.searchsorted(keys)
        is_found = places < len(self._keys)
        is_found[is_found] = self._keys[places[is_found]] == keys[is_found]
        places = np.where(is_found, places, 0)
        starts = self._starts[places].astype(np.int64)
        ends = self._starts[np.minimum(places + 1, len(self._keys))]
        return starts, np.where(is_found, ends - starts, 0)
