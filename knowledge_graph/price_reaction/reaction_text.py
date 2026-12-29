"""센 결과를 문장으로 쓴다. (검증 20, 21)

과거에 있었던 횟수만 말한다. 원인이나 앞으로의 가격은 말하지 않는다.
"""

from collections import Counter
from collections.abc import Sequence

from knowledge_graph.price_reaction.disclosure_days import Role
from knowledge_graph.price_reaction.event_builder import StockResult
from knowledge_graph.price_reaction.reaction_count import (
    RoleCount,
    Tally,
    count_reactions,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

LIMITS = (
    "과거에 있었던 횟수예요. 공시가 주가를 움직였다는 뜻이 아니에요.",
    "장이 끝나기 전에 나온 공시는 전날 종가와 그날 종가를, 끝난 뒤에 나온"
    " 공시는 그날 종가와 다음 거래일 종가를 비교했어요. 장중 공시에는"
    " 공시가 나오기 전의 움직임도 섞여 있어요.",
    "상장폐지된 회사는 가격이 없어 빠졌어요."
    " 시장을 옮긴 회사도 지금 속한 시장과 비교했어요.",
)


def create_report(results: Sequence[StockResult], title: str) -> list[str]:
    market = _find_market_name(results)
    lines = [f"== {title} =="]
    for role in Role:
        lines += _describe_role(count_reactions(results, role), market)
        lines += _describe_skipped(results, role)
    if len(results) == 1:
        lines += ["", *_describe_quiet_days(results[0], market)]
    return [*lines, "", *(f"- {limit}" for limit in LIMITS)]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 이보다 적으면 비율을 믿기 어렵다고 적는다.
_FEW_EVENTS = 20
_MARKET_NAMES = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}


def _find_market_name(results: Sequence[StockResult]) -> str:
    names = {_MARKET_NAMES[result.market] for result in results}
    return names.pop() if len(names) == 1 else "속한 시장의 지수"


def _describe_role(count: RoleCount, market: str) -> list[str]:
    head = ["", f"[{count.role.value}] 종목 {count.stock_count:,}개"]
    if count.ups.total == 0:
        return [*head, "셀 수 있는 공급계약 공시가 없어요."]
    lines = [
        *head,
        f"공급계약 공시 {_format_tally(count.ups)},"
        f" 그 하루에 {market}보다 더 올랐어요."
        f" {_compare_with_quiet(count.ups)}",
    ]
    if count.big_ups.total == 0:
        return [*lines, "평소를 알 만큼 앞선 가격이 없어요."]
    return [
        *lines,
        f"평소보다 크게 오른 것은 {_format_tally(count.big_ups)}이에요."
        f" {_compare_with_quiet(count.big_ups)}",
        f"평소보다 크게 내린 것은 {_format_tally(count.big_downs)}이에요."
        f" {_compare_with_quiet(count.big_downs)}",
    ]


def _format_tally(tally: Tally) -> str:
    share = tally.hits / tally.total
    few = "" if tally.total >= _FEW_EVENTS else ", 횟수가 적어요"
    return f"{tally.total:,}번 중 {tally.hits:,}번({share:.1%}{few})"


def _compare_with_quiet(tally: Tally) -> str:
    share = tally.expected / tally.total
    chance = (
        "우연으로도 나올 수 있는 차이예요" if tally.is_common_by_chance
        else "우연만으로는 드문 차이예요"
    )
    return (
        f"공시가 없던 날의 비율({share:.1%})이면"
        f" {tally.expected:,.1f}번이에요. {chance}."
    )


def _describe_skipped(
    results: Sequence[StockResult], role: Role
) -> list[str]:
    counts: Counter[str] = Counter()
    for result in results:
        for (skipped_role, reason), number in result.skipped.items():
            if skipped_role is role:
                counts[reason] += number
    return [
        f"세지 않은 것: {reason} {number:,}번"
        for reason, number in counts.most_common()
    ]


def _describe_quiet_days(result: StockResult, market: str) -> list[str]:
    if result.quiet_days == 0:
        return ["견줄 공시 없던 날이 없어요."]
    share = result.quiet_ups / result.quiet_days
    return [
        f"공시가 없던 날 {result.quiet_days:,}번 중"
        f" {result.quiet_ups:,}번({share:.1%}), 그 하루에 {market}보다"
        " 더 올랐어요."
    ]
