"""두 회사가 함께 움직인 기록(화면 명세 FE-GRAPH-08) (검증 4).

지난 일을 센 것일 뿐이고, 앞으로도 그렇다는 뜻이 아니다.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np

from knowledge_graph.prices.market_moves import MarketMoves
from knowledge_graph.scores.co_movement import calculate_pair_score

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MovementRecord:
    """`score`는 상관계수다. 쓸 수 없으면 None이다.

    `hit_days`는 가운데 회사가 크게 오른 날 가운데 상대도 시장 평균보다 더
    오른 날이고, `miss_days`는 그러지 못한 날이다.
    """

    score: float | None
    hit_days: tuple[date, ...]
    miss_days: tuple[date, ...]


def find_movement_record(
    window: MarketMoves, center: int, partner: int, min_rise_percent: float
) -> MovementRecord:
    """상대가 거래되지 않은 날은 어느 쪽으로도 세지 않는다."""
    is_rise_day = window.changes[:, center] >= min_rise_percent
    excess = window.excess[:, partner]
    return MovementRecord(
        score=calculate_pair_score(window, center, partner),
        hit_days=_find_days(window, is_rise_day & (excess > 0)),
        miss_days=_find_days(window, is_rise_day & (excess <= 0)),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_days(window: MarketMoves, is_found: np.ndarray) -> tuple[date, ...]:
    return tuple(window.days[i] for i in np.flatnonzero(is_found))
