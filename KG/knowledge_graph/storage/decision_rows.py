"""기사를 남길지 뺄지 정한 기록 (검증 6, 26, 27)."""

from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.storage.change_writer import ChangeBatch


@dataclass(frozen=True)
class Decision:
    """`skip_reason`이 None이면 남긴 기사다."""

    article: int
    read_from: str
    skip_reason: str | None = None
    is_unsure: bool = False
    duplicate_of: int | None = None


def save_decision(
    batch: ChangeBatch, decided_at: int, decision: Decision
) -> None:
    values = {
        "article_id": decision.article,
        "decided_at": decided_at,
        "read_from": decision.read_from,
        "keep": decision.skip_reason is None,
        "reason": decision.skip_reason,
        "unsure": decision.is_unsure,
        "duplicate_of": decision.duplicate_of,
    }
    batch.save_record("article_decisions", values)


def find_decision(connection: Connection, article: int) -> Decision | None:
    """마지막으로 정한 것. 아직 정하지 않았으면 None."""
    row = connection.execute(
        "SELECT read_from, reason, unsure, duplicate_of "
        "FROM 지식.article_decisions WHERE article_id = %s "
        "ORDER BY id DESC LIMIT 1",
        [article],
    ).fetchone()
    return None if row is None else Decision(article, *row)


def find_copies(connection: Connection, article: int) -> list[Decision]:
    """이 기사를 베낀 것으로 마지막에 정한 기사마다의 기록."""
    rows = connection.execute(
        "SELECT article_id, read_from, reason, unsure, duplicate_of FROM ("
        "  SELECT DISTINCT ON (article_id) * FROM 지식.article_decisions"
        "  WHERE article_id IN (SELECT article_id"
        "    FROM 지식.article_decisions WHERE duplicate_of = %(article)s)"
        "  ORDER BY article_id, id DESC"
        ") AS latest WHERE duplicate_of = %(article)s ORDER BY article_id",
        {"article": article},
    ).fetchall()
    return [Decision(*row) for row in rows]
