"""회사마다 자기 소식이 있던 거래일(명세 7.7) (검증 4).

장이 끝난 뒤에 나온 것은 다음 거래일의 소식이다. 받아 둔 공시와 기사만 안다.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from knowledge_graph.graph.graph import SUBJECT, Graph
from knowledge_graph.storage.source_reader import FiledTimes
from knowledge_graph.trading_calendar import find_regular_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NewsDays:
    """줄은 거래일, 칸은 회사의 자리다.

    `has_news`는 공시를 냈거나 기사의 주인공이었던 날이다. 공시가 몇 시에
    나왔는지 모르면 장이 끝난 뒤였을 수도 있어서 다음 거래일도 그날로 친다.
    """

    has_disclosed: np.ndarray
    has_news: np.ndarray


def create_news_days(
    graph: Graph, days: Sequence[date], filings: Iterable[FiledTimes], at: int
) -> NewsDays:
    """`at`까지 알려진 것으로. 떼어 낸 기사는 세지 않는다."""
    closes = np.array([find_regular_close(day) for day in days], np.int64)
    shape = (len(days), len(graph.companies))
    has_disclosed, has_news = np.zeros((2, *shape), bool)
    for filed in filings:
        place = graph.companies.find_by_code(filed.company_code)
        if place is None:
            continue
        sessions = find_sessions(closes, np.array(filed.moments))
        is_unsure = ~np.array(filed.is_time_known)
        _mark(has_disclosed, sessions, place)
        _mark(has_news, sessions, place)
        _mark(has_news, sessions[is_unsure] + 1, place)
    links = graph.event_links
    rows = np.flatnonzero((links["role"] == SUBJECT) & (links["company"] >= 0))
    rows = links.keep_valid(rows, at)
    sessions = find_sessions(closes, links["published_at"][rows])
    _mark(has_news, sessions, links["company"][rows])
    return NewsDays(has_disclosed, has_news)


def find_sessions(closes: np.ndarray, moments: np.ndarray) -> np.ndarray:
    """그 시각 뒤에 처음 끝나는 정규장이 몇 번째 거래일인지.

    마지막 장이 끝난 뒤면 거래일의 수와 같다. 첫날보다 앞선 것은 모두 첫날의
    것이 되는데, 견줄 앞날이 없는 첫날들은 어차피 재지 않는다.
    """
    return np.searchsorted(closes, moments, side="right")


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _mark(
    table: np.ndarray, sessions: np.ndarray, places: np.ndarray | int
) -> None:
    """아직 열리지 않은 날의 것은 버린다."""
    is_past = sessions < len(table)
    chosen = places if isinstance(places, int) else places[is_past]
    table[sessions[is_past], chosen] = True
