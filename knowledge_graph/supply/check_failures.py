"""관계로 못 만든 이유를 자세히 센다. 규칙을 정할 때 보고, 저장하지 않는다.

실행: python -m knowledge_graph.supply.check_failures 공시파일 회사파일
"""

import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

from knowledge_graph.supply.alias_file import read_aliases
from knowledge_graph.supply.build_result import BuildResult, IssueReason
from knowledge_graph.supply.company_lookup import Company, UnmatchedReason
from knowledge_graph.supply.contract_matching import MatchFailure
from knowledge_graph.supply.disclosure import Disclosure, DisclosureKind
from knowledge_graph.supply.input_files import (
    read_companies,
    read_disclosures,
)
from knowledge_graph.supply.name_cleaning import clean_name
from knowledge_graph.supply.supply_graph import (
    SupplyGraph,
    create_supply_graph,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_failure_report(
    graph: SupplyGraph, companies: Iterable[Company]
) -> list[str]:
    return [
        *_check_cancellations(graph),
        *_check_corrections(graph),
        *_check_missing_ends(graph),
        *_check_ambiguous_names(graph, companies),
        *_check_unknown_names(graph),
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_EXAMPLE_LIMIT = 8
_NAME_LIMIT = 40


def _find_issues(
    graph: SupplyGraph, reasons: set[IssueReason], detail: str | None = None
) -> list[tuple[Disclosure, BuildResult]]:
    return [
        (item, result) for item, result in graph.results
        if any(
            issue.reason in reasons and detail in (None, issue.detail)
            for issue in result.issues
        )
    ]


def _get_buyers(item: Disclosure, result: BuildResult) -> frozenset[str]:
    codes = {buyer.company.corp_code for buyer in result.buyers}
    return frozenset(codes or {clean_name(item.counterparty)} - {""})


def _check_cancellations(graph: SupplyGraph) -> list[str]:
    """종료일로 찾으면 해지가 몇 건이나 이어지는지 본다."""
    signed = defaultdict(list)
    for item, result in graph.results:
        if item.kind is DisclosureKind.SIGNED:
            signed[item.seller_corp_code].append((item, result))
    cancelled = [
        (item, result) for item, result in graph.results
        if item.kind is DisclosureKind.CANCELLED and not item.is_correction
    ]
    counts: Counter[str] = Counter()
    for item, result in cancelled:
        buyers = _get_buyers(item, result)
        contracts = {
            other_result.contract_id or other.disclosure_id
            for other, other_result in signed[item.seller_corp_code]
            if other.disclosed_on <= item.disclosed_on
            and other.contract_end == item.contract_end is not None
            and buyers and _get_buyers(other, other_result) == buyers
        }
        label = {0: "없음", 1: "하나"}.get(len(contracts), "둘 이상")
        listed = "상장사" if result.buyers else "그 밖"
        counts[f"{listed}: 종료일까지 같은 계약 {label}"] += 1
    with_day = sum(item.signed_on is not None for item, _ in cancelled)
    linked = sum(result.contract_id is not None for _, result in cancelled)
    return [
        f"== 해지 {len(cancelled)}건 (지금 규칙으로 이은 것 {linked}건,"
        f" 계약한 날이 적힌 것 {with_day}건) ==",
        *_format_counts(counts),
    ]


def _check_corrections(graph: SupplyGraph) -> list[str]:
    """고치는 날짜에 그 회사의 공시가 우리 데이터에 있는지 본다."""
    days = defaultdict(dict)
    for item, result in graph.results:
        days[item.seller_corp_code][item.disclosed_on] = result
    counts: Counter[str] = Counter()
    examples: dict[str, list[str]] = defaultdict(list)
    failed = _find_issues(
        graph, {IssueReason.UNKNOWN_CORRECTION},
        MatchFailure.NO_CONTRACT.value,
    )
    for item, result in failed:
        same_company = days[item.seller_corp_code]
        original = same_company.get(item.corrected_on)
        near = any(
            0 < abs((day - item.corrected_on).days) <= 3
            for day in same_company
        )
        if original is not None:
            reasons = {issue.reason.value for issue in original.issues}
            label = "그날 공시가 있음: " + ", ".join(sorted(reasons))
        else:
            label = "그날 공시가 없음" + (", 3일 안에는 있음" if near else "")
        counts[label] += 1
        counts["(이 중 사는 쪽이 상장사)"] += bool(result.buyers)
        examples[label].append(
            f"{item.disclosure_id} {item.seller_name} -> {item.corrected_on}"
        )
    lines = [
        f"== 계약을 못 찾은 정정 {len(failed)}건 ==", *_format_counts(counts)
    ]
    for label, texts in examples.items():
        lines += [f"-- {label}", *texts[-_EXAMPLE_LIMIT:]]
    return ["", *lines]


def _check_missing_ends(graph: SupplyGraph) -> list[str]:
    failed = _find_issues(graph, {IssueReason.NO_END_DATE})
    listed = [item for item, result in failed if result.buyers]
    return [
        "",
        f"== 종료일 모름 {len(failed)}건 (상장사에 판 것 {len(listed)}건) ==",
        *(
            f"{item.disclosure_id} {item.seller_name} -> {item.counterparty}"
            for item in listed[-_EXAMPLE_LIMIT:]
        ),
    ]


def _check_ambiguous_names(
    graph: SupplyGraph, companies: Iterable[Company]
) -> list[str]:
    same_names = defaultdict(list)
    for company in companies:
        names = (company.corp_name, company.english_name)
        for name in set(map(clean_name, names)):
            same_names[name].append(company)
    lines = ["", "== 후보가 둘 이상인 이름 =="]
    for name, count in _count_names(graph, UnmatchedReason.AMBIGUOUS):
        found = same_names[clean_name(name)]
        listed = [
            f"{company.corp_name}({company.stock_code})"
            for company in found if company.stock_code
        ]
        lines.append(
            f"{count:>6}  {name}: 후보 {len(found)}곳,"
            f" 상장사 {', '.join(listed) or '없음'}"
        )
    return lines


def _check_unknown_names(graph: SupplyGraph) -> list[str]:
    counted = Counter(dict(_count_names(graph, UnmatchedReason.UNKNOWN)))
    return ["", "== 목록에 없는 이름 ==", *_format_counts(counted)]


def _count_names(
    graph: SupplyGraph, reason: UnmatchedReason
) -> list[tuple[str, int]]:
    return Counter(
        name.written_name for _, result in graph.results
        for name in result.unmatched if name.reason is reason
    ).most_common(_NAME_LIMIT)


def _format_counts(counts: Counter[str]) -> list[str]:
    return [f"{count:>6}  {label}" for label, count in counts.most_common()]


def main(arguments: list[str]) -> None:
    companies = read_companies(Path(arguments[1]))
    graph = create_supply_graph(
        read_disclosures(Path(arguments[0])).disclosures,
        companies,
        read_aliases(Path(__file__).with_name("company_aliases.tsv")),
    )
    print("\n".join(create_failure_report(graph, companies)))


if __name__ == "__main__":
    main(sys.argv[1:])
