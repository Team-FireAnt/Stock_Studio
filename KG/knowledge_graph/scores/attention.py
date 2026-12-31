"""주요도. 요즘 기사가 평소의 몇 배인지 센다(명세 6절) (검증 4, 9, 23, 25).

나누는 수와 나뉘는 수는 같은 곳에서 받은 기사로만 센다. 베낀 기사와 뺀
기사는 회사와 이어지지 않아서 저절로 빠진다.
"""

from collections import Counter
from datetime import date

import numpy as np

from knowledge_graph.graph.coverage import NEWS, CoverageRow, measure_share
from knowledge_graph.graph.event_lookup import find_subjects
from knowledge_graph.graph.graph import SUBJECT, Graph
from knowledge_graph.moments import DAY, HOUR, find_day
from knowledge_graph.storage.graph_rows import SITES

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_usual_ratio(graph: Graph, company: int, at: int) -> float | None:
    """그 회사가 주인공인 기사가 평소의 몇 배인지. 모르면 None."""
    periods = graph.coverage.find_periods(NEWS, at, company)
    if not _is_countable(graph, periods, at):
        return None
    site = SITES.index(periods[0].source)
    return _calculate_ratio(graph, company, site, at)


def find_event_ratio(graph: Graph, event: int, at: int) -> float | None:
    """주인공이 둘이면 큰 쪽이다. 주인공 회사가 없으면 None."""
    ratios = [
        find_usual_ratio(graph, company, at)
        for company in find_subjects(graph, event, at)
    ]
    return max((ratio for ratio in ratios if ratio is not None), default=None)


def count_articles(graph: Graph, events: list[int], at: int) -> int:
    """붙어 있는 기사 수. 베낀 기사는 원래 기사와 함께 하나로 센다."""
    return len(_find_articles(graph, events, at))


def count_articles_by_day(
    graph: Graph, events: list[int], at: int
) -> dict[date, int]:
    """기사가 나온 날마다."""
    days = [
        find_day(published_at)
        for published_at in _find_articles(graph, events, at).values()
    ]
    return dict(sorted(Counter(days).items()))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _is_countable(
    graph: Graph, periods: list[CoverageRow], at: int
) -> bool:
    """평소로 볼 기간 내내 받고 있었는지. 잘린 기간은 받은 것이 아니다."""
    rows = [row for row in periods if row.is_complete]
    if not any(row.starts_at <= at < row.ends_at for row in rows):
        return False
    parameters = graph.parameters.find(at)
    first = at - parameters.attention_usual_days * DAY
    share = measure_share(rows, first, at)
    return (
        min(row.starts_at for row in rows) <= first
        and share >= parameters.attention_min_coverage
    )


def _calculate_ratio(
    graph: Graph, company: int, site: int, at: int
) -> float:
    parameters = graph.parameters.find(at)
    window = parameters.attention_window * HOUR
    usual_period = parameters.attention_usual_days * DAY
    published_at = _find_published(graph, company, site, at)
    recent = int((published_at > at - window).sum())
    usual = int((published_at > at - usual_period).sum())
    average = usual * window / usual_period
    return recent / max(average, parameters.attention_usual_floor)


def _find_published(
    graph: Graph, company: int, site: int, at: int
) -> np.ndarray:
    """그 회사가 주인공인 기사가 나온 시각. 사건 둘에 붙어도 하나다."""
    links = graph.event_links
    rows = links.find_rows("company", company, at)
    is_counted = (
        (links["role"][rows] == SUBJECT)
        & links["is_article"][rows]
        & (links["site"][rows] == site)
        & (links["published_at"][rows] <= at)
    )
    rows = rows[is_counted]
    _, first = np.unique(links["source"][rows], return_index=True)
    return links["published_at"][rows[first]]


def _find_articles(
    graph: Graph, events: list[int], at: int
) -> dict[int, int]:
    """원래 기사마다 나온 시각. 베낀 기사는 원래 기사의 것으로 친다."""
    sources = graph.event_sources
    articles: dict[int, int] = {}
    for event in events:
        rows = sources.find_rows("event", event, at)
        rows = rows[sources["is_article"][rows]]
        origins = sources["origin"][rows].tolist()
        moments = sources["published_at"][rows].tolist()
        for origin, published_at in zip(origins, moments, strict=True):
            known = articles.get(origin, published_at)
            articles[origin] = min(known, published_at)
    return articles
