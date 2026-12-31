"""AI에게 하는 두 가지 좁은 질문 (검증 5, 30).

하나는 기사에서 정해진 칸을 채우는 것, 다른 하나는 두 글이 같은 일인지
고르는 것이다. 중요한지, 호재인지는 묻지 않는다.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 묻는 말을 바꾸면 올린다. 올리면 같은 기사도 다시 묻는다.
INSTRUCTION_VERSION = 1


@dataclass(frozen=True)
class KindChoice:
    """AI가 고를 수 있는 사건의 종류."""

    name: str
    meaning: str


@dataclass(frozen=True)
class ArticleQuestion:
    """기사 하나. `text`는 요약이나 본문이고, 제목만 있으면 None이다."""

    read_from: str
    published_on: date
    title: str
    text: str | None
    kinds: Sequence[KindChoice]

    @property
    def source_text(self) -> str:
        """근거 문장이 글자 그대로 있어야 하는 글."""
        return self.title if self.text is None else f"{self.title}\n{self.text}"

    @property
    def question_hash(self) -> str:
        """종류의 목록은 넣지 않는다. 목록이 늘어도 다시 묻지 않게 한다."""
        parts = (self.read_from, str(self.published_on), self.source_text)
        return _create_hash("article", parts)


@dataclass(frozen=True)
class SameEventQuestion:
    """새로 들어온 일과 이미 아는 사건이 같은 일인가."""

    new_summary: str
    new_text: str
    known_summary: str
    known_text: str

    @property
    def question_hash(self) -> str:
        parts = (
            self.new_summary,
            self.new_text,
            self.known_summary,
            self.known_text,
        )
        return _create_hash("same_event", parts)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_hash(name: str, parts: Sequence[str]) -> str:
    text = json.dumps([name, INSTRUCTION_VERSION, *parts], ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()
