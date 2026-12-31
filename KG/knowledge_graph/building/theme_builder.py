"""하루치 테마 목록을 앞의 목록과 견줘 달라진 것만 넣는다 (검증 4).

왜 그 테마인지는 받는 곳이 주지 않는다. 지어내지 않고 어디의 분류인지만
적는다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import THEME, THEME_SOURCE_LABELS
from knowledge_graph.source_rows import ThemeMember
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.relation_rows import (
    RelationValues,
    append_relation,
    create_relation,
    read_relation,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def save_theme_list(
    workspace: Workspace, members: Sequence[ThemeMember], known_at: int
) -> None:
    """`members`는 한 곳에서 하루에 받은 전부다. 빠진 회사는 끝낸다."""
    listed = _group_by_theme(members)
    with workspace.open_batch(known_at) as batch:
        for code, items in listed.items():
            theme = _save_theme(workspace, batch, items[0], known_at)
            workspace.sync(known_at)
            _save_members(workspace, batch, theme, items, known_at)
        _end_missing_themes(workspace, batch, listed, known_at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _group_by_theme(
    members: Sequence[ThemeMember],
) -> dict[str, list[ThemeMember]]:
    listed: dict[str, list[ThemeMember]] = {}
    for member in members:
        listed.setdefault(member.theme_code, []).append(member)
    return listed


def _save_theme(
    workspace: Workspace, batch: ChangeBatch, item: ThemeMember, known_at: int
) -> int:
    """테마의 번호. 처음 보거나 이름이 바뀌었으면 줄을 더한다."""
    themes = workspace.graph.themes
    values = {
        "code": item.theme_code,
        "name": item.theme_name,
        "source": item.source,
        "starts_at": known_at,
    }
    place = themes.find_by_code(item.theme_code)
    if place is None:
        return batch.create("themes", values)
    theme = themes[place]
    if theme.name != item.theme_name:
        batch.append("themes", theme.number, values)
    return theme.number


def _save_members(
    workspace: Workspace,
    batch: ChangeBatch,
    theme: int,
    items: Sequence[ThemeMember],
    known_at: int,
) -> None:
    current = _find_current_members(workspace.graph, theme, known_at)
    listed = [workspace.find_company_number(item.stock) for item in items]
    companies = {number for number in listed if number is not None}
    for company in sorted(companies - set(current)):
        values = RelationValues(
            kind=workspace.find_relation_kind(THEME),
            from_company=company,
            to_theme=theme,
            starts_at=known_at,
            label=items[0].theme_name,
            evidence=THEME_SOURCE_LABELS[items[0].source],
        )
        create_relation(batch, known_at, values)
    for company in sorted(set(current) - companies):
        _end_member(workspace, batch, current[company], known_at)


def _find_current_members(
    graph: Graph, theme: int, at: int
) -> dict[int, int]:
    """지금 그 테마에 있는 회사의 번호와 관계의 번호."""
    place = graph.themes.find_by_number(theme)
    if place is None:
        return {}
    relations = graph.relations
    rows = relations.find_rows("theme", place, at)
    return {
        graph.companies[relations["from_company"][row]].number: int(
            relations["relation"][row]
        )
        for row in rows
    }


def _end_member(
    workspace: Workspace, batch: ChangeBatch, relation: int, known_at: int
) -> None:
    last = read_relation(workspace.connection, relation)
    append_relation(batch, relation, known_at, replace(last, is_active=False))


def _end_missing_themes(
    workspace: Workspace,
    batch: ChangeBatch,
    listed: Mapping[str, Sequence[ThemeMember]],
    known_at: int,
) -> None:
    """목록에서 통째로 없어진 테마."""
    sources = {items[0].source for items in listed.values()}
    for theme in workspace.graph.themes.nodes:
        if theme.source not in sources or theme.code in listed:
            continue
        current = _find_current_members(
            workspace.graph, theme.number, known_at
        )
        for relation in current.values():
            _end_member(workspace, batch, relation, known_at)
