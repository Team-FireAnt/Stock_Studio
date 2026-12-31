"""백테스트에 넣을 봉을 읽어 VM의 TSV로 적는다.

- 첫날 앞에 지표를 준비할 봉을 넣는다. 수는 코드 검사가 알려 준 `warmup_bars`다(FE-VM-13).
- 1년치 20종목이면 200만 줄이 넘는다. 며칠씩 나눠 읽고 적어 메모리를 적게 쓴다.
- 봉은 `market_data.bar_files`로만 읽는다. 긴 봉은 차트와 같은 함수로 묶어야 체결이 차트의 봉과 맞는다.
- 액면분할처럼 주식 수가 바뀐 날이 기간에 들어 있으면 돌리지 않는다. 그대로 돌리면 없던 손실로 손절한다(Alchemy 명세 11.3).
  그런 날은 가격을 견주어 찾지 않고, 저장할 때 적어 둔 목록만 본다(틱큐 명세 2번).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from app.vm_rows import NO_BARS, Bars, RowMaker, columns_for
from market_data import bar_files, intervals
from shared import clock, market_calendar

_CODE_DAYS_AT_ONCE = 100  # 한 번에 읽는 종목 수 × 거래일


class CannotRun(Exception):
    """돌릴 수 없는 까닭. 화면에 보여 주는 문장이다."""


@dataclass(frozen=True)
class Plan:
    codes: list[str]
    first_day: date
    last_day: date
    minutes: int
    columns: list[str]
    warmup_bars: int
    from_day_start: bool
    leader: str | None
    share_changes: Mapping[str, Sequence[date]]  # 주식 수가 바뀐 날. 바뀐 적이 없는 종목은 없다


@dataclass
class Written:
    """적은 봉에 대해 결과를 만들 때 필요한 것."""

    rows: int = 0
    last_close: dict[str, int] = field(default_factory=dict)  # 기간의 마지막 종가. 봉이 하나도 없던 종목은 빠진다
    is_warmup_short: bool = False


def make_plan(request: Mapping[str, Any], checked: Mapping[str, Any]) -> Plan:
    columns, unknown = columns_for(checked)
    if unknown:
        raise CannotRun(f"코드가 쓰는 값 가운데 우리 시세에 없는 것({', '.join(unknown)})이 있어서 돌릴 수 없어요.")
    share_changes = bar_files.share_changes()
    if share_changes is None:
        raise CannotRun("액면분할한 종목의 목록이 아직 준비되지 않아 돌릴 수 없으니 잠시 뒤에 다시 돌려 주세요.")
    return Plan(
        codes=request["codes"],
        first_day=date.fromisoformat(request["from"]),
        last_day=date.fromisoformat(request["to"]),
        minutes=int(checked["interval"].removesuffix("m")),
        columns=columns,
        warmup_bars=checked["warmup_bars"],
        from_day_start=checked["warmup_from_day_start"],
        leader=checked["leader"]["code"] if checked["leader"] else None,
        share_changes=share_changes,
    )


def find_days(plan: Plan) -> tuple[list[date], list[date]]:
    """돌릴 거래일과, 1분봉 저장이 끝나지 않아 빼는 거래일."""
    ready = set(bar_files.ready_days(plan.first_day, plan.last_day))
    trading = market_calendar.trading_days(plan.first_day, plan.last_day)
    days = [day for day in trading if day in ready]
    if not days:
        raise CannotRun("고른 기간의 1분봉이 아직 저장되지 않아 돌릴 수 없으니 다른 기간을 골라 주세요.")
    return days, [day for day in trading if day not in ready]


def first_time(plan: Plan, first_day: date) -> int:
    """지표용 봉까지 쳐서 맨 앞 봉의 시각. 관계는 이때부터 있어야 한다."""
    warmups = (_read_warmup(plan, code, first_day) for code in plan.codes)
    return min([clock.day_start(first_day), *(int(bars["t"][0]) for bars in warmups if len(bars))])


def write_bars(
    path: Path,
    plan: Plan,
    days: Sequence[date],
    *,
    relations: Iterable[Mapping[str, Any]] = (),
    names: Mapping[str, str] | None = None,
    report: Callable[[float], None] = lambda done: None,
) -> Written:
    """TSV를 적는다. `names`는 까닭을 적을 때 쓸 종목 이름이고, `report`에는 얼마나 적었는지(0~1)를 준다."""
    maker = RowMaker(plan.codes, plan.minutes, plan.columns)
    maker.set_relations(relations)
    leader = plan.leader if maker.needs_leader_bars else None
    _refuse_share_changes(plan, leader, days, names or {})
    written = Written()
    with path.open("w", encoding="utf-8") as file:

        def write(bars: dict[str, Bars], leader_bars: Bars) -> None:
            maker.add_leader(leader_bars)
            file.writelines(f"{line}\n" for line in maker.lines(bars))

        file.write(f"{maker.header}\n")
        warmup = {code: _read_warmup(plan, code, days[0]) for code in plan.codes}
        written.is_warmup_short = any(len(bars) < plan.warmup_bars for bars in warmup.values())
        write(warmup, _read_warmup(plan, leader, days[0]) if leader else NO_BARS)
        done = 0
        for some_days in _split_days(plan, days):
            bars = {code: _read_days(plan, code, some_days) for code in plan.codes}
            write(bars, _read_days(plan, leader, some_days) if leader else NO_BARS)
            for code, rows in bars.items():
                if len(rows):
                    written.last_close[code] = int(rows["close"][-1])
                    written.rows += len(rows)
            done += len(some_days)
            report(done / len(days))
    if not written.rows:
        raise CannotRun("고른 종목이 이 기간에 거래된 적이 없어 돌릴 수 없으니 종목이나 기간을 바꿔 주세요.")
    return written


# --- 읽기 ---


def _group(plan: Plan, minutes: np.ndarray) -> Bars:
    return intervals.group_minutes(intervals.from_minutes(minutes), plan.minutes)


def _read_warmup(plan: Plan, code: str, first_day: date) -> Bars:
    """첫날 바로 앞의 봉. 모자라면 있는 만큼만 넣는다."""
    if not plan.warmup_bars:
        return NO_BARS
    # 맨 앞의 긴 봉은 1분봉이 덜 들었을 수 있어 하나 더 읽고 버린다
    minutes = bar_files.read_bars_before(code, first_day, (plan.warmup_bars + 1) * plan.minutes)
    bars = _group(plan, minutes)[-plan.warmup_bars :]
    if plan.from_day_start and len(bars):
        day = clock.to_kst(int(bars["t"][0]) - 1).date()
        bars = _group(plan, bar_files.read_minute_bars(code, day, first_day - timedelta(days=1)))
    changed = max((day for day in plan.share_changes.get(code, ()) if day < first_day), default=None)
    if changed:  # 주식 수가 바뀌기 전의 가격이 섞이면 지표가 틀린다. 모자란 만큼은 짧게 준비한다
        bars = bars[bars["t"] > clock.day_start(changed)]
    return bars


def _read_days(plan: Plan, code: str, days: Sequence[date]) -> Bars:
    minutes = bar_files.read_minute_bars(code, days[0], days[-1])
    if len(days) < (days[-1] - days[0]).days + 1:  # 사이에 뺀 날이 있을 수 있다
        starts = np.array([clock.day_start(day) for day in days])
        minutes = minutes[np.isin(intervals.day_start(minutes["time"]), starts)]
    return _group(plan, minutes)


def _split_days(plan: Plan, days: Sequence[date]) -> Iterator[Sequence[date]]:
    size = max(1, _CODE_DAYS_AT_ONCE // len(plan.codes))
    for start in range(0, len(days), size):
        yield days[start : start + size]


def _refuse_share_changes(plan: Plan, leader: str | None, days: Sequence[date], names: Mapping[str, str]) -> None:
    """바뀐 날도 뺀다. 그날의 봉에 적힌 전날 종가는 바뀌기 전의 가격이라 등락률이 틀린다."""
    codes = dict.fromkeys([*plan.codes, *([leader] if leader else [])])
    found = sorted((day, names.get(code, code)) for code in codes for day in plan.share_changes.get(code, ()) if days[0] <= day <= days[-1])
    if found:
        told = ", ".join(f"{day.month}월 {day.day}일에 {name}" for day, name in found)
        raise CannotRun(f"{told}의 주식 수가 바뀌어 앞뒤 가격을 견줄 수 없으니, 그날의 앞이나 뒤로 기간을 나눠 돌려 주세요.")
