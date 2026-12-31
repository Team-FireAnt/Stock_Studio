"""docs/interfaces.md 6장의 주소. 지금 화면과 시세 서버가 쓴다.

새 화면이 다 붙을 때까지 켜 둔다(명세 10.2) (검증 1, 2, 4, 18).
"""

from collections.abc import Callable

from fastapi import Request

from knowledge_graph.api import shapes
from knowledge_graph.api.movements import find_co_movement
from knowledge_graph.api.questions import read_moment_or_now, read_period
from knowledge_graph.api.service import GraphService
from knowledge_graph.graph.coverage import THEME_DATA
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.relation_lookup import (
    SupplyRow,
    find_company_themes,
    find_supply_history,
    find_supply_rows,
    find_theme_members,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_relation_answers(service: GraphService) -> dict[str, Callable]:
    """주소마다 답하는 함수."""

    async def answer_relations(request: Request, code: str) -> shapes.Shape:
        graph = service.graph
        at = read_moment_or_now(request.query_params, "t")
        rows = _find_visible_rows(graph, code, at)
        texts = await service.texts.read_relations(
            [row.seq for row in rows or ()]
        )
        center = graph.companies.find_by_code(code)
        movement = await find_co_movement(
            graph, service.prices, center, rows, at
        )
        return shapes.create_relations(graph, code, rows, texts, movement)

    async def answer_history(request: Request, code: str) -> shapes.Shape:
        first, last = read_period(request.query_params)
        graph = service.graph
        company = graph.companies.find_by_code(code)
        history = find_supply_history(graph, company, first, last)
        return shapes.create_relation_history(graph, code, history)

    async def answer_theme_members(request: Request) -> shapes.Shape:
        graph = service.graph
        at = read_moment_or_now(request.query_params, "t")
        members = _find_all_members(graph, at)
        return shapes.create_theme_members(graph, members)

    async def answer_company_themes(
        request: Request, code: str
    ) -> shapes.Shape:
        graph = service.graph
        at = read_moment_or_now(request.query_params, "t")
        company = graph.companies.find_by_code(code)
        themes = find_company_themes(graph, company, at)
        return shapes.create_company_themes(graph, themes)

    return {
        "/relations": answer_relations,
        "/relations/history": answer_history,
        "/themes/members": answer_theme_members,
        "/companies/{code}/themes": answer_company_themes,
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_visible_rows(
    graph: Graph, code: str, at: int
) -> list[SupplyRow] | None:
    """화면에서는 그날 거래가 멈춘 상대를 뺀다(명세 7.2)."""
    center = graph.companies.find_by_code(code)
    rows = find_supply_rows(graph, center, at)
    if rows is None:
        return None
    stopped = graph.trading_gaps.find_stopped(at) - {center}
    return [
        row
        for row in rows
        if row.seller not in stopped and row.buyer not in stopped
    ]


def _find_all_members(graph: Graph, at: int) -> dict[int, list[int]] | None:
    """회사가 하나도 없는 테마는 끝난 것이라 넣지 않는다."""
    if not graph.coverage.is_known(THEME_DATA, at):
        return None
    members = {
        theme: find_theme_members(graph, theme, at) or []
        for theme in range(len(graph.themes))
    }
    return {theme: places for theme, places in members.items() if places}
