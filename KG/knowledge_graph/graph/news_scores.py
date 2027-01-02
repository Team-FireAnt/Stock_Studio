"""회사 화면에 사건을 늘어놓는 점수(명세 10.2) (검증 1, 16, 23).

순서 점수 = 비율 × 연관 점수 + (1 − 비율) × 소식 크기. 소식 크기는 그때까지
붙은 기사의 수로 셈한다. 주가는 쓰지 않는다.
"""

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def calculate_news_scores(
    graph: Graph, events: np.ndarray, relatedness: np.ndarray, at: int
) -> np.ndarray:
    """사건마다 0~1. `relatedness`는 사건마다 가운데 회사의 연관 점수다."""
    parameters = graph.parameters.find(at)
    sizes = _measure_sizes(graph, events, parameters, at)
    return _mix(parameters, relatedness, sizes)


def can_be_shown(
    parameters: Parameters, relatedness: np.ndarray
) -> np.ndarray:
    """기사가 아무리 많아져도 `news_min_score`를 못 넘는 것은 거짓이다."""
    highest = _mix(parameters, relatedness, np.ones(len(relatedness)))
    return highest >= parameters.news_min_score


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _measure_sizes(
    graph: Graph, events: np.ndarray, parameters: Parameters, at: int
) -> np.ndarray:
    """기사가 많을수록 천천히 커진다. 공시가 있으면 어느 크기보다는 크다."""
    sources = graph.event_sources
    owners, rows = sources.find_many_rows("event", events, at)
    is_article = sources["is_article"][rows]
    counts = _count_articles(
        owners[is_article], sources["origin"][rows[is_article]], len(events)
    )
    full = np.log1p(parameters.news_full_article_count)
    sizes = np.minimum(1.0, np.log1p(counts) / full)
    disclosed = np.unique(owners[~is_article])
    sizes[disclosed] = np.maximum(
        sizes[disclosed], parameters.news_disclosure_size
    )
    return sizes


def _count_articles(
    owners: np.ndarray, origins: np.ndarray, event_count: int
) -> np.ndarray:
    """`attention.count_articles`를 사건 여럿에 한꺼번에 한 것과 같다."""
    order = np.lexsort((origins, owners))
    owners, origins = owners[order], origins[order]
    is_new = np.ones(len(owners), bool)
    is_new[1:] = (owners[1:] != owners[:-1]) | (origins[1:] != origins[:-1])
    return np.bincount(owners[is_new], minlength=event_count)


def _mix(
    parameters: Parameters, relatedness: np.ndarray, sizes: np.ndarray
) -> np.ndarray:
    weight = parameters.news_relatedness_weight
    return weight * relatedness + (1 - weight) * sizes
