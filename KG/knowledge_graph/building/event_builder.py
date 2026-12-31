"""사건에 기사와 공시를 붙이고 뗀다 (검증 2, 3, 8, 23, 27).

붙이거나 뗄 때마다 붙어 있는 것 전부로 사건의 모습과 이은 회사를 다시
셈하고, 달라진 것만 새 줄로 더한다.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from knowledge_graph.building.event_state import combine_sources, create_links
from knowledge_graph.building.issue_builder import IssueBuilder
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.event_rows import (
    EventSource,
    EventValues,
    LinkValues,
    SourceReference,
    append_event,
    append_event_link,
    append_event_source,
    create_event,
    read_event,
    read_event_links,
    read_event_sources,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SavedEvent:
    """`has_new_links`가 참이면 연관 점수를 다시 계산해야 한다."""

    number: int
    has_new_links: bool


class EventBuilder:
    def __init__(self, workspace: Workspace, issues: IssueBuilder) -> None:
        self._workspace = workspace
        self._issues = issues

    def save_source(
        self,
        batch: ChangeBatch,
        event: int | None,
        source: EventSource,
        known_at: int,
        is_live: bool,
    ) -> SavedEvent:
        """`event`가 None이면 새 사건을 만든다. 다시 읽은 것이면 바꾼다."""
        if event is None:
            values = self._create_values([source], is_live)
            event = create_event(batch, known_at, values)
        append_event_source(batch, event, known_at, source)
        return self._refresh(batch, event, known_at)

    def remove_source(
        self,
        batch: ChangeBatch,
        event: int,
        reference: SourceReference,
        known_at: int,
        merged_into: int | None = None,
    ) -> SavedEvent:
        """남은 것이 없으면 사건도 떼어 낸 것이 된다.

        원래 기사를 떼면 그것을 베낀 기사도 함께 뗀다.
        """
        for source in read_event_sources(self._workspace.connection, event):
            if source.is_from(reference):
                append_event_source(batch, event, known_at, source, False)
        return self._refresh(batch, event, known_at, merged_into)

    def merge(
        self, batch: ChangeBatch, lost: int, kept: int, known_at: int
    ) -> SavedEvent:
        """`lost`에 붙은 것을 모두 `kept`로 옮긴다."""
        for source in read_event_sources(self._workspace.connection, lost):
            append_event_source(batch, lost, known_at, source, False)
            append_event_source(batch, kept, known_at, source)
        self._refresh(batch, lost, known_at, kept)
        return self._refresh(batch, kept, known_at)

    def _create_values(
        self, sources: Sequence[EventSource], is_live: bool
    ) -> EventValues:
        state = combine_sources(sources)
        reading = state.reading
        return EventValues(
            kind=self._workspace.find_event_kind(reading.kind),
            stage=reading.stage,
            summary=reading.summary,
            checked_by=state.checked_by,
            is_live=is_live,
            is_unsure=reading.is_unsure,
            happened_on=reading.happened_on,
            amount=reading.amount,
            currency=reading.currency,
            counterparty=reading.counterparty,
            subject_name=reading.subject_name,
            people=reading.people,
        )

    def _refresh(
        self,
        batch: ChangeBatch,
        event: int,
        known_at: int,
        merged_into: int | None = None,
    ) -> SavedEvent:
        """붙어 있는 것으로 다시 셈해 달라진 줄만 더한다."""
        connection = self._workspace.connection
        sources = read_event_sources(connection, event)
        last = read_event(connection, event)
        if sources:
            # 실시간으로 만든 사건이라는 표시는 무엇이 더 붙어도 남는다
            values = self._create_values(sources, last.is_live)
        else:
            values = replace(last, is_active=False, merged_into=merged_into)
        if values != last:
            append_event(batch, event, known_at, values)
        links = create_links(sources)
        has_new_links = self._save_links(batch, event, links, known_at)
        if sources:
            reading = combine_sources(sources).reading
            self._issues.refresh(batch, event, reading, links, known_at)
        else:
            self._issues.remove_event(batch, event, known_at)
        return SavedEvent(event, has_new_links)

    def _save_links(
        self,
        batch: ChangeBatch,
        event: int,
        links: Sequence[LinkValues],
        known_at: int,
    ) -> bool:
        """이은 회사나 역할이 달라졌으면 True. 글만 늘었으면 False."""
        known = {
            _find_key(link): link
            for link in read_event_links(self._workspace.connection, event)
        }
        wanted = {_find_key(link): link for link in links}
        for key, link in known.items():
            if key not in wanted:
                ended = replace(link, is_active=False)
                append_event_link(batch, event, known_at, ended)
        for key, link in wanted.items():
            if known.get(key) != link:
                append_event_link(batch, event, known_at, link)
        return _find_targets(known.values()) != _find_targets(links)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_key(
    link: LinkValues,
) -> tuple[int | None, int | None, SourceReference]:
    return link.company, link.theme, link.source


def _find_targets(
    links: Iterable[LinkValues],
) -> set[tuple[str, int | None, int | None]]:
    return {(link.role, link.company, link.theme) for link in links}
