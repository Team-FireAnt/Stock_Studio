"""실시간으로 받았는데 아직 `지식`에 넣지 않은 것을 찾는다 (검증 9, 27).

나중에 한꺼번에 받은 옛 자료(live가 거짓)는 여기에 나오지 않는다. 순서가
뒤바뀌면 답이 달라져서, 그때는 처음부터 다시 짓는다.
"""

from dataclasses import dataclass
from datetime import date

from psycopg import Connection

from knowledge_graph.moments import convert_datetime, convert_moment
from knowledge_graph.source_rows import Article, Disclosure, ThemeMember
from knowledge_graph.storage.source_reader import (
    read_articles,
    read_disclosures,
    read_theme_members,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WaitingArticle:
    """`arrived_at`은 읽을 글이 온 때다. 본문이면 본문을 받은 때다."""

    article: Article
    arrived_at: int


def read_waiting_disclosures(
    connection: Connection, since: int
) -> list[Disclosure]:
    """사건도, 못 만든 까닭도 없는 공시. 표가 새로 온 것도 들어 있다."""
    numbers = _read_numbers(
        connection,
        "SELECT d.id FROM 원본.disclosures d "
        "WHERE d.live AND d.received_at >= %s AND NOT EXISTS ("
        "  SELECT FROM 지식.event_sources s WHERE s.disclosure_id = d.id"
        "  AND (s.read_from = 'disclosure' OR d.fields IS NULL)"
        ") AND NOT EXISTS ("
        "  SELECT FROM 지식.unresolved u WHERE u.disclosure_id = d.id"
        ")",
        since,
    )
    return read_disclosures(connection, numbers)


def read_recent_disclosures(
    connection: Connection, since: int
) -> list[Disclosure]:
    """사건으로 만든 공시. 다시 켰을 때 같은 일의 기사와 견준다."""
    numbers = _read_numbers(
        connection,
        "SELECT d.id FROM 원본.disclosures d "
        "WHERE d.live AND d.received_at >= %s AND EXISTS ("
        "  SELECT FROM 지식.event_sources s WHERE s.disclosure_id = d.id"
        ")",
        since,
    )
    return read_disclosures(connection, numbers)


def read_waiting_articles(
    connection: Connection, since: int
) -> list[WaitingArticle]:
    """지금 있는 가장 좋은 글을 아직 읽지 않은 기사. 나온 순서다."""
    rows = connection.execute(
        "SELECT a.id, coalesce(b.fetched_at, a.received_at) "
        "FROM 원본.articles a "
        "LEFT JOIN 원본.article_bodies b ON b.article_id = a.id "
        "WHERE a.live AND a.received_at >= %s AND NOT EXISTS ("
        "  SELECT FROM 지식.article_decisions d"
        "  WHERE d.article_id = a.id AND d.read_from = CASE"
        "    WHEN b.body IS NOT NULL THEN 'body'"
        "    WHEN a.summary <> '' THEN 'summary' ELSE 'title' END"
        ")",
        [convert_moment(since)],
    ).fetchall()
    arrived = {number: convert_datetime(moment) for number, moment in rows}
    return [
        WaitingArticle(article, arrived[article.id])
        for article in read_articles(connection, list(arrived))
    ]


def read_decided_articles(
    connection: Connection, since: int
) -> list[Article]:
    """이미 정한 기사. 다시 켰을 때 베낀 기사를 알아보려고 읽는다."""
    numbers = _read_numbers(
        connection,
        "SELECT a.id FROM 원본.articles a "
        "WHERE a.published_at >= %s AND EXISTS ("
        "  SELECT FROM 지식.article_decisions d WHERE d.article_id = a.id"
        ")",
        since,
    )
    return read_articles(connection, numbers)


def read_articles_without_body(
    connection: Connection, source: str
) -> list[Article]:
    """본문을 기다리는 기사. 제목에서 사건이 나온 것이 앞이다."""
    rows = connection.execute(
        "SELECT a.id FROM 원본.articles a "
        "WHERE a.live AND a.source = %s AND NOT EXISTS ("
        "  SELECT FROM 원본.article_bodies b WHERE b.article_id = a.id"
        ") ORDER BY EXISTS ("
        "  SELECT FROM 지식.event_sources s WHERE s.article_id = a.id"
        ") DESC, a.received_at DESC LIMIT %s",
        [source, _MAX_BODIES],
    ).fetchall()
    numbers = [row[0] for row in rows]
    articles = {item.id: item for item in read_articles(connection, numbers)}
    return [articles[number] for number in numbers]


def read_waiting_reports(
    connection: Connection, since: int
) -> list[Disclosure]:
    """지분이 적힌 보고서 가운데 아무것도 남기지 않은 것."""
    numbers = _read_numbers(
        connection,
        "SELECT d.id FROM 원본.disclosures d "
        "WHERE d.live AND d.received_at >= %s AND EXISTS ("
        "  SELECT FROM 원본.holders h WHERE h.disclosure_id = d.id"
        ") AND NOT EXISTS ("
        "  SELECT FROM 지식.relations r WHERE r.disclosure_id = d.id"
        ") AND NOT EXISTS ("
        "  SELECT FROM 지식.unresolved u WHERE u.disclosure_id = d.id"
        ")",
        since,
    )
    return read_disclosures(connection, numbers)


def read_newest_theme_lists(
    connection: Connection,
) -> dict[tuple[str, date], list[ThemeMember]]:
    """받는 곳마다 마지막으로 받은 날의 목록."""
    rows = connection.execute(
        "SELECT source, max(day) FROM 원본.theme_members GROUP BY source"
    ).fetchall()
    return {
        (source, day): read_theme_members(connection, source, day)
        for source, day in rows
    }


def find_last_received(connection: Connection, source: str) -> int | None:
    """그곳에서 마지막으로 받은 시각. 받은 것이 없으면 None."""
    row = connection.execute(
        "SELECT max(received_at) FROM ("
        "  SELECT received_at FROM 원본.articles WHERE source = %(source)s"
        "  UNION ALL SELECT received_at FROM 원본.disclosures"
        "    WHERE source = %(source)s"
        "  UNION ALL SELECT received_at FROM 원본.theme_members"
        "    WHERE source = %(source)s"
        ") AS received",
        {"source": source},
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return convert_datetime(row[0])


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 한 번에 다 받을 수 없는 수보다 크기만 하면 된다
_MAX_BODIES = 100


def _read_numbers(connection: Connection, query: str, since: int) -> list:
    rows = connection.execute(query, [convert_moment(since)]).fetchall()
    return [row[0] for row in rows]
