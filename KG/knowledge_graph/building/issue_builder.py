"""이어지는 사건을 이슈로 묶는다(명세 5.5) (검증 21).

순서는 시간 순서일 뿐이다. 앞의 일이 원인이라는 뜻이 아니다. 회사와 종류만
같다고 잇지 않는다.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.company_names import simplify_name
from knowledge_graph.graph.event_lookup import (
    find_event,
    find_events_without_subject,
    find_first_known,
    find_subject_events,
)
from knowledge_graph.moments import DAY, convert_datetime
from knowledge_graph.readings import Reading
from knowledge_graph.storage.change_writer import ChangeBatch
from knowledge_graph.storage.event_rows import LinkValues, read_event

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class IssueBuilder:
    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    def refresh(
        self,
        batch: ChangeBatch,
        event: int,
        reading: Reading,
        links: Sequence[LinkValues],
        known_at: int,
    ) -> None:
        """이을 사건을 다시 찾아, 더는 맞지 않는 이슈에서 빼고 새로 넣는다."""
        self._workspace.sync(known_at)
        connection = self._workspace.connection
        matches = self._find_matches(event, reading, links, known_at)
        for issue in _find_issues(connection, event):
            if not matches.intersection(_read_members(connection, issue)):
                self._leave_issue(batch, issue, event, known_at)
        for earlier in _sort_by_time(connection, matches):
            self._save_pair(batch, earlier, event, known_at)

    def remove_event(
        self, batch: ChangeBatch, event: int, known_at: int
    ) -> None:
        """떼어 낸 사건을 모든 이슈에서 뺀다."""
        for issue in _find_issues(self._workspace.connection, event):
            self._leave_issue(batch, issue, event, known_at)

    def _find_matches(
        self,
        event: int,
        reading: Reading,
        links: Sequence[LinkValues],
        known_at: int,
    ) -> set[int]:
        """상대나 이름이 같거나, 글에 직접 적혀 있는 사건."""
        candidates = self._find_candidates(event, reading, links, known_at)
        names = _read_names(self._workspace.connection, candidates)
        partner = self._find_partner_key(reading.counterparty)
        subject_name = _simplify(reading.subject_name)
        same = {
            number
            for number, (counterparty, name) in names.items()
            if _is_same(partner, self._find_partner_key(counterparty))
            or _is_same(subject_name, _simplify(name))
        }
        return same | candidates.intersection(reading.earlier_events)

    def _find_candidates(
        self,
        event: int,
        reading: Reading,
        links: Sequence[LinkValues],
        known_at: int,
    ) -> set[int]:
        """주인공이 같거나 둘 다 없고, 정해 둔 날수 안에 안 사건."""
        graph = self._workspace.graph
        window = graph.parameters.find(known_at).issue_window_days * DAY
        first_known = find_first_known(graph, event)
        first, last = first_known - window, first_known + window
        subjects = [
            graph.companies.find_by_number(link.company)
            for link in links
            if link.role == "subject" and link.company is not None
        ]
        if subjects:
            found = {
                number
                for company in subjects
                if company is not None
                for number in find_subject_events(graph, company, known_at)
                if first <= find_first_known(graph, number) <= last
            }
        elif reading.unlisted_names:
            # 우리 목록에 없는 회사라 같은 회사인지 확실하지 않다
            found = set()
        else:
            found = set(
                find_events_without_subject(graph, first, last, known_at)
            )
        return {
            number
            for number in found - {event}
            if find_event(graph, number, known_at) is not None
        }

    def _find_partner_key(self, counterparty: str | None) -> str | None:
        """우리 목록에 있는 회사면 번호, 없으면 줄인 이름."""
        if counterparty is None:
            return None
        match = self._workspace.directory.find_one(counterparty)
        if match.companies:
            return str(match.companies[0])
        return simplify_name(counterparty)

    def _save_pair(
        self, batch: ChangeBatch, earlier: int, later: int, known_at: int
    ) -> None:
        """앞 사건이 속한 이슈마다 넣는다. 없으면 둘로 새 이슈를 만든다."""
        connection = self._workspace.connection
        issues = _find_issues(connection, earlier)
        if not issues:
            self._create_issue(batch, (earlier, later), known_at)
        for issue in issues:
            self._add_event(batch, issue, later, known_at)

    def _create_issue(
        self, batch: ChangeBatch, events: tuple[int, ...], known_at: int
    ) -> None:
        connection = self._workspace.connection
        first, *others = _sort_by_time(connection, events)
        values = {
            "known_at": known_at,
            "name": _find_name(connection, first),
            "event_id": first,
            "order": 1,
            "status": "active",
        }
        issue = batch.create("issues", values)
        for event in others:
            self._add_event(batch, issue, event, known_at)

    def _add_event(
        self, batch: ChangeBatch, issue: int, event: int, known_at: int
    ) -> None:
        """늦게 이은 옛 사건이 끼어들면 뒤의 순서도 새 줄로 고친다."""
        connection = self._workspace.connection
        members = _read_members(connection, issue)
        if event in members:
            return
        ordered = _sort_by_time(connection, (*members, event))
        for order, number in enumerate(ordered, 1):
            last = members.get(number)
            if last is None or last.order != order:
                member = _Member(_find_issue_name(members), order)
                self._save_member(
                    batch, issue, number, member, known_at, True
                )

    def _leave_issue(
        self, batch: ChangeBatch, issue: int, event: int, known_at: int
    ) -> None:
        """사건 하나만 남으면 이슈가 아니다."""
        members = _read_members(self._workspace.connection, issue)
        others = [number for number in members if number != event]
        removed = [event, *others] if len(others) == 1 else [event]
        for number in removed:
            self._save_member(
                batch, issue, number, members[number], known_at, False
            )

    def _save_member(
        self,
        batch: ChangeBatch,
        issue: int,
        event: int,
        member: "_Member",
        known_at: int,
        is_active: bool,
    ) -> None:
        values = {
            "known_at": known_at,
            "name": member.issue_name,
            "event_id": event,
            "order": member.order,
            "status": "active" if is_active else "removed",
        }
        batch.append("issues", issue, values)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Member:
    issue_name: str
    order: int


def _find_issues(connection: Connection, event: int) -> list[int]:
    rows = connection.execute(
        "SELECT issue_id FROM ("
        "  SELECT DISTINCT ON (issue_id) issue_id, status FROM 지식.issues"
        "  WHERE event_id = %s ORDER BY issue_id, seq DESC"
        ") AS latest WHERE status = 'active' ORDER BY issue_id",
        [event],
    ).fetchall()
    return [row[0] for row in rows]


def _read_members(connection: Connection, issue: int) -> dict[int, _Member]:
    """이슈에 지금 들어 있는 사건마다의 순서."""
    rows = connection.execute(
        'SELECT event_id, name, "order" FROM ('
        "  SELECT DISTINCT ON (event_id) * FROM 지식.issues"
        "  WHERE issue_id = %s ORDER BY event_id, seq DESC"
        ") AS latest WHERE status = 'active' ORDER BY \"order\"",
        [issue],
    ).fetchall()
    return {event: _Member(name, order) for event, name, order in rows}


def _sort_by_time(
    connection: Connection, events: Iterable[int]
) -> list[int]:
    """처음 안 시각 순서."""
    numbers = list(events)
    rows = connection.execute(
        "SELECT event_id, known_at FROM 지식.events "
        "WHERE event_id = seq AND event_id = ANY(%s)",
        [numbers],
    ).fetchall()
    known_at = {event: convert_datetime(moment) for event, moment in rows}
    return sorted(numbers, key=lambda event: (known_at[event], event))


def _read_names(
    connection: Connection, events: Iterable[int]
) -> dict[int, tuple[str | None, str | None]]:
    """사건마다 마지막 줄의 계약 상대와 제품·재판의 이름."""
    rows = connection.execute(
        "SELECT DISTINCT ON (event_id) event_id, counterparty, subject_name "
        "FROM 지식.events WHERE event_id = ANY(%s) "
        "ORDER BY event_id, seq DESC",
        [list(events)],
    ).fetchall()
    return {event: (partner, name) for event, partner, name in rows}


def _simplify(name: str | None) -> str | None:
    return None if name is None else simplify_name(name)


def _is_same(first: str | None, second: str | None) -> bool:
    """둘 다 적혀 있을 때만 견준다."""
    return first is not None and first == second


def _find_name(connection: Connection, event: int) -> str:
    """제품이나 재판의 이름이 있으면 그것, 없으면 첫 사건의 요약이다."""
    values = read_event(connection, event)
    return values.subject_name or values.summary


def _find_issue_name(members: Mapping[int, _Member]) -> str:
    return next(iter(members.values())).issue_name
