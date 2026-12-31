"""기사 하나를 어떻게 할지 정한다. `지식`의 사건은 건드리지 않는다.

읽은 일마다 이미 아는 사건과 같은 일인지 찾는다 (검증 5, 7, 21, 26, 27).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.building.article_interpreter import ArticleInterpreter
from knowledge_graph.building.event_finder import EventFinder, NewItem
from knowledge_graph.reading.article_check import CheckedAnswer
from knowledge_graph.reading.question_desk import OpenQuestion
from knowledge_graph.reading.source_texts import format_article
from knowledge_graph.readings import Reading
from knowledge_graph.source_rows import Article
from knowledge_graph.storage.event_rows import (
    SourceReference,
    find_source_events,
)


@dataclass(frozen=True)
class Judgement:
    """`events`는 읽은 일마다 붙일 사건이다. None이면 새 사건이다.

    `left_events`는 앞서 제목을 읽고 붙였지만 이제 떼야 할 사건이다.
    """

    answer: CheckedAnswer
    events: tuple[int | None, ...] = ()
    left_events: tuple[int, ...] = ()


class ArticleJudge:
    def __init__(
        self,
        connection: Connection,
        interpreter: ArticleInterpreter,
        finder: EventFinder,
    ) -> None:
        self._connection = connection
        self._interpreter = interpreter
        self._finder = finder

    def judge(
        self, article: Article, read_from: str, at: int
    ) -> Judgement | None:
        """AI가 답하지 않으면 None이다. 나중에 다시 부른다."""
        answer = self._interpreter.read(article, read_from, at)
        if answer is None:
            return None
        if not answer.is_accepted:
            # 믿지 못할 답으로는 아무것도 바꾸지 않는다
            return Judgement(answer)
        reference = SourceReference(article=article.id)
        current = find_source_events(self._connection, reference)
        events = self._find_events(article, answer.readings, current, at)
        left = tuple(event for event in current if event not in events)
        return Judgement(answer, events, left)

    def find_open_questions(
        self, article: Article, read_from: str, at: int
    ) -> list[OpenQuestion]:
        """`judge`가 물을 것 가운데 아직 답을 모르는 것.

        여러 기사의 질문을 한꺼번에 물어 두고 나서 하나씩 넣을 때 쓴다.
        """
        question = self._interpreter.find_open_question(
            article, read_from, at
        )
        if question is not None:
            return [question]
        answer = self._interpreter.read(article, read_from, at)
        reference = SourceReference(article=article.id)
        text, published_at = format_article(article), article.published_at
        items = [
            NewItem(reference, reading, text, published_at)
            for reading in (() if answer is None else answer.readings)
        ]
        return [
            question
            for item in items
            for question in self._finder.find_open_questions(
                item, self._finder.find_candidates(item, at)
            )
        ]

    def _find_events(
        self,
        article: Article,
        readings: Sequence[Reading],
        current: Sequence[int],
        at: int,
    ) -> tuple[int | None, ...]:
        """기사 하나에 적힌 두 일이 한 사건에 함께 붙지 않게 한다."""
        reference = SourceReference(article=article.id)
        text, published_at = format_article(article), article.published_at
        own = [
            event
            for event in current
            if self._finder.is_only_source(event, reference)
        ]
        found: list[int | None] = []
        for reading in readings:
            item = NewItem(reference, reading, text, published_at)
            taken = [event for event in found if event is not None]
            event = self._finder.find_same(item, at, taken)
            if event is None and own:
                # 이 기사만 붙어 있던 사건은 다시 읽은 대로 고친다
                event = own.pop(0)
            found.append(event)
        return tuple(found)
