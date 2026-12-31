"""두 회사가 얼마나 자주 함께 나왔는지 센다(명세 7.6).

기사 수가 아니라 사건 수로 센다. 계약 상대로만 적힌 회사는 공급 관계로
이어지므로 여기서 다시 세지 않는다. 다시 세면 작은 납품사의 소식에 큰
고객사가 1위로 나온다 (검증 24).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations

import numpy as np

from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.moments import DAY

type Pair = tuple[int, int]


@dataclass(frozen=True)
class MentionScore:
    """`count`는 함께 나온 사건 수, `article`은 그 가운데 마지막 기사다."""

    strength: float
    count: int
    article: int


class MentionCounter:
    """`at`에서 본 최근 `co_mention_days`일. 회사는 모두 자리로 부른다."""

    def __init__(self, graph: Graph, at: int) -> None:
        parameters = graph.parameters.find(at)
        self._graph = graph
        self._at = at
        self._first = at - parameters.co_mention_days * DAY
        self._max_companies = parameters.co_mention_max_companies
        self._companies: dict[int, frozenset[int]] = {}
        self._articles: dict[int, dict[int, set[int]]] = {}

    def find_article_pairs(self, article: int) -> list[Pair]:
        """이 기사에 함께 나온 두 회사 전부. 앞이 작은 자리다."""
        companies = sorted(self._find_companies(article))
        if len(companies) > self._max_companies:
            return []
        return list(combinations(companies, 2))

    def find_all_pairs(self) -> set[Pair]:
        """기간 안의 기사에 함께 나온 짝 전부."""
        sources = self._graph.event_sources
        rows = np.flatnonzero(
            sources["is_article"] & self._is_recent(sources["published_at"])
        )
        rows = sources.keep_valid(rows, self._at)
        articles = np.unique(sources["source"][rows]).tolist()
        return {
            pair
            for article in articles
            for pair in self.find_article_pairs(article)
        }

    def calculate(self, pair: Pair) -> MentionScore | None:
        """함께 나온 사건 수 ÷ 둘 중 적게 나온 쪽의 사건 수."""
        first, second = (self._find_mentions(company) for company in pair)
        together = {
            event: first[event] & second[event]
            for event in first.keys() & second.keys()
            if first[event] & second[event]
        }
        if not together:
            return None
        return MentionScore(
            strength=len(together) / min(len(first), len(second)),
            count=len(together),
            article=self._find_last(together.values()),
        )

    def _is_recent(self, published_at: np.ndarray) -> np.ndarray:
        return (self._first < published_at) & (published_at <= self._at)

    def _find_companies(self, article: int) -> frozenset[int]:
        if article not in self._companies:
            self._companies[article] = self._read_companies(article)
        return self._companies[article]

    def _read_companies(self, article: int) -> frozenset[int]:
        sources, links = self._graph.event_sources, self._graph.event_links
        rows = sources.find_rows("source", article, self._at)
        found: set[int] = set()
        for event in sources["event"][rows].tolist():
            linked = links.find_rows("event", event, self._at)
            linked = linked[links["source"][linked] == article]
            found.update(links["company"][linked].tolist())
        return frozenset(found - {NOTHING})

    def _find_mentions(self, company: int) -> dict[int, set[int]]:
        """그 회사가 나온 사건마다, 그 회사를 적은 기사."""
        if company not in self._articles:
            self._articles[company] = self._read_mentions(company)
        return self._articles[company]

    def _read_mentions(self, company: int) -> dict[int, set[int]]:
        links = self._graph.event_links
        rows = links.find_rows("company", company, self._at)
        is_recent = self._is_recent(links["published_at"][rows])
        rows = rows[is_recent & links["is_article"][rows]]
        found: dict[int, set[int]] = {}
        for event, article in zip(
            links["event"][rows].tolist(),
            links["source"][rows].tolist(),
            strict=True,
        ):
            if len(self._find_companies(article)) <= self._max_companies:
                found.setdefault(event, set()).add(article)
        return found

    def _find_last(self, articles: Iterable[set[int]]) -> int:
        """가장 나중에 나온 기사."""
        sources = self._graph.event_sources
        numbers = {article for group in articles for article in group}

        def find_order(article: int) -> tuple[int, int]:
            rows = sources.find_all_rows("source", article)
            return int(sources["published_at"][rows[0]]), article

        return max(numbers, key=find_order)
