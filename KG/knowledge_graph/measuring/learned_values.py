"""관계 점수에서 바로 나오는 새 값(명세 8.1). 제안일 뿐이다 (검증 17)."""

from collections.abc import Mapping, Sequence

from knowledge_graph.kinds import KIND_PASSED
from knowledge_graph.measuring.kind_result import KindResult
from knowledge_graph.measuring.relation_gap import GapSummary
from knowledge_graph.parameters import Parameters

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_kind_values(
    results: Sequence[KindResult], parameters: Parameters
) -> Mapping[str, float]:
    """연습 구간의 관계 점수의 비율. 가장 높은 종류가 1이다.

    합격하지 못한 종류는 간신히 합격할 때의 값으로 둔다. 합격한 종류가 하나도
    없으면 모두 1이다. 점수에 넣지 않는 종류(같은 고객사)는 빠진다.
    """
    names = tuple(parameters.relation_kind_value)
    passed = {
        result.kind: result.practice.same_day.gap or 0.0
        for result in results
        if result.status == KIND_PASSED and result.kind in names
    }
    if not passed:
        return dict.fromkeys(names, 1.0)
    highest = max(passed.values())
    return {
        name: round(
            passed.get(name, parameters.relation_pass_gap) / highest, _DIGITS
        )
        for name in names
    }


def find_hop_decay(
    one_hop: GapSummary, two_hops: GapSummary, parameters: Parameters
) -> float | None:
    """두 칸의 관계 점수 ÷ 한 칸의 관계 점수(0~1).

    사건이 모자라면 None이다. 한 칸의 점수가 낮게 잡아 0보다 크지 않아도
    그렇다. 우연일 수 있는 작은 수로 나누면 아무 값이나 나온다.
    """
    if min(one_hop.count, two_hops.count) < parameters.relation_pass_count:
        return None
    if one_hop.gap is None or one_hop.low is None or one_hop.low <= 0:
        return None
    if two_hops.gap is None:
        return None
    return round(min(1.0, max(0.0, two_hops.gap / one_hop.gap)), _DIGITS)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_DIGITS = 4
