"""공시 하나로 무엇을 할지 정한다. DB에는 쓰지 않는다 (검증 2, 8, 18)."""

from dataclasses import dataclass

from knowledge_graph.building.contract_builder import (
    ContractBuilder,
    ContractPlan,
)
from knowledge_graph.building.correction_finder import find_corrected_event
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.disclosures.titles import DisclosureTitle
from knowledge_graph.errors import DisclosureError
from knowledge_graph.moments import find_day
from knowledge_graph.readings import (
    READ_DISCLOSURE,
    READ_TITLE,
    FoundName,
    Reading,
)
from knowledge_graph.source_rows import Disclosure
from knowledge_graph.storage.event_rows import (
    SourceReference,
    find_source_events,
)
from knowledge_graph.storage.review_rows import (
    UNRESOLVED_CORRECTION,
    UNRESOLVED_NAME,
    UNRESOLVED_TABLE,
    Unresolved,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DisclosurePlan:
    """`company`는 공시를 낸 회사의 번호다.

    `event`는 이 공시를 붙일 사건이고 None이면 새 사건이다. `problem`은
    사건은 만들되 사람이 봐야 하는 것이다.
    """

    title: DisclosureTitle
    company: int
    reading: Reading
    read_from: str = READ_DISCLOSURE
    event: int | None = None
    contract: ContractPlan | None = None
    problem: Unresolved | None = None

    @property
    def is_waiting(self) -> bool:
        """제목만 떴고 표는 아직 없다."""
        return self.read_from == READ_TITLE


class DisclosurePlanner:
    def __init__(
        self, workspace: Workspace, contracts: ContractBuilder
    ) -> None:
        self._workspace = workspace
        self._contracts = contracts

    def create_plan(
        self, disclosure: Disclosure, title: DisclosureTitle
    ) -> DisclosurePlan | Unresolved | None:
        """사건을 만들지 못하면 까닭(Unresolved), 할 일이 없으면 None."""
        code = disclosure.company_code
        company = self._workspace.find_company_number(code)
        if company is None:
            reason = "공시를 낸 회사가 목록에 없음"
            return Unresolved(UNRESOLVED_NAME, code, reason)
        own_event = self._find_own_event(disclosure)
        if disclosure.fields is None:
            # 무엇을 고친 것인지는 표에 있어서 정정은 표가 올 때까지 기다린다
            if title.is_correction or own_event is not None:
                return None
            reading = _create_reading(disclosure, title, company)
            return DisclosurePlan(title, company, reading, READ_TITLE)
        if title.is_supply_contract:
            return self._plan_contract(disclosure, title, company, own_event)
        return self._plan_other(disclosure, title, company, own_event)

    def _find_own_event(self, disclosure: Disclosure) -> int | None:
        """제목만 보고 먼저 만들어 둔 사건."""
        reference = SourceReference(disclosure=disclosure.id)
        events = find_source_events(self._workspace.connection, reference)
        return events[0] if events else None

    def _plan_contract(
        self,
        disclosure: Disclosure,
        title: DisclosureTitle,
        company: int,
        own_event: int | None,
    ) -> DisclosurePlan | Unresolved:
        try:
            plan = self._contracts.create_plan(disclosure, title, company)
        except DisclosureError as error:
            return Unresolved(UNRESOLVED_TABLE, disclosure.title, str(error))
        if title.is_correction and plan.problem is not None:
            return plan.problem
        return DisclosurePlan(
            title,
            company,
            plan.reading,
            event=plan.event if plan.event is not None else own_event,
            contract=plan,
            problem=plan.problem,
        )

    def _plan_other(
        self,
        disclosure: Disclosure,
        title: DisclosureTitle,
        company: int,
        own_event: int | None,
    ) -> DisclosurePlan | Unresolved:
        """정정이면 앞 사건의 새 모습, 아니면 새 사건이다."""
        reading = _create_reading(disclosure, title, company)
        if not title.is_correction:
            return DisclosurePlan(title, company, reading, event=own_event)
        connection = self._workspace.connection
        event, reason = find_corrected_event(connection, disclosure)
        if event is None:
            text = disclosure.title
            return Unresolved(UNRESOLVED_CORRECTION, text, reason or "")
        return DisclosurePlan(title, company, reading, event=event)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_reading(
    disclosure: Disclosure, title: DisclosureTitle, company: int
) -> Reading:
    """제목으로 아는 것만 적는다."""
    return Reading(
        kind=title.kind,
        stage=title.stage,
        summary=_remove_marks(disclosure.title),
        evidence=disclosure.title,
        subjects=(FoundName(company, disclosure.title),),
        happened_on=find_day(disclosure.published_at),
    )


def _remove_marks(title: str) -> str:
    """앞의 [기재정정] 같은 표시만 뺀 제목."""
    return title.rsplit("]", 1)[-1].strip()
