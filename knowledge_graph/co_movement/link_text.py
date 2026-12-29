"""달마다의 성적을 사람이 읽는 글로 바꾼다. (검증 30)"""

from collections.abc import Sequence

from knowledge_graph.co_movement.link_check import (
    BUYER_RISE,
    HitCount,
    LinkResult,
)
from knowledge_graph.co_movement.link_score import LinkParameters
from knowledge_graph.co_movement.monthly_links import MonthLinks

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_report(
    months: Sequence[MonthLinks], parameters: LinkParameters
) -> list[str]:
    total = LinkResult()
    for month in months:
        total += month.result
    return [
        f"고객사가 {BUYER_RISE:.0%} 넘게 오른 날,"
        " 공급사가 시장 평균보다 더 오른 비율",
        f"기준: 최근 {parameters.window}거래일,"
        f" 점수 {parameters.threshold} 이상이면 선 있음",
        *(
            f"{month.started_on:%Y-%m}  {_describe_result(month.result)}"
            for month in months
        ),
        f"합계     {_describe_result(total)}",
        f"짝: 선 있음 {total.linked_pairs:,}, 없음 {total.unlinked_pairs:,},"
        f" 모름 {total.unknown_pairs:,} (달마다 다시 센 수)",
        *_LIMITS,
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LIMITS = (
    "같은 날 함께 움직인 과거 기록이다. 보고 나서 산 결과가 아니다.",
    "납품 때문인지, 업종이 같아서인지는 알 수 없다.",
    "상장폐지된 회사는 가격이 없어 빠졌다.",
)


def _describe_result(result: LinkResult) -> str:
    return (
        f"선 있음 {_describe_count(result.linked)}"
        f" / 없음 {_describe_count(result.unlinked)}"
    )


def _describe_count(count: HitCount) -> str:
    if count.rate is None:
        return "센 날 없음"
    return f"{count.total:,}번 중 {count.hits:,}번, {count.rate:.1%}"
