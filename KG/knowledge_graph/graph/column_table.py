"""칸마다 빽빽한 배열 하나로 두는 표.

파이썬 객체로 두면 줄마다 수백 바이트를 쓴다. 관계가 지금의 100배가 되어도
100MB 안에 들어가게 숫자 배열로만 둔다(명세 11.4).
"""

from collections.abc import Mapping
from typing import Any

import numpy as np

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ColumnTable:
    """줄은 끝에 더하기만 한다."""

    def __init__(self, types: Mapping[str, str]) -> None:
        self._columns = {
            name: np.empty(0, dtype) for name, dtype in types.items()
        }
        self._count = 0

    def __len__(self) -> int:
        return self._count

    def __getitem__(self, name: str) -> np.ndarray:
        """쓰는 부분만 보여 준다. 줄이 늘면 다시 불러야 한다."""
        return self._columns[name][: self._count]

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._columns)

    @property
    def byte_count(self) -> int:
        return sum(column.nbytes for column in self._columns.values())

    def is_same(self, other: "ColumnTable") -> bool:
        """줄의 순서까지 같은가. 모르는 값(NaN)끼리는 같다."""
        return self.names == other.names and all(
            np.array_equal(self[name], other[name], equal_nan=True)
            for name in self.names
        )

    def load(self, columns: Mapping[str, np.ndarray]) -> None:
        """처음 한 번 통째로 채운다. 있던 줄은 버린다.

        빈자리를 조금 둔다. 그래야 다음에 올 줄 하나 때문에 표를 통째로
        베끼지 않는다.
        """
        count = len(next(iter(columns.values())))
        for name, column in self._columns.items():
            self._columns[name] = np.empty(_find_room(count), column.dtype)
            self._columns[name][:count] = columns[name]
        self._count = count

    def append(self, row: Mapping[str, Any]) -> int:
        """새 줄의 번호를 돌려준다."""
        self._reserve(self._count + 1)
        for name, column in self._columns.items():
            column[self._count] = row[name]
        self._count += 1
        return self._count - 1

    def extend(self, columns: Mapping[str, np.ndarray]) -> None:
        """여러 줄을 한꺼번에 더한다."""
        first = self._count
        count = len(next(iter(columns.values())))
        self._reserve(first + count)
        for name, column in self._columns.items():
            column[first : first + count] = columns[name]
        self._count += count

    def _reserve(self, count: int) -> None:
        capacity = len(next(iter(self._columns.values())))
        if count <= capacity:
            return
        for name, column in self._columns.items():
            room = np.empty(_find_room(count) - capacity, column.dtype)
            self._columns[name] = np.concatenate((column, room))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 자리가 모자랄 때 두 배로 늘리면 메모리의 절반이 비므로 조금씩 늘린다
_MIN_EXTRA_ROWS = 256
_GROW_PART = 32


def _find_room(count: int) -> int:
    """`count`줄과 빈자리를 더한 수. 줄이 없으면 빈자리도 두지 않는다."""
    return count + max(_MIN_EXTRA_ROWS, count // _GROW_PART) if count else 0
