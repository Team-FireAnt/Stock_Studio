"""공급계약 공시 뒤 주가가 시장보다 더 올랐는지 센다.

실행: python -m knowledge_graph.price_reaction 데이터폴더 [--stock 종목코드]
--conditions를 붙이면 경계를 찾는 기간의 자료만 읽고 조건마다 나눠 센다.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from knowledge_graph.price_reaction.condition_groups import SEARCH_END
from knowledge_graph.price_reaction.condition_text import (
    create_condition_report,
)
from knowledge_graph.price_reaction.contract_facts import (
    read_contract_facts,
)
from knowledge_graph.price_reaction.disclosure_days import (
    StockDisclosures,
    group_disclosures,
)
from knowledge_graph.price_reaction.disclosure_time import (
    read_disclosure_times,
)
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.price_reaction.event_builder import (
    StockResult,
    create_stock_result,
)
from knowledge_graph.price_reaction.event_file import write_events
from knowledge_graph.price_reaction.price_files import (
    read_indices,
    read_markets,
    read_prices,
)
from knowledge_graph.price_reaction.reaction_text import create_report
from knowledge_graph.supply import alias_file
from knowledge_graph.supply.company_lookup import create_company_index
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.input_files import (
    read_companies,
    read_disclosures,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def main(arguments: list[str] | None = None) -> int:
    options = _parse_arguments(arguments)
    try:
        results, missing = _create_results(
            options.directory, options.stock,
            SEARCH_END if options.conditions else date.max,
        )
    except (PriceError, SupplyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if options.save is not None:
        write_events(
            (event for result in results for event in result.events),
            options.save,
        )
    if results:
        print("\n".join(create_report(results, options.stock or "전체")))
    if results and options.conditions:
        print("\n".join(["", *create_condition_report(results)]))
    print(f"\n가격이나 소속 시장이 없어 빠진 종목: {missing:,}개")
    return 0


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_MARKETS = ("KOSPI", "KOSDAQ")


def _parse_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m knowledge_graph.price_reaction"
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument("--stock", metavar="STOCK_CODE")
    parser.add_argument("--conditions", action="store_true")
    parser.add_argument("--save", type=Path, metavar="FILE")
    return parser.parse_args(arguments)


def _create_results(
    directory: Path, stock_code: str | None, last_day: date
) -> tuple[list[StockResult], int]:
    """센 종목과, 가격이나 소속 시장이 없어 못 센 종목의 수."""
    prices = directory / "prices"
    indices = read_indices(prices / "index_daily.tsv")
    _check_indices(indices)
    # 뒤의 날을 여기서 버리면 그 뒤의 어떤 계산에도 들어가지 않는다.
    indices = {
        market: {day: value for day, value in index.items()
                 if day <= last_day}
        for market, index in indices.items()
    }
    if not indices["KOSPI"]:
        raise PriceError(f"expected index days until {last_day} but got none")
    times = read_disclosure_times(prices / "disclosure_times.tsv")
    stocks = _read_stocks(directory, sorted(indices["KOSPI"]), times, last_day)
    if stock_code is not None:
        stocks = {
            code: stock for code, stock in stocks.items()
            if code == stock_code
        }
    markets = read_markets(prices / "markets.tsv")
    facts = read_contract_facts(prices / "contracts.tsv", times)
    known = {code for code in stocks if code in markets}
    results = [
        create_stock_result(
            raw, markets[raw.stock_code], indices[markets[raw.stock_code]],
            stocks[raw.stock_code], facts,
        )
        for raw in read_prices(prices, known)
    ]
    return results, len(stocks) - len(results)


def _check_indices(indices: dict) -> None:
    for market in _MARKETS:
        if market not in indices:
            raise PriceError(f"expected {market} index but found none")
    if indices["KOSPI"].keys() != indices["KOSDAQ"].keys():
        raise PriceError("expected the same days in both indices")


def _read_stocks(
    directory: Path, trading_days: list, times: dict, last_day: date
) -> dict[str, StockDisclosures]:
    index = create_company_index(
        read_companies(directory / "companies.jsonl"),
        alias_file.read_aliases(alias_file.ALIAS_PATH),
    )
    file = read_disclosures(directory / "disclosures.jsonl")
    disclosures = [
        item for item in file.disclosures if item.disclosed_on <= last_day
    ]
    return group_disclosures(disclosures, index, trading_days, times)


if __name__ == "__main__":
    sys.exit(main())
