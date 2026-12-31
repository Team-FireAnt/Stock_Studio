"""빠진 자리에 들어갈 체결을 KRX와 NXT의 조회 결과에서 찾아 순서를 맞춘다(지금-규칙 4번 "순서 맞추기").

통합 시세의 누적 값은 KRX의 누적 값과 NXT의 누적 값을 더한 것이다. 그래서 빠진 자리의 앞 체결과 뒤 체결이
"KRX는 여기까지, NXT는 여기까지" 온 때인지 찾으면, 두 자리 사이에 있는 것이 빠진 체결이다.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import groupby
from operator import attrgetter
from typing import NamedTuple

from market_data.ls import Execution
from market_data.tick import Tick

Totals = tuple[int, int, int, int]  # sell_n, buy_n, sell_vol, buy_vol
ZERO: Totals = (0, 0, 0, 0)


class Filled(NamedTuple):
    tick: Tick
    estimated: bool  # 같은 초에 두 거래소의 체결이 있어 순서를 추정했다


class Place(NamedTuple):
    """어느 순간 두 거래소의 누적 거래량. 더하면 통합 시세의 누적 거래량이다."""

    krx: int
    nxt: int


class Tape:
    """한 거래소에서 받아 둔 체결. 누적 거래량이 번호다."""

    def __init__(self) -> None:
        self.rows: dict[int, Execution] = {}
        self._edges: set[int] = set()  # 체결과 체결 사이의 누적 거래량. 받은 것의 앞과 뒤도 들어간다

    def add(self, rows: Iterable[Execution]) -> None:
        for row in rows:
            self.rows[row.cum_volume] = row
            self._edges.update((row.before, row.cum_volume))

    def has_edge(self, cum_volume: int) -> bool:
        """그 누적 거래량에서 멈춘 순간이 있었는지. 0은 그 거래소의 첫 체결 전이라 늘 있다. 장 전에는 KRX가 0이다."""
        return cum_volume == 0 or cum_volume in self._edges

    def like(self, tick: Tick) -> list[Execution]:
        return [row for row in self.rows.values() if row.ts == tick.ts and row.price == tick.price and row.volume == tick.volume]

    def between(self, after: int, until: int) -> list[Execution] | None:
        """(after, until]의 체결. 빈 곳이 있으면 None."""
        rows = sorted((row for cum, row in self.rows.items() if after < cum <= until), key=attrgetter("cum_volume"))
        return rows if sum(row.volume for row in rows) == until - after else None

    def totals_at(self, cum_volume: int) -> Totals | None:
        if cum_volume == 0:
            return ZERO
        row = self.rows.get(cum_volume)
        return _totals(row) if row else None


def match(before: Tick | None, after: Tick, krx: Tape, nxt: Tape) -> list[Filled] | None:
    """before와 after 사이의 체결. before가 None이면 그날 처음부터다. 정확히 맞지 않으면 None."""
    starts = _places(before, krx, nxt) if before else [Place(0, 0)]
    for start in starts:
        for end in _places(after, krx, nxt):
            if end.krx < start.krx or end.nxt < start.nxt:
                continue
            found = krx.between(start.krx, end.krx), nxt.between(start.nxt, end.nxt)
            if found[0] is not None and found[1] is not None:
                return _build(before, after, start, *found, krx, nxt)
    return None


def _places(tick: Tick, krx: Tape, nxt: Tape) -> list[Place]:
    """그 체결이 온 순간일 수 있는 자리들. 보통 하나다."""
    own, other = (nxt, krx) if tick.venue == "NXT" else (krx, nxt)
    found = []
    for row in own.like(tick):
        rest = tick.cum_volume - row.cum_volume
        if not other.has_edge(rest):
            continue
        others = other.totals_at(rest)
        if others is not None and _add(_totals(row), others) != _known_totals(tick):
            continue  # 거래량은 우연히 맞아도 건수나 매수·매도 수량이 다르면 다른 자리다
        found.append(Place(rest, row.cum_volume) if own is nxt else Place(row.cum_volume, rest))
    return found


def _build(before: Tick | None, after: Tick, start: Place, krx_rows: list[Execution], nxt_rows: list[Execution], krx: Tape, nxt: Tape) -> list[Filled]:
    known = _known_totals(before) if before else ZERO
    krx_totals, nxt_totals = krx.totals_at(start.krx), nxt.totals_at(start.nxt)
    if krx_totals is None:  # 앞의 체결을 받지 않은 거래소는 통합 값에서 다른 쪽을 빼서 안다
        krx_totals = _subtract(known, nxt_totals or ZERO)
    if nxt_totals is None:
        nxt_totals = _subtract(known, krx_totals)

    own = nxt_rows if after.venue == "NXT" else krx_rows
    own.pop()  # after 자신은 이미 받았다
    steps = [("KRX", row, step) for row, step in _steps(krx_rows, krx_totals)] + [("NXT", row, step) for row, step in _steps(nxt_rows, nxt_totals)]
    ordered = _in_order(steps)

    cum_volume, totals = before.cum_volume if before else 0, known
    first = before.recv_ts if before else None
    filled = []
    for i, ((venue, row, step), estimated) in enumerate(ordered, start=1):
        cum_volume, totals = cum_volume + row.volume, _add(totals, step)
        received = row.ts * 1_000_000 if first is None else first + (after.recv_ts - first) * i // (len(ordered) + 1)
        side = "sell" if step[:2] == (1, 0) else "buy" if step[:2] == (0, 1) else "unknown"
        filled.append(Filled(Tick(after.symbol, row.ts, received, venue, row.price, row.volume, side, cum_volume, *totals, None, row.change, after.key_id), estimated))
    return filled


def _steps(rows: list[Execution], totals: Totals) -> list[tuple[Execution, Totals]]:
    """체결마다 누적 건수와 수량이 얼마나 늘었는지."""
    found = []
    for row in rows:
        found.append((row, _subtract(_totals(row), totals)))
        totals = _totals(row)
    return found


def _in_order(steps: list[tuple[str, Execution, Totals]]) -> list[tuple[tuple[str, Execution, Totals], bool]]:
    """초 순서로 놓는다. 같은 초에 두 거래소가 있으면 누가 먼저인지 몰라 고르게 섞는다. 한 거래소 안의 순서는 바꾸지 않는다."""
    found = []
    for _, group in groupby(sorted(steps, key=lambda step: step[1].ts), key=lambda step: step[1].ts):
        same_second = list(group)
        krx = [step for step in same_second if step[0] == "KRX"]
        nxt = [step for step in same_second if step[0] == "NXT"]
        spots = [((i + 0.5) / len(side), order, step) for order, side in enumerate((krx, nxt)) for i, step in enumerate(side)]
        found += [(step, bool(krx and nxt)) for _, _, step in sorted(spots, key=lambda spot: spot[:2])]
    return found


def _totals(row: Execution) -> Totals:
    return row.sell_n, row.buy_n, row.sell_vol, row.buy_vol


def _known_totals(tick: Tick) -> Totals:
    return tick.sell_n or 0, tick.buy_n or 0, tick.sell_vol or 0, tick.buy_vol or 0


def _add(a: Totals, b: Totals) -> Totals:
    return a[0] + b[0], a[1] + b[1], a[2] + b[2], a[3] + b[3]


def _subtract(a: Totals, b: Totals) -> Totals:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2], a[3] - b[3]
