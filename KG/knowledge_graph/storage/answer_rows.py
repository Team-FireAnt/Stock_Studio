"""AI의 답을 적어 두고 같은 질문은 다시 묻지 않는다(명세 5.2)."""

from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.moments import convert_moment
from knowledge_graph.storage.event_rows import SourceReference


@dataclass(frozen=True)
class AnswerRow:
    """`answer`는 답한 글자 그대로다. 답하지 않았으면 None이다.

    받아들였어도 일부를 버렸으면 `reject_reason`에 까닭이 있다.
    """

    question_hash: str
    model: str
    asked_at: int
    source: SourceReference
    answer: str | None
    is_accepted: bool
    reject_reason: str | None


def save_answer(connection: Connection, row: AnswerRow) -> None:
    connection.execute(
        "INSERT INTO 지식.ai_answers (question_hash, model, asked_at,"
        " article_id, disclosure_id, answer, accepted, reject_reason)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [
            row.question_hash,
            row.model,
            convert_moment(row.asked_at),
            row.source.article,
            row.source.disclosure,
            row.answer,
            row.is_accepted,
            row.reject_reason,
        ],
    )


def find_answer(
    connection: Connection, question_hash: str, models: Sequence[str]
) -> str | None:
    """앞에 받은 답. 답하지 않았던 것은 다시 물을 수 있게 None이다."""
    row = connection.execute(
        "SELECT answer FROM 지식.ai_answers "
        "WHERE question_hash = %s AND model = ANY(%s) "
        "AND answer IS NOT NULL ORDER BY id LIMIT 1",
        [question_hash, list(models)],
    ).fetchone()
    return None if row is None else row[0]


def has_only_failed(
    connection: Connection, question_hash: str, count: int, since: int
) -> bool:
    """`since` 뒤로, 다른 질문에는 답하면서 이것에만 `count`번 답하지 않았는가.

    AI가 통째로 답하지 않는 동안에는 거짓이다. 다시 붙으면 물어봐야 한다.
    """
    row = connection.execute(
        "WITH failed AS ("
        "  SELECT count(*) AS count, min(asked_at) AS first_at"
        "  FROM 지식.ai_answers WHERE question_hash = %s AND answer IS NULL"
        "  AND asked_at >= %s"
        ") SELECT failed.count >= %s AND EXISTS ("
        "  SELECT FROM 지식.ai_answers"
        "  WHERE answer IS NOT NULL AND asked_at > failed.first_at"
        ") FROM failed",
        [question_hash, convert_moment(since), count],
    ).fetchone()
    return row is not None and row[0]
