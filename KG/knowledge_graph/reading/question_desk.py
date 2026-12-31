"""AI에게 묻고, 답을 확인하고, 적어 둔다 (검증 5, 6).

AI가 답하지 않거나 틀린 답을 하면 까닭을 적고 넘어간다. 기사 하나 때문에
다음 기사가 멈추지 않는다.
"""

from collections.abc import Callable
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.clock import now
from knowledge_graph.errors import ReaderAbsentError, ReaderError
from knowledge_graph.reading.article_check import (
    CheckedAnswer,
    NameBook,
    check_article_answer,
)
from knowledge_graph.reading.article_reader import ArticleReader, ReaderAnswer
from knowledge_graph.reading.questions import (
    ArticleQuestion,
    SameEventQuestion,
)
from knowledge_graph.reading.same_event_check import check_same_event_answer
from knowledge_graph.storage.answer_rows import (
    AnswerRow,
    find_answer,
    has_only_failed,
    save_answer,
)
from knowledge_graph.storage.event_rows import SourceReference


@dataclass(frozen=True)
class OpenQuestion:
    """아직 답을 모르는 질문. `ask`는 다른 스레드에서 불러도 된다."""

    key: str
    ask: Callable[[], object]


class QuestionDesk:
    """`connection`은 답을 적는 연결이다.

    사건을 넣는 묶음과 다른 연결을 주면, 그 묶음이 실패해도 받은 답은 남는다.
    `give_up_count`번 답하지 않은 질문은 더 묻지 않는다. 사람이 시켜서 다시
    묻는 것이면 `since`를 주어 그 전에 실패한 것은 세지 않는다.
    """

    def __init__(
        self,
        connection: Connection,
        reader: ArticleReader,
        give_up_count: int,
        since: int = 0,
    ) -> None:
        self._connection = connection
        self._reader = reader
        self._give_up_count = give_up_count
        self._since = since

    def is_open(self, question: ArticleQuestion | SameEventQuestion) -> bool:
        """답을 받지 못했고 아직 물어볼 만한가."""
        is_known = self._find_known(question) is not None
        return not is_known and not self._has_given_up(question)

    def read_article(
        self,
        question: ArticleQuestion,
        source: SourceReference,
        names: NameBook,
    ) -> CheckedAnswer | None:
        """답하지 않았으면 None. 틀린 답이면 `is_accepted`가 거짓이다."""
        known = self._find_known(question)
        if known is not None:
            return check_article_answer(known, question, names)
        if self._has_given_up(question):
            return CheckedAnswer(problems=("no answer after several tries",))
        answer = self._ask(self._reader.read_article, question, source)
        if answer is None:
            return None
        checked = check_article_answer(answer.text, question, names)
        problem = "; ".join(checked.problems)
        self._save(question, source, answer, checked.is_accepted, problem)
        return checked

    def is_same_event(
        self, question: SameEventQuestion, source: SourceReference
    ) -> bool:
        """답하지 않았거나 믿지 못할 답이면 같지 않은 것으로 본다."""
        known = self._find_known(question)
        if known is not None:
            return check_same_event_answer(known, question).is_same
        if self._has_given_up(question):
            return False
        answer = self._ask(self._reader.compare_events, question, source)
        if answer is None:
            return False
        checked = check_same_event_answer(answer.text, question)
        is_accepted = checked.problem is None
        self._save(
            question, source, answer, is_accepted, checked.problem or ""
        )
        return checked.is_same

    def _find_known(
        self, question: ArticleQuestion | SameEventQuestion
    ) -> str | None:
        """앞에 받은 답. 같은 질문은 다시 묻지 않는다."""
        return find_answer(
            self._connection, question.question_hash, self._reader.models
        )

    def _has_given_up(
        self, question: ArticleQuestion | SameEventQuestion
    ) -> bool:
        return has_only_failed(
            self._connection,
            question.question_hash,
            self._give_up_count,
            self._since,
        )

    def _ask[Question: ArticleQuestion | SameEventQuestion](
        self,
        ask: Callable[[Question], ReaderAnswer],
        question: Question,
        source: SourceReference,
    ) -> ReaderAnswer | None:
        """답하지 않은 것도 까닭과 함께 적는다."""
        try:
            return ask(question)
        except ReaderAbsentError:
            return None
        except ReaderError as error:
            self._save(question, source, None, False, f"no answer: {error}")
            return None

    def _save(
        self,
        question: ArticleQuestion | SameEventQuestion,
        source: SourceReference,
        answer: ReaderAnswer | None,
        is_accepted: bool,
        problem: str,
    ) -> None:
        first_model = self._reader.models[0]
        row = AnswerRow(
            question_hash=question.question_hash,
            model=first_model if answer is None else answer.model,
            asked_at=now(),
            source=source,
            answer=None if answer is None else answer.text,
            is_accepted=is_accepted,
            reject_reason=problem or None,
        )
        save_answer(self._connection, row)
