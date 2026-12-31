"""지분 보고서로 상장사끼리의 지분 관계를 만든다(명세 7.3).

타법인 출자현황은 보고서를 낸 회사가 가진 쪽이고, 대량보유 보고는 보고서에
적힌 회사가 대상이다. 반대로 읽으면 방향이 뒤집힌다. 최대주주 현황은 오너
일가를 확인할 때만 쓰고 여기서는 읽지 않는다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date

from psycopg import Connection

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.relation_lookup import find_linked_pairs
from knowledge_graph.kinds import OWNERSHIP
from knowledge_graph.source_rows import Disclosure, Holder
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.event_rows import SourceReference
from knowledge_graph.storage.relation_rows import (
    RelationValues,
    append_relation,
    create_relation,
    read_relation,
)
from knowledge_graph.storage.review_rows import (
    UNRESOLVED_NAME,
    Unresolved,
    save_unresolved,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

REPORT_INVESTMENT = "타법인 출자"
REPORT_LARGE_HOLDING = "대량보유"


def save_holders(
    workspace: Workspace,
    disclosure: Disclosure,
    holders: Sequence[Holder],
    known_at: int,
) -> None:
    """`holders`는 이 공시 하나에 있던 줄 전부다. 여러 번 불러도 된다."""
    used = [
        holder
        for holder in holders
        if holder.report in (REPORT_INVESTMENT, REPORT_LARGE_HOLDING)
    ]
    if not used:
        return
    with workspace.open_batch(known_at) as batch:
        stakes = _find_stakes(workspace, batch, used, known_at)
        live = find_linked_pairs(workspace.graph, OWNERSHIP, known_at)
        for pair, stake in stakes.items():
            _save_stake(
                workspace, batch, disclosure, stake, live.get(pair), known_at
            )
        for relation in _find_missing(workspace, used[0], stakes, live):
            _end_stake(
                workspace, batch, disclosure, used[0].as_of, relation, known_at
            )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

type _Pair = tuple[int, int]


@dataclass(frozen=True)
class _Stake:
    """누가 누구의 몇 %를 가졌는지. 회사는 번호다."""

    owner: int
    target: int
    percent: float
    as_of: date


def _find_stakes(
    workspace: Workspace,
    batch: ChangeBatch,
    holders: Sequence[Holder],
    known_at: int,
) -> dict[_Pair, _Stake]:
    """상장사끼리인 줄만. 열쇠는 가진 회사와 그 회사의 자리다."""
    companies = workspace.graph.companies
    stakes = {}
    for holder in holders:
        reporter = companies.find_by_code(holder.reporter_code)
        other = _find_other(workspace, batch, holder, known_at)
        if reporter is None or other is None or other == reporter:
            continue
        is_owner = holder.report == REPORT_INVESTMENT
        pair = (reporter, other) if is_owner else (other, reporter)
        stakes[pair] = _Stake(
            owner=companies[pair[0]].number,
            target=companies[pair[1]].number,
            percent=holder.percent or 0.0,
            as_of=holder.as_of,
        )
    return stakes


def _find_other(
    workspace: Workspace, batch: ChangeBatch, holder: Holder, known_at: int
) -> int | None:
    """이름만 있는 쪽. 개인, 기관, 비상장사는 잇지 않는다."""
    is_owner = holder.report == REPORT_INVESTMENT
    name = holder.target_name if is_owner else holder.holder_name
    match = workspace.directory.find_one(name)
    if match.is_ambiguous:
        source = SourceReference(disclosure=holder.disclosure_id)
        unresolved = Unresolved(UNRESOLVED_NAME, name, match.reason or "")
        save_unresolved(batch, known_at, source, unresolved)
    if not match.companies:
        return None
    companies = workspace.graph.companies
    place = companies.find_by_number(match.companies[0])
    if place is None or companies[place].code is None:
        return None
    return place


def _save_stake(
    workspace: Workspace,
    batch: ChangeBatch,
    disclosure: Disclosure,
    stake: _Stake,
    relation: int | None,
    known_at: int,
) -> None:
    """더 옛날을 기준으로 한 보고서는 지금 모습을 바꾸지 못한다."""
    minimum = workspace.graph.parameters.find(known_at).ownership_min_percent
    if stake.percent < minimum:
        if relation is not None:
            _end_stake(
                workspace, batch, disclosure, stake.as_of, relation, known_at
            )
        return
    values = RelationValues(
        kind=workspace.find_relation_kind(OWNERSHIP),
        from_company=stake.owner,
        to_company=stake.target,
        starts_at=known_at,
        strength=min(1.0, stake.percent / 100),
        strength_back=min(1.0, stake.percent / 100),
        label=f"지분 {stake.percent:g}%",
        evidence=f"{stake.as_of} 기준 지분 {stake.percent:g}%",
        link=disclosure.link,
        disclosure=disclosure.id,
    )
    if relation is None:
        create_relation(batch, known_at, values)
        return
    last = read_relation(workspace.connection, relation)
    values = replace(values, starts_at=last.starts_at)
    is_older = stake.as_of < _find_as_of(workspace.connection, last)
    if not is_older and values != last:
        append_relation(batch, relation, known_at, values)


def _end_stake(
    workspace: Workspace,
    batch: ChangeBatch,
    disclosure: Disclosure,
    as_of: date,
    relation: int,
    known_at: int,
) -> None:
    last = read_relation(workspace.connection, relation)
    if as_of < _find_as_of(workspace.connection, last):
        return
    ended = replace(
        last,
        is_active=False,
        evidence=f"{as_of} 기준 보고서에서 빠지거나 기준보다 작아짐",
        link=disclosure.link,
        disclosure=disclosure.id,
    )
    append_relation(batch, relation, known_at, ended)


def _find_as_of(connection: Connection, relation: RelationValues) -> date:
    """지금 모습이 언제를 기준으로 한 보고서에서 왔는지."""
    row = connection.execute(
        "SELECT max(as_of) FROM 원본.holders WHERE disclosure_id = %s",
        [relation.disclosure],
    ).fetchone()
    return date.min if row is None or row[0] is None else row[0]


def _find_missing(
    workspace: Workspace,
    holder: Holder,
    stakes: Mapping[_Pair, _Stake],
    live: Mapping[_Pair, int],
) -> list[int]:
    """타법인 출자현황은 가진 것 전부라서, 거기 없으면 판 것이다."""
    if holder.report != REPORT_INVESTMENT:
        return []
    owner = workspace.graph.companies.find_by_code(holder.reporter_code)
    return [
        relation
        for pair, relation in live.items()
        if pair[0] == owner and pair not in stakes
    ]
