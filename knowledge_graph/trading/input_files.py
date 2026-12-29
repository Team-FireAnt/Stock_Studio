"""ClickHouse에서 꺼낸 정지 기록과 틱이 있던 날을 읽는다. (검증 24)"""

import json
from collections import defaultdict
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import TypeVar

from knowledge_graph.trading.errors import TradingError
from knowledge_graph.trading.trading_gap import ClosedCompany, HaltEvent

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

CLOSED_COMPANY_PATH = Path(__file__).with_name("closed_companies.tsv")


def read_halts(path: Path) -> list[HaltEvent]:
    """정지된 회사가 하나도 없으면 TradingError. 잘못 받은 것으로 본다."""
    halts = _read_rows(path, _parse_halt)
    if not any(event.is_start for event in halts):
        raise TradingError(f"{path.name}: expected halted stocks but got none")
    return halts


def read_tick_days(path: Path) -> dict[str, list[date]]:
    """비어 있으면 TradingError. 다시 열린 회사까지 모두 숨기게 된다."""
    days: dict[str, list[date]] = defaultdict(list)
    for stock_code, day in _read_rows(path, _parse_tick_day):
        days[stock_code].append(day)
    if not days:
        raise TradingError(f"{path.name}: expected tick days but got none")
    return dict(days)


def read_closed_companies(path: Path) -> list[ClosedCompany]:
    """한 줄에 "종목코드<탭>날짜<탭>이유". #으로 시작하면 건너뛴다."""
    return [
        _parse_closed_company(line, place)
        for place, line in _read_lines(path) if not line.startswith("#")
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_Row = TypeVar("_Row")
_IS_START = {"on": True, "off": False}


def _read_rows(path: Path, parse: Callable[[dict], _Row]) -> list[_Row]:
    rows: list[_Row] = []
    for place, line in _read_lines(path):
        try:
            rows.append(parse(json.loads(line)))
        except (ValueError, KeyError, TypeError) as error:
            raise TradingError(
                f"{place}: expected a JSON row but got {error!r}"
            ) from error
    return rows


def _read_lines(path: Path) -> Iterator[tuple[str, str]]:
    if not path.exists():
        raise TradingError(f"expected input file but not found: {path}")
    with path.open(encoding="utf-8-sig") as file:
        for number, line in enumerate(file, start=1):
            if line.strip():
                yield f"{path.name}:{number}", line.rstrip("\n")


def _parse_halt(row: dict) -> HaltEvent:
    halted_on = row["halted_on"]
    return HaltEvent(
        stock_code=row["symbol"],
        is_start=_IS_START[row["state"]],
        noticed_on=date.fromisoformat(row["noticed_on"]),
        halted_on=date.fromisoformat(halted_on) if halted_on else None,
    )


def _parse_tick_day(row: dict) -> tuple[str, date]:
    return row["symbol"], date.fromisoformat(row["day"])


def _parse_closed_company(line: str, place: str) -> ClosedCompany:
    try:
        stock_code, closed_on, reason = line.split("\t")
        return ClosedCompany(stock_code, date.fromisoformat(closed_on), reason)
    except ValueError as error:
        raise TradingError(
            f"{place}: expected 'code<TAB>date<TAB>reason' but got {line!r}"
        ) from error
