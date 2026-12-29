"""ClickHouse에서 꺼낸 파일을 읽는다. 한 줄이 JSON 하나다. (검증 1)"""

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from knowledge_graph.supply.company_lookup import Company
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.disclosure import Disclosure, DisclosureKind
from knowledge_graph.supply.errors import SupplyError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


# 한 줄에 공시 번호, 탭, 나온 시각(14:33). 시각을 모르는 공시는 줄이 없다.
TIME_FILE_NAME = "disclosure_times.tsv"


@dataclass(frozen=True)
class DisclosureFile:
    """failures는 읽지 못한 줄의 이유다. 나머지 공시는 그대로 쓴다."""

    disclosures: tuple[Disclosure, ...]
    failures: tuple[str, ...]


def read_disclosures(path: Path) -> DisclosureFile:
    """같은 폴더의 TIME_FILE_NAME도 읽는다. 없으면 SupplyError.

    없는데 그냥 돌리면 모든 known_at이 말없이 다음 날 0시로 돌아간다.
    """
    times = _read_times(path.with_name(TIME_FILE_NAME))
    return parse_disclosures(_read_lines(path), times)


def parse_disclosures(
    lines: Iterable[tuple[str, str]], times: Mapping[str, time]
) -> DisclosureFile:
    """lines는 (어디의 몇 번째 줄인지, JSON)이다."""
    disclosures: list[Disclosure] = []
    failures: list[str] = []
    for place, line in lines:
        try:
            disclosures.append(_parse_disclosure(line, place, times))
        except SupplyError as error:
            failures.append(str(error))
    return DisclosureFile(tuple(disclosures), tuple(failures))


def read_companies(path: Path) -> list[Company]:
    """한 줄이라도 틀리면 SupplyError. 빠진 회사는 틀린 연결을 만든다."""
    return parse_companies(_read_lines(path))


def parse_companies(lines: Iterable[tuple[str, str]]) -> list[Company]:
    return [_parse_company(line, place) for place, line in lines]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_READABLE_STATUSES = {"ok", "partial"}


def _read_lines(path: Path) -> Iterator[tuple[str, str]]:
    if not path.exists():
        raise SupplyError(f"expected input file but not found: {path}")
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            if line.strip():
                yield f"{path.name}:{number}", line


def _read_times(path: Path) -> dict[str, time]:
    """한 줄이라도 틀리면 SupplyError."""
    times: dict[str, time] = {}
    for place, line in _read_lines(path):
        try:
            disclosure_id, text = line.rstrip("\n").split("\t")
            times[disclosure_id] = time.fromisoformat(text)
        except ValueError as error:
            raise SupplyError(
                f"{place}: expected an id and a time but got {line!r}"
            ) from error
    return times


def _parse_disclosure(
    line: str, place: str, times: Mapping[str, time]
) -> Disclosure:
    try:
        row = json.loads(line)
        return Disclosure(
            disclosure_id=row["rcept_no"],
            disclosed_on=date.fromisoformat(row["rcept_dt"]),
            report_name=row["report_nm"],
            kind=DisclosureKind(row["kind"]),
            is_readable=row["status"] in _READABLE_STATUSES,
            seller_corp_code=row["corp_code"],
            seller_name=row["corp_name"],
            seller_stock_code=row["stock_code"].strip(),
            counterparty=row["counterparty"],
            subsidiary=row["subsidiary"],
            item=row["item"],
            detail=row["detail"],
            signed_on=_parse_date(row["signed_dt"]),
            contract_end=_parse_date(row["end_dt"]),
            corrected_on=_parse_date(row["origin_dt"]),
            related_on=_parse_related_days(row["related"]),
            disclosed_time=times.get(row["rcept_no"]),
            received_at=_parse_moment(row["received_at"]),
        )
    except (ValueError, KeyError, TypeError) as error:
        raise SupplyError(
            f"{place}: expected a disclosure row but got {error!r}"
        ) from error


def _parse_date(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


def _parse_moment(seconds: int | None) -> datetime | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, KOREA_TIME)


def _parse_related_days(text: str) -> tuple[date, ...]:
    # "2026-06-25 단일판매ㆍ공급계약체결"처럼 날짜와 공시 이름이 이어진다.
    days = re.findall(r"\d{4}-\d{2}-\d{2}", text)
    return tuple(date.fromisoformat(day) for day in days)


def _parse_company(line: str, place: str) -> Company:
    try:
        row = json.loads(line)
        return Company(
            corp_code=row["corp_code"],
            corp_name=row["corp_name"],
            english_name=row["corp_eng_name"],
            stock_code=row["stock_code"].strip(),
        )
    except (ValueError, KeyError, AttributeError) as error:
        raise SupplyError(
            f"{place}: expected a company row but got {error!r}"
        ) from error
