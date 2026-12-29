"""공시마다 계약 크기, 기간, 나온 시각을 읽는다. (검증 48)"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

from knowledge_graph.price_reaction.errors import PriceError

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ContractFacts:
    """공시에 없는 값은 None이다.

    sales_ratio는 계약 금액이 공급사 매출의 몇 %인지다.
    """

    sales_ratio: float | None = None
    period_days: int | None = None
    disclosed_time: time | None = None


def read_contract_facts(
    path: Path, times: Mapping[str, time]
) -> dict[str, ContractFacts]:
    """공시 번호 → 값."""
    if not path.exists():
        raise PriceError(f"expected contract file but not found: {path.name}")
    facts: dict[str, ContractFacts] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        cells = line.split("\t")
        if len(cells) != 4:
            raise PriceError(
                f"{path.name}:{number}: expected 4 cells but got {len(cells)}"
            )
        disclosure_id, ratio, start, end = cells
        facts[disclosure_id] = ContractFacts(
            float(ratio) if ratio and float(ratio) > 0 else None,
            _count_days(start, end),
            times.get(disclosure_id),
        )
    return facts


def combine_facts(
    facts: Mapping[str, ContractFacts], disclosure_ids: Sequence[str]
) -> ContractFacts:
    """같은 날 여러 건이면 크기는 더하고, 가장 긴 기간과 이른 시각을 쓴다.

    한 건이라도 모르면 그 값은 모르는 것으로 한다.
    """
    found = [facts.get(item, ContractFacts()) for item in disclosure_ids]
    return ContractFacts(
        _combine([item.sales_ratio for item in found], sum),
        _combine([item.period_days for item in found], max),
        _combine([item.disclosed_time for item in found], min),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _count_days(start: str, end: str) -> int | None:
    if not start or not end:
        return None
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    return days if days > 0 else None


def _combine(values: list, choose: Callable):
    return None if None in values else choose(values)
