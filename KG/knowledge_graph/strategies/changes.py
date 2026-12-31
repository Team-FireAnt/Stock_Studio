"""전략 실행기에 보내는 것(명세 9.1, 9.2) (검증 15).

실시간으로 하나씩 보낼 때와 백테스트로 한꺼번에 줄 때가 같은 모양이다. 문법과
보내는 방법은 아직 정하지 않았다([확인] 5). 정하면 바깥 모양은 다른 답과
마찬가지로 `api/shapes.py`에서 만든다.

회사와 테마는 메모리의 자리로 적는다. `no`는 바뀐 것의 번호, `at`은 안
시각이다.
"""

from dataclasses import dataclass

from knowledge_graph.graph.event_lookup import EventScore


@dataclass(frozen=True)
class RelationChange:
    """이어진 선의 줄 하나. `is_active`가 거짓이면 끊긴 것이다.

    `starts_at`부터 `ends_at` 전까지 쓸 수 있다. 기간이 끝나는 것은 따로
    알리지 않으므로 받는 쪽이 `ends_at`을 본다.
    """

    no: int
    at: int
    relation: int
    kind: str
    from_company: int
    to_company: int | None
    to_theme: int | None
    starts_at: int
    ends_at: int | None
    is_active: bool
    strength: float | None
    strength_back: float | None


@dataclass(frozen=True)
class EventChange:
    """사건 하나의 그때 모습 전부. 앞에 받은 것을 통째로 바꾼다.

    `is_late`면 너무 늦게 확인한 것이라 주문하지 않고 기록만 한다.
    `usual_ratio`는 주인공의 기사가 평소의 몇 배인지이고, 모르면 None이다.
    """

    no: int
    at: int
    event: int
    kind: str
    stage: str
    checked_by: str
    is_late: bool
    subjects: tuple[int, ...]
    mentioned: tuple[int, ...]
    themes: tuple[int, ...]
    scores: tuple[EventScore, ...]
    usual_ratio: float | None


@dataclass(frozen=True)
class EventRemoval:
    """앞에 보낸 사건을 떼었거나, 다른 사건과 합쳤거나, 확인을 물렀다."""

    no: int
    at: int
    event: int


@dataclass(frozen=True)
class CoverageChange:
    """자료 하나를 `since`부터 아는지, 모르는지.

    회사의 것이 따로 오면 그 회사는 그것을 쓰고, 없으면 `company`가 None인
    전체의 것을 쓴다. 한 번도 오지 않은 자료는 "모름"이다.
    """

    no: int
    at: int
    data: str
    company: int | None
    is_known: bool
    since: int


type Change = RelationChange | EventChange | EventRemoval | CoverageChange


@dataclass(frozen=True)
class FeedPart:
    """`no`까지 모두 담겼다. 다음에는 그 번호 다음부터 묻는다."""

    no: int
    changes: tuple[Change, ...]
