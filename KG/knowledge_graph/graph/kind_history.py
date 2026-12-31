"""종류의 이름과, 시각마다의 상태 (검증 12, 17)."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from knowledge_graph.moments import FOREVER
from knowledge_graph.storage.kind_rows import KIND_CONFIRMED


@dataclass(frozen=True)
class KindRow:
    """`지식.event_kinds`나 `지식.relation_kinds`의 한 줄."""

    number: int
    seq: int
    name: str
    status: str
    starts_at: int
    merged_into: int = -1
    gap: float | None = None


class KindHistory:
    def __init__(self) -> None:
        self._rows: list[list[KindRow]] = []
        self._places: dict[int, int] = {}

    def __len__(self) -> int:
        return len(self._rows)

    @property
    def rows(self) -> tuple[KindRow, ...]:
        """자리마다, 쓰기 시작한 순서."""
        return tuple(row for rows in self._rows for row in rows)

    @property
    def names(self) -> tuple[str, ...]:
        """자리 순서. 이름이 바뀌었으면 마지막 이름이다."""
        return tuple(rows[-1].name for rows in self._rows)

    def add(self, rows: Sequence[KindRow]) -> None:
        for row in rows:
            if row.number not in self._places:
                self._places[row.number] = len(self._rows)
                self._rows.append([])
            history = self._rows[self._places[row.number]]
            history.append(row)
            history.sort(key=lambda item: (item.starts_at, item.seq))

    def find_place(self, name: str) -> int | None:
        for place, rows in enumerate(self._rows):
            if any(row.name == name for row in rows):
                return place
        return None

    def find_number(self, name: str) -> int | None:
        """DB에 적는 번호."""
        place = self.find_place(name)
        return None if place is None else self._rows[place][0].number

    def find_places(self, numbers: np.ndarray) -> np.ndarray:
        places = [self._places[int(number)] for number in numbers]
        return np.array(places, np.int8)

    def find_row(self, place: int, at: int) -> KindRow:
        """시작하기 전이면 첫 줄을 준다."""
        rows = self._rows[place]
        known = [row for row in rows if row.starts_at <= at]
        return known[-1] if known else rows[0]

    def find_confirmed_name(self, place: int, at: int) -> str | None:
        """사람이 확인한 종류의 이름. 합쳤으면 남은 쪽의 이름이다."""
        row = self.find_row(place, at)
        if row.merged_into in self._places:
            return self.find_confirmed_name(self._places[row.merged_into], at)
        return row.name if row.status == KIND_CONFIRMED else None

    def find_next_start(self, at: int) -> int:
        """다음에 상태가 바뀌는 시각. 없으면 아주 먼 때."""
        starts = [row.starts_at for rows in self._rows for row in rows]
        return min((start for start in starts if start > at), default=FOREVER)
