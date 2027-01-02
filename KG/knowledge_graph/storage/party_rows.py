"""사건에 붙은 글마다, 거기 적힌 당사자를 읽는다 (검증 1, 4).

계약 상대는 `지식.event_links`에 잇지 않으므로 글을 읽은 결과에서 꺼낸다.
"""

from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.moments import convert_moment


@dataclass(frozen=True)
class SourceParties:
    """`disclosure`가 None이면 기사다. 회사는 모두 DB의 번호다."""

    event: int
    disclosure: str | None
    published_at: int
    subjects: tuple[int, ...]
    partners: tuple[int, ...]


def read_source_parties(
    connection: Connection, at: int
) -> list[SourceParties]:
    """`at`에 붙어 있던 것만. 베낀 기사는 원래 기사로 센다."""
    rows = connection.execute(
        "SELECT latest.event_id, latest.disclosure_id, "
        "(extract(epoch FROM coalesce(a.published_at, d.published_at)) "
        "* 1000000)::bigint, "
        "jsonb_path_query_array(latest.reading, '$.subjects[*][0]'), "
        "latest.reading->'partners' "
        "FROM ("
        "  SELECT DISTINCT ON (event_id, article_id, disclosure_id) *"
        "  FROM 지식.event_sources WHERE known_at <= %s"
        "  ORDER BY event_id, article_id, disclosure_id, seq DESC"
        ") AS latest "
        "LEFT JOIN 원본.articles a ON a.id = latest.article_id "
        "LEFT JOIN 원본.disclosures d ON d.id = latest.disclosure_id "
        "WHERE latest.status = 'active' AND latest.duplicate_of IS NULL "
        "ORDER BY latest.seq",
        [convert_moment(at)],
    ).fetchall()
    return [
        SourceParties(event, disclosure, moment, tuple(subjects), tuple(named))
        for event, disclosure, moment, subjects, named in rows
    ]
