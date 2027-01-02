"""수집기가 ClickHouse에 모아 둔 것을 꺼낸 폴더를 읽는다 (검증 1, 6).

`deploy/export_collected.sh`가 만든 파일 네 개다. 지금은 공급계약 공시와 회사
목록만 들어 있다. 수집기의 표는 `원본`과 칸이 달라서 여기서 맞춘다.
"""

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from knowledge_graph.errors import GraphError
from knowledge_graph.moments import KST, convert_datetime
from knowledge_graph.source_rows import Disclosure, ListedCompany

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

COLLECTED_SOURCE = "dart"


@dataclass(frozen=True)
class CollectedData:
    """`unlisted_names`는 비상장사의 이름이다. `taken_at`에 꺼냈다."""

    companies: tuple[ListedCompany, ...]
    unlisted_names: tuple[str, ...]
    disclosures: tuple[Disclosure, ...]
    taken_at: int


def read_collected_folder(folder: Path) -> CollectedData:
    """파일이 하나라도 없으면 GraphError다. 모자란 채로 넣지 않는다."""
    rows = list(_read_rows(folder / "companies.jsonl"))
    times = _read_times(folder / "disclosure_times.tsv")
    return CollectedData(
        companies=tuple(
            _create_company(row) for row in rows if row["stock_code"]
        ),
        unlisted_names=tuple(_find_unlisted_names(rows)),
        disclosures=tuple(
            _create_disclosure(row, times.get(row["rcept_no"]))
            for row in _read_rows(folder / "contracts.jsonl")
            if row["stock_code"]
        ),
        taken_at=int(_read_text(folder / "taken_at.txt")),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LINK = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="
# 코넥스와 상장이 끝난 회사는 시장을 비워 둔다
_MARKETS = {"Y": "KOSPI", "K": "KOSDAQ"}
_CORRECTED_DAY_ITEM = "정정관련 공시서류제출일"


def _read_rows(path: Path) -> Iterator[dict[str, Any]]:
    for number, line in enumerate(_read_text(path).split("\n"), start=1):
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError as error:
            raise GraphError(
                f"{path.name}:{number}: expected a JSON line but got {error}"
            ) from error


def _read_text(path: Path) -> str:
    if not path.exists():
        raise GraphError(f"{path}: expected a collected file but not found")
    return path.read_text(encoding="utf-8").strip("\n")


def _read_times(path: Path) -> dict[str, time]:
    """접수번호마다 나온 시각. 분까지만 안다."""
    times = {}
    for number, line in enumerate(_read_text(path).split("\n"), start=1):
        disclosure_id, _, text = line.partition("\t")
        try:
            times[disclosure_id] = time.fromisoformat(text)
        except ValueError as error:
            raise GraphError(
                f"{path.name}:{number}: expected an id and a time "
                f"but got {line!r}"
            ) from error
    return times


def _create_company(row: Mapping[str, Any]) -> ListedCompany:
    return ListedCompany(
        code=row["stock_code"],
        name=row["corp_name"],
        name_en=row["corp_eng_name"] or None,
        market=_MARKETS.get(row["corp_cls"]),
    )


def _find_unlisted_names(rows: list[dict[str, Any]]) -> list[str]:
    names = {
        name
        for row in rows
        if not row["stock_code"]
        for name in (row["corp_name"], row["corp_eng_name"])
    }
    return sorted(names - {""})


def _create_disclosure(
    row: Mapping[str, Any], written_time: time | None
) -> Disclosure:
    """시각은 거래소에 적힌 것, 나오자마자 받은 때, 날짜만의 차례로 쓴다."""
    is_live = bool(row["live"])
    day = date.fromisoformat(row["rcept_dt"])
    moment = datetime.combine(day, written_time or time(), KST)
    published_at = convert_datetime(moment)
    if written_time is None and is_live:
        published_at = int(row["listed_at"])
    return Disclosure(
        id=row["rcept_no"],
        source=COLLECTED_SOURCE,
        company_code=row["stock_code"],
        title=row["report_nm"],
        published_at=published_at,
        received_at=int(row["received_at"]),
        fields=_create_fields(row),
        link=_LINK + row["rcept_no"],
        is_live=is_live,
        is_time_known=written_time is not None or is_live,
    )


def _create_fields(
    row: Mapping[str, Any],
) -> tuple[tuple[str, str], ...] | None:
    """수집기는 고치는 날짜를 표가 아니라 따로 둔 칸에 준다."""
    table = json.loads(row["fields"] or "[]")
    if not table:
        return None
    fields = tuple((name, value) for name, value in table)
    if row["origin_dt"] is None:
        return fields
    return ((_CORRECTED_DAY_ITEM, row["origin_dt"]), *fields)
