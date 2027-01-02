"""`fetch_times`로 받은 시각을 `원본`의 공시에 넣는다 (검증 1).

`python -m knowledge_graph.load_times 폴더 --check`

쓰는 종류의 공시만 고친다. 여러 번 돌려도 결과가 같다. 이미 지은 그래프는
바뀌지 않아서, 넣은 뒤에 `python -m knowledge_graph.rebuild`를 돌려야 한다.
"""

import argparse
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from pathlib import Path

from psycopg import Connection

from knowledge_graph.errors import GraphError
from knowledge_graph.moments import (
    KST,
    convert_datetime,
    find_day,
    find_day_start,
)
from knowledge_graph.settings import load_environment, read_database_url
from knowledge_graph.sources.source_store import save_filed_times
from knowledge_graph.storage.database import connect_database, update_tables
from knowledge_graph.storage.source_reader import (
    FiledDisclosure,
    read_used_times,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ListedTimes:
    """`days`는 목록을 받은 날, `moments`는 접수번호마다 적힌 시각이다."""

    days: frozenset[date]
    moments: Mapping[str, int]


@dataclass(frozen=True)
class TimeCounts:
    """`missing`은 그날 목록을 받았는데 나온 시각을 모르는 공시다.

    `compared`는 찾은 것 가운데, 나중에 받았는데도 시각을 알던 공시다. 처음
    넣을 때는 KIND의 시각과 견준 것이 된다.
    """

    found: int
    missing: int
    unasked: int
    compared: int
    different: int


def load_times(
    connection: Connection, listed: ListedTimes, is_check: bool
) -> TimeCounts:
    """`is_check`이면 세기만 하고 고치지 않는다."""
    filed = read_used_times(connection)
    if not is_check:
        corrected = [_correct_time(item, listed) for item in filed]
        changed = [
            new
            for old, new in zip(filed, corrected, strict=True)
            if new != old
        ]
        save_filed_times(connection, changed)
    return _count_times(filed, listed)


def read_times_folder(folder: Path) -> ListedTimes:
    """파일의 이름이 그날의 날짜다."""
    paths = sorted(folder.glob("*.tsv"))
    if not paths:
        raise GraphError(f"{folder}: expected fetched days but got none")
    days = {_read_day(path): path for path in paths}
    return ListedTimes(
        days=frozenset(days),
        moments={
            disclosure_id: moment
            for day, path in days.items()
            for disclosure_id, moment in _read_moments(day, path)
        },
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    options = _parse_options()
    load_environment()
    try:
        listed = read_times_folder(options.folder)
        with connect_database(read_database_url()) as connection:
            if not options.check:
                update_tables(connection)
            counts = load_times(connection, listed, options.check)
    except GraphError as error:
        raise SystemExit(f"load_times: {error}") from error
    logging.info("%s", counts)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _correct_time(
    item: FiledDisclosure, listed: ListedTimes
) -> FiledDisclosure:
    """못 찾았으면 날짜만 안다. 실시간으로 받은 때는 우리가 본 것이라 둔다."""
    moment = _find_moment(item, listed)
    if moment is not None:
        return replace(item, published_at=moment, is_time_known=True)
    if item.is_live or item.accepted_on not in listed.days:
        return item
    return replace(
        item,
        published_at=find_day_start(item.accepted_on),
        is_time_known=False,
    )


def _find_moment(item: FiledDisclosure, listed: ListedTimes) -> int | None:
    """공시가 처음 나온 시각.

    DART는 첨부를 나중에 더한 공시를 더한 날의 목록으로 옮긴다. 그래서
    접수일보다 늦은 날에 적힌 것은 나온 시각이 아니다. 18시가 지나 낸 것은
    접수일이 다음 영업일이라 목록의 날짜가 더 빠르다.
    """
    moment = listed.moments.get(item.id)
    if moment is None or find_day(moment) > item.accepted_on:
        return None
    return moment


def _count_times(
    filed: Sequence[FiledDisclosure], listed: ListedTimes
) -> TimeCounts:
    moments = [_find_moment(item, listed) for item in filed]
    compared = [
        (item.published_at, moment)
        for item, moment in zip(filed, moments, strict=True)
        if moment is not None and item.is_time_known and not item.is_live
    ]
    missing_days = [
        item.accepted_on
        for item, moment in zip(filed, moments, strict=True)
        if moment is None
    ]
    missing = sum(day in listed.days for day in missing_days)
    return TimeCounts(
        found=len(filed) - len(missing_days),
        missing=missing,
        unasked=len(missing_days) - missing,
        compared=len(compared),
        different=sum(known != moment for known, moment in compared),
    )


def _read_day(path: Path) -> date:
    try:
        return date.fromisoformat(path.stem)
    except ValueError as error:
        raise GraphError(
            f"{path.name}: expected a day for its name"
        ) from error


def _read_moments(day: date, path: Path) -> list[tuple[str, int]]:
    try:
        rows = [
            line.split("\t")
            for line in path.read_text(encoding="utf-8").splitlines()
        ]
        return [
            (disclosure_id, _create_moment(day, text))
            for disclosure_id, text in rows
        ]
    except ValueError as error:
        raise GraphError(
            f"{path.name}: expected lines of an id and a time but got {error}"
        ) from error


def _create_moment(day: date, text: str) -> int:
    return convert_datetime(
        datetime.combine(day, time.fromisoformat(text), KST)
    )


def _parse_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="받은 파일이 든 폴더")
    parser.add_argument(
        "--check", action="store_true", help="세기만 하고 고치지 않는다"
    )
    return parser.parse_args()


if __name__ == "__main__":
    main()
