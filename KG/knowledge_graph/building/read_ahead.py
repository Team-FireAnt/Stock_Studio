"""다시 짓기 전에, 답이 없는 질문을 나란히 미리 물어 둔다 (검증 5).

지을 때는 시간 순서대로 하나씩 넣어야 해서, 그때 물으면 기사 수만큼 기다린다.
"""

from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import Executor, wait

from knowledge_graph.building.builders import create_builders
from knowledge_graph.building.contract_book import ContractBook
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.reading.duplicates import find_best_text
from knowledge_graph.reading.question_desk import OpenQuestion, QuestionDesk
from knowledge_graph.source_rows import Article

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def read_ahead(
    workspace: Workspace,
    desk: QuestionDesk,
    articles: Sequence[Article],
    pool: Executor,
) -> int:
    """물어본 수를 돌려준다. 답이 오면 그 답으로 물을 것이 또 생긴다."""
    return ask_together(_find_questions(workspace, desk, articles), pool)


def ask_together(questions: Iterable[OpenQuestion], pool: Executor) -> int:
    """같은 질문은 한 번만 묻고, 다 묻고 나서 물어본 수를 돌려준다."""
    different = {question.key: question for question in questions}
    futures = [pool.submit(item.ask) for item in different.values()]
    for future in wait(futures).done:
        # 답하지 않은 것 말고 다른 까닭으로 실패했으면 여기서 드러난다
        future.result()
    return len(futures)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_questions(
    workspace: Workspace, desk: QuestionDesk, articles: Sequence[Article]
) -> Iterator[OpenQuestion]:
    builder = create_builders(workspace, ContractBook(), desk).articles
    for article in articles:
        read_from = find_best_text(article)[0]
        at = article.published_at
        yield from builder.find_open_questions(article, read_from, at)
