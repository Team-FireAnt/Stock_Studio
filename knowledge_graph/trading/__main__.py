"""거래가 끊긴 회사를 찾아 PostgreSQL에 저장한다.

실행: python -m knowledge_graph.trading 정지파일 틱파일
"""

import argparse
import os
import sys
from collections import Counter
from pathlib import Path

from knowledge_graph.trading.errors import TradingError
from knowledge_graph.trading.input_files import (
    CLOSED_COMPANY_PATH,
    read_closed_companies,
    read_halts,
    read_tick_days,
)
from knowledge_graph.trading.trading_gap import TradingGap, find_gaps

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    try:
        gaps = find_gaps(
            read_halts(options.halts),
            read_closed_companies(CLOSED_COMPANY_PATH),
            read_tick_days(options.tick_days),
        )
        if not options.dry_run:
            _save_gaps(gaps)
    except TradingError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(_create_summary(gaps))
    print("저장하지 않음" if options.dry_run else "PostgreSQL에 저장함")
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DATABASE_VARIABLE = "GRAPH_DATABASE_URL"


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m knowledge_graph.trading")
    parser.add_argument("halts", type=Path)
    parser.add_argument("tick_days", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(arguments)


def _save_gaps(gaps: list[TradingGap]) -> None:
    # 저장하지 않고 볼 때는 psycopg가 없어도 되게 여기서 가져온다.
    import psycopg

    from knowledge_graph.trading.gap_store import replace_gaps

    url = os.environ.get(_DATABASE_VARIABLE)
    if not url:
        raise TradingError(f"expected {_DATABASE_VARIABLE} but it is not set")
    try:
        with psycopg.connect(url) as connection:
            replace_gaps(connection, gaps)
    except psycopg.Error as error:
        raise TradingError(f"postgres: {error}") from error


def _create_summary(gaps: list[TradingGap]) -> str:
    still_closed = Counter(
        gap.reason for gap in gaps if gap.reopened_on is None
    )
    counts = ", ".join(
        f"{reason} {count}곳" for reason, count in still_closed.most_common()
    )
    reopened = len(gaps) - still_closed.total()
    return f"지금 끊긴 회사: {counts} / 다시 열린 기록: {reopened}건"


if __name__ == "__main__":
    sys.exit(main())
