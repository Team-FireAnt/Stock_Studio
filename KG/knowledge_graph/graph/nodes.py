"""점. 회사와 테마.

이름은 답마다 쓰여서 메모리에 둔다. 제목, 링크, 근거 문장은 두지 않는다.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Company:
    number: int
    name: str
    name_en: str | None
    code: str | None
    market: str | None
    country: str


@dataclass(frozen=True)
class Theme:
    number: int
    code: str
    name: str
    source: str


class NodeList[Node: (Company, Theme)]:
    """DB의 번호 대신 몇 번째인지(자리)로 부른다. 자리는 바뀌지 않는다."""

    def __init__(self) -> None:
        self._nodes: list[Node] = []
        self._numbers = np.empty(0, np.int64)
        self._places_by_code: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._nodes)

    def __getitem__(self, place: int) -> Node:
        return self._nodes[place]

    @property
    def nodes(self) -> tuple[Node, ...]:
        return tuple(self._nodes)

    def add(self, nodes: Sequence[Node]) -> None:
        """번호가 이미 있으면 그 자리의 것을 바꾼다(테마 이름 변경)."""
        for node in nodes:
            place = self.find_by_number(node.number)
            if place is None:
                place = len(self._nodes)
                self._nodes.append(node)
                self._numbers = np.append(self._numbers, node.number)
            self._nodes[place] = node
            if node.code is not None:
                self._places_by_code[node.code] = place

    def find_by_code(self, code: str) -> int | None:
        return self._places_by_code.get(code)

    def find_by_number(self, number: int) -> int | None:
        place = int(np.searchsorted(self._numbers, number))
        is_found = (
            place < len(self._numbers) and self._numbers[place] == number
        )
        return place if is_found else None

    def find_places(self, numbers: np.ndarray) -> np.ndarray:
        """없음(-1)은 그대로 둔다. 번호는 커지는 순서로만 들어온다."""
        places = np.searchsorted(self._numbers, numbers)
        return np.where(numbers < 0, -1, places)
