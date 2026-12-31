"""자료가 있는 기간. "모름"과 "없음"을 가른다 (검증 4, 9, 25)."""

from collections.abc import Sequence
from dataclasses import dataclass

from knowledge_graph.moments import FOREVER
from knowledge_graph.storage.graph_rows import SITES

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

NEWS = "뉴스"
DISCLOSURE = "공시"
OWNERSHIP_DATA = "지분"
THEME_DATA = "테마"
PRICE = "주가"


@dataclass(frozen=True)
class CoverageRow:
    """회사와 테마가 둘 다 -1이면 그 자료 전체의 기간이다."""

    number: int
    seq: int
    known_at: int
    company: int
    theme: int
    data: str
    source: str
    starts_at: int
    ends_at: int
    is_complete: bool


class CoverageTable:
    """기간마다 마지막 줄만 쓴다.

    수집이 끊긴 것은 조금 늦게 안다. 그 사이로 물으면 "없음"이 아니라
    "모름"이라고 답해야 해서, 언제 알았는지는 따지지 않는다. 그때 전략이
    알던 것이 필요하면 `history`로 새 표를 만든다.
    """

    def __init__(self) -> None:
        self.history: tuple[CoverageRow, ...] = ()
        self._rows: dict[tuple[str, int], dict[int, CoverageRow]] = {}

    @property
    def targets(self) -> tuple[tuple[str, int], ...]:
        """기간이 적혀 있는 자료와 회사. 자료 전체면 회사가 -1이다."""
        return tuple(self._rows)

    def add(self, rows: Sequence[CoverageRow]) -> None:
        self.history += tuple(rows)
        for row in rows:
            key = row.data, row.company
            self._rows.setdefault(key, {})[row.number] = row

    def find_rows(self, data: str, company: int = -1) -> list[CoverageRow]:
        """자료 전체의 기간. 회사를 주면 그 회사의 기간이다."""
        return list(self._rows.get((data, company), {}).values())

    def find_periods(
        self, data: str, at: int, company: int = -1
    ) -> list[CoverageRow]:
        """그때 그 자료를 맡은 곳의 기간 전부.

        받는 곳이 여럿이면 `at`까지 시작한 곳 가운데 `SITES`에서 앞선 곳만
        본다. 모두 받던 곳이 끊긴 것을 일부만 받는 곳으로 가리지 않는다.
        그곳에 회사의 기간이 따로 적혀 있으면 전체의 기간보다 맞다.
        """
        general = self.find_rows(data)
        own = self.find_rows(data, company) if company >= 0 else []
        started = {
            row.source for row in (*own, *general) if row.starts_at <= at
        }
        source = min(started, key=_find_order, default=None)
        own = [row for row in own if row.source == source]
        return own or [row for row in general if row.source == source]

    def is_known(self, data: str, at: int, company: int = -1) -> bool:
        return self.find_open_row(data, at, company) is not None

    def find_open_row(
        self, data: str, at: int, company: int = -1
    ) -> CoverageRow | None:
        for row in self.find_periods(data, at, company):
            if row.starts_at <= at < row.ends_at:
                return row
        return None

    def measure_share(
        self, data: str, first: int, last: int, company: int = -1
    ) -> float:
        """`first`부터 `last`까지 가운데 자료를 받고 있던 때의 비율."""
        return measure_share(
            self.find_periods(data, last, company), first, last
        )

    def find_boundaries(self, data: str, company: int = -1) -> list[int]:
        """알고 모르고가 바뀔 수 있는 시각."""
        own = self.find_rows(data, company) if company >= 0 else []
        return find_boundaries([*self.find_rows(data), *own])


def measure_share(
    rows: Sequence[CoverageRow], first: int, last: int
) -> float:
    """기간이 겹쳐도 한 번만 센다."""
    covered, end = 0, first
    for row in sorted(rows, key=lambda row: row.starts_at):
        start, stop = max(row.starts_at, end), min(row.ends_at, last)
        if stop > start:
            covered, end = covered + stop - start, stop
    return covered / (last - first) if last > first else 0.0


def find_boundaries(rows: Sequence[CoverageRow]) -> list[int]:
    moments = {row.starts_at for row in rows} | {row.ends_at for row in rows}
    return sorted(moments - {FOREVER})


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_order(source: str) -> int:
    return SITES.index(source) if source in SITES else len(SITES)
