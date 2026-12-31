"""실시간으로 받은 것을 처음에 언제 알았는지 (검증 1, 15).

`지식`을 다시 지으면 줄이 모두 새로 생긴다. 그래도 그때 실제로 안 시각은
바뀌지 않아야 해서, 비우기 전에 읽어 둔다.
"""

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from psycopg import Connection

from knowledge_graph.graph.coverage import PRICE
from knowledge_graph.kinds import CO_MENTION, OWNERSHIP
from knowledge_graph.moments import convert_datetime, find_day

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnownTimes:
    """기사와 공시의 열쇠는 번호와, 무엇을 읽었는지(`read_from`)다.

    `merges`는 공시마다 기사의 사건을 모은 때, `holders`는 지분 보고서마다,
    `price_months`는 제때 계산한 달의 첫 거래일마다, `mention_days`는 함께
    언급된 짝을 다시 센 날마다, `themes`는 받은 곳마다 테마를 고친 때 전부다.
    """

    articles: Mapping[tuple[int, str], int] = field(default_factory=dict)
    disclosures: Mapping[tuple[str, str], int] = field(default_factory=dict)
    merges: Mapping[str, int] = field(default_factory=dict)
    holders: Mapping[str, int] = field(default_factory=dict)
    price_months: Mapping[date, int] = field(default_factory=dict)
    mention_days: Mapping[date, int] = field(default_factory=dict)
    themes: Mapping[str, Sequence[int]] = field(default_factory=dict)

    def find_theme_moment(self, source: str, first: int, last: int) -> int:
        """`first`에 받아 `last` 앞에 넣은 목록. 고친 것이 없으면 받은 때다."""
        moments = self.themes.get(source, ())
        place = bisect_left(moments, first)
        is_found = place < len(moments) and moments[place] < last
        return moments[place] if is_found else first


def read_known_times(connection: Connection) -> KnownTimes:
    return KnownTimes(
        articles=_read_pairs(connection, _ARTICLES),
        disclosures=_read_pairs(connection, _DISCLOSURES),
        merges=dict(_read_moments(connection, _MERGES)),
        holders=dict(_read_moments(connection, _HOLDERS, OWNERSHIP)),
        price_months={
            find_day(convert_datetime(starts_at)): moment
            for starts_at, moment in _read_moments(
                connection, _PRICE_MONTHS, PRICE
            )
        },
        mention_days=dict(_read_moments(connection, _MENTIONS, CO_MENTION)),
        themes=_group_moments(_read_moments(connection, _THEMES)),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_ARTICLES = """
SELECT d.article_id, d.read_from, min(d.decided_at)
FROM 지식.article_decisions d
JOIN 원본.articles a ON a.id = d.article_id AND a.live
GROUP BY 1, 2
"""
_DISCLOSURES = """
SELECT s.disclosure_id, s.read_from, min(s.known_at)
FROM 지식.event_sources s
JOIN 원본.disclosures d ON d.id = s.disclosure_id AND d.live
GROUP BY 1, 2
"""
_MERGES = """
SELECT s.disclosure_id, max(e.known_at)
FROM 지식.events e
JOIN 지식.event_sources s ON s.event_id = e.merged_into
JOIN 원본.disclosures d ON d.id = s.disclosure_id AND d.live
GROUP BY 1
"""
_HOLDERS = """
SELECT r.disclosure_id, min(r.known_at)
FROM 지식.relations r
JOIN 지식.relation_kinds k ON k.id = r.kind_id AND k.id = k.seq
JOIN 원본.disclosures d ON d.id = r.disclosure_id AND d.live
WHERE k.name = %s
GROUP BY 1
"""
_PRICE_MONTHS = """
SELECT starts_at, known_at
FROM 지식.coverage
WHERE data = %s AND company_id IS NULL AND coverage_id = seq
  AND known_at > starts_at
"""
# 기사가 들어올 때 고친 것은 그 기사를 읽은 때라서 뺀다
_MENTIONS = """
SELECT (r.known_at AT TIME ZONE 'Asia/Seoul')::date, min(r.known_at)
FROM 지식.relations r
JOIN 지식.relation_kinds k ON k.id = r.kind_id AND k.id = k.seq
JOIN 원본.articles a ON a.id = r.article_id AND a.live
WHERE k.name = %s AND NOT EXISTS (
    SELECT FROM 지식.article_decisions d WHERE d.decided_at = r.known_at
)
GROUP BY 1
"""
_THEMES = """
SELECT DISTINCT t.source, r.known_at
FROM 지식.relations r
JOIN 지식.themes t ON t.id = r.to_theme_id AND t.id = t.seq
WHERE r.relation_id = r.seq OR r.status = 'ended'
ORDER BY 1, 2
"""


def _read_pairs(connection: Connection, query: str) -> dict:
    rows = connection.execute(query).fetchall()
    return {
        (key, read_from): convert_datetime(moment)
        for key, read_from, moment in rows
    }


def _read_moments(
    connection: Connection, query: str, *values: str
) -> list[tuple[Any, int]]:
    rows = connection.execute(query, values).fetchall()
    return [(key, convert_datetime(moment)) for key, moment in rows]


def _group_moments(
    rows: Sequence[tuple[str, int]],
) -> dict[str, list[int]]:
    groups: dict[str, list[int]] = {}
    for source, moment in rows:
        groups.setdefault(source, []).append(moment)
    return groups
