"""한 작업대에서 함께 쓰는 만드는 것들을 짝 맞춰 만든다."""

from dataclasses import dataclass

from knowledge_graph.building.article_builder import ArticleBuilder
from knowledge_graph.building.article_interpreter import ArticleInterpreter
from knowledge_graph.building.article_judge import ArticleJudge
from knowledge_graph.building.contract_book import ContractBook
from knowledge_graph.building.disclosure_builder import DisclosureBuilder
from knowledge_graph.building.event_builder import EventBuilder
from knowledge_graph.building.event_finder import EventFinder
from knowledge_graph.building.issue_builder import IssueBuilder
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.reading.question_desk import QuestionDesk


@dataclass(frozen=True)
class Builders:
    contracts: ContractBook
    events: EventBuilder
    disclosures: DisclosureBuilder
    articles: ArticleBuilder


def create_builders(
    workspace: Workspace, book: ContractBook, desk: QuestionDesk
) -> Builders:
    """`book`은 지금까지 안 계약이다. 처음부터 지을 때는 비어 있다."""
    events = EventBuilder(workspace, IssueBuilder(workspace))
    finder = EventFinder(workspace, desk)
    interpreter = ArticleInterpreter(workspace, desk)
    judge = ArticleJudge(workspace.connection, interpreter, finder)
    return Builders(
        contracts=book,
        events=events,
        disclosures=DisclosureBuilder(workspace, book, events, finder),
        articles=ArticleBuilder(workspace, events, judge),
    )
