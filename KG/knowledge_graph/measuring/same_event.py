"""그날 상대 회사의 소식이 공시한 회사의 그 사건인지 가른다(명세 7.7).

글에 적힌 회사만 보고 가른다. 주가를 보고 가르면 움직인 회사만 골라 남기게
된다 (검증 1, 4).
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from knowledge_graph.graph.graph import SUBJECT, Graph
from knowledge_graph.measuring.day_closes import DayCloses
from knowledge_graph.storage.party_rows import SourceParties
from knowledge_graph.storage.source_reader import Filing

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FiledNews:
    """회사가 낸 공시 하나. 날은 그 회사에 몇 번째 거래일의 소식인지다.

    몇 시에 나왔는지 모르면 `last_day`가 하루 뒤다. `partners`는 공시에 적힌
    계약 상대이고, 비공개이거나 우리 목록에 없으면 비어 있다.
    """

    first_day: int
    last_day: int
    event: int | None
    partners: frozenset[int]
    is_contract: bool
    is_correction: bool


# 기사에 주인공이나 계약 상대로 적힌 회사와, 그 회사에 며칠의 소식인지
type ArticleDays = Mapping[int, int]


@dataclass(frozen=True)
class SameEvents:
    """`filings`와 `own_articles`는 회사의 자리, `articles`는 사건으로 찾는다.

    `own_articles`는 그 회사가 주인공인 기사의 날과 사건이다.
    """

    filings: Mapping[int, Sequence[FiledNews]] = field(default_factory=dict)
    own_articles: Mapping[int, Sequence[tuple[int, int]]] = field(
        default_factory=dict
    )
    articles: Mapping[int, Sequence[ArticleDays]] = field(default_factory=dict)

    def find_partners(
        self,
        company: int,
        first_days: np.ndarray,
        day_offset: int,
        among: np.ndarray,
    ) -> np.ndarray:
        """`among` 가운데, 그 사이의 소식이 `company`의 사건뿐인 회사.

        `first_days`는 회사마다 재기 시작하는 날이고 `day_offset`거래일 뒤까지
        본다. 관계없는 소식이 하나라도 섞였거나 알 수 없으면 넣지 않는다.
        """
        first_day = int(first_days[company])
        own = [
            filed
            for filed in self.filings.get(company, ())
            if filed.first_day == first_day and not filed.is_correction
        ]
        if not any(
            filed.is_contract or filed.event in self.articles for filed in own
        ):
            return among[:0]
        windows = {
            place: range(start, start + day_offset + 1)
            for place in (company, *among.tolist())
            for start in [int(first_days[place])]
        }
        found = [
            partner
            for partner in among.tolist()
            if self._is_same(
                own,
                partner,
                {company: windows[company], partner: windows[partner]},
            )
        ]
        return np.array(found, among.dtype)

    def _is_same(
        self,
        own: Sequence[FiledNews],
        partner: int,
        windows: Mapping[int, range],
    ) -> bool:
        days = windows[partner]
        filings = [
            filed
            for filed in self.filings.get(partner, ())
            if filed.first_day in days or filed.last_day in days
        ]
        articles = [
            event
            for day, event in self.own_articles.get(partner, ())
            if day in days
        ]
        events = {filed.event for filed in (*own, *filings)}
        if any(event not in events for event in articles):
            return False
        if not filings:
            return any(self._is_joint(mine.event, windows) for mine in own)
        return all(
            any(self._is_same_contract(mine, other, windows) for mine in own)
            for other in filings
        )

    def _is_same_contract(
        self, mine: FiledNews, other: FiledNews, windows: Mapping[int, range]
    ) -> bool:
        """적힌 상대가 서로 맞는지. 적지 않은 쪽은 기사로 메운다."""
        if not (mine.is_contract and other.is_contract):
            return False
        named = [filed.partners for filed in (mine, other) if filed.partners]
        if any(partners.isdisjoint(windows) for partners in named):
            return False
        return len(named) == 2 or any(
            self._is_joint(filed.event, windows) for filed in (mine, other)
        )

    def _is_joint(
        self, event: int | None, windows: Mapping[int, range]
    ) -> bool:
        """그 사이에 나온 그 사건의 기사에 두 회사가 함께 나오는지."""
        if event is None:
            return False
        return any(
            all(article.get(place) in days for place, days in windows.items())
            for article in self.articles.get(event, ())
        )


def create_same_events(
    graph: Graph,
    closes: DayCloses,
    filings: Iterable[Filing],
    sources: Iterable[SourceParties],
    at: int,
) -> SameEvents:
    filed_sources: dict[str, SourceParties] = {}
    articles: dict[int, list[ArticleDays]] = defaultdict(list)
    for source in sources:
        if source.disclosure is not None:
            filed_sources[source.disclosure] = source
            continue
        named = _find_places(graph, (*source.subjects, *source.partners))
        parties = np.array(sorted(named), np.int64)
        days = closes.find_sessions(source.published_at, parties)
        articles[source.event].append(
            dict(zip(parties.tolist(), days.tolist(), strict=True))
        )
    return SameEvents(
        filings=_list_filings(graph, closes, filings, filed_sources),
        own_articles=_list_own_articles(graph, closes, at),
        articles=articles,
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_places(graph: Graph, numbers: Iterable[int]) -> frozenset[int]:
    found = (graph.companies.find_by_number(number) for number in numbers)
    return frozenset(place for place in found if place is not None)


def _list_filings(
    graph: Graph,
    closes: DayCloses,
    filings: Iterable[Filing],
    sources: Mapping[str, SourceParties],
) -> dict[int, list[FiledNews]]:
    known = [
        (filing, place)
        for filing in filings
        if (place := graph.companies.find_by_code(filing.company_code))
        is not None
    ]
    days = closes.find_sessions(
        np.array([filing.published_at for filing, _ in known], np.int64),
        np.array([place for _, place in known], np.int64),
    )
    listed: dict[int, list[FiledNews]] = defaultdict(list)
    for (filing, place), day in zip(known, days.tolist(), strict=True):
        source = sources.get(filing.id)
        listed[place].append(
            FiledNews(
                first_day=day,
                last_day=day if filing.is_time_known else day + 1,
                event=None if source is None else source.event,
                partners=(
                    frozenset()
                    if source is None
                    else _find_places(graph, source.partners)
                ),
                is_contract=filing.is_contract,
                is_correction=filing.is_correction,
            )
        )
    return listed


def _list_own_articles(
    graph: Graph, closes: DayCloses, at: int
) -> dict[int, list[tuple[int, int]]]:
    links = graph.event_links
    is_own = (links["role"] == SUBJECT) & (links["company"] >= 0)
    rows = links.keep_valid(np.flatnonzero(is_own & links["is_article"]), at)
    places = links["company"][rows]
    days = closes.find_sessions(links["published_at"][rows], places)
    listed: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for company, day, event in zip(
        places.tolist(),
        days.tolist(),
        links["event"][rows].tolist(),
        strict=True,
    ):
        listed[company].append((day, event))
    return listed
