"""거래가 멈춘 기간. 화면에서만 그 회사를 뺀다(명세 7.2)."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class TradingGap:
    number: int
    seq: int
    known_at: int
    company: int
    stopped_at: int
    resumed_at: int


class TradingGaps:
    def __init__(self) -> None:
        self._rows: dict[int, list[TradingGap]] = {}

    @property
    def rows(self) -> tuple[TradingGap, ...]:
        """더한 순서."""
        found = [row for rows in self._rows.values() for row in rows]
        return tuple(sorted(found, key=lambda row: row.seq))

    def add(self, rows: Iterable[TradingGap]) -> None:
        for row in rows:
            self._rows.setdefault(row.number, []).append(row)

    def find_stopped(self, at: int) -> frozenset[int]:
        """그 시각에 거래가 멈춘 것으로 알려진 회사의 자리."""
        gaps = [self._find_known(rows, at) for rows in self._rows.values()]
        return frozenset(
            gap.company
            for gap in gaps
            if gap is not None and gap.stopped_at <= at < gap.resumed_at
        )

    def find_open(self, company: int, at: int) -> TradingGap | None:
        """그 회사가 지금 멈춰 있으면 그 기간."""
        for rows in self._rows.values():
            gap = self._find_known(rows, at)
            if gap is None or gap.company != company:
                continue
            if gap.stopped_at <= at < gap.resumed_at:
                return gap
        return None

    def find_history(self, companies: Collection[int]) -> list[TradingGap]:
        """그 회사들의 줄 전부."""
        return [
            row
            for history in self._rows.values()
            for row in history
            if row.company in companies
        ]

    def _find_known(
        self, rows: list[TradingGap], at: int
    ) -> TradingGap | None:
        known = [row for row in rows if row.known_at <= at]
        return known[-1] if known else None
