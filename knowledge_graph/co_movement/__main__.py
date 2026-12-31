"""공급 관계가 있는 회사들이 실제로 함께 움직였는지 잰다.

실행: python -m knowledge_graph.co_movement 데이터폴더 --from 2025-01-01
          --to 2026-06-30 [--window 120] [--threshold 0.3]
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from knowledge_graph.co_movement.link_score import LinkParameters
from knowledge_graph.co_movement.link_text import create_report
from knowledge_graph.co_movement.monthly_links import (
    MonthLinks,
    create_monthly_links,
)
from knowledge_graph.co_movement.parameter_history import PARAMETER_HISTORY
from knowledge_graph.co_movement.price_history import (
    read_moves,
    read_trading_days,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation_store import read_relations

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    parameters = LinkParameters(options.window, options.threshold)
    try:
        months = _create_months(
            options.directory, options.first_day, options.last_day, parameters
        )
    except (PriceError, SupplyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("\n".join(create_report(months, parameters)))
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LATEST = PARAMETER_HISTORY[-1].parameters


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m knowledge_graph.co_movement"
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--from", dest="first_day", type=date.fromisoformat, required=True
    )
    parser.add_argument(
        "--to", dest="last_day", type=date.fromisoformat, required=True
    )
    parser.add_argument("--window", type=int, default=_LATEST.window)
    parser.add_argument("--threshold", type=float, default=_LATEST.threshold)
    return parser.parse_args(arguments)


def _create_months(
    directory: Path,
    first_day: date,
    last_day: date,
    parameters: LinkParameters,
) -> list[MonthLinks]:
    prices = directory / "prices"
    trading_days = read_trading_days(
        prices, first_day, last_day, parameters.window
    )
    relations = read_relations(directory / "relations.jsonl")
    moves = read_moves(prices, trading_days)
    return create_monthly_links(
        relations, moves, trading_days, first_day, parameters
    )


if __name__ == "__main__":
    sys.exit(main())
