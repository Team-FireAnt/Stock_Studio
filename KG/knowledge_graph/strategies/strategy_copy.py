"""전략 실행기가 갖고 있을 복사본의 본보기 (검증 15).

실행기는 다른 팀이 만든다. 받은 것을 어떻게 쌓아야 하는지를 코드로 적어 둔
것이고, 시험에서 실시간과 백테스트의 결과를 견줄 때 쓴다.
"""

from collections.abc import Iterable

from knowledge_graph.strategies.changes import (
    Change,
    CoverageChange,
    EventChange,
    EventRemoval,
    FeedPart,
    RelationChange,
)


class StrategyCopy:
    def __init__(self) -> None:
        self.last_no = 0
        self.relations: dict[int, RelationChange] = {}
        self.events: dict[int, EventChange] = {}
        self._coverage: dict[tuple[str, int | None], CoverageChange] = {}

    def receive(self, part: FeedPart) -> None:
        """받은 것을 모두 넣은 뒤에 번호를 올린다."""
        self.apply(part.changes)
        self.last_no = part.no

    def apply(self, changes: Iterable[Change]) -> None:
        for change in changes:
            self._apply_one(change)

    def find_relations(self, at: int) -> list[RelationChange]:
        """그 시각에 살아 있는 선. 끝나는 시각은 받는 쪽이 본다."""
        return [
            relation
            for relation in self.relations.values()
            if relation.starts_at <= at
            and (relation.ends_at is None or at < relation.ends_at)
        ]

    def is_known(self, data: str, company: int | None = None) -> bool:
        """거짓이면 그 조건은 "없음"이 아니라 "모름"이다."""
        general = self._coverage.get((data, None))
        change = self._coverage.get((data, company), general)
        return change is not None and change.is_known

    def _apply_one(self, change: Change) -> None:
        match change:
            case RelationChange(is_active=True):
                self.relations[change.relation] = change
            case RelationChange():
                self.relations.pop(change.relation, None)
            case EventChange():
                self.events[change.event] = change
            case EventRemoval():
                self.events.pop(change.event, None)
            case CoverageChange():
                self._coverage[change.data, change.company] = change
