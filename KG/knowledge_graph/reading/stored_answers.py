"""AI에게 새로 묻지 않고, 앞에 받아 둔 답만 쓰게 하는 읽기.

열쇠가 없거나, 있던 답으로 `지식`을 다시 짓기만 할 때 쓴다. 답이 없는 기사는
읽지 않은 채로 남는다.
"""

from collections.abc import Sequence

from knowledge_graph.errors import ReaderAbsentError
from knowledge_graph.reading.article_reader import ReaderAnswer
from knowledge_graph.reading.questions import (
    ArticleQuestion,
    SameEventQuestion,
)


class StoredAnswerReader:
    """`models`는 답을 믿고 쓸 AI다."""

    def __init__(self, models: Sequence[str]) -> None:
        self._models = tuple(models)

    @property
    def models(self) -> tuple[str, ...]:
        return self._models

    def read_article(self, question: ArticleQuestion) -> ReaderAnswer:
        raise ReaderAbsentError(
            f"article {question.question_hash}: expected a stored answer"
        )

    def compare_events(self, question: SameEventQuestion) -> ReaderAnswer:
        raise ReaderAbsentError(
            f"same event {question.question_hash}: expected a stored answer"
        )
