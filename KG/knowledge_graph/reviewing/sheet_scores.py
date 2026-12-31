"""읽은 것을 정답지와 견준다(명세 5.7).

뺄지 남길지, 일마다의 종류, 단계, 주인공 회사, 테마가 모두 같아야 맞은 것이다.
하나라도 다르면 그 기사는 틀렸다.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from knowledge_graph.building.knowledge import Knowledge
from knowledge_graph.company_names import simplify_name
from knowledge_graph.errors import GraphError
from knowledge_graph.kinds import SKIP_REASONS, STAGES
from knowledge_graph.reviewing.answer_sheet import (
    SheetAnswer,
    SheetArticle,
    SheetBundle,
    SheetEvent,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HitCount:
    """`count`개 가운데 `hits`개를 맞혔다."""

    hits: int
    count: int

    @property
    def rate(self) -> float:
        return self.hits / self.count


@dataclass(frozen=True)
class ArticleScore:
    """`problems`는 지금 다른 점이다. 비어 있으면 맞고, None이면 모른다.

    `was_right`는 한 번이라도 맞았던 적이 있는가다.
    """

    article: SheetArticle
    problems: tuple[str, ...] | None
    was_right_at_first: bool
    was_right: bool

    @property
    def is_broken(self) -> bool:
        """맞던 것이 틀려졌다."""
        return self.was_right and bool(self.problems)


@dataclass(frozen=True)
class BundleScore:
    number: int
    articles: tuple[ArticleScore, ...]

    @property
    def first(self) -> HitCount:
        """처음 본 때의 것. 규칙을 고친 뒤에도 바뀌지 않는다."""
        hits = sum(item.was_right_at_first for item in self.articles)
        return HitCount(hits, len(self.articles))

    @property
    def current(self) -> HitCount | None:
        """답이 없는 기사가 하나라도 있으면 모른다."""
        return _count_hits(self.articles)

    @property
    def held_back(self) -> HitCount | None:
        """따로 빼 둔 것만."""
        return _count_hits(
            [item for item in self.articles if item.article.is_held_back]
        )


class AnswerComparer:
    """이름을 다르게 적었어도 같은 회사나 같은 종류면 같다고 본다."""

    def __init__(self, knowledge: Knowledge, at: int) -> None:
        self._kinds = knowledge.graph.event_kinds
        self._directory = knowledge.directory
        self._at = at

    def score(
        self, bundle: SheetBundle, current: Sequence[SheetAnswer | None]
    ) -> BundleScore:
        """`current`는 기사마다 지금 읽은 것이다. 답이 없으면 None이다."""
        return BundleScore(
            number=bundle.number,
            articles=tuple(
                self._score_article(article, reading)
                for article, reading in zip(
                    bundle.articles, current, strict=True
                )
            ),
        )

    def find_problems(
        self, right: SheetAnswer, reading: SheetAnswer
    ) -> tuple[str, ...]:
        """다른 점. 비어 있으면 맞았다."""
        if right.skip is not None:
            is_same = reading.skip is not None
            return () if is_same else (f"{right.skip}: 빼야 하는데 남김",)
        if reading.skip is not None:
            return (f"{reading.skip}: 남겨야 하는데 뺌",)
        if not reading.events:
            return ("믿지 못할 답이라 아무것도 읽지 못함",)
        if len(right.events) != len(reading.events):
            return ("일의 개수가 다름",)
        rights = Counter(map(self._simplify, right.events))
        read = Counter(map(self._simplify, reading.events))
        pairs = zip(
            (rights - read).elements(), (read - rights).elements(), strict=True
        )
        return tuple(
            problem for pair in pairs for problem in _list_differences(*pair)
        )

    def _score_article(
        self, article: SheetArticle, current: SheetAnswer | None
    ) -> ArticleScore:
        self._check_right(article)
        were_right = [
            not self.find_problems(article.right, reading)
            for reading in article.readings
        ]
        return ArticleScore(
            article=article,
            problems=(
                None
                if current is None
                else self.find_problems(article.right, current)
            ),
            was_right_at_first=were_right[0],
            was_right=any(were_right),
        )

    def _check_right(self, article: SheetArticle) -> None:
        """잘못 적은 정답은 언제까지나 틀린 것으로 세므로 먼저 알린다."""
        where, right = f"answer sheet: article {article.article}", article.right
        if (right.skip is None) == (not right.events):
            raise GraphError(f"{where}: expected either skip or events")
        if right.skip is not None and right.skip not in SKIP_REASONS:
            raise GraphError(
                f"{where}: expected skip among {SKIP_REASONS} "
                f"but got {right.skip!r}"
            )
        for event in right.events:
            if self._kinds.find_place(event.kind) is None:
                raise GraphError(f"{where}: unknown kind {event.kind!r}")
            if event.stage not in STAGES:
                raise GraphError(f"{where}: unknown stage {event.stage!r}")

    def _simplify(self, event: SheetEvent) -> "_SimpleEvent":
        return _SimpleEvent(
            kind=self._find_kind(event.kind),
            stage=event.stage,
            companies=frozenset(map(self._find_company, event.companies)),
            themes=frozenset(map(simplify_name, event.themes)),
        )

    def _find_kind(self, name: str) -> str:
        """합친 종류는 남은 쪽의 이름으로 본다."""
        place = self._kinds.find_place(name)
        if place is None:
            return name
        return self._kinds.find_confirmed_name(place, self._at) or name

    def _find_company(self, name: str) -> int | str:
        """우리 목록에 없는 회사는 이름으로 견준다."""
        companies = self._directory.find_one(name).companies
        return companies[0] if companies else simplify_name(name)


def count_streak(scores: Sequence[BundleScore], pass_rate: float) -> int:
    """처음 본 묶음을 합격선 이상 맞힌 것이 가장 최근까지 몇 번 이어졌는가."""
    count = 0
    for score in reversed(scores):
        if score.first.rate < pass_rate:
            break
        count += 1
    return count


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _count_hits(articles: Sequence[ArticleScore]) -> HitCount | None:
    if not articles or any(item.problems is None for item in articles):
        return None
    hits = sum(not item.problems for item in articles)
    return HitCount(hits, len(articles))


@dataclass(frozen=True)
class _SimpleEvent:
    kind: str
    stage: str
    companies: frozenset[int | str]
    themes: frozenset[str]


def _list_differences(
    right: _SimpleEvent, reading: _SimpleEvent
) -> list[str]:
    differences = {
        f"종류: {right.kind}인데 {reading.kind}": right.kind != reading.kind,
        f"단계: {right.stage}인데 {reading.stage}": (
            right.stage != reading.stage
        ),
        "주인공 회사가 다름": right.companies != reading.companies,
        "테마가 다름": right.themes != reading.themes,
    }
    return [text for text, is_different in differences.items() if is_different]
