"""거래정지와 해제 공시로 거래가 멈춘 기간을 적는다.

공시의 표에 적힌 멈춘 시각은 실제 공시와 항목 이름을 맞춰 보기 전이라 쓰지
않는다. 공시를 안 때부터 멈춘 것으로 본다.
"""

from knowledge_graph.building.workspace import Workspace
from knowledge_graph.disclosures.titles import DisclosureTitle
from knowledge_graph.storage.change_writer import ChangeBatch


def save_trading_gap(
    workspace: Workspace,
    batch: ChangeBatch,
    title: DisclosureTitle,
    company: int,
    known_at: int,
) -> None:
    """이미 멈춘 회사를 또 멈추거나, 안 멈춘 회사를 풀지 않는다."""
    graph = workspace.graph
    place = graph.companies.find_by_number(company)
    if place is None or title.is_correction:
        return
    gap = graph.trading_gaps.find_open(place, known_at)
    if title.is_trading_resumed and gap is not None:
        values = {
            "known_at": known_at,
            "company_id": company,
            "stopped_at": gap.stopped_at,
            "resumed_at": known_at,
            "reason": title.name,
        }
        batch.append("trading_gaps", gap.number, values)
    if not title.is_trading_resumed and gap is None:
        values = {
            "known_at": known_at,
            "company_id": company,
            "stopped_at": known_at,
            "reason": title.name,
        }
        batch.create("trading_gaps", values)
