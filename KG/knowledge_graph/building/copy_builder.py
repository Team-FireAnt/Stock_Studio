"""베낀 기사를 원래 기사와 같은 사건에 붙인다(명세 5.4) (검증 6, 23)."""

from collections.abc import Sequence
from dataclasses import replace

from psycopg import Connection

from knowledge_graph.building.event_builder import EventBuilder, SavedEvent
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.reading.duplicates import find_best_text
from knowledge_graph.reading.source_texts import cut_article, format_article
from knowledge_graph.reading.written_text import find_written
from knowledge_graph.readings import FoundName, Reading
from knowledge_graph.source_rows import Article
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.decision_rows import find_copies
from knowledge_graph.storage.event_rows import (
    EventSource,
    SourceReference,
    find_source_events,
    read_event_sources,
)
from knowledge_graph.storage.source_reader import read_articles

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def sync_copy(
    workspace: Workspace,
    events: EventBuilder,
    batch: ChangeBatch,
    copy: Article,
    original: int,
    known_at: int,
) -> list[SavedEvent]:
    """원래 기사가 붙은 사건에만 붙어 있게 맞춘다."""
    connection = workspace.connection
    reference = SourceReference(article=copy.id)
    wanted = _find_original_sources(connection, original)
    current = find_source_events(connection, reference)
    merged_into = min(wanted, default=None)
    saved = [
        events.remove_source(batch, event, reference, known_at, merged_into)
        for event in current
        if event not in wanted
    ]
    for event, source in wanted.items():
        copied = _copy_source(copy, original, source)
        if copied not in read_event_sources(connection, event):
            saved.append(
                events.save_source(
                    batch, event, copied, known_at, copy.is_live
                )
            )
    return saved


def sync_copies(
    workspace: Workspace,
    events: EventBuilder,
    batch: ChangeBatch,
    original: int,
    known_at: int,
) -> list[SavedEvent]:
    """원래 기사를 다시 읽어 붙은 사건이 바뀌면 베낀 기사도 따라간다."""
    connection = workspace.connection
    levels = {
        decision.article: decision.read_from
        for decision in find_copies(connection, original)
    }
    if not levels:
        return []
    return [
        saved
        for article in read_articles(connection, list(levels))
        for saved in sync_copy(
            workspace,
            events,
            batch,
            cut_article(article, levels[article.id]),
            original,
            known_at,
        )
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_original_sources(
    connection: Connection, original: int
) -> dict[int, EventSource]:
    """원래 기사가 붙은 사건마다, 거기서 읽은 것."""
    reference = SourceReference(article=original)
    return {
        event: source
        for event in find_source_events(connection, reference)
        for source in read_event_sources(connection, event)
        if source.reference == reference
    }


def _copy_source(
    copy: Article, original: int, source: EventSource
) -> EventSource:
    """근거 문장은 베낀 기사에도 글자 그대로 있어야 한다."""
    text = format_article(copy)
    return EventSource(
        reference=SourceReference(article=copy.id),
        read_from=find_best_text(copy)[0],
        reading=_copy_reading(source.reading, copy.title, text),
        duplicate_of=original,
    )


def _copy_reading(reading: Reading, title: str, text: str) -> Reading:
    return replace(
        reading,
        evidence=find_written(reading.evidence, text) or title,
        subjects=_copy_names(reading.subjects, title, text),
        mentioned=_copy_names(reading.mentioned, title, text),
        themes=_copy_names(reading.themes, title, text),
    )


def _copy_names(
    names: Sequence[FoundName], title: str, text: str
) -> tuple[FoundName, ...]:
    return tuple(
        FoundName(name.number, find_written(name.evidence, text) or title)
        for name in names
    )
