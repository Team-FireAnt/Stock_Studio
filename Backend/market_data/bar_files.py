"""종목별 1분봉 파일. 백테스트는 ClickHouse를 읽지 않고 이 파일만 읽는다(명세 2번, 8번).

- 자리: `{var}/bars/{종목}/{연-월}.bar`. 한 달을 한 파일에 두면 하루를 고칠 때 그 달만 다시 쓴다.
- 파일은 옆에 새로 쓰고 이름을 바꾼다. 읽는 중에 고쳐도 반쯤 쓴 파일을 읽지 않는다.
- 끝난 날은 `days.json`에 적는다. 그날의 모든 종목을 다 쓴 뒤에만 적으므로, 적힌 날은 빠진 종목이 없다.
- 액면분할처럼 주식 수가 바뀐 날은 `share_changes.json`에 적는다. 봉의 가격은 고치지 않은 것이라 그날의 앞과 뒤를 견줄 수 없다.

읽는 함수는 다른 폴더(Backend/app)가 쓴다. 모양을 바꾸려면 docs/interfaces.md 7장을 함께 고친다.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from shared import clock, settings

MINUTE_BAR = np.dtype([("time", "i8"), ("bar_close_time", "i8"), ("open", "i8"), ("high", "i8"),
                       ("low", "i8"), ("close", "i8"), ("volume", "i8"), ("traded_value", "i8"),
                       ("prev_close", "i8"), ("session", "i1")])  # fmt: skip
"""시각은 Unix 초. prev_close를 모르면 -1. session은 0 pre, 1 regular, 2 after."""

SESSIONS = ("pre", "regular", "after")

FOLDER = settings.VAR / "bars"


def read_minute_bars(code: str, first_day: date, last_day: date) -> np.ndarray:
    """first_day부터 last_day까지(둘 다 포함)의 봉을 오래된 것부터. 없으면 빈 배열이다."""
    months = [_read_month(FOLDER, code, month) for month in _months(first_day, last_day)]
    bars = _unpack(np.concatenate(months)) if months else np.zeros(0, MINUTE_BAR)
    first, last = np.searchsorted(bars["time"], [clock.day_start(first_day), clock.day_start(last_day + timedelta(days=1))])
    return bars[first:last]


def read_bars_before(code: str, day: date, count: int) -> np.ndarray:
    """day 0시 앞의 마지막 count개. 지표의 앞쪽 값을 준비할 때 쓴다. 모자라면 있는 만큼 준다."""
    found: list[np.ndarray] = []
    total = 0
    names = sorted((path.stem for path in (FOLDER / code).glob("*.bar")), reverse=True) if count > 0 else []
    for name in names:
        if name > f"{day:%Y-%m}":
            continue
        month = _read_month(FOLDER, code, name)
        month = month[: np.searchsorted(month["time"], clock.day_start(day))]
        found.append(month)
        total += len(month)
        if total >= count:
            break
    return _unpack(np.concatenate(found[::-1])[-count:]) if found else np.zeros(0, MINUTE_BAR)


def ready_days(first_day: date, last_day: date, folder: Path | None = None) -> list[date]:
    """1분봉 저장이 끝나 백테스트에 쓸 수 있는 날. 여기 없는 거래일은 빼고 돌린 뒤 뺀 날을 알려 준다."""
    return [day for day in sorted(_read_days(folder or FOLDER)) if first_day <= day <= last_day]


def share_changes(folder: Path | None = None) -> dict[str, list[date]] | None:
    """주식 수가 바뀐 종목과, 새 주식 수로 거래된 첫날들. 바뀐 적이 없는 종목은 없다. 목록을 아직 복사하지 않았으면 None이다."""
    try:
        written = json.loads(((folder or FOLDER) / "share_changes.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return {code: [date.fromisoformat(day) for day in days] for code, days in written.items()}


# --- 쓰는 쪽. 1분봉 저장 프로그램과 시험 자료 넣기만 쓴다 ---


def write_share_changes(changes: Mapping[str, Sequence[date]], folder: Path | None = None) -> None:
    body = {code: [day.isoformat() for day in sorted(days)] for code, days in sorted(changes.items())}
    _replace((folder or FOLDER) / "share_changes.json", json.dumps(body).encode())


def write_day(day: date, bars: dict[str, np.ndarray], folder: Path | None = None, saved: int | None = None) -> None:
    """그날의 모든 종목을 쓰고 끝난 날로 적는다. 다시 쓰면 그날만 바뀐다. saved는 원본(candles_minute)을 저장한 때다."""
    write_bars(bars, day, day, folder)
    mark_days([day], folder, saved)


def copied_at(folder: Path | None = None) -> dict[date, int]:
    """복사한 날과 그때 원본이 저장된 때. 원본이 그 뒤에 바뀌었으면 다시 복사한다."""
    return _read_days(folder or FOLDER)


def write_bars(bars: dict[str, np.ndarray], first_day: date, last_day: date, folder: Path | None = None) -> None:
    """first_day부터 last_day까지를 bars로 갈아 끼운다. 그 밖의 날은 그대로 둔다."""
    folder = folder or FOLDER
    begin, end = clock.day_start(first_day), clock.day_start(last_day + timedelta(days=1))
    for code, rows in bars.items():
        packed = _pack(rows)
        for month in _months(first_day, last_day):
            old = _read_month(folder, code, month)
            start, stop = _month_range(month)
            new = packed[(packed["time"] >= start) & (packed["time"] < stop)]
            kept = old[(old["time"] < begin) | (old["time"] >= end)]
            merged = np.concatenate([kept, new])
            merged = merged[np.argsort(merged["time"], kind="stable")]
            if len(merged) or len(old):
                _replace(folder / code / f"{month}.bar", merged.tobytes())


def mark_days(days: Iterable[date], folder: Path | None = None, saved: int | None = None) -> None:
    folder = folder or FOLDER
    moment = int(clock.now()) if saved is None else saved
    _write_days(folder, _read_days(folder) | dict.fromkeys(days, moment))


def forget_days(days: Iterable[date], folder: Path | None = None) -> None:
    """그날의 봉과 끝난 표시를 지운다. 시험 자료를 다시 시작할 때만 쓴다."""
    folder = folder or FOLDER
    gone = set(days)
    _write_days(folder, {day: saved for day, saved in _read_days(folder).items() if day not in gone})
    for day in sorted(gone):
        for place in folder.glob("*/"):
            if (place / f"{day:%Y-%m}.bar").exists():
                write_bars({place.name: np.zeros(0, MINUTE_BAR)}, day, day, folder)


# --- 도우미 ---

# 디스크에는 작게 적는다. 2,657종목 1년이면 줄이 3억이 넘는다
_STORED = np.dtype([("time", "<u4"), ("open", "<u4"), ("high", "<u4"), ("low", "<u4"), ("close", "<u4"),
                    ("volume", "<u8"), ("traded_value", "<u8"), ("prev_close", "<i4"), ("session", "i1")])  # fmt: skip


def _pack(bars: np.ndarray) -> np.ndarray:
    packed = np.zeros(len(bars), _STORED)
    for name in _STORED.names or ():
        packed[name] = bars[name]
    return packed


def _unpack(packed: np.ndarray) -> np.ndarray:
    bars = np.zeros(len(packed), MINUTE_BAR)
    for name in _STORED.names or ():
        bars[name] = packed[name]
    bars["bar_close_time"] = bars["time"] + 60
    return bars


def _read_month(folder: Path, code: str, month: str) -> np.ndarray:
    try:
        return np.fromfile(folder / code / f"{month}.bar", _STORED)
    except FileNotFoundError:
        return np.zeros(0, _STORED)


def _months(first_day: date, last_day: date) -> list[str]:
    months = []
    year, month = first_day.year, first_day.month
    while (year, month) <= (last_day.year, last_day.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _month_range(month: str) -> tuple[int, int]:
    first = date.fromisoformat(f"{month}-01")
    following = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return clock.day_start(first), clock.day_start(following)


def _read_days(folder: Path) -> dict[date, int]:
    try:
        written = json.loads((folder / "days.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    pairs = written.items() if isinstance(written, dict) else ((day, 0) for day in written)
    return {date.fromisoformat(day): saved for day, saved in pairs}


def _write_days(folder: Path, days: dict[date, int]) -> None:
    _replace(folder / "days.json", json.dumps({day.isoformat(): days[day] for day in sorted(days)}).encode())


def _replace(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.{os.getpid()}.new")
    fresh.write_bytes(body)
    os.replace(fresh, path)
