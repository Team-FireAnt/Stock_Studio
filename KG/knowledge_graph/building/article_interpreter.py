"""기사 하나를 읽고 답을 확인한다. 어느 사건인지는 정하지 않는다 (검증 5, 26).

뻔한 기사는 코드가 빼고, 나머지는 AI가 읽는다. 쓰지 않으므로 정답지를 채점할
때도 쓴다.
"""

from dataclasses import replace
from functools import partial

from knowledge_graph.building.knowledge import Knowledge
from knowledge_graph.company_names import simplify_name
from knowledge_graph.moments import find_day
from knowledge_graph.reading.article_check import CheckedAnswer, NameBook
from knowledge_graph.reading.obvious_skips import find_obvious_skip
from knowledge_graph.reading.people_check import is_known_person
from knowledge_graph.reading.question_desk import OpenQuestion, QuestionDesk
from knowledge_graph.reading.questions import ArticleQuestion, KindChoice
from knowledge_graph.reading.source_texts import find_article_text
from knowledge_graph.readings import Reading
from knowledge_graph.source_rows import Article
from knowledge_graph.storage.event_rows import SourceReference
from knowledge_graph.storage.kind_rows import read_confirmed_kinds
from knowledge_graph.storage.source_reader import read_owner_names


class ArticleInterpreter:
    def __init__(self, knowledge: Knowledge, desk: QuestionDesk) -> None:
        self._knowledge = knowledge
        self._desk = desk

    def read(
        self, article: Article, read_from: str, at: int
    ) -> CheckedAnswer | None:
        """AI가 답하지 않으면 None이다. 나중에 다시 부른다."""
        reason = find_obvious_skip(article.title)
        if reason is not None:
            return CheckedAnswer(skip_reason=reason)
        question = self._create_question(article, read_from, at)
        reference = SourceReference(article=article.id)
        names = self._create_name_book()
        answer = self._desk.read_article(question, reference, names)
        if answer is None:
            return None
        text = question.source_text
        readings = [self._check_people(item, text) for item in answer.readings]
        return replace(answer, readings=tuple(readings))

    def find_open_question(
        self, article: Article, read_from: str, at: int
    ) -> OpenQuestion | None:
        """`read`가 물을 것. 묻지 않아도 되면 None이다."""
        if find_obvious_skip(article.title) is not None:
            return None
        question = self._create_question(article, read_from, at)
        if not self._desk.is_open(question):
            return None
        ask = partial(
            self._desk.read_article,
            question,
            SourceReference(article=article.id),
            self._create_name_book(),
        )
        return OpenQuestion(question.question_hash, ask)

    def _create_question(
        self, article: Article, read_from: str, at: int
    ) -> ArticleQuestion:
        kinds = read_confirmed_kinds(self._knowledge.connection, at)
        return ArticleQuestion(
            read_from=read_from,
            published_on=find_day(article.published_at),
            title=article.title,
            text=find_article_text(article, read_from),
            kinds=tuple(KindChoice(*kind) for kind in kinds),
        )

    def _create_name_book(self) -> NameBook:
        themes = self._knowledge.graph.themes.nodes
        numbers = {simplify_name(theme.name): theme.number for theme in themes}
        return NameBook(self._knowledge.directory, numbers)

    def _check_people(self, reading: Reading, text: str) -> Reading:
        """오너 일가나 대표이사인지 확인할 수 없으면 "애매함"이다."""
        if not reading.people:
            return reading
        companies = self._knowledge.graph.companies
        places = [
            companies.find_by_number(name.number) for name in reading.subjects
        ]
        codes = [
            companies[place].code or ""
            for place in places
            if place is not None
        ]
        owners = read_owner_names(self._knowledge.connection, codes)
        is_known = any(
            is_known_person(person, owners, text) for person in reading.people
        )
        return replace(reading, is_unsure=reading.is_unsure or not is_known)
