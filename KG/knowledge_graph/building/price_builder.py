"""매달 첫 거래일에 같이 움직임과 테마 점수를 다시 계산한다 (검증 1, 4).

전날까지의 주가로 계산한다. 주가가 모자란 회사는 0점이 아니라 "모름"이다.
"""

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

import numpy as np
from psycopg import Connection

from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    close_coverage,
    open_coverage,
)
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.coverage import PRICE
from knowledge_graph.graph.relation_lookup import find_supply_pairs
from knowledge_graph.kinds import CO_MOVEMENT, THEME
from knowledge_graph.moments import (
    convert_datetime,
    find_day,
    find_day_start,
)
from knowledge_graph.prices.market_moves import MarketMoves
from knowledge_graph.scores.co_movement import (
    calculate_scores,
    calculate_theme_scores,
    find_complete,
    find_window,
)
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.relation_rows import (
    RelationValues,
    append_relation,
    create_relation,
    read_live_relations,
)
from knowledge_graph.trading_calendar import read_trading_calendar

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

PRICE_SOURCE = "candles_day"


@dataclass(frozen=True)
class PriceMonth:
    """`is_computed_later`는 그달이 지난 뒤에 계산했다는 표시다."""

    first_day: date
    known_at: int
    is_computed_later: bool


def find_price_months(
    days: Sequence[date], today: date, day_count: int
) -> list[date]:
    """앞의 주가가 `day_count`거래일 이상 있는 달마다의 첫 거래일.

    하루 봉이 있는 달은 봉에서, 막 시작한 달은 달력에서 찾는다.
    """
    first_days: dict[tuple[int, int], date] = {}
    this_month = read_trading_calendar().find_month_start(today)
    for day in (*days, this_month):
        first_days.setdefault((day.year, day.month), day)
    return [
        day
        for day in sorted(first_days.values())
        if day <= today and bisect_left(days, day) >= day_count
    ]


def save_price_month(
    workspace: Workspace, moves: MarketMoves, month: PriceMonth
) -> bool:
    """날이 모자라 아무것도 계산하지 못했으면 False."""
    parameters = workspace.graph.parameters.find(month.known_at)
    day_count = parameters.co_movement_days
    window = find_window(moves, month.first_day, day_count)
    if window is None:
        return False
    with workspace.open_batch(month.known_at) as batch:
        _save_coverage(workspace, batch, window, month)
        _save_co_movement(workspace, batch, window, month)
        _save_theme_scores(workspace, batch, window, month)
    return True


def read_price_months(connection: Connection) -> set[date]:
    """이미 계산한 달의 첫 거래일."""
    rows = connection.execute(
        "SELECT starts_at FROM 지식.coverage "
        "WHERE data = %s AND company_id IS NULL",
        [PRICE],
    ).fetchall()
    return {find_day(convert_datetime(row[0])) for row in rows}


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _save_coverage(
    workspace: Workspace,
    batch: ChangeBatch,
    window: MarketMoves,
    month: PriceMonth,
) -> None:
    """자료 전체의 기간은 달마다 새로 연다. 그달을 계산했다는 표시다."""
    starts_at = find_day_start(month.first_day)
    whole = CoverageStart(PRICE, PRICE_SOURCE, starts_at)
    close_coverage(workspace, batch, whole, starts_at, month.known_at)
    workspace.sync(month.known_at)
    open_coverage(workspace, batch, whole, month.known_at)
    complete = set(find_complete(window).tolist())
    for place, company in enumerate(workspace.graph.companies.nodes):
        start = CoverageStart(PRICE, PRICE_SOURCE, starts_at, company.number)
        if place in complete:
            open_coverage(workspace, batch, start, month.known_at)
        else:
            close_coverage(workspace, batch, start, starts_at, month.known_at)


def _save_co_movement(
    workspace: Workspace,
    batch: ChangeBatch,
    window: MarketMoves,
    month: PriceMonth,
) -> None:
    """기준을 넘은 짝마다 새 줄. 이어져 있다가 낮아진 짝은 끝낸다."""
    kind = workspace.find_relation_kind(CO_MOVEMENT)
    known = _read_known_pairs(workspace, kind)
    found = _find_pairs(workspace, window, month, kind)
    for pair, values in found.items():
        if pair not in known:
            create_relation(batch, month.known_at, values)
            continue
        number, last = known[pair]
        values = replace(values, starts_at=last.starts_at)
        append_relation(batch, number, month.known_at, values)
    for pair in sorted(known.keys() - found.keys()):
        number, last = known[pair]
        ended = replace(last, is_active=False)
        append_relation(batch, number, month.known_at, ended)


def _read_known_pairs(
    workspace: Workspace, kind: int
) -> dict[tuple[int, int | None], tuple[int, RelationValues]]:
    """지금 이어진 짝마다 관계의 번호와 마지막 줄."""
    relations = read_live_relations(workspace.connection, kind)
    return {
        (values.from_company, values.to_company): (number, values)
        for number, values in relations.items()
    }


def _find_pairs(
    workspace: Workspace, window: MarketMoves, month: PriceMonth, kind: int
) -> dict[tuple[int, int | None], RelationValues]:
    """기준을 넘은 짝. 공급 관계가 없는 짝은 기준이 더 높다."""
    graph = workspace.graph
    parameters = graph.parameters.find(month.known_at)
    scores = calculate_scores(window)
    is_supplied = find_supply_pairs(graph, month.known_at)
    limits = np.where(
        is_supplied,
        parameters.co_movement_min,
        parameters.co_movement_min_unlinked,
    )
    is_linked = np.triu(np.nan_to_num(scores, nan=-1.0) >= limits, k=1)
    pairs = {}
    for first, second in np.argwhere(is_linked).tolist():
        score = float(scores[first, second])
        is_price_only = not is_supplied[first, second]
        values = RelationValues(
            kind=kind,
            from_company=graph.companies[first].number,
            to_company=graph.companies[second].number,
            starts_at=month.known_at,
            strength=score,
            strength_back=score,
            label="같이 움직임" + "(근거가 주가뿐)" * is_price_only,
            evidence=_format_evidence(window, score),
            is_computed_later=month.is_computed_later,
        )
        pairs[values.from_company, values.to_company] = values
    return pairs


def _format_evidence(window: MarketMoves, score: float) -> str:
    first, last = window.days[0], window.days[-1]
    return (
        f"{first}부터 {last}까지 {len(window.days)}거래일의 "
        f"상관계수 {score:.2f}"
    )


def _save_theme_scores(
    workspace: Workspace,
    batch: ChangeBatch,
    window: MarketMoves,
    month: PriceMonth,
) -> None:
    """테마에 있는 회사마다 새 점수를 적는다. 모르면 비워 둔다."""
    kind = workspace.find_relation_kind(THEME)
    members = read_live_relations(workspace.connection, kind)
    for relations in _group_by_theme(members).values():
        places = {
            workspace.graph.companies.find_by_number(
                values.from_company
            ): number
            for number, values in relations.items()
        }
        scores = calculate_theme_scores(window, sorted(places))
        for place, number in places.items():
            last = relations[number]
            _save_member_score(batch, number, last, scores.get(place), month)


def _group_by_theme(
    members: Mapping[int, RelationValues],
) -> dict[int | None, dict[int, RelationValues]]:
    groups: dict[int | None, dict[int, RelationValues]] = {}
    for number, values in members.items():
        groups.setdefault(values.to_theme, {})[number] = values
    return groups


def _save_member_score(
    batch: ChangeBatch,
    relation: int,
    last: RelationValues,
    score: float | None,
    month: PriceMonth,
) -> None:
    """앞에도 몰랐고 지금도 모르면 새 줄을 더하지 않는다."""
    if score is None and last.strength is None:
        return
    values = replace(
        last,
        strength=score,
        strength_back=score,
        is_computed_later=month.is_computed_later,
    )
    append_relation(batch, relation, month.known_at, values)
