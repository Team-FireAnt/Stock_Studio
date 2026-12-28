"""공시 하나를 처리한 결과의 모양."""

from dataclasses import dataclass
from enum import Enum

from knowledge_graph.supply.counterparty import Buyer, UnmatchedName
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.relation import Relation


class IssueReason(Enum):
    UNREADABLE = "공시 내용을 못 읽음"
    NO_SELLER_CODE = "파는 회사의 종목코드가 없음"
    UNKNOWN_CORRECTION = "어느 계약인지 모르는 정정"
    UNKNOWN_CANCELLATION = "어느 계약인지 모르는 해지"
    CANCELLATION_WITHOUT_DAY = "계약한 날이 없는 해지"
    CORRECTED_CANCELLATION = "해지 공시의 정정"
    CORRECTION_AFTER_CANCEL = "해지된 계약의 정정"
    NO_END_DATE = "종료일 모름"
    SAME_COMPANY = "파는 회사와 사는 회사가 같음"


@dataclass(frozen=True)
class DisclosureIssue:
    """관계로 만들지 못한 이유. 사람이 나중에 확인한다."""

    disclosure: Disclosure
    reason: IssueReason
    detail: str = ""


@dataclass(frozen=True)
class BuildResult:
    """relations는 새로 더할 줄이다. 순서대로 저장해야 한다.

    contract_id는 이 공시가 말하는 계약이다. 못 찾았으면 None이다.
    """

    relations: tuple[Relation, ...] = ()
    contract_id: str | None = None
    buyers: tuple[Buyer, ...] = ()
    issues: tuple[DisclosureIssue, ...] = ()
    unmatched: tuple[UnmatchedName, ...] = ()


def create_issue_result(
    disclosure: Disclosure, reason: IssueReason, detail: str = ""
) -> BuildResult:
    issue = DisclosureIssue(disclosure, reason, detail)
    return BuildResult(issues=(issue,))
