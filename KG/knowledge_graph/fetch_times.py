"""DART의 공시 목록에서 나온 시각을 받아 날마다 파일 하나로 둔다.

`python -m knowledge_graph.fetch_times 폴더 --first 2026-01-01`

늦은 날부터 거꾸로 받는다. 멈췄다 다시 켜면 없는 날만 받는다. DB에 넣는
것은 `load_times`다.
"""

import argparse
import logging
from datetime import date, timedelta
from pathlib import Path

from knowledge_graph.clock import now
from knowledge_graph.errors import CollectorError
from knowledge_graph.moments import find_day
from knowledge_graph.sources.dart_times import (
    PageReader,
    create_page_reader,
    read_listed_times,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def fetch_times(
    read_page: PageReader, folder: Path, first: date, last: date
) -> int:
    """새로 받은 날의 수. 다 받은 날만 파일로 남는다."""
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for day in _find_weekdays(first, last):
        path = folder / f"{day}.tsv"
        if path.exists():
            continue
        times = read_listed_times(read_page, day)
        lines = [f"{key}\t{time:%H:%M}\n" for key, time in times.items()]
        unfinished = path.with_suffix(".new")
        unfinished.write_text("".join(lines), encoding="utf-8")
        unfinished.replace(path)
        logging.info("%s %d", day, len(times))
        count += 1
    return count


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    options = _parse_options()
    try:
        count = fetch_times(
            create_page_reader(), options.folder, options.first, options.last
        )
    except CollectorError as error:
        raise SystemExit(f"fetch_times: {error}") from error
    logging.info("%d days added", count)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_weekdays(first: date, last: date) -> list[date]:
    """늦은 날부터. 주말에는 접수된 공시가 없다."""
    days = [last - timedelta(days=i) for i in range((last - first).days + 1)]
    return [day for day in days if day.weekday() < 5]


def _parse_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="받은 파일을 둘 폴더")
    parser.add_argument("--first", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--last",
        type=date.fromisoformat,
        # 오늘은 아직 공시가 더 나온다
        default=find_day(now()) - timedelta(days=1),
    )
    return parser.parse_args()


if __name__ == "__main__":
    main()
