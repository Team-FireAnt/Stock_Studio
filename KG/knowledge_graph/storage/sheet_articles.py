"""정답지에 올릴 기사를 고른다(명세 5.7의 1번)."""

from collections.abc import Sequence

from psycopg import Connection


def pick_articles(
    connection: Connection,
    used: Sequence[int],
    seed: int,
    count: int,
    is_unread_allowed: bool,
) -> list[int]:
    """아무거나 고르지만 `seed`가 같으면 같은 것을 고른다.

    베낀 기사는 따로 읽지 않으므로 뺀다. 읽었는데 믿지 못한 것은 넣는다.
    """
    rows = connection.execute(
        "SELECT a.id FROM 원본.articles a LEFT JOIN LATERAL ("
        "  SELECT duplicate_of, true AS is_decided"
        "  FROM 지식.article_decisions WHERE article_id = a.id"
        "  ORDER BY id DESC LIMIT 1"
        ") decision ON true "
        "WHERE a.id <> ALL(%(used)s) AND decision.duplicate_of IS NULL AND ("
        "  %(is_unread_allowed)s OR decision.is_decided OR EXISTS ("
        "    SELECT FROM 지식.ai_answers"
        "    WHERE article_id = a.id AND answer IS NOT NULL)"
        ") ORDER BY md5(%(seed)s || ':' || a.id) LIMIT %(count)s",
        {
            "used": list(used),
            "seed": str(seed),
            "count": count,
            "is_unread_allowed": is_unread_allowed,
        },
    ).fetchall()
    return [number for (number,) in rows]
