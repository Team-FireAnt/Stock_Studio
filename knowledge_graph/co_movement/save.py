"""달마다의 선과 성적을 PostgreSQL에 저장한다.

실행: python -m knowledge_graph.co_movement.save 데이터폴더 --from 2025-01-01
이미 저장한 달은 건너뛴다. 매달 첫 거래일의 장이 끝난 뒤에 돌린다.
"""

import argparse
import os
import sys
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path

import psycopg

from knowledge_graph.co_movement.link_check import check_links
from knowledge_graph.co_movement.link_score import find_month_starts
from knowledge_graph.co_movement.link_store import (
    append_months,
    append_result,
    prepare_tables,
    read_unchecked_months,
    read_unknown_shares,
)
from knowledge_graph.co_movement.parameter_history import PARAMETER_HISTORY
from knowledge_graph.co_movement.price_history import (
    read_moves,
    read_trading_days,
)
from knowledge_graph.co_movement.saved_month import (
    SavedMonth,
    check_months,
    create_saved_months,
)
from knowledge_graph.co_movement.stock_moves import StockMoves
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation_store import read_relations

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    try:
        report = _save_links(options.directory, options.first_day)
    except (PriceError, SupplyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"error: postgres: {error}", file=sys.stderr)
        return 1
    print(report)
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DATABASE_VARIABLE = "GRAPH_DATABASE_URL"


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m knowledge_graph.co_movement.save"
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--from", dest="first_day", type=date.fromisoformat, required=True
    )
    return parser.parse_args(arguments)


def _save_links(directory: Path, first_day: date) -> str:
    url = os.environ.get(_DATABASE_VARIABLE)
    if not url:
        raise PriceError(f"expected {_DATABASE_VARIABLE} but it is not set")
    now = datetime.now(KOREA_TIME)
    prices = directory / "prices"
    window = max(item.parameters.window for item in PARAMETER_HISTORY)
    trading_days = read_trading_days(prices, first_day, now.date(), window)
    moves = read_moves(prices, trading_days)
    months = create_saved_months(
        read_relations(directory / "relations.jsonl"),
        moves, trading_days, first_day, PARAMETER_HISTORY, now,
    )
    # 연결을 닫을 때 한꺼번에 저장된다. 중간에 실패하면 아무것도 남지 않는다.
    with psycopg.connect(url) as connection:
        prepare_tables(connection, PARAMETER_HISTORY)
        added = _append_new_months(connection, months)
        checked = _append_results(connection, moves, trading_days)
    links = sum(len(month.links) for month in added)
    return f"새 달 {len(added)}개, 선 {links:,}줄, 성적 {checked}개를 저장함"


def _append_new_months(
    connection: psycopg.Connection, months: list[SavedMonth]
) -> list[SavedMonth]:
    shares = read_unknown_shares(connection)
    added = [month for month in months if month.started_on not in shares]
    check_months(added, shares.values())
    if added:
        append_months(connection, added)
    return added


def _append_results(
    connection: psycopg.Connection,
    moves: Mapping[str, StockMoves],
    trading_days: list[date],
) -> int:
    """끝난 달만 매긴다. 다시 그은 선이 아니라 저장된 선으로 센다."""
    starts = find_month_starts(trading_days)
    finished = {
        trading_days[start]: range(start, end)
        for start, end in zip(starts, starts[1:])
    }
    unchecked = read_unchecked_months(connection)
    for started_on in unchecked.keys() & finished.keys():
        links, threshold = unchecked[started_on]
        result = check_links(links, moves, finished[started_on], threshold)
        append_result(connection, started_on, result)
    return len(unchecked.keys() & finished.keys())


if __name__ == "__main__":
    sys.exit(main())
