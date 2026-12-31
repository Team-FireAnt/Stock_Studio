"""처리한 결과를 사람이 볼 수 있게 요약한다. (검증 1, 4, 6)"""

from collections import Counter
from collections.abc import Iterable
from datetime import datetime

from knowledge_graph.supply.build_result import IssueReason
from knowledge_graph.supply.disclosure import Disclosure
from knowledge_graph.supply.name_cleaning import clean_name
from knowledge_graph.supply.relation_view import find_visible_relations
from knowledge_graph.supply.supply_graph import SupplyGraph
from knowledge_graph.supply.unmatched_file import count_unmatched_names

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_summary(
    graph: SupplyGraph, checked_stock: str, at: datetime
) -> list[str]:
    """checked_stock은 빠진 공시가 없는지 자세히 볼 종목이다."""
    return [
        *_summarize_counts(graph),
        *_summarize_issues(graph),
        *_summarize_unmatched(graph),
        *_summarize_stock(graph, checked_stock, at),
        *_summarize_split_names(graph),
        *_summarize_corrected_cancellations(graph),
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LIST_LIMIT = 20


def _summarize_counts(graph: SupplyGraph) -> list[str]:
    disclosures = [item for item, _ in graph.results]
    linked = sum(1 for _, result in graph.results if result.buyers)
    others = [item for item in disclosures if item.received_at is None]
    received = len(disclosures) - len(others)
    unknown = sum(1 for item in others if item.disclosed_time is None)
    missing_end = sum(1 for item in disclosures if item.contract_end is None)
    last_day = max(item.disclosed_on for item in disclosures)
    pairs = {(line.from_id, line.to_id) for line in graph.relations}
    return [
        "== 전체 ==",
        f"공시: {len(disclosures)}건 ({graph.data_start} ~ {last_day})",
        f"받은 시각을 쓴 공시: {received}건",
        f"나온 시각을 쓴 공시: {len(others) - unknown}건",
        f"시각을 몰라 다음 날 0시로 둔 공시: {unknown}건",
        f"사는 상장사를 찾은 공시: {linked}건",
        f"관계 줄: {len(graph.relations)}줄, 회사 짝: {len(pairs)}쌍",
        f"종료일이 빈 공시: {missing_end}건",
    ]


def _summarize_issues(graph: SupplyGraph) -> list[str]:
    reasons = Counter(
        (issue.reason.value, issue.detail)
        for _, result in graph.results for issue in result.issues
    )
    return ["", "== 관계로 못 만든 이유 =="] + [
        f"{count:>6}  {reason}" + (f" ({detail})" if detail else "")
        for (reason, detail), count in reasons.most_common()
    ]


def _summarize_unmatched(graph: SupplyGraph) -> list[str]:
    names = [
        name for _, result in graph.results for name in result.unmatched
    ]
    reasons = Counter(name.reason.value for name in names)
    counted = count_unmatched_names(names)
    return [
        "",
        "== 못 바꾼 이름 ==",
        *(f"{count:>6}  {why}" for why, count in reasons.most_common()),
        f"-- 많이 나온 {_LIST_LIMIT}개",
        *(
            f"{count:>6}  {name.written_name} ({name.reason.value})"
            for name, count in counted[:_LIST_LIMIT]
        ),
    ]


def _summarize_stock(
    graph: SupplyGraph, stock_code: str, at: datetime
) -> list[str]:
    names = {item.stock_code: item.corp_name for item in graph.companies}
    if stock_code not in names:
        return ["", f"== {stock_code}: 회사 목록에 없음 =="]
    cleaned = clean_name(names[stock_code])
    suppliers = sorted({
        line.from_id for line in find_visible_relations(graph.relations, at)
        if line.to_id == stock_code
    })
    missed = [
        name for _, result in graph.results for name in result.unmatched
        if cleaned in clean_name(name.written_name)
    ]
    return [
        "",
        f"== {names[stock_code]} ({stock_code}) ==",
        f"지금 공급사 {len(suppliers)}곳: "
        + ", ".join(f"{names.get(code, '?')}({code})" for code in suppliers),
        f"이름이 들어 있는데 못 이은 것 {len(missed)}건",
        *(
            f"{count:>6}  {name.written_name} ({name.reason.value})"
            for name, count in count_unmatched_names(missed)[:_LIST_LIMIT]
        ),
    ]


def _summarize_split_names(graph: SupplyGraph) -> list[str]:
    # 한 이름을 둘로 잘못 나눴을 수 있어서 사람이 봐야 한다.
    split = [
        item for item, result in graph.results
        if any(
            buyer.written_name != item.counterparty.strip()
            for buyer in result.buyers
        )
    ]
    return _format_disclosures("이름을 나눠서 이은 공시", split)


def _summarize_corrected_cancellations(graph: SupplyGraph) -> list[str]:
    corrected = [
        item for item, result in graph.results
        if any(
            issue.reason is IssueReason.CORRECTED_CANCELLATION
            for issue in result.issues
        )
    ]
    return _format_disclosures("해지 공시의 정정", corrected)


def _format_disclosures(
    title: str, disclosures: Iterable[Disclosure]
) -> list[str]:
    disclosures = list(disclosures)
    return ["", f"== {title}: {len(disclosures)}건 =="] + [
        f"{item.disclosure_id}  {item.seller_name} -> {item.counterparty}"
        for item in disclosures[-_LIST_LIMIT:]
    ]
