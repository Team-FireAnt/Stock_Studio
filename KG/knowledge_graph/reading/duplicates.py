"""베낀 기사를 찾는다(명세 5.4) (검증 6).

띄어쓰기를 빼고 세 글자씩 자른 조각이 얼마나 겹치는지 본다.
"""

import re
from collections import Counter
from dataclasses import dataclass

from knowledge_graph.moments import DAY
from knowledge_graph.readings import READ_BODY, READ_SUMMARY, READ_TITLE
from knowledge_graph.source_rows import Article

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class DuplicateFinder:
    """요즘 기사의 조각을 기억해 두고 새 기사와 견준다."""

    def __init__(self) -> None:
        self._articles: dict[int, _KnownArticle] = {}
        self._articles_by_piece: dict[tuple[str, str], set[int]] = {}

    def add(
        self, article: Article, window_days: int, original: int | None = None
    ) -> None:
        """본문이 나중에 오면 다시 부른다. 기간이 지난 기사는 잊는다."""
        self._forget_old(article.published_at - window_days * DAY)
        self.forget(article.id)
        level, text = find_best_text(article)
        pieces = create_pieces(text)
        self._articles[article.id] = _KnownArticle(
            published_at=article.published_at,
            level=level,
            pieces=pieces,
            original=article.id if original is None else original,
        )
        for piece in pieces:
            key = level, piece
            self._articles_by_piece.setdefault(key, set()).add(article.id)

    def forget(self, number: int) -> None:
        """이 기사는 이제 원래 기사로 치지 않는다."""
        known = self._articles.pop(number, None)
        if known is None:
            return
        for piece in known.pieces:
            key = known.level, piece
            self._articles_by_piece[key].discard(number)
            if not self._articles_by_piece[key]:
                del self._articles_by_piece[key]

    def find_original(self, article: Article, similarity: float) -> int | None:
        """먼저 나온 기사가 원래 기사다. 베낀 것이 아니면 None.

        베낀 기사를 또 베꼈으면 맨 처음 기사를 준다.
        """
        level, text = find_best_text(article)
        pieces = create_pieces(text)
        shared = Counter(
            number
            for piece in pieces
            for number in self._articles_by_piece.get((level, piece), ())
            if number != article.id
        )
        copied = [
            (self._articles[number].published_at, number)
            for number, count in shared.items()
            if self._is_copied(number, len(pieces), count, similarity)
        ]
        if not copied:
            return None
        original = self._articles[min(copied)[1]].original
        return None if original == article.id else original

    def _is_copied(
        self, number: int, piece_count: int, shared: int, similarity: float
    ) -> bool:
        other_count = len(self._articles[number].pieces)
        return shared / (piece_count + other_count - shared) >= similarity

    def _forget_old(self, oldest: int) -> None:
        old = [
            number
            for number, known in self._articles.items()
            if known.published_at < oldest
        ]
        for number in old:
            self.forget(number)


def find_best_text(article: Article) -> tuple[str, str]:
    """본문, 없으면 요약, 그것도 없으면 제목. 같은 것끼리만 견준다."""
    if article.body is not None:
        return READ_BODY, article.body
    if article.summary:
        return READ_SUMMARY, article.summary
    return READ_TITLE, article.title


def create_pieces(text: str) -> frozenset[str]:
    """세 글자보다 짧은 글은 통째로 한 조각이다."""
    compact = _SPACES.sub("", text)
    count = max(1, len(compact) - _PIECE_SIZE + 1)
    return frozenset(compact[i : i + _PIECE_SIZE] for i in range(count))


def calculate_similarity(first: str, second: str) -> float:
    """겹치는 조각 수 ÷ 두 글의 서로 다른 조각 수."""
    pieces, others = create_pieces(first), create_pieces(second)
    return len(pieces & others) / len(pieces | others)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_PIECE_SIZE = 3
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class _KnownArticle:
    published_at: int
    level: str
    pieces: frozenset[str]
    original: int
