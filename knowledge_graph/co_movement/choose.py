"""해마다 그 전해까지의 자료만으로 고른 기간을 보여 준다. 저장하지 않는다.

실행: python -m knowledge_graph.co_movement.choose 데이터폴더 --last-year 2025
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from knowledge_graph.co_movement.price_history import (
    read_moves,
    read_trading_days,
)
from knowledge_graph.co_movement.window_choice import (
    CANDIDATES,
    choose_window,
    create_pair_months,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation_store import read_relations

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    try:
        lines = _create_lines(options.directory, options.last_year)
    except (PriceError, SupplyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 가격을 2015년 6월 15일부터 쓴다. 가장 긴 후보 250일을 채우고 한 해를 모두
# 볼 수 있는 첫 해다.
_FIRST_YEAR = 2017


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m knowledge_graph.co_movement.choose"
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument("--last-year", type=int, required=True)
    return parser.parse_args(arguments)


def _create_lines(directory: Path, last_year: int) -> list[str]:
    prices = directory / "prices"
    # last_year의 값은 그 전해까지로 고른다. 그 뒤의 자료는 읽지도 않는다.
    trading_days = read_trading_days(
        prices, date(_FIRST_YEAR, 1, 1), date(last_year - 1, 12, 31),
        max(CANDIDATES),
    )
    months = create_pair_months(
        read_relations(directory / "relations.jsonl"),
        read_moves(prices, trading_days), trading_days, _FIRST_YEAR,
    )
    lines = []
    for year in range(_FIRST_YEAR + 1, last_year + 1):
        window, gaps = choose_window(months, year)
        details = ", ".join(
            f"{candidate}일 {gap:.2%}"
            for candidate, gap in zip(CANDIDATES, gaps)
        )
        lines.append(f"{year}년에 쓸 기간: {window}일 ({details})")
    return lines


if __name__ == "__main__":
    sys.exit(main())
