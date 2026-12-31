"""기사 하나를 사건에 붙인다(명세 5절) (검증 5, 6, 7, 21, 26, 27, 29).

읽고 묻는 데 시간이 걸린다. 그동안은 DB에 쓰지 않고, 다 정한 다음에 한
묶음으로 넣는다.
"""

from collections.abc import Iterable, Mapping

from knowledge_graph.building.article_judge import ArticleJudge, Judgement
from knowledge_graph.building.copy_builder import sync_copies, sync_copy
from knowledge_graph.building.event_builder import EventBuilder, SavedEvent
from knowledge_graph.building.known_time import KnownClock
from knowledge_graph.building.mention_builder import save_article_mentions
from knowledge_graph.building.score_builder import save_event_scores
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.reading.article_check import NewKind
from knowledge_graph.reading.duplicates import DuplicateFinder, find_best_text
from knowledge_graph.reading.question_desk import OpenQuestion
from knowledge_graph.source_rows import Article
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.decision_rows import (
    Decision,
    find_decision,
    save_decision,
)
from knowledge_graph.storage.event_rows import EventSource, SourceReference
from knowledge_graph.storage.kind_rows import (
    KIND_NEW,
    KindValues,
    create_event_kind,
)
from knowledge_graph.storage.review_rows import (
    UNRESOLVED_NAME,
    Unresolved,
    save_unresolved,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class ArticleBuilder:
    def __init__(
        self, workspace: Workspace, events: EventBuilder, judge: ArticleJudge
    ) -> None:
        self._workspace = workspace
        self._events = events
        self._judge = judge
        self._duplicates = DuplicateFinder()

    def add(
        self,
        article: Article,
        read_from: str,
        clock: KnownClock,
        traded_values: Mapping[int, float],
    ) -> bool:
        """정했으면 True. AI가 답하지 않았으면 False이고 다시 불러야 한다."""
        original = self.remember(article)
        if original is not None:
            return self._add_copy(article, original, clock)
        judgement = self._judge.judge(article, read_from, clock())
        if judgement is None:
            return False
        if judgement.answer.is_accepted:
            self._save(
                article, read_from, judgement, clock(), traded_values
            )
        else:
            # 이 기사를 베낀 기사가 오면 그 기사를 따로 읽는다
            self._duplicates.forget(article.id)
        return True

    def find_open_questions(
        self, article: Article, read_from: str, at: int
    ) -> list[OpenQuestion]:
        """`add`를 부르기 전에 답을 받아 두면 좋은 질문."""
        if self.remember(article) is not None:
            return []
        return self._judge.find_open_questions(article, read_from, at)

    def remember(self, article: Article) -> int | None:
        """베낀 기사를 찾게 기억해 둔다. 베낀 것이면 원래 기사의 번호다."""
        graph = self._workspace.graph
        parameters = graph.parameters.find(article.published_at)
        original = self._duplicates.find_original(
            article, parameters.duplicate_similarity
        )
        self._duplicates.add(article, parameters.event_window_days, original)
        return original

    def _add_copy(
        self, copy: Article, original: int, clock: KnownClock
    ) -> bool:
        """원래 기사와 똑같이 한다. 원래 기사를 아직 못 읽었으면 기다린다."""
        workspace = self._workspace
        decision = find_decision(workspace.connection, original)
        if decision is None:
            return False
        known_at = clock()
        copied = Decision(
            article=copy.id,
            read_from=find_best_text(copy)[0],
            skip_reason=decision.skip_reason,
            is_unsure=decision.is_unsure,
            duplicate_of=original,
        )
        with workspace.open_batch(known_at) as batch:
            save_decision(batch, known_at, copied)
            sync_copy(
                workspace, self._events, batch, copy, original, known_at
            )
        return True

    def _save(
        self,
        article: Article,
        read_from: str,
        judgement: Judgement,
        known_at: int,
        traded_values: Mapping[int, float],
    ) -> None:
        workspace = self._workspace
        answer = judgement.answer
        decision = Decision(
            article=article.id,
            read_from=read_from,
            skip_reason=answer.skip_reason,
            is_unsure=any(item.is_unsure for item in answer.readings),
        )
        with workspace.open_batch(known_at) as batch:
            save_decision(batch, known_at, decision)
            self._save_new_kinds(batch, answer.new_kinds, known_at)
            _save_unknown_names(
                batch, article.id, answer.unknown_names, known_at
            )
            saved = self._attach(
                batch, article, read_from, judgement, known_at
            )
            for event in _find_rescored(saved):
                save_event_scores(
                    workspace, batch, event, known_at, traded_values
                )
            save_article_mentions(workspace, batch, article.id, known_at)

    def _save_new_kinds(
        self, batch: ChangeBatch, kinds: Iterable[NewKind], known_at: int
    ) -> None:
        """같은 이름을 또 내면 앞에 만든 것을 쓴다."""
        for kind in kinds:
            known = self._workspace.graph.event_kinds.find_place(kind.name)
            if known is None:
                values = KindValues(
                    name=kind.name,
                    meaning=kind.meaning,
                    status=KIND_NEW,
                    starts_at=known_at,
                    reason=kind.reason,
                )
                create_event_kind(batch, values)
                self._workspace.sync(known_at)

    def _attach(
        self,
        batch: ChangeBatch,
        article: Article,
        read_from: str,
        judgement: Judgement,
        known_at: int,
    ) -> list[SavedEvent]:
        """읽은 일마다 사건에 붙이고, 아닌 것으로 밝혀진 사건에서는 뗀다."""
        reference = SourceReference(article=article.id)
        pairs = zip(judgement.answer.readings, judgement.events, strict=True)
        saved = [
            self._events.save_source(
                batch,
                event,
                EventSource(reference, read_from, reading),
                known_at,
                article.is_live,
            )
            for reading, event in pairs
        ]
        moved_to = saved[0].number if saved else None
        left = [
            self._events.remove_source(
                batch, event, reference, known_at, moved_to
            )
            for event in judgement.left_events
        ]
        copied = sync_copies(
            self._workspace, self._events, batch, article.id, known_at
        )
        return [*saved, *left, *copied]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _save_unknown_names(
    batch: ChangeBatch,
    article: int,
    names: Iterable[tuple[str, str]],
    known_at: int,
) -> None:
    source = SourceReference(article=article)
    for name, reason in names:
        unresolved = Unresolved(UNRESOLVED_NAME, name, reason)
        save_unresolved(batch, known_at, source, unresolved)


def _find_rescored(saved: Iterable[SavedEvent]) -> list[int]:
    """이은 회사가 바뀐 사건. 한 번씩만 다시 계산한다."""
    return list(
        dict.fromkeys(item.number for item in saved if item.has_new_links)
    )
