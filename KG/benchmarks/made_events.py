"""지어낸 사건과 뉴스 (검증 20).

계약 공시는 하나가 사건 하나가 되고, 정정과 해지는 그 사건의 새 줄이 된다.
뉴스는 제목만 읽었을 때 한 줄, 본문을 확인하고 한 줄이 생긴다.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from made_companies import CompanyPool
from made_relations import Columns

from knowledge_graph.graph.graph import MENTIONED, NOTHING, SUBJECT
from knowledge_graph.kinds import STAGE_CANCELLED, STAGE_CONFIRMED, STAGES
from knowledge_graph.moments import DAY, HOUR, SECOND
from knowledge_graph.storage.graph_rows import CHECKED_BY, SITES

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EventSize:
    """뉴스 사건의 수. 계약 사건은 계약 수와 같다."""

    news: int = 10_000


@dataclass(frozen=True)
class MadeEvents:
    """`event`는 계약 사건이 먼저, 뉴스 사건이 뒤다. 0부터 센다."""

    events: Columns
    event_sources: Columns
    event_links: Columns
    issues: Columns
    score_batches: Columns


class EventMaker:
    def __init__(
        self, random: np.random.Generator, pool: CompanyPool, now: int
    ) -> None:
        self._random = random
        self._pool = pool
        self._now = now

    def create(
        self, contracts: Columns, news_count: int, theme_count: int
    ) -> MadeEvents:
        news = self._choose_news(news_count, theme_count)
        offset = int(contracts["relation"].max()) + 1
        disclosed = _create_disclosed(contracts)
        reported = self._create_reported(news, offset)
        return MadeEvents(
            **{
                name: _join(disclosed.get(name), reported[name])
                for name in reported
            }
        )

    def _choose_news(self, count: int, theme_count: int) -> "_News":
        """열에 하나 반은 정책이나 세상일이라 주인공이 테마다."""
        first = self._now - 362 * DAY
        is_theme = self._random.random(count) < 0.15
        companies = self._pool.choose(count, _NEWS_SLOPE)
        themes = self._random.integers(0, theme_count, count)
        return _News(
            known_at=np.sort(self._random.integers(first, self._now, count)),
            company=np.where(is_theme, NOTHING, companies),
            theme=np.where(is_theme, themes, NOTHING),
        )

    def _create_reported(
        self, news: "_News", offset: int
    ) -> dict[str, Columns]:
        articles = self._create_articles(news)
        issues = self._create_issues(news)
        for columns in (articles, issues):
            columns["event"] = columns["event"] + offset
        return {
            "events": self._create_news_rows(news, offset),
            "event_sources": articles,
            "event_links": self._create_news_links(news, articles, offset),
            "issues": issues,
            "score_batches": {
                "event": np.arange(len(news.known_at)) + offset,
                "known_at": news.known_at,
                "company": news.company,
            },
        }

    def _create_news_rows(self, news: "_News", offset: int) -> Columns:
        """본문까지 확인하는 데 몇 초가 걸린다."""
        count = len(news.known_at)
        event = np.repeat(np.arange(count), 2)
        is_checked = np.tile([False, True], count)
        waited = np.repeat(self._random.integers(3, 12, count), 2) * SECOND
        kinds = self._random.integers(0, _KIND_COUNT, count)
        return {
            "event": event + offset,
            "known_at": news.known_at[event] + is_checked * waited,
            "kind": kinds[event],
            "stage": self._random.integers(0, len(STAGES), count)[event],
            "is_checked": is_checked,
            "checked_by": np.where(is_checked, CHECKED_BY.index("body"), -1),
            "is_live": np.ones(count * 2, bool),
        }

    def _create_articles(self, news: "_News") -> dict[str, np.ndarray]:
        """기사 여섯에 하나는 베낀 것이라 첫 기사가 원래 기사다."""
        counts = 1 + self._random.poisson(1.5, len(news.known_at))
        event = np.repeat(np.arange(len(counts)), counts)
        starts = np.cumsum(counts) - counts
        is_first = np.arange(len(event)) == starts[event]
        waited = self._random.exponential(8 * HOUR, len(event))
        waited = np.where(is_first, 0, waited.astype(np.int64))
        source = _FIRST_ARTICLE + np.arange(len(event))
        is_copy = ~is_first & (self._random.random(len(event)) < 1 / 6)
        known_at = np.minimum(news.known_at[event] + waited, self._now)
        return {
            "event": event,
            "known_at": known_at,
            "source": source,
            "origin": np.where(is_copy, source[starts[event]], source),
            "is_article": np.ones(len(event), bool),
            "published_at": known_at - 5 * SECOND,
            "site": np.full(len(event), SITES.index("ls")),
        }

    def _create_news_links(
        self, news: "_News", articles: Columns, offset: int
    ) -> Columns:
        """기사마다 주인공을 잇고, 다섯에 둘은 함께 나온 회사도 잇는다."""
        places = articles["event"] - offset
        others = self._pool.choose(len(places), 0.5)
        is_linked = (self._random.random(len(places)) < 0.4) & (
            others != news.company[places]
        )
        shared = ("event", "known_at", "source", "is_article")
        names = (*shared, "published_at", "site")
        subject = {
            **{name: articles[name] for name in names},
            "company": news.company[places],
            "theme": news.theme[places],
            "role": np.full(len(places), SUBJECT),
        }
        count = int(is_linked.sum())
        mentioned = {
            **{name: articles[name][is_linked] for name in names},
            "company": others[is_linked],
            "theme": np.full(count, NOTHING),
            "role": np.full(count, MENTIONED),
        }
        return _join(subject, mentioned)

    def _create_issues(self, news: "_News") -> dict[str, np.ndarray]:
        """같은 회사의 이어진 사건 가운데 열에 넷을 앞 사건과 잇는다."""
        rows = np.flatnonzero(news.company != NOTHING)
        rows = rows[np.lexsort((news.known_at[rows], news.company[rows]))]
        is_next = np.zeros(len(rows), bool)
        is_next[1:] = news.company[rows[1:]] == news.company[rows[:-1]]
        is_next &= self._random.random(len(rows)) < 0.4
        issue = np.cumsum(~is_next) - 1
        lengths = np.bincount(issue)
        starts = np.cumsum(lengths) - lengths
        order = np.arange(len(rows)) - starts[issue] + 1
        is_kept = lengths[issue] > 1
        # 이슈는 두 번째 사건이 왔을 때 생기고, 그때 첫 사건도 함께 들어간다
        known_at = news.known_at[rows]
        known_at = np.where(order == 1, np.roll(known_at, -1), known_at)
        _, issue = np.unique(issue[is_kept], return_inverse=True)
        return {
            "issue": issue,
            "event": rows[is_kept],
            "known_at": known_at[is_kept],
            "order": order[is_kept],
        }


def create_scores(
    random: np.random.Generator, batches: Columns, company_count: int
) -> dict[str, np.ndarray]:
    """묶음마다 가까운 종목 표를 가득 채운 점수. 한 줄이 회사 하나다.

    주인공 회사가 있으면 맨 앞에 1점으로 들어가고, 거기서부터 고르게 띄어
    고른다. 그래야 주인공이 두 번 나오지 않는다.
    """
    count = len(batches["event"])
    order = np.arange(_SCORE_COUNT)
    steps = np.array(_STEPS)[random.integers(0, len(_STEPS), count)]
    has_subject = batches["company"] != NOTHING
    others = random.integers(0, company_count, count)
    first = np.where(has_subject, batches["company"], others)
    companies = (first[:, None] + order * steps[:, None]) % company_count
    scores = np.sort(random.uniform(0.05, 0.95, companies.shape))[:, ::-1]
    scores[:, 0] = np.where(has_subject, 1.0, scores[:, 0])
    other_ranks = order + 1 - has_subject[:, None]
    hops = np.where(order < _SCORE_COUNT // 2, 1, 2)
    return {
        "batch": np.repeat(np.arange(count), _SCORE_COUNT),
        "company": companies.ravel(),
        "score": scores.ravel(),
        "rank": np.tile(order + 1, count),
        "rank_without_subject": np.where(
            other_ranks == 0, -1, other_ranks
        ).ravel(),
        "hops": np.where(other_ranks == 0, 0, hops).ravel(),
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_KIND_COUNT = 15
_NEWS_SLOPE = 0.8
_FIRST_ARTICLE = 5_000_001
_FIRST_DISCLOSURE = 9_000_001
# 주인공 하나와 near_table_size곳
_SCORE_COUNT = 51
# 회사 수와 서로 나누어떨어지지 않아 한 묶음에 같은 회사가 두 번 안 나온다
_STEPS = (7, 11, 13, 17, 19, 23, 29, 31)


@dataclass(frozen=True)
class _News:
    """뉴스 사건마다 하나. 주인공이 테마면 `company`가 -1이다."""

    known_at: np.ndarray
    company: np.ndarray
    theme: np.ndarray


def _create_disclosed(contracts: Columns) -> Mapping[str, Columns]:
    """공급계약의 줄마다 공시가 하나씩 있다. 해지는 취소 단계다."""
    count = len(contracts["known_at"])
    event, known_at = contracts["relation"], contracts["known_at"]
    first = np.unique(event, return_index=True)[1]
    source = {
        "event": event,
        "known_at": known_at,
        "source": _FIRST_DISCLOSURE + np.arange(count),
        "is_article": np.zeros(count, bool),
        "published_at": known_at - 60 * SECOND,
        "site": np.full(count, SITES.index("dart")),
    }
    return {
        "events": {
            "event": event,
            "known_at": known_at,
            "kind": np.zeros(count, np.int64),
            "stage": np.where(
                contracts["is_active"],
                STAGES.index(STAGE_CONFIRMED),
                STAGES.index(STAGE_CANCELLED),
            ),
            "is_checked": np.ones(count, bool),
            "checked_by": np.full(count, CHECKED_BY.index("disclosure")),
            "is_live": np.zeros(count, bool),
        },
        "event_sources": {**source, "origin": source["source"]},
        "event_links": {
            **source,
            "company": contracts["from_company"],
            "theme": np.full(count, NOTHING),
            "role": np.full(count, SUBJECT),
        },
        "score_batches": {
            "event": event[first],
            "known_at": known_at[first],
            "company": contracts["from_company"][first],
        },
    }


def _join(first: Columns | None, second: Columns) -> dict[str, np.ndarray]:
    if first is None:
        return dict(second)
    return {
        name: np.concatenate((first[name], second[name])) for name in second
    }
