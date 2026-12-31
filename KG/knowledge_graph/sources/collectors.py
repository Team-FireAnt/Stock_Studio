"""자료를 받는 곳의 약속 (검증 4, 9, 25).

LS증권, 네이버, DART에서 실제로 받는 코드는 아직 없다. 받은 것을 저장하고,
화면에 보이고, AI에 넣어도 되는지 답을 받지 못했다(명세 15절 1, 2번).
답을 받으면 `Collector`의 모양대로 만들고, 꺼 둔 까닭을 적은 표에서 뺀다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from knowledge_graph.errors import GraphError, SourceDisabledError
from knowledge_graph.source_rows import (
    Article,
    Disclosure,
    Holder,
    ThemeMember,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Collected:
    """한 번에 받은 것. `bodies`는 기사의 번호마다 그 본문이다.

    `theme_members`는 하루치 목록 전부여야 한다. 덜 받은 목록을 주면 빠진
    회사가 테마에서 나간 것이 된다.
    """

    articles: Sequence[Article] = ()
    bodies: Mapping[int, str] = field(default_factory=dict)
    disclosures: Sequence[Disclosure] = ()
    holders: Sequence[Holder] = ()
    theme_members: Sequence[ThemeMember] = ()


class Collector(Protocol):
    """한 곳에서 받는 것. 켜고 끄는 단위다."""

    @property
    def source(self) -> str:
        """`원본`의 source 칸에 적는 이름."""
        ...

    @property
    def data(self) -> tuple[str, ...]:
        """받는 자료. `지식.coverage`의 data 칸에 적는 이름이다."""
        ...

    @property
    def pause_seconds(self) -> float:
        """한 번 받고 나서 쉬는 시간."""
        ...

    def collect(self, wanted: Sequence[Article]) -> Collected:
        """새로 온 것. 없으면 빈 것이고, 받지 못했으면 CollectorError다.

        `wanted`는 본문이 필요한 기사다. 급한 것이 앞이다.
        """
        ...


def create_collectors(names: Sequence[str]) -> list[Collector]:
    """켜 달라고 한 것만. 아직은 모두 켤 수 없다."""
    for name in names:
        if name not in _CLOSED_REASONS:
            raise GraphError(
                f"KG_COLLECTORS: expected one of {sorted(_CLOSED_REASONS)} "
                f"but got {name!r}"
            )
        raise SourceDisabledError(
            f"collector {name}: expected an answer to the open question "
            f"but it is still open: {_CLOSED_REASONS[name]}"
        )
    return []


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_CLOSED_REASONS = {
    "ls_news": (
        "spec 15-1, may LS news be stored, shown and given to the AI? "
        "(also 15-3 and 15-4)"
    ),
    "ls_themes": "spec 15-1, may LS themes be stored and shown?",
    "naver_news": (
        "spec 15-2, may Naver search results be stored and given to the AI?"
    ),
    "dart": "the terms for storing and showing have not been checked yet",
}
