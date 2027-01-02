"""수집기는 모든 공시를 넣지만 쓰는 종류만 읽는다 (검증 4)."""

from datetime import date

from kit import COMPANIES, CONTRACT_TITLE, CORRECTION_TITLE, BuildKit

from knowledge_graph.clock import now
from knowledge_graph.source_rows import Holder
from knowledge_graph.sources.source_store import save_holders
from knowledge_graph.storage.source_reader import (
    read_filed_times,
    read_used_disclosures,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

INSIDER_TITLE = "임원ㆍ주요주주특정증권등소유상황보고서"
USED_TITLES = (
    CONTRACT_TITLE,
    CORRECTION_TITLE,
    "연결재무제표기준영업(잠정)실적(공정공시)",
    "주요사항보고서(유상증자결정)",
    "투자판단 관련 주요경영사항(임상시험계획 승인)",
)
UNUSED_TITLES = (
    INSIDER_TITLE,
    "주주총회소집공고",
    "투자판단 관련 주요경영사항(특허권 취득)",
)


def test_only_used_kinds_are_read_for_the_graph(kit: BuildKit) -> None:
    for title in (*UNUSED_TITLES, *USED_TITLES):
        kit.receive_disclosure(title)
    read = read_used_disclosures(kit.connection)
    assert [item.title for item in read] == list(USED_TITLES)


def test_ownership_report_is_read_whatever_its_title(kit: BuildKit) -> None:
    """지분 관계는 제목이 아니라 보고서의 줄에서 나온다."""
    kit.receive_disclosure(INSIDER_TITLE)
    report = kit.receive_disclosure("사업보고서 (2025.12)")
    row = Holder(
        disclosure_id=report.id,
        line_no=1,
        report="최대주주",
        reporter_code=COMPANIES[0].code,
        holder_name="가상전자",
        target_name="가상소재",
        relation=None,
        percent=30.0,
        as_of=date(2025, 12, 31),
    )
    save_holders(kit.connection, [row])
    read = read_used_disclosures(kit.connection)
    assert [item.id for item in read] == [report.id]


def test_v4_unused_kind_is_not_own_news(kit: BuildKit) -> None:
    """임원 지분 보고만 낸 회사는 조용했던 회사다."""
    first, second = COMPANIES[0].code, COMPANIES[1].code
    moment = now()
    kit.receive_disclosure(INSIDER_TITLE, code=first)
    kit.receive_disclosure(INSIDER_TITLE, code=second)
    kit.receive_disclosure(CONTRACT_TITLE, code=second)
    (filed,) = read_filed_times(kit.connection, moment)
    assert filed.company_code == second
    assert len(filed.moments) == 1
