"""정답지를 만들고 다시 맞혀 보는 명령(명세 5.7) (검증 5).

`지식`에는 AI의 답만 적으므로 builder를 켜 둔 채 써도 된다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from psycopg import Connection

from knowledge_graph.building.knowledge import Knowledge
from knowledge_graph.errors import GraphError
from knowledge_graph.reading.article_reader import ArticleReader
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reviewing.answer_sheet import (
    BUNDLE_SIZE,
    HELD_BACK_COUNT,
    AnswerSheet,
    SheetAnswer,
    SheetArticle,
    SheetBundle,
    read_answer_sheet,
    write_answer_sheet,
)
from knowledge_graph.reviewing.score_texts import describe_scores
from knowledge_graph.reviewing.sheet_reader import SheetReader
from knowledge_graph.reviewing.sheet_scores import AnswerComparer, BundleScore
from knowledge_graph.source_rows import Article
from knowledge_graph.storage.graph_rows import open_snapshot
from knowledge_graph.storage.sheet_articles import pick_articles
from knowledge_graph.storage.source_reader import (
    has_only_sample,
    read_articles,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScoreDesk:
    """`path`는 정답지의 자리, `is_asking`이면 답이 없는 기사를 새로 묻는다."""

    connection: Connection
    reader: ArticleReader
    path: Path
    at: int
    is_asking: bool = False


def add_bundle(desk: ScoreDesk) -> list[str]:
    """새 기사 한 묶음을 읽어 초안을 만든다. 사람이 고쳐야 쓸 수 있다."""
    sheet = read_answer_sheet(desk.path)
    number = len(sheet.bundles) + 1
    articles = _pick_new_articles(desk, sheet, number)
    readings = _read_together(desk, _load_knowledge(desk), articles)
    bundle = _create_draft(number, articles, readings)
    write_answer_sheet(
        desk.path, AnswerSheet(bundles=(*sheet.bundles, bundle))
    )
    return [
        *_warn_about_data(desk.connection),
        f"{desk.path}에 묶음 {number}번(기사 {BUNDLE_SIZE}개)을 더했다.",
        "right에 적힌 것이 지금 읽은 답이다. 기사를 보고 틀린 것을 고친 뒤 "
        "checked_by에 이름을 적는다. readings는 고치지 않는다.",
    ]


def score_sheet(desk: ScoreDesk) -> list[str]:
    """정답지 전체를 다시 맞혀 본다."""
    sheet = read_answer_sheet(desk.path)
    checked = [bundle for bundle in sheet.bundles if bundle.checked_by]
    if not checked:
        raise GraphError(
            f"{desk.path}: expected a bundle with checked_by but found none. "
            "make one with --new-bundle and correct it first"
        )
    knowledge = _load_knowledge(desk)
    current = _read_again(desk, knowledge, checked)
    scores = _score_bundles(desk, knowledge, checked, current)
    write_answer_sheet(desk.path, _add_readings(sheet, current))
    pass_rate = knowledge.graph.parameters.find(desk.at).reading_pass_rate
    waiting = [item.number for item in sheet.bundles if not item.checked_by]
    return [
        *_warn_about_data(desk.connection),
        *describe_scores(scores, waiting, pass_rate),
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

type _Readings = Mapping[int, SheetAnswer | None]


def _pick_new_articles(
    desk: ScoreDesk, sheet: AnswerSheet, number: int
) -> list[Article]:
    """앞의 묶음에 없던 기사. 읽지 않은 것은 새로 물을 때만 고른다."""
    used = [
        item.article for bundle in sheet.bundles for item in bundle.articles
    ]
    picked = pick_articles(
        desk.connection, used, number, BUNDLE_SIZE, desk.is_asking
    )
    if len(picked) < BUNDLE_SIZE:
        raise GraphError(
            f"answer sheet: expected {BUNDLE_SIZE} new articles that were "
            f"read but found {len(picked)}. --ask also takes unread ones"
        )
    return _find_articles(desk.connection, picked)


def _find_articles(
    connection: Connection, numbers: Sequence[int]
) -> list[Article]:
    """준 순서대로."""
    articles = {item.id: item for item in read_articles(connection, numbers)}
    missing = sorted(set(numbers) - set(articles))
    if missing:
        raise GraphError(
            f"answer sheet: expected articles of this database but it has no "
            f"{missing[:5]}"
        )
    return [articles[number] for number in numbers]


def _load_knowledge(desk: ScoreDesk) -> Knowledge:
    """builder가 쓰고 있어도 한 순간의 모습으로 읽는다."""
    with open_snapshot(desk.connection):
        return Knowledge(desk.connection, desk.at)


def _read_together(
    desk: ScoreDesk, knowledge: Knowledge, articles: Sequence[Article]
) -> _Readings:
    """기사의 번호마다 지금 읽은 것."""
    parameters = knowledge.graph.parameters.find(desk.at)
    questions = QuestionDesk(
        desk.connection,
        desk.reader,
        parameters.reader_give_up_count,
        since=desk.at,
    )
    reader = SheetReader(knowledge, questions, desk.at)
    if desk.is_asking:
        reader.ask(articles, parameters.reader_worker_count)
    return {article.id: reader.read(article) for article in articles}


def _create_draft(
    number: int, articles: Sequence[Article], readings: _Readings
) -> SheetBundle:
    """아무거나 고른 순서의 앞쪽 몇 개를 따로 빼 둔다."""
    unread = [article for article, answer in readings.items() if answer is None]
    if unread:
        raise GraphError(
            f"answer sheet: expected answers for {BUNDLE_SIZE} articles but "
            f"{len(unread)} have none. run again with --ask"
        )
    drafts = [
        SheetArticle(
            article=article.id,
            title=article.title,
            link=article.link,
            is_held_back=place < HELD_BACK_COUNT,
            right=reading,
            readings=(reading,),
        )
        for place, article in enumerate(articles)
        if (reading := readings[article.id]) is not None
    ]
    return SheetBundle(number=number, checked_by=None, articles=tuple(drafts))


def _warn_about_data(connection: Connection) -> Sequence[str]:
    if not has_only_sample(connection):
        return ()
    return (
        "주의: 지어낸 기사를 정해 둔 규칙으로 읽었다. AI의 점수가 아니다.",
        "",
    )


def _read_again(
    desk: ScoreDesk, knowledge: Knowledge, bundles: Sequence[SheetBundle]
) -> _Readings:
    listed = [item for bundle in bundles for item in bundle.articles]
    numbers = [item.article for item in listed]
    articles = _find_articles(desk.connection, numbers)
    for item, article in zip(listed, articles, strict=True):
        if item.title != article.title:
            # 다른 DB에서 만든 정답지면 번호가 다른 기사를 가리킨다
            raise GraphError(
                f"answer sheet: article {item.article}: expected the title "
                "on the sheet but this database has another article"
            )
    return _read_together(desk, knowledge, articles)


def _score_bundles(
    desk: ScoreDesk,
    knowledge: Knowledge,
    bundles: Sequence[SheetBundle],
    current: _Readings,
) -> list[BundleScore]:
    comparer = AnswerComparer(knowledge, desk.at)
    return [
        comparer.score(
            bundle, [current[item.article] for item in bundle.articles]
        )
        for bundle in bundles
    ]


def _add_readings(sheet: AnswerSheet, current: _Readings) -> AnswerSheet:
    """읽은 것이 앞과 달라진 기사에만 하나씩 붙인다."""
    bundles = [
        SheetBundle(
            number=bundle.number,
            checked_by=bundle.checked_by,
            articles=tuple(
                _add_reading(item, current.get(item.article))
                for item in bundle.articles
            ),
        )
        for bundle in sheet.bundles
    ]
    return AnswerSheet(bundles=tuple(bundles))


def _add_reading(
    item: SheetArticle, reading: SheetAnswer | None
) -> SheetArticle:
    if reading is None or reading == item.readings[-1]:
        return item
    return item.model_copy(update={"readings": (*item.readings, reading)})
