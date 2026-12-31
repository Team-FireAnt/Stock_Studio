"""지분 보고서와 거래정지 공시 (검증 2)."""

from datetime import date

from kit import (
    CONTRACT_TITLE,
    COVERED_FROM,
    SOURCE,
    BuildKit,
    create_contract_fields,
)

from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    open_coverage,
)
from knowledge_graph.building.holder_builder import (
    REPORT_INVESTMENT,
    REPORT_LARGE_HOLDING,
)
from knowledge_graph.clock import now
from knowledge_graph.graph.company_edges import find_relation_edges
from knowledge_graph.graph.coverage import OWNERSHIP_DATA
from knowledge_graph.graph.edges import COMPANY, Node
from knowledge_graph.graph.relation_lookup import find_customers
from knowledge_graph.kinds import OWNERSHIP, SUPPLY
from knowledge_graph.moments import DAY
from knowledge_graph.source_rows import Holder
from knowledge_graph.sources.source_store import save_holders

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

LARGEST_HOLDER = "최대주주"
HALT_TITLE = "주권매매거래정지"
RESUME_TITLE = "주권매매거래정지해제"


def test_reporter_of_investment_is_the_owner(kit: BuildKit) -> None:
    """타법인 출자현황은 보고서를 낸 회사가 가진 쪽이다."""
    _receive_report(kit, REPORT_INVESTMENT, "가상소재", "가상전자", 30.0)
    assert _list_stakes(kit) == [("가상소재", "가상전자", 0.3, "active")]


def test_reporter_of_large_holding_is_the_target(kit: BuildKit) -> None:
    """대량보유 보고는 보고서에 적힌 회사가 대상이다."""
    _receive_report(kit, REPORT_LARGE_HOLDING, "가상항공", "가상소재", 12.5)
    assert _list_stakes(kit) == [("가상항공", "가상소재", 0.125, "active")]


def test_only_listed_companies_are_linked(kit: BuildKit) -> None:
    """개인과 기관, 최대주주 현황은 잇지 않는다."""
    _receive_report(kit, REPORT_LARGE_HOLDING, "홍길동", "가상소재", 20.0)
    _receive_report(kit, LARGEST_HOLDER, "가상항공", "가상소재", 20.0)
    assert _list_stakes(kit) == []


def test_small_stake_is_not_linked(kit: BuildKit) -> None:
    minimum = kit.graph.parameters.find(now()).ownership_min_percent
    percent = minimum - 0.1
    _receive_report(kit, REPORT_INVESTMENT, "가상소재", "가상전자", percent)
    assert _list_stakes(kit) == []


def test_v2_stake_missing_from_next_report_ends(kit: BuildKit) -> None:
    _open_ownership(kit)
    _receive_report(kit, REPORT_INVESTMENT, "가상소재", "가상전자", 30.0)
    before = now()
    kit.clock.skip(DAY // 1_000_000)
    _receive_report(
        kit,
        REPORT_INVESTMENT,
        "가상소재",
        "가상항공",
        15.0,
        as_of=date(2026, 6, 30),
    )
    assert _list_stakes(kit) == [
        ("가상소재", "가상전자", 0.3, "active"),
        ("가상소재", "가상항공", 0.15, "active"),
        ("가상소재", "가상전자", 0.3, "ended"),
    ]
    assert _count_edges(kit, OWNERSHIP, before) == 1
    assert _count_edges(kit, OWNERSHIP, now()) == 1


def test_older_report_does_not_change_newer_stake(kit: BuildKit) -> None:
    """정기 보고서를 뒤늦게 받아도 지금 모습이 옛날로 돌아가지 않는다."""
    _receive_report(kit, REPORT_INVESTMENT, "가상소재", "가상전자", 30.0)
    _receive_report(
        kit,
        REPORT_INVESTMENT,
        "가상소재",
        "가상전자",
        10.0,
        as_of=date(2025, 12, 31),
    )
    assert _list_stakes(kit) == [("가상소재", "가상전자", 0.3, "active")]


def test_v2_halted_company_leaves_screen_until_it_trades(
    kit: BuildKit,
) -> None:
    """화면의 관계에서만 뺀다. 전략에 주는 답에서는 빼지 않는다."""
    kit.receive_disclosure(CONTRACT_TITLE, create_contract_fields())
    kit.run()
    before = now()
    kit.receive_disclosure(HALT_TITLE, {"사유": "-"}, code="990020")
    kit.run()
    halted = now()
    kit.clock.skip(DAY // 1_000_000)
    kit.receive_disclosure(RESUME_TITLE, {"사유": "-"}, code="990020")
    kit.run()
    counts = [
        _count_edges(kit, SUPPLY, at) for at in (before, halted, now())
    ]
    assert counts == [1, 0, 1]
    seller, buyer = kit.find_place("가상소재"), kit.find_place("가상전자")
    assert find_customers(kit.graph, seller, halted) == [buyer]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_CODES = {"가상소재": "990010", "가상전자": "990020", "가상항공": "990050"}


def _receive_report(
    kit: BuildKit,
    report: str,
    owner: str,
    target: str,
    percent: float,
    as_of: date = date(2026, 3, 31),
) -> None:
    """보고서를 낸 회사는 종류에 따라 다르다. 줄은 하나뿐이다."""
    reporter = owner if report == REPORT_INVESTMENT else target
    code = _CODES[reporter]
    disclosure = kit.receive_disclosure("지분 보고서", code=code)
    holder = Holder(
        disclosure_id=disclosure.id,
        line_no=1,
        report=report,
        reporter_code=code,
        holder_name=owner,
        target_name=target,
        relation=None,
        percent=percent,
        as_of=as_of,
    )
    save_holders(kit.connection, [holder])
    kit.run()


def _open_ownership(kit: BuildKit) -> None:
    """보고서를 받기 시작했다고 적어야 "모름"이 아니게 된다."""
    at = now()
    start = CoverageStart(OWNERSHIP_DATA, SOURCE, COVERED_FROM)
    with kit.workspace.open_batch(at) as batch:
        open_coverage(kit.workspace, batch, start, at)


def _list_stakes(kit: BuildKit) -> list[tuple[str, str, float, str]]:
    return kit.fetch_rows(
        "SELECT owner.name, target.name, r.strength, r.status "
        "FROM 지식.relations AS r "
        "JOIN 지식.companies AS owner ON owner.id = r.from_company_id "
        "JOIN 지식.companies AS target ON target.id = r.to_company_id "
        "ORDER BY r.seq"
    )


def _count_edges(kit: BuildKit, kind: str, at: int) -> int:
    center = Node(COMPANY, kit.find_place("가상소재"))
    return len(find_relation_edges(kit.graph, center, at)[kind])
