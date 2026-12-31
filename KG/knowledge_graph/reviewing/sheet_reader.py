"""정답지의 기사를 지금의 규칙으로 읽는다. `지식`의 사건은 건드리지 않는다."""

from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor

from knowledge_graph.building.article_interpreter import ArticleInterpreter
from knowledge_graph.building.knowledge import Knowledge
from knowledge_graph.building.read_ahead import ask_together
from knowledge_graph.reading.article_check import CheckedAnswer
from knowledge_graph.reading.duplicates import find_best_text
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.readings import FoundName
from knowledge_graph.reviewing.answer_sheet import SheetAnswer, SheetEvent
from knowledge_graph.source_rows import Article


class SheetReader:
    """`at`은 읽는 때다. 그때까지 확인된 종류로 읽는다."""

    def __init__(
        self, knowledge: Knowledge, desk: QuestionDesk, at: int
    ) -> None:
        self._graph = knowledge.graph
        self._interpreter = ArticleInterpreter(knowledge, desk)
        self._at = at

    def ask(self, articles: Sequence[Article], worker_count: int) -> int:
        """답이 없는 것을 나란히 묻고, 몇 개를 물었는지 돌려준다."""
        found = [
            self._interpreter.find_open_question(
                article, find_best_text(article)[0], self._at
            )
            for article in articles
        ]
        questions = [item for item in found if item is not None]
        with ThreadPoolExecutor(worker_count, "reader") as pool:
            return ask_together(questions, pool)

    def read(self, article: Article) -> SheetAnswer | None:
        """받아 둔 답이 없으면 None이다. 믿지 못할 답이면 빈 것이다."""
        read_from = find_best_text(article)[0]
        answer = self._interpreter.read(article, read_from, self._at)
        return None if answer is None else self._convert(answer)

    def _convert(self, answer: CheckedAnswer) -> SheetAnswer:
        return SheetAnswer(
            skip=answer.skip_reason,
            events=tuple(
                SheetEvent(
                    kind=reading.kind,
                    stage=reading.stage,
                    companies=(
                        *self._find_companies(reading.subjects),
                        *reading.unlisted_names,
                    ),
                    themes=self._find_themes(reading.themes),
                )
                for reading in answer.readings
            ),
        )

    def _find_companies(self, found: Iterable[FoundName]) -> tuple[str, ...]:
        companies = self._graph.companies
        places = [companies.find_by_number(name.number) for name in found]
        return tuple(
            companies[place].name for place in places if place is not None
        )

    def _find_themes(self, found: Iterable[FoundName]) -> tuple[str, ...]:
        themes = self._graph.themes
        places = [themes.find_by_number(name.number) for name in found]
        return tuple(
            themes[place].name for place in places if place is not None
        )
