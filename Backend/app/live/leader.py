"""켜 둔 전략이 쓰는 기준 종목의 회사 관계"""

from __future__ import annotations

import logging
from typing import Any

from app.clients.graph import GraphClient, GraphUnavailable

log = logging.getLogger(__name__)


class LeaderRelations:
    """같은 분에 같은 것을 여러 전략이 물으면 한 번만 묻는다."""

    def __init__(self, graph: GraphClient) -> None:
        self._graph = graph
        self._known: dict[tuple[str, int, int], list[dict[str, Any]]] = {}

    async def between(self, leader: str, first_t: int, last_t: int) -> list[dict[str, Any]]:
        """그사이에 알려진 관계. 받지 못하면 모르는 것으로 두고 가격 판단은 이어 간다(Alchemy 명세 11.2)."""
        key = (leader, first_t, last_t)
        if key in self._known:
            return self._known[key]
        try:
            rows = await self._graph.history(leader, first_t, last_t)
        except GraphUnavailable:
            log.warning("relations of a leader are unavailable")
            return [{"known_at": first_t, "suppliers": None, "customers": None}]
        # 첫 줄은 그보다 먼저 알려진 것일 수 있다. first_t에는 이미 아는 것이므로 그때로 적는다.
        rows = [row | {"known_at": max(row["known_at"], first_t)} for row in rows]
        self._known = {known: found for known, found in self._known.items() if known[2] >= last_t} | {key: rows}
        return rows
