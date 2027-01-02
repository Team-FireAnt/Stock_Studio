"""회사마다 자기 소식이 있던 거래일(명세 7.7) (검증 4).

하루가 끝난 뒤에 나온 것은 다음 거래일의 소식이다. 받아 둔 공시와 기사만 안다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from knowledge_graph.graph.graph import SUBJECT, Graph
from knowledge_graph.measuring.day_closes import (
    DayCloses,
    create_regular_closes,
)
from knowledge_graph.storage.source_reader import Filing

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NewsDays:
    """줄은 거래일, 칸은 회사의 자리다. 날은 그 회사의 하루로 가른다.

    `has_disclosed`는 새 공시를 낸 날이고, `first_filed`는 그 (날, 회사)마다
    처음 낸 시각이다. `has_news`는 공시를 냈거나 기사의 주인공이었던 날이다.
    공시가 몇 시에 나왔는지 모르면 하루가 끝난 뒤였을 수도 있어서 다음
    거래일도 그날로 친다.
    """

    closes: DayCloses
    has_disclosed: np.ndarray
    has_news: np.ndarray
    first_filed: Mapping[tuple[int, int], int]


def create_news_days(
    graph: Graph, closes: DayCloses, filings: Iterable[Filing], at: int
) -> NewsDays:
    """`at`까지 알려진 것으로. 떼어 낸 기사는 세지 않는다.

    정정은 새 사건이 아니라서 `has_disclosed`에 넣지 않는다. 그래도 그날
    주가를 움직였을 수 있어 `has_news`에는 넣는다.
    """
    filings = list(filings)
    news = [filing for filing in filings if not filing.is_correction]
    return _create_days(graph, closes, news, filings, at)


def create_old_news_days(
    graph: Graph, days: Sequence[date], filings: Iterable[Filing], at: int
) -> NewsDays:
    """예전 기준. 하루를 늘 15:30에서 가르고 정정도 새 사건으로 센다."""
    filings = list(filings)
    closes = create_regular_closes(graph, days)
    return _create_days(graph, closes, filings, filings, at)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_days(
    graph: Graph,
    closes: DayCloses,
    disclosed: Sequence[Filing],
    filings: Sequence[Filing],
    at: int,
) -> NewsDays:
    has_disclosed, has_news = np.zeros((2, *closes.has_evening.shape), bool)
    moments, places = _find_filed(graph, disclosed)
    sessions = closes.find_sessions(moments, places)
    _mark(has_disclosed, sessions, places)
    first_filed = _find_first_moments(sessions, places, moments)
    moments, places = _find_filed(graph, filings)
    _mark(has_news, closes.find_sessions(moments, places), places)
    unsure = [filing for filing in filings if not filing.is_time_known]
    moments, places = _find_filed(graph, unsure)
    _mark(has_news, closes.find_sessions(moments, places) + 1, places)
    links = graph.event_links
    rows = np.flatnonzero((links["role"] == SUBJECT) & (links["company"] >= 0))
    rows = links.keep_valid(rows, at)
    places = links["company"][rows]
    sessions = closes.find_sessions(links["published_at"][rows], places)
    _mark(has_news, sessions, places)
    return NewsDays(closes, has_disclosed, has_news, first_filed)


def _find_filed(
    graph: Graph, filings: Sequence[Filing]
) -> tuple[np.ndarray, np.ndarray]:
    """공시마다 나온 시각과 회사의 자리. 모르는 회사의 것은 뺀다."""
    found = [
        (filing.published_at, place)
        for filing in filings
        if (place := graph.companies.find_by_code(filing.company_code))
        is not None
    ]
    moments, places = np.array(found, np.int64).reshape(-1, 2).T
    return moments, places


def _mark(
    table: np.ndarray, sessions: np.ndarray, places: np.ndarray
) -> None:
    """아직 열리지 않은 날의 것은 버린다."""
    is_past = sessions < len(table)
    table[sessions[is_past], places[is_past]] = True


def _find_first_moments(
    sessions: np.ndarray, places: np.ndarray, moments: np.ndarray
) -> dict[tuple[int, int], int]:
    """늦은 것부터 넣어 이른 것이 남는다."""
    order = np.argsort(-moments, kind="stable")
    keys = zip(sessions[order].tolist(), places[order].tolist(), strict=True)
    return dict(zip(keys, moments[order].tolist(), strict=True))
