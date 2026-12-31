"""기사를 읽는 AI의 약속. 진짜 AI와 시험용 규칙이 같은 모양으로 답한다."""

from dataclasses import dataclass
from typing import Protocol

from knowledge_graph.reading.questions import (
    ArticleQuestion,
    SameEventQuestion,
)


@dataclass(frozen=True)
class ReaderAnswer:
    """`text`는 답한 JSON 글자 그대로, `model`은 실제로 답한 AI다."""

    text: str
    model: str


class ArticleReader(Protocol):
    """답이 맞는지는 코드가 확인한다. 답을 받지 못하면 ReaderError다."""

    @property
    def models(self) -> tuple[str, ...]:
        """답할 수 있는 AI들. 먼저 물어보는 것이 앞이다.

        여기에 있는 AI가 한 번 답한 질문은 다시 묻지 않는다. 빼면 그 AI가
        답했던 질문을 다시 묻는다.
        """
        ...

    def read_article(self, question: ArticleQuestion) -> ReaderAnswer: ...

    def compare_events(self, question: SameEventQuestion) -> ReaderAnswer: ...
