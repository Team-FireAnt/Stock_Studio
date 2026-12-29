"""공시를 종목마다 셀 날과 빼야 할 날로 나눈다. (검증 17)"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, time
from enum import Enum

from knowledge_graph.price_reaction.disclosure_time import (
    find_move_position,
)
from knowledge_graph.supply.company_lookup import CompanyIndex
from knowledge_graph.supply.counterparty import find_buyers
from knowledge_graph.supply.disclosure import Disclosure, DisclosureKind

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class Role(Enum):
    SUPPLIER = "공급사"
    CUSTOMER = "고객사"


@dataclass(frozen=True)
class StockDisclosures:
    """한 종목의 공시. 하루는 움직임의 자리로 적는다.

    자리 i는 i번째 거래일 종가에서 다음 거래일 종가까지다.
    new_contracts는 역할마다 자리 → 새 계약 공시 번호다. 같은 하루에 여러
    건이면 한 자리에 모인다. other_positions는 정정, 해지, 읽지 못한 공시와
    시각을 모르는 공시가 들어갈 수 있는 자리다. untimed는 시각을 몰라 세지
    못한 새 계약의 수다.
    """

    new_contracts: dict[Role, dict[int, list[str]]] = field(
        default_factory=lambda: {role: {} for role in Role}
    )
    other_positions: set[int] = field(default_factory=set)
    untimed: Counter[Role] = field(default_factory=Counter)

    @property
    def blocked_positions(self) -> set[int]:
        """공시가 없던 날로 볼 수 없는 자리."""
        positions = set(self.other_positions)
        for contracts in self.new_contracts.values():
            positions |= contracts.keys()
        return positions


def group_disclosures(
    disclosures: Iterable[Disclosure],
    index: CompanyIndex,
    trading_days: Sequence[date],
    times: Mapping[str, time],
) -> dict[str, StockDisclosures]:
    """종목코드 → 그 종목이 공급사나 고객사로 나온 공시."""
    stocks: dict[str, StockDisclosures] = {}
    for disclosure in disclosures:
        positions = _find_positions(disclosure, trading_days, times)
        if not positions:
            continue
        for stock_code, role in _find_stocks(disclosure, index):
            stock = stocks.setdefault(stock_code, StockDisclosures())
            is_new = _is_new_contract(disclosure)
            if is_new and disclosure.disclosure_id in times:
                (position,) = positions
                stock.new_contracts[role].setdefault(position, []).append(
                    disclosure.disclosure_id
                )
                continue
            stock.other_positions.update(positions)
            stock.untimed[role] += is_new
    return stocks


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_positions(
    disclosure: Disclosure,
    trading_days: Sequence[date],
    times: Mapping[str, time],
) -> set[int]:
    """시각을 모르면 그날 들어갈 수 있는 자리를 모두 준다."""
    known = times.get(disclosure.disclosure_id)
    candidates = (time.min, time.max) if known is None else (known,)
    found = {
        find_move_position(trading_days, disclosure.disclosed_on, item)
        for item in candidates
    }
    return found - {None}


def _find_stocks(
    disclosure: Disclosure, index: CompanyIndex
) -> list[tuple[str, Role]]:
    seller = disclosure.seller_stock_code
    buyers = [
        buyer.company.stock_code
        for buyer in find_buyers(index, disclosure.counterparty).buyers
    ]
    found = [(code, Role.CUSTOMER) for code in buyers if code != seller]
    return [(seller, Role.SUPPLIER), *found] if seller else found


def _is_new_contract(disclosure: Disclosure) -> bool:
    return (
        disclosure.kind is DisclosureKind.SIGNED
        and disclosure.is_readable
        and not disclosure.is_correction
    )
