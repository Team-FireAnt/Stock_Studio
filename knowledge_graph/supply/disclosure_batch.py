"""공시 여러 건을 차례로 처리한다."""

from collections.abc import Iterable, Mapping
from datetime import date, datetime

from knowledge_graph.supply.build_result import (
    BuildResult,
    IssueReason,
    create_issue_result,
)
from knowledge_graph.supply.disclosure import Disclosure, DisclosureKind
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation_builder import RelationBuilder

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def process_disclosures(
    builder: RelationBuilder,
    disclosures: Iterable[Disclosure],
    saved_times: Mapping[str, datetime | None] | None = None,
) -> list[tuple[Disclosure, BuildResult]]:
    """넣은 순서와 상관없이 공시한 날짜 순서로 처리한다.

    saved_times는 공시 번호 → 저장된 시각이다. 있으면 그때부터 안다.
    """
    return [
        (disclosure, _process(builder, disclosure, saved_times or {}))
        for disclosure in sorted(disclosures, key=_get_order)
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _process(
    builder: RelationBuilder,
    disclosure: Disclosure,
    saved_times: Mapping[str, datetime | None],
) -> BuildResult:
    # 공시 하나가 이상해도 나머지는 처리한다.
    try:
        return builder.process_disclosure(
            disclosure, saved_times.get(disclosure.disclosure_id)
        )
    except SupplyError as error:
        return create_issue_result(
            disclosure, IssueReason.UNREADABLE, str(error)
        )


def _get_order(disclosure: Disclosure) -> tuple[date, bool, bool, str]:
    # 공시 번호는 올라온 순서가 아닐 수 있다. 같은 날이면 새 계약, 정정,
    # 해지 순서로 처리해야 앞 공시를 찾을 수 있다.
    return (
        disclosure.disclosed_on,
        disclosure.kind is DisclosureKind.CANCELLED,
        disclosure.is_correction,
        disclosure.disclosure_id,
    )
