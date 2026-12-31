"""몇 칸 떨어졌는지로 나눈 회사. `hop_decay`를 정할 때 쓴다(명세 8.1)."""

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.measuring.partners import Groups

ONE_HOP = "한 칸"
TWO_HOPS = "두 칸"


class HopFinder:
    """연관 점수와 같은 규칙으로 길을 찾는다. 앞선 시각부터 물어야 한다."""

    def __init__(self, graph: Graph) -> None:
        self._graph = graph
        self._view: LiveView | None = None

    def find_groups(self, company: int, at: int) -> Groups:
        """가장 짧은 길의 칸 수로 나눈다."""
        if self._view is None:
            self._view = LiveView(self._graph, at)
        self._view.advance(at)
        near = self._view.near.find(company)
        return {
            name: np.array(
                [item.company for item in near if item.hops == hops], np.int64
            )
            for name, hops in ((ONE_HOP, 1), (TWO_HOPS, 2))
        }
