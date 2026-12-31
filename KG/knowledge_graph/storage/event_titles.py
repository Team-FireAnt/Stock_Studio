"""사건에 붙은 기사와 공시의 제목. 사람이 볼 때 쓴다."""

from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.moments import convert_datetime


@dataclass(frozen=True)
class EventTitle:
    """`source`는 "article:12"나 "disclosure:접수번호"다.

    `company`는 공시를 낸 회사의 이름이다. 기사면 None이다.
    """

    event: int
    source: str
    site: str
    company: str | None
    title: str
    published_at: int


def read_event_titles(connection: Connection) -> list[EventTitle]:
    """사건마다 먼저 나온 것부터. 떼어 낸 것은 뺀다."""
    rows = connection.execute(
        "SELECT s.event_id, "
        "CASE WHEN s.article_id IS NULL THEN 'disclosure:' || s.disclosure_id "
        "ELSE 'article:' || s.article_id END, "
        "coalesce(a.source, d.source), c.name, coalesce(a.title, d.title), "
        "coalesce(a.published_at, d.published_at) AS published_at "
        "FROM (SELECT DISTINCT ON (event_id, article_id, disclosure_id) * "
        "      FROM 지식.event_sources "
        "      ORDER BY event_id, article_id, disclosure_id, seq DESC) s "
        "LEFT JOIN 원본.articles a ON a.id = s.article_id "
        "LEFT JOIN 원본.disclosures d ON d.id = s.disclosure_id "
        "LEFT JOIN 지식.companies c ON c.code = d.company_code "
        "WHERE s.status = 'active' "
        "ORDER BY s.event_id, published_at, s.seq"
    ).fetchall()
    return [
        EventTitle(*columns, published_at=convert_datetime(published_at))
        for *columns, published_at in rows
    ]
